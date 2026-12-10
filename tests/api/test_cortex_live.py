"""Source change notices through the capture API, PostgreSQL, and HTTP."""

from __future__ import annotations

import json
import time

import httpx

from .test_cortex_capture import _COLLECTION, _SOURCE, _append, _diagnostics, _request, _response
from .test_cortex_content import _content_link, _processor
from .test_trace_events_stream import _SseReader


def _notice(reader: _SseReader, timeout: float = 3) -> dict:
    frame = reader.next_event(timeout=timeout)
    assert frame is not None
    assert frame["event"] == "change"
    return json.loads(frame["data"])


def test_catalogue_stream_starts_current_and_reconnects_at_current_state(api_server):
    assert api_server.app.state.change_hub.connected.wait(5)
    base = f"http://127.0.0.1:{api_server.port}"
    reader = _SseReader(base + "/api/sources/events")
    try:
        before = _notice(reader)
        assert before["scope"] == {"view": "sources"}
        assert before["links"]["self"] == "/api/sources"
        with httpx.Client(base_url=base) as api:
            empty = api.get(before["links"]["self"])
            assert api.get("/api/sources", headers={"If-None-Match": empty.headers["ETag"]}).status_code == 304
            assert api.post(_COLLECTION, json=_request()).status_code == 201
            after = _notice(reader)
            assert before["change_token"] != after["change_token"]
            assert api.get(after["links"]["self"]).json()["items"][0]["id"] == "cortex"
    finally:
        reader.close()

    reader = _SseReader(base + "/api/sources/events")
    try:
        assert _notice(reader) == after
    finally:
        reader.close()


def test_exchange_progress_keeps_content_and_native_tokens_independent(api_server, configured_db):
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
            time.sleep(0.05)
        assert api.post(_COLLECTION, json=_response(b'{"object":"response","output":[]}', status_code=200)).status_code == 201
        source = _SseReader(base + _SOURCE + "/events")
        selected = _SseReader(base + exchange + "/events")
        try:
            source_before = _notice(source)
            before = _notice(selected)
            assert before["scope"]["view"] == "exchange"
            assert before["links"]["self"] == exchange
            retained = api.get(content)
            assert retained.status_code == 200
            for _ in range(5):
                assert _append(api, f"{_COLLECTION}/response-1", b" ").status_code == 200
            after = _notice(selected)
            assert after["tokens"]["response_raw"] != before["tokens"]["response_raw"]
            assert after["tokens"]["request_content"] == before["tokens"]["request_content"]
            assert "response_content" not in after["tokens"]
            assert api.get(content, headers={"If-None-Match": retained.headers["ETag"]}).status_code == 304
            source_after = _notice(source)
            assert source_after["tokens"]["metadata"] != source_before["tokens"]["metadata"]
            assert source_after["tokens"]["native"] == source_before["tokens"]["native"]

            assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
            ended = _notice(selected)
            assert ended["tokens"]["response"] != after["tokens"]["response"]
            assert api.get(ended["links"]["self"]).json()["data"]["response_state"] == "complete"
            _content_link(api, process, "response-1")
            if "response_content" not in ended["tokens"]:
                ended = _notice(selected)
            assert "response_content" in ended["tokens"]
            assert ended["tokens"]["request_content"] == before["tokens"]["request_content"]
        finally:
            source.close()
            selected.close()


def test_conditional_exchange_read_changes_at_deadline_without_a_write(api_server, configured_db, monkeypatch):
    base = f"http://127.0.0.1:{api_server.port}"
    request = _request(b'{"model":"fixture","input":"fixture"}')
    request["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with httpx.Client(base_url=base) as api, _processor(configured_db) as process:
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        exchange = _diagnostics(api)["request-1"]["links"]["exchange"]
        before = api.get(exchange)
        assert before.json()["data"]["response_state"] == "waiting"
        headers = {"If-None-Match": before.headers["ETag"]}
        assert api.get(exchange, headers=headers).status_code == 304
        monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
        after = api.get(exchange, headers=headers)
        assert after.status_code == 200
        assert after.json()["data"]["response_state"] == "timed_out"
        assert not after.json()["data"]["phases"]["response"]["saved"]


def test_quiet_catalogue_stream_sends_keepalive_after_fifteen_seconds(api_server):
    base = f"http://127.0.0.1:{api_server.port}"
    reader = _SseReader(base + "/api/sources/events")
    try:
        _notice(reader)
        started = time.monotonic()
        while reader.comment_count == 0 and time.monotonic() - started < 17:
            time.sleep(0.1)
        assert reader.comment_count == 1
        assert 14 <= time.monotonic() - started < 17
    finally:
        reader.close()
