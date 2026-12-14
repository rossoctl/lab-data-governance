"""Cortex capture controls and Source inspection through the real DG API."""

from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import httpx
import psycopg
import pytest

from data_governance import db
from data_governance.api import SpansApiServer
from data_governance.processors.native_publication import lock_publication
from tests.api.conftest import _wait_port


_COLLECTION = "/api/v1/sources/cortex/instances/producer-1/reviews"
_SOURCE = "/api/sources/cortex"
_ALLOW = {
    "action": "allow",
    "state": "allowed",
    "reason": "Capture accepted; policy has not been evaluated.",
    "replacement_body_base64": None,
}


def test_missing_source_resources_return_scoped_read_errors(api_server):
    identifier = "0" * 32
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        for source, path, scope in (
            ("cortex", f"diagnostics/{identifier}", {"diagnostic_id": identifier, "view": "diagnostics"}),
            ("cortex", "diagnostics/bad-id", {"diagnostic_id": "bad-id", "view": "diagnostics"}),
            ("foreign", f"diagnostics/{identifier}", {"diagnostic_id": identifier, "view": "diagnostics"}),
            ("foreign", f"entities/{identifier}/analysis/lineage", {"entity_id": identifier, "view": "entity_analysis"}),
        ):
            url = f"/api/sources/{source}/{path}"
            response = api.get(url)
            assert response.status_code == 404
            body = response.json()
            assert body["error"]["code"] == "not_found"
            assert body["error"]["message"]
            assert body["scope"] == {"source_id": source, **scope}
            assert body["change_token"] is None
            assert body["links"]["self"] == url
            assert body["links"]["sources"] == "/api/sources"

        # The producer wire contract has its own error envelope.
        missing_decision = api.get(f"{_COLLECTION}/absent/decision")
        assert missing_decision.status_code == 404
        assert missing_decision.json() == {"error": "capture_not_found"}


def _request(body: bytes = b"{malformed\xff") -> dict:
    return {
        "id": "request-1",
        "exchange_id": "exchange-1",
        "phase": "request",
        "state": "pending",
        "method": "POST",
        "url": "https://provider.invalid/v1/responses",
        "headers": {"User-Agent": ["codex/1.0"]},
        "body_base64": base64.b64encode(body).decode(),
    }


def test_request_is_allowed_and_discoverable_before_interpretation(api_server):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        result = api.post(_COLLECTION, json=_request())
        assert result.status_code == 201
        decision = api.get(f"{_COLLECTION}/request-1/decision?wait_seconds=25")
        assert decision.status_code == 200
        assert decision.json() == _ALLOW

        sources = api.get("/api/sources").json()["items"]
        assert [entry["id"] for entry in sources] == ["cortex"]
        source = api.get(_SOURCE).json()
        diagnostics = api.get(source["links"]["diagnostics"]).json()["items"]
        assert len(diagnostics) == 1
        diagnostic = api.get(diagnostics[0]["links"]["self"]).json()
        assert diagnostic["data"]["state"] == "pending"
        assert diagnostic["data"]["producer_instance_id"] == "producer-1"
        assert diagnostic["data"]["reported_phase_id"] == "request-1"
        assert diagnostic["data"]["metadata"]["headers"] == {"User-Agent": ["codex/1.0"]}
        raw = api.get(diagnostic["links"]["raw"])
        assert raw.status_code == 200
        assert raw.headers["Content-Type"] == "application/octet-stream"
        assert raw.content == b"{malformed\xff"


def test_request_replay_and_later_cancel_survive_api_restart(api_server, configured_db):
    port = api_server.port
    url = f"http://127.0.0.1:{port}"
    review = f"{_COLLECTION}/request-1"
    initial = _request(b"\x00initial\xff")
    with httpx.Client(base_url=url) as api:
        assert api.post(_COLLECTION, json=initial).status_code == 201
        original = api.get(f"{_SOURCE}/diagnostics").json()["items"][0]

    api_server.stop(grace=5.0)
    db.close_pool()
    db.configure(configured_db)
    restarted_api = SpansApiServer(host="127.0.0.1", port=port, listen_dsn=configured_db)
    restarted_api.start()
    try:
        _wait_port("127.0.0.1", port)
        with httpx.Client(base_url=url) as api:
            assert api.post(_COLLECTION, json=initial).status_code == 200
            assert api.get(f"{review}/decision").json() == _ALLOW
            assert api.post(_COLLECTION, json=_request(b"changed")).status_code == 409
            assert api.post(_COLLECTION, json=initial | {"id": "request-2"}).status_code == 409
            cancel = {"reason": "The originating exchange ended"}
            assert api.post(f"{review}/cancel", json=cancel).status_code == 200
            assert api.post(f"{review}/cancel", json=cancel).status_code == 200
            assert api.get(f"{review}/decision").json() == _ALLOW
            diagnostics = api.get(f"{_SOURCE}/diagnostics").json()["items"]
            assert [entry["id"] for entry in diagnostics] == [original["id"]]
            assert diagnostics[0]["cancelled_at"] is not None
            raw = api.get(original["links"]["raw"])
            assert raw.status_code == 200
            assert raw.content == b"\x00initial\xff"
    finally:
        restarted_api.stop(grace=5.0)


