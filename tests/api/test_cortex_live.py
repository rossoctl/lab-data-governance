"""Source change notices through the capture API, PostgreSQL, and HTTP."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from math import ceil

import httpx
import pytest

from .test_cortex_capture import _COLLECTION, _SOURCE, _append, _diagnostics, _request, _response
from .test_cortex_content import _content_link, _processor


@asynccontextmanager
async def _stream(url: str):
    async with httpx.AsyncClient(timeout=httpx.Timeout(5, read=None)) as client:
        async with client.stream("GET", url) as reply:
            assert reply.status_code == 200
            assert reply.headers["Content-Type"].startswith("text/event-stream")
            yield reply.aiter_lines()


async def _notice(lines, timeout: float = 3) -> dict:
    async with asyncio.timeout(timeout):
        frame = {}
        async for line in lines:
            if not line and frame:
                assert frame["event"] == "change"
                return json.loads(frame["data"])
            if line and not line.startswith(":"):
                name, _, value = line.partition(":")
                frame[name] = value.lstrip()
    raise AssertionError("The Source stream closed before its next notice")


@pytest.mark.asyncio
async def test_catalogue_stream_starts_current_and_reconnects_at_current_state(api_server):
    assert api_server.app.state.change_hub.connected.wait(5)
    base = f"http://127.0.0.1:{api_server.port}"
    url = base + "/api/sources/events"
    async with _stream(url) as reader:
        before = await _notice(reader)
        assert before["scope"] == {"view": "sources"}
        assert before["links"]["self"] == "/api/sources"
        with httpx.Client(base_url=base) as api:
            empty = api.get(before["links"]["self"])
            assert api.get("/api/sources", headers={"If-None-Match": empty.headers["ETag"]}).status_code == 304
            assert api.post(_COLLECTION, json=_request()).status_code == 201
            after = await _notice(reader)
            assert before["change_token"] != after["change_token"]
            assert api.get(after["links"]["self"]).json()["items"][0]["id"] == "cortex"

    async with _stream(url) as reader:
        assert await _notice(reader) == after


@pytest.mark.asyncio
async def test_exchange_progress_keeps_content_and_native_tokens_independent(api_server, configured_db):
    base = f"http://127.0.0.1:{api_server.port}"
    assert api_server.app.state.change_hub.connected.wait(5)
    request = _request(b'{"model":"fixture","input":"fixture"}')
    request["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with httpx.Client(base_url=base) as api, _processor(configured_db) as process:
        assert api.post(_COLLECTION, json=request).status_code == 201
        content = _content_link(api, process)
        exchange = _diagnostics(api)["request-1"]["links"]["exchange"]
        deadline = time.monotonic() + 5
        while not api.get(exchange).json()["data"]["phases"]["request"]["native_leg"]:
            assert time.monotonic() < deadline, "Request publication did not complete"
            await asyncio.sleep(0.05)
        assert api.post(_COLLECTION, json=_response(b'{"object":"response","output":[]}', status_code=200)).status_code == 201
        async with (
            _stream(base + _SOURCE + "/events") as source,
            _stream(base + exchange + "/events") as selected,
        ):
            source_before = await _notice(source)
            before = await _notice(selected)
            assert before["scope"]["view"] == "exchange"
            assert before["links"]["self"] == exchange
            retained = api.get(content)
            assert retained.status_code == 200
            for _ in range(5):
                assert _append(api, f"{_COLLECTION}/response-1", b" ").status_code == 200
            after = await _notice(selected)
            assert after["tokens"]["response_raw"] != before["tokens"]["response_raw"]
            assert after["tokens"]["request_content"] == before["tokens"]["request_content"]
            assert "response_content" not in after["tokens"]
            assert api.get(content, headers={"If-None-Match": retained.headers["ETag"]}).status_code == 304
            source_after = await _notice(source)
            assert source_after["tokens"]["metadata"] != source_before["tokens"]["metadata"]
            assert source_after["tokens"]["native"] == source_before["tokens"]["native"]

            assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
            ended = await _notice(selected)
            assert ended["tokens"]["response"] != after["tokens"]["response"]
            assert api.get(ended["links"]["self"]).json()["data"]["response_state"] == "complete"
            _content_link(api, process, "response-1")
            async with asyncio.timeout(3):
                while "response_content" not in ended["tokens"]:
                    ended = await _notice(selected)
            assert ended["tokens"]["request_content"] == before["tokens"]["request_content"]


def test_conditional_exchange_read_changes_at_deadline_without_a_write(api_server, configured_db, monkeypatch):
    base = f"http://127.0.0.1:{api_server.port}"
    request = _request(b'{"model":"fixture","input":"fixture"}')
    request["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with httpx.Client(base_url=base) as api, _processor(configured_db) as process:
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        exchange = _diagnostics(api)["request-1"]["links"]["exchange"]
        created = datetime.fromisoformat(api.get(exchange).json()["data"]["first_observed_at"])
        age = (datetime.now(UTC) - created).total_seconds()
        monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", str(ceil(age) + 2))
        before = api.get(exchange)
        assert before.json()["data"]["response_state"] == "waiting"
        headers = {"If-None-Match": before.headers["ETag"]}
        assert api.get(exchange, headers=headers).status_code == 304
        deadline = datetime.fromisoformat(before.json()["data"]["response_due_at"])
        time.sleep(max(0, (deadline - datetime.now(UTC)).total_seconds()) + 0.05)
        after = api.get(exchange, headers=headers)
        assert after.status_code == 200
        assert after.json()["data"]["response_state"] == "timed_out"
        assert not after.json()["data"]["phases"]["response"]["saved"]


@pytest.mark.asyncio
async def test_quiet_catalogue_stream_sends_keepalive_after_fifteen_seconds(api_server):
    base = f"http://127.0.0.1:{api_server.port}"
    async with _stream(base + "/api/sources/events") as reader:
        await _notice(reader)
        started = time.monotonic()
        async with asyncio.timeout(18):
            async for line in reader:
                if line == ": keepalive":
                    assert 14 <= time.monotonic() - started < 18
                    break
            else:
                pytest.fail("The Source stream closed without a keepalive")


@pytest.mark.asyncio
async def test_catalogue_progress_notices_are_spaced_during_append_bursts(api_server):
    assert api_server.app.state.change_hub.connected.wait(5)
    base = f"http://127.0.0.1:{api_server.port}"
    review = f"{_COLLECTION}/response-1"
    with httpx.Client(base_url=base) as api:
        assert api.post(_COLLECTION, json=_response(b"{}")).status_code == 201
        async with _stream(base + "/api/sources/events") as reader:
            previous = await _notice(reader)
            await asyncio.sleep(0.25)
            assert _append(api, review, b" ").status_code == 200
            first = await _notice(reader)
            first_arrival = time.monotonic()
            for _ in range(6):
                assert _append(api, review, b" ").status_code == 200
            second = await _notice(reader)
            assert time.monotonic() - first_arrival >= 0.23
            assert len({notice["change_token"] for notice in (previous, first, second)}) == 3


@pytest.mark.asyncio
async def test_classification_refresh_leaves_the_native_graph_and_readable_content_current(api_server, configured_db):
    from data_governance.processors.classification import driver as classification
    from data_governance.processors.classification.detector import NullDetector

    assert api_server.app.state.change_hub.connected.wait(5)
    base = f"http://127.0.0.1:{api_server.port}"
    request = _request(b'{"model":"fixture","input":"A public classification example."}')
    request["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with httpx.Client(base_url=base) as api, _processor(configured_db) as process:
        assert api.post(_COLLECTION, json=request).status_code == 201
        content = _content_link(api, process)
        request_links = _diagnostics(api)["request-1"]["links"]
        detail = api.get(request_links["interaction"]).json()
        classification_url = detail["links"]["classification"]
        content_etag = api.get(content).headers["ETag"]
        graph = api.get(f"{_SOURCE}/interactions")

        async with _stream(base + _SOURCE + "/events") as reader:
            before = await _notice(reader)
            classification.drain(0, detector=NullDetector())
            after = await _notice(reader)
            assert after["tokens"]["analysis"] != before["tokens"]["analysis"]
            assert after["tokens"]["native"] == before["tokens"]["native"]
            assert api.get(classification_url).json()["data"]["legs"]["request"]["status"] == "current"
            assert api.get(content, headers={"If-None-Match": content_etag}).status_code == 304
            assert api.get(f"{_SOURCE}/interactions", headers={"If-None-Match": graph.headers["ETag"]}).status_code == 304