def test_safe_metadata_is_retained_and_credentials_are_omitted(api_server, caplog):
    payload = _request(b"an unsupported provider body")
    payload["url"] = (
        "https://secret-user:secret-password@provider.invalid/v1/responses"
        "?api-version=2026-12-10&%61pi_key=secret-query&st%72eam=true#secret-fragment"
    )
    payload["headers"] = {
        "User-Agent": ["codex/1.0"],
        "X-Codex-Session-Id": ["session-fixture"],
        "Authorization": ["secret-authorization"],
        "X-Apikey": ["secret-apikey"],
        "Set-Cookie": ["secret-cookie"],
    }
    payload["content_type"] = "application/octet-stream"
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        created = api.post(_COLLECTION, json=payload)
        assert created.status_code == 201
        items = api.get(f"{_SOURCE}/diagnostics").json()["items"]
        detail = api.get(items[0]["links"]["self"])
        metadata = detail.json()["data"]["metadata"]
        assert metadata["url"] == (
            "https://provider.invalid/v1/responses?api-version=2026-12-10&st%72eam=true"
        )
        assert metadata["headers"] == {
            "User-Agent": ["codex/1.0"], "X-Codex-Session-Id": ["session-fixture"],
        }
        assert metadata["content_type"] == "application/octet-stream"
        assert "secret-" not in created.text + detail.text + caplog.text


def test_request_admission_accepts_empty_body_and_enforces_exact_limits(api_server):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=20.0) as api:
        empty = _request()
        del empty["body_base64"]
        assert api.post(_COLLECTION, json=empty).status_code == 201
        assert api.post(_COLLECTION, json=empty | {"body_base64": None}).status_code == 200
        assert api.post(_COLLECTION, json=empty | {"body_base64": ""}).status_code == 200

        max_metadata = _request(b"") | {
            "id": "metadata-max", "exchange_id": "metadata-exchange", "headers": {"X-Safe": [""]},
        }
        metadata_bytes = len(json.dumps(
            {key: value for key, value in max_metadata.items() if key != "body_base64"},
            ensure_ascii=False, separators=(",", ":"),
        ).encode())
        max_metadata["headers"]["X-Safe"][0] = "m" * ((64 << 10) - metadata_bytes)
        assert api.post(_COLLECTION, json=max_metadata).status_code == 201
        max_metadata["headers"]["X-Safe"][0] += "m"
        too_much_metadata = api.post(_COLLECTION, json=max_metadata)
        assert too_much_metadata.status_code == 413
        assert too_much_metadata.json() == {"error": "metadata_limit"}

        full_body = b"\x00" * ((32 << 20) - 3) + b"\xff\xfe\xfd"
        full = _request(full_body) | {"id": "body-max", "exchange_id": "body-exchange"}
        assert api.post(_COLLECTION, json=full).status_code == 201
        full["body_base64"] = base64.b64encode(full_body + b"\x00").decode()
        too_large = api.post(_COLLECTION, json=full)
        assert too_large.status_code == 413
        assert too_large.json() == {"error": "capture_limit"}

        items = api.get(f"{_SOURCE}/diagnostics").json()["items"]
        by_phase = {item["reported_phase_id"]: item for item in items}
        assert api.get(by_phase["request-1"]["links"]["raw"]).content == b""
        assert api.get(by_phase["body-max"]["links"]["raw"]).content == full_body


def test_invalid_envelopes_and_unknown_controls_have_bounded_errors(api_server):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        for invalid in [
            {"id": "bad/id"}, {"id": "i" * 129}, {"exchange_id": ""}, {"exchange_id": "e" * 129},
            {"method": "m" * 33}, {"url": "https://provider.invalid/" + "a" * 8192},
            {"phase": "unrecognized"}, {"state": "capturing"}, {"headers": {"X-Name": "a string"}},
            {"headers": {"X-Name": [12]}}, {"model": 12}, {"content_type": None},
            {"body_base64": "_not_base64_"}, {"body_base64": 12}, {"decision_timeout_ms": True},
        ]:
            reply = api.post(_COLLECTION, json=_request() | invalid)
            assert reply.status_code == 422, invalid
            assert len(reply.content) < 100
        for invalid in [b"not JSON", b'{"id": "duplicate", "id": "duplicate"}', b"[]"]:
            reply = api.post(_COLLECTION, content=invalid)
            assert reply.status_code == 422
            assert reply.json() == {"error": "invalid_envelope"}

        unknown = f"{_COLLECTION}/unknown"
        wait = api.get(f"{unknown}/decision?wait_seconds=25")
        cancel = api.post(f"{unknown}/cancel", json={})
        assert wait.status_code == cancel.status_code == 404
        assert wait.json() == cancel.json() == {"error": "capture_not_found"}
        assert api.get(f"{unknown}/decision?wait_seconds=31").status_code == 422
        assert api.get("/api/sources").json()["items"] == []


@contextmanager
def _reject_work_inserts(dsn: str) -> Iterator[None]:
    """Fail capture work INSERTs while keeping Source reads available."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("""
            CREATE FUNCTION reject_work_insert() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'injected capture work insert failure';
            END;
            $$;
            CREATE TRIGGER reject_work_insert BEFORE INSERT ON capture_work
            FOR EACH ROW EXECUTE FUNCTION reject_work_insert();
        """)
        try:
            yield
        finally:
            conn.execute("""
                DROP TRIGGER reject_work_insert ON capture_work;
                DROP FUNCTION reject_work_insert();
            """)


def test_create_rolls_back_if_storage_cannot_record_work(api_server, configured_db, caplog):
    payload = _request() | {"headers": {"Authorization": ["secret-fixture"]}}
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        with _reject_work_inserts(configured_db):
            unavailable = api.post(_COLLECTION, json=payload)
            assert unavailable.status_code == 503
            assert unavailable.json() == {"error": "capture_storage_unavailable"}
            assert "secret-fixture" not in caplog.text
            assert api.get(f"{_COLLECTION}/request-1/decision").status_code == 404
            sources = api.get("/api/sources")
            assert sources.status_code == 200
            assert sources.json()["items"] == []

        assert api.post(_COLLECTION, json=payload).status_code == 201
        assert api.get(f"{_COLLECTION}/request-1/decision").json() == _ALLOW
        raw = api.get(_diagnostics(api)["request-1"]["links"]["raw"])
        assert raw.status_code == 200
        assert raw.content == b"{malformed\xff"


def _response(body: bytes, **fields: object) -> dict:
    return _request(body) | {"id": "response-1", "phase": "response", "state": "capturing"} | fields


def _append(api: httpx.Client, review: str, body: bytes) -> httpx.Response:
    return api.patch(f"{review}/capture", json={"chunk_base64": base64.b64encode(body).decode()})


def _diagnostics(api: httpx.Client) -> dict[str, dict]:
    diagnostics = api.get(f"{_SOURCE}/diagnostics")
    assert diagnostics.status_code == 200
    return {
        item["reported_phase_id"]: item
        for item in diagnostics.json()["items"]
    }


def test_open_response_keeps_ordered_raw_after_a_provider_terminal_event(api_server):
    initial = b'event: response.completed\ndata: {"type":"response.completed"}\n\n'
    repeated = b"\x00same\xff"
    review = f"{_COLLECTION}/response-1"
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_response(initial)).status_code == 201
        original = _diagnostics(api)["response-1"]
        assert original["completed_at"] is None
        assert original["transport_eof_observed"] is False
        assert original["permission"] is None
        assert _append(api, review, repeated).status_code == 200
        assert _append(api, review, repeated).status_code == 200

        wait_started = time.monotonic()
        waiting = api.get(f"{review}/decision?wait_seconds=1")
        assert time.monotonic() - wait_started >= 1
        assert waiting.status_code == 202
        assert waiting.json() == {"state": "capturing"}

        current = _diagnostics(api)["response-1"]
        raw = api.get(current["links"]["raw"])
        assert raw.status_code == 200
        assert raw.content == initial + repeated + repeated
        assert raw.headers["X-Capture-Complete"] == "false"
        pinned = api.get(original["links"]["raw"])
        assert pinned.status_code == 200
        assert pinned.content == initial
        assert int(pinned.headers["X-Captured-Bytes"]) == len(raw.content)


def test_ready_allows_response_during_a_long_poll(api_server, configured_db):
    review = f"{_COLLECTION}/response-1"
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=4.0) as api,
        ThreadPoolExecutor(max_workers=1) as executor,
    ):
        assert api.post(_COLLECTION, json=_response(b'{"status":"completed"}')).status_code == 201
        assert api.get(f"{review}/decision?wait_seconds=31").status_code == 422
        waiting = executor.submit(api.get, f"{review}/decision?wait_seconds=25")
        # Give the request enough time to make its first decision query.
        time.sleep(0.35)
        assert not waiting.done()
        # A sleeping poll has released its read transaction and native publication is independent.
        with psycopg.connect(configured_db) as conn:
            conn.execute("SET LOCAL lock_timeout = '750ms'")
            conn.execute("LOCK TABLE capture_inputs IN ACCESS EXCLUSIVE MODE")
        with db.transaction() as tx:
            lock_publication(tx, [])
            assert _append(api, review, b"\n").status_code == 200
            assert api.post(f"{review}/ready", json={}).status_code == 200
            decision = waiting.result(timeout=2.0)
        assert decision.status_code == 200
        assert decision.json() == _ALLOW
        current = _diagnostics(api)["response-1"]
        assert current["completed_at"] is not None
        assert current["transport_eof_observed"] is True
        assert current["cancelled_at"] is None
        assert current["permission"] == _ALLOW
        raw = api.get(current["links"]["raw"])
        assert raw.content == b'{"status":"completed"}\n'
        assert raw.headers["X-Capture-Complete"] == "true"
        assert _append(api, review, b"late").status_code == 409


@pytest.mark.parametrize("ready_before_cancel", [False, True])
def test_response_controls_replay_with_the_original_bytes_after_restart(
    api_server, configured_db, ready_before_cancel,
):
    port = api_server.port
    url = f"http://127.0.0.1:{port}"
    initial = _response(b"initial", status_code=502)
    review = f"{_COLLECTION}/response-1"
    cancel = {"reason": "The exchange ended"}
    decision = _ALLOW if ready_before_cancel else {
        "action": "deny",
        "state": "cancelled",
        "reason": "The originating exchange ended before capture completed.",
        "replacement_body_base64": None,
    }
    with httpx.Client(base_url=url) as api:
        assert api.post(_COLLECTION, json=initial).status_code == 201
        assert _append(api, review, b"\x00prefix\xff").status_code == 200
        if ready_before_cancel:
            assert api.post(f"{review}/ready", json={}).status_code == 200
        assert api.post(f"{review}/cancel", json=cancel).status_code == 200
        original = _diagnostics(api)["response-1"]
        assert original["permission"] == decision
        assert original["cancelled_at"] is not None

    api_server.stop(grace=5.0)
    db.close_pool()
    db.configure(configured_db)
    restarted = SpansApiServer(host="127.0.0.1", port=port, listen_dsn=configured_db)
    restarted.start()
    try:
        _wait_port("127.0.0.1", port)
        with httpx.Client(base_url=url) as api:
            assert api.post(_COLLECTION, json=initial).status_code == 200
            assert api.post(
                _COLLECTION, json=_response(b"initial\x00prefix\xff", status_code=502),
            ).status_code == 409
            assert api.post(_COLLECTION, json=initial | {"id": "new-response"}).status_code == 409
            assert api.post(f"{review}/cancel", json=cancel).status_code == 200
            assert api.post(f"{review}/cancel", json={"reason": "different"}).status_code == 409
            ready = api.post(f"{review}/ready", json={})
            assert ready.status_code == (200 if ready_before_cancel else 409)
            assert _append(api, review, b"late").status_code == 409
            assert api.get(f"{review}/decision?wait_seconds=30").json() == decision
            assert _diagnostics(api) == {"response-1": original}
            detail = api.get(original["links"]["self"]).json()["data"]
            assert detail["metadata"]["status_code"] == 502
            assert detail["transport_eof_observed"] is ready_before_cancel
            raw = api.get(original["links"]["raw"])
            assert raw.content == b"initial\x00prefix\xff"
            assert raw.headers["X-Capture-Complete"] == str(ready_before_cancel).lower()
    finally:
        restarted.stop(grace=5.0)


def test_response_first_pairs_only_with_the_exact_later_request(api_server):
    review = f"{_COLLECTION}/response-1"
    foreign = _COLLECTION.replace("producer-1", "producer-2")
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_response(b"initial")).status_code == 201
        assert _append(api, review, b" suffix").status_code == 200
        assert api.post(f"{review}/ready", json={}).status_code == 200
        assert api.get(f"{review}/decision").json() == _ALLOW
        assert api.post(foreign, json=_request() | {"id": "foreign-request"}).status_code == 201
        wrong_exchange = _request() | {"id": "other-request", "exchange_id": "other-exchange"}
        assert api.post(_COLLECTION, json=wrong_exchange).status_code == 201
        unpaired = _diagnostics(api)["response-1"]
        assert unpaired["paired_capture_id"] is None

        assert api.post(_COLLECTION, json=_request()).status_code == 201
        assert api.post(_COLLECTION, json=_response(b"initial")).status_code == 200
        phases = _diagnostics(api)
        response, request = phases["response-1"], phases["request-1"]
        assert response["id"] == unpaired["id"]
        assert response["paired_capture_id"] == request["id"]
        assert request["paired_capture_id"] == response["id"]
        detail = api.get(response["links"]["self"]).json()["data"]
        assert detail["paired_capture_id"] == request["id"]
        assert detail["permission"] == _ALLOW
        assert api.get(response["links"]["raw"]).content == b"initial suffix"


def test_concurrent_appends_respect_the_accumulated_response_limit(api_server):
    limit = 10 << 20
    initial = b"z" * (limit - 2)
    review = f"{_COLLECTION}/response-1"
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=20.0) as api,
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        too_large = _response(initial + b"xyz")
        assert api.post(_COLLECTION, json=too_large).status_code == 413
        assert api.post(_COLLECTION, json=_response(initial)).status_code == 201
        attempts = {
            b"ab": executor.submit(_append, api, review, b"ab"),
            b"cd": executor.submit(_append, api, review, b"cd"),
        }
        status = {chunk: call.result().status_code for chunk, call in attempts.items()}
        assert sorted(status.values()) == [200, 413]
        accepted = next(chunk for chunk, result in status.items() if result == 200)
        current = _diagnostics(api)["response-1"]
        assert current["body_bytes"] == limit
        assert api.get(current["links"]["raw"]).content == initial + accepted


@pytest.mark.parametrize("operation", ["ready", "cancel"])
def test_response_ending_rolls_back_when_work_cannot_be_recorded(api_server, configured_db, operation):
    review = f"{_COLLECTION}/response-1"
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_response(b"initial")).status_code == 201
        original = _diagnostics(api)["response-1"]
        with _reject_work_inserts(configured_db):
            unavailable = api.post(f"{review}/{operation}", json={})
            assert unavailable.status_code == 503
            assert unavailable.json() == {"error": "capture_storage_unavailable"}
            waiting = api.get(f"{review}/decision")
            assert waiting.status_code == 202
            assert waiting.json() == {"state": "capturing"}
            assert _diagnostics(api)["response-1"] == original
            raw = api.get(original["links"]["raw"])
            assert raw.status_code == 200
            assert raw.content == b"initial"
            assert _append(api, review, b" same stream").status_code == 200

        assert api.post(f"{review}/{operation}", json={}).status_code == 200
        assert api.get(f"{review}/decision").status_code == 200
        current = _diagnostics(api)["response-1"]
        raw = api.get(current["links"]["raw"])
        assert raw.status_code == 200
        assert raw.content == b"initial same stream"


def test_response_controls_validate_envelopes_and_reject_request_reopens(api_server):
    response = f"{_COLLECTION}/response-1"
    unknown = f"{_COLLECTION}/unknown"
    request = f"{_COLLECTION}/request-1"
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_request()).status_code == 201
        assert _append(api, request, b"unexpected").status_code == 409
        assert api.post(f"{request}/ready", json={}).status_code == 409
        assert _append(api, unknown, b"unknown").status_code == 404
        assert api.post(f"{unknown}/ready", json={}).status_code == 404
        assert api.post(_COLLECTION, json=_response(b"")).status_code == 201
        for invalid in [{}, {"chunk_base64": None}, {"chunk_base64": "abc?"}, {"chunk_base64": "", "extra": 1}]:
            assert api.patch(f"{response}/capture", json=invalid).status_code == 422
        assert api.post(f"{response}/ready", json={"replacement_body_base64": ""}).status_code == 422
        assert api.get(f"{response}/decision").status_code == 202
