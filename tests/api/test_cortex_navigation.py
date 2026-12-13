"""Source navigation through capture, the processor and the public metadata reads."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor


def test_sessions_and_threads_are_stable_across_producer_instances(api_server, configured_db):
    body = json.dumps({
        "client_metadata": {
            "x-codex-turn-metadata": '{"session_id":"session-fixture","thread_id":"thread-fixture"}',
            "session_id": "weaker-session",
        },
        "input": "private fixture message",
    }).encode()
    request = _request(body)
    request["headers"].update({"X-Codex-Thread-Id": ["weaker-thread"], "Authorization": ["secret"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for instance, phase_id in (("producer-1", "request-1"), ("producer-2", "request-2")):
            collection = _COLLECTION.replace("producer-1", instance)
            assert api.post(collection, json=request | {"id": phase_id}).status_code == 201
            _content_link(api, process, phase_id)

        source, = api.get("/api/sources").json()["items"]
        source_detail = api.get(source["links"]["self"]).json()
        assert source_detail["data"]["counts"]["sessions"] == 1
        sessions = api.get(source_detail["links"]["sessions"]).json()
        session, = sessions["items"]
        assert session["reported_id"] == "session-fixture"
        assert session["id"] != session["reported_id"]
        assert session["counts"]["exchanges"] == 2
        session_detail = api.get(session["links"]["self"]).json()
        thread, = api.get(session_detail["links"]["threads"]).json()["items"]
        assert thread["reported_id"] == "thread-fixture"
        assert thread["id"] != thread["reported_id"]
        thread_detail = api.get(thread["links"]["self"]).json()

        session_exchanges = api.get(session_detail["links"]["exchanges"]).json()
        thread_exchanges = api.get(thread_detail["links"]["exchanges"]).json()
        assert [item["id"] for item in session_exchanges["items"]] == [
            item["id"] for item in thread_exchanges["items"]
        ]
        assert [item["producer_instance_id"] for item in session_exchanges["items"]] == [
            "producer-2", "producer-1",
        ]
        assert "private fixture message" not in json.dumps(session_exchanges)
        exchange = api.get(session_exchanges["items"][0]["links"]["self"]).json()
        assert exchange["data"]["phases"]["response"] == {"saved": False, "native_leg": False}
        leg = api.get(exchange["links"]["request"]).json()
        assert leg["data"]["saved"] is True
        assert leg["data"]["native_leg"] is True
        assert exchange["data"]["phases"]["request"] == {"saved": True, "native_leg": True}
        assert session_exchanges["items"][0]["phases"]["request"]["native_leg"] is True
        assert api.get(leg["links"]["interaction"]).status_code == 200
        assert "Authorization" not in leg["data"]["metadata"]["headers"]
        assert api.get(leg["links"]["content"]).json()["data"]["items"][0]["content"][0]["text"] == "private fixture message"
        assert api.get(leg["links"]["raw"]).content == body


@pytest.mark.parametrize("has_response_context", [False, True])
def test_a_later_exact_request_reuses_the_same_response_first_exchange(api_server, configured_db, has_response_context):
    initial = b'{"object":"response","output":[]}'
    response = _response(initial, status_code=200)
    if has_response_context:
        response["headers"].update({"X-Codex-Session-Id": ["old-session"], "Thread-Id": ["old-thread"]})
    request = _request(b'{"input":"request"}')
    request["headers"].update({"X-Codex-Session-Id": ["new-session"], "Thread-Id": ["new-thread"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=response).status_code == 201
        unresolved = _diagnostics(api)["response-1"]
        assert "exchange" not in unresolved["links"]
        assert api.get(unresolved["links"]["raw"]).content == initial
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200

        old_response = _processed_diagnostic(api, "response-1")
        old_content = old_response["links"].get("content")
        assert bool(old_content) == has_response_context
        old_exchange = api.get(old_response["links"]["exchange"]).json()["data"] if old_content else None
        assert api.get(old_response["links"]["raw"]).content == initial

        foreign = _COLLECTION.replace("producer-1", "producer-2")
        assert api.post(foreign, json=request | {"id": "foreign-request"}).status_code == 201
        _content_link(api, process, "foreign-request")
        assert _diagnostics(api)["response-1"]["paired_capture_id"] is None
        if old_content:
            assert api.get(old_content).status_code == 200
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)

        current = _diagnostics(api)["response-1"]
        assert current["id"] == unresolved["id"]
        new_exchange = api.get(current["links"]["exchange"]).json()
        assert new_exchange["data"]["phases"]["response"] == {"saved": True, "native_leg": False}
        result = api.get(current["links"]["content"]).json()["data"]
        assert result["source"]["input_revision"] == old_response["input_revision"]
        assert result["status"] == old_response["interpretation"]["status"]
        if old_exchange:
            assert current["links"]["exchange"] != old_response["links"]["exchange"]
            assert new_exchange["data"]["id"] == old_exchange["id"]
            for endpoint in ("exchange", "phase", "content"):
                moved = api.get(old_response["links"][endpoint])
                assert moved.status_code == 409
                assert moved.json()["error"]["code"] == "context_changed"
                assert moved.json()["links"]["current"] == current["links"][endpoint]
                followed = api.get(moved.json()["links"]["current"],
                                   params={"expected_change_token": moved.json()["change_token"]})
                assert followed.status_code == 200, followed.text
        current_phase = api.get(current["links"]["phase"]).json()
        assert api.get(current_phase["links"]["raw"]).content == initial


def _processed_diagnostic(api, phase):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        record = _diagnostics(api)[phase]
        if record["interpretation"]["status"] != "pending":
            return record
        time.sleep(0.05)
    raise AssertionError(f"{phase} did not finish parsing")


def test_catalogue_cursors_bind_parent_and_current_snapshot(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for number in range(1, 3):
            request = _request(b'{"input":"request"}') | {
                "id": f"request-{number}", "exchange_id": f"exchange-{number}",
                "headers": {"X-Codex-Session-Id": [f"session-{number}"], "Thread-Id": ["thread"]},
            }
            assert api.post(_COLLECTION, json=request).status_code == 201
            _content_link(api, process, f"request-{number}")

        sessions = f"{_SOURCE}/sessions"
        first = api.get(sessions, params={"limit": 1}).json()
        assert first["items"][0]["reported_id"] == "session-2"
        cursor = first["page"]["next_cursor"]
        assert cursor
        next_page = api.get(sessions, params={"limit": 1, "cursor": cursor}).json()
        assert next_page["items"][0]["reported_id"] == "session-1"
        assert next_page["change_token"] == first["change_token"]
        assert next_page["page"]["has_more"] is False
        wrong_scope = api.get(first["items"][0]["links"]["threads"], params={"cursor": cursor})
        assert wrong_scope.status_code == 400
        assert wrong_scope.json()["error"]["code"] == "invalid_page"

        assert api.post(_COLLECTION, json=_response(b"open", exchange_id="exchange-2")).status_code == 201
        stale = api.get(sessions, params={"cursor": cursor})
        assert stale.status_code == 409
        assert stale.json()["error"]["code"] == "read_changed"
        assert stale.json()["change_token"] != first["change_token"]
        assert stale.json()["links"]["self"] == sessions


def test_source_retains_reported_harness_claims_with_bounded_continuation(api_server):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        curl = _request() | {
            "id": "generic-http", "exchange_id": "generic-http", "headers": {"User-Agent": ["curl/8.0"]},
        }
        assert api.post(_COLLECTION, json=curl).status_code == 201
        unknown = api.get(_SOURCE).json()["data"]["harness"]
        assert unknown["state"] == "unknown" and unknown["claims"]["count"] == 0
        agents = ("codex/1.0", "codex_cli_rs/1.0 (Fixture)", "codex-tui/1.0 (Fixture)", "claude-cli/2.0")
        for number, agent in enumerate(agents):
            request = _request() | {
                "id": f"request-{number}", "exchange_id": f"exchange-{number}",
                "headers": {"User-Agent": [agent]},
            }
            assert api.post(_COLLECTION, json=request).status_code == 201
            source = api.get(_SOURCE, params={"harness_limit": 1}).json()
            harness = source["data"]["harness"]
            assert harness["claims"]["count"] == number + 1
            assert harness["state"] == ("single" if number < 3 else "multiple")

        claims = harness["claims"]
        assert claims["items"][0]["name"] == "claude-code"
        assert claims["items"][0]["source"] == {"kind": "safe_header", "name": "user-agent"}
        more = api.get(_SOURCE, params={"harness_limit": 1, "harness_cursor": claims["page"]["next_cursor"]}).json()
        claim, = more["data"]["harness"]["claims"]["items"]
        assert claim["name"] == "codex"
        assert claim["literal"] == "codex-tui/1.0 (Fixture)"
        assert claim["first_observed_at"] == claim["last_observed_at"]
        assert more["change_token"] == source["change_token"]


def test_reported_identity_fallback_retains_ambiguity_and_canonical_omissions(api_server, configured_db):
    def request(phase_id, canonical, flat, headers):
        body = json.dumps({
            "input": "synthetic",
            "client_metadata": {"x-codex-turn-metadata": json.dumps(canonical), **flat},
        }).encode()
        return _request(body) | {"id": phase_id, "exchange_id": phase_id, "headers": headers}

    duplicate = _request(json.dumps({
        "input": "synthetic",
        "client_metadata": {
            "x-codex-turn-metadata": '{"session_id":"first","session_id":"second","thread_id":"thread"}',
        },
    }).encode()) | {"id": "duplicate", "exchange_id": "duplicate"}
    inputs = [
        duplicate,
        request("fallback", {"session_id": "canonical-session"}, {"thread_id": "flat-thread"}, {
            "Thread-Id": ["weaker-thread"], "Session-Id": ["cache-affinity"],
        }),
        request("ambiguous", {"session_id": "canonical-session"}, {}, {
            "Thread-Id": ["ambiguous-a"], "X-Codex-Thread-Id": ["ambiguous-b"],
        }),
        request("memory", {"session_id": "canonical-session", "request_kind": "memory"}, {
            "thread_id": "incompatible-thread",
        }, {"Thread-Id": ["another-incompatible-thread"]}),
    ]
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for envelope in inputs:
            assert api.post(_COLLECTION, json=envelope).status_code == 201
        content = api.get(_content_link(api, process, "fallback")).json()["data"]
        assert content["reported_identity"] == {"session_id": "canonical-session", "thread_id": "flat-thread"}
        assert content["reported_identity_state"] == {"state": "known", "ambiguous_fields": []}
        disagreements = [
            diagnostic["source"]["json_pointer"]
            for diagnostic in content["diagnostics"] if diagnostic["code"] == "conflicting_metadata_claim"
        ]
        assert disagreements == ["/client_metadata/thread_id", "/headers/Thread-Id/0"]
        assert "cache-affinity" not in json.dumps(content["reported_metadata"])

        def context_for(phase):
            diagnostic = _processed_diagnostic(api, phase)
            assert "exchange" not in diagnostic["links"]
            return api.get(diagnostic["links"]["self"]).json()["data"]

        ambiguous = context_for("ambiguous")
        assert ambiguous["reason"]["code"] == "context_ambiguous"
        assert ambiguous["reported_identity_state"] == {"state": "ambiguous", "ambiguous_fields": ["thread_id"]}
        duplicate_context = context_for("duplicate")
        assert duplicate_context["reason"]["code"] == "context_ambiguous"
        assert duplicate_context["reported_identity_state"]["ambiguous_fields"] == ["session_id"]
        memory = context_for("memory")
        assert memory["reported_identity_state"] == {"state": "unknown", "ambiguous_fields": []}
        assert memory["reported_identity"] == {"session_id": "canonical-session", "request_kind": "memory"}


@pytest.mark.parametrize("response_window,stall_window", [(1200, 600), (45, 30)])
def test_response_observations_survive_late_capture_append_and_ready(
    api_server, configured_db, monkeypatch, response_window, stall_window,
):
    from datetime import datetime, timedelta, timezone

    from data_governance.capture_source import observations
    from tests.api.test_cortex_capture import _append

    start = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)
    current = start
    monkeypatch.setattr(observations, "now", lambda tx: current)
    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", str(response_window))
    monkeypatch.setenv("DG_CAPTURE_RESPONSE_STALL_SECONDS", str(stall_window))
    review = f"{_COLLECTION}/response-1"
    request = _request(b'{"input":"clock fixture"}') | {
        "headers": {"X-Codex-Session-Id": ["clock-session"], "X-Codex-Thread-Id": ["clock-thread"]},
    }
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        content = _content_link(api, process)
        request_content = api.get(content)
        exchange = _diagnostics(api)["request-1"]["links"]["exchange"]
        waiting = api.get(exchange)
        response = waiting.json()["links"]["response"]
        assert waiting.json()["data"]["response_state"] == "waiting"
        current = start + timedelta(seconds=response_window - 1)
        assert api.get(exchange, headers={"If-None-Match": waiting.headers["ETag"]}).status_code == 304
        current += timedelta(seconds=1)
        expired = api.get(exchange, headers={"If-None-Match": waiting.headers["ETag"]})
        assert expired.json()["data"]["response_state"] == "timed_out"
        assert expired.json()["data"]["phases"]["response"] == {"saved": False, "native_leg": False}
        assert expired.json()["change_token"] != waiting.json()["change_token"]
        for suffix in ("", "/raw", "/content"):
            missing = api.get(response + suffix)
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "response_not_observed"
        assert api.get(content, headers={"If-None-Match": request_content.headers["ETag"]}).status_code == 304

        current += timedelta(seconds=1)
        first_response_at = current
        assert api.post(_COLLECTION, json=_response(b'{"output":')).status_code == 201
        capturing = api.get(response)
        assert capturing.json()["data"]["activity"] == "capturing"
        current += timedelta(seconds=stall_window)
        stalled = api.get(response, headers={"If-None-Match": capturing.headers["ETag"]})
        assert stalled.json()["data"]["activity"] == "stalled"
        assert stalled.json()["data"]["transport_eof_observed"] is False
        assert stalled.json()["data"]["permission"] is None
        pending = api.get(stalled.json()["links"]["content"])
        assert pending.status_code == 200 and pending.json()["data"]["status"] == "not_eligible"
        stalled_at = current
        assert api.get(review + "/decision").status_code == 202

        current += timedelta(seconds=1)
        assert _append(api, review, b"[]}").status_code == 200
        resumed = api.get(response).json()
        assert resumed["data"]["activity"] == "capturing"
        assert resumed["data"]["body_bytes"] > stalled.json()["data"]["body_bytes"]
        content_url = resumed["links"]["content"]
        pinned = {"expected_change_token": pending.json()["change_token"]}
        unchanged = api.get(content_url, params=pinned)
        assert unchanged.status_code == 200
        assert unchanged.json() == pending.json()
        conditional = api.get(content_url, params=pinned, headers={"If-None-Match": pending.headers["ETag"]})
        assert conditional.status_code == 304
        assert api.get(unchanged.json()["links"]["raw"]).content == b'{"output":[]}'

        current += timedelta(seconds=stall_window + 1)
        assert api.post(review + "/ready", json={}).status_code == 200
        assert api.get(content_url, params=pinned).status_code == 409
        ended = api.get(exchange + "?history_limit=1").json()
        assert ended["data"]["response_state"] == "complete"
        latest = ended["data"]["history"]
        assert latest["page"]["returned"] == 1
        assert latest["page"]["has_more"] is True
        remaining = api.get(ended["links"]["history_next"]).json()
        assert remaining["change_token"] == ended["change_token"]

        full = api.get(exchange).json()["data"]["history"]["items"]
        assert {"kind": "timed_out", "observed_at": (start + timedelta(seconds=response_window)).isoformat()} in full
        assert {"kind": "late_response", "observed_at": first_response_at.isoformat()} in full
        assert {"kind": "stalled", "observed_at": stalled_at.isoformat()} in full
        assert [item["kind"] for item in full].count("stalled") == 2
        assert api.get(review + "/decision").json()["action"] == "allow"


def test_duplicate_flat_identity_claims_remain_ambiguous_in_json_and_sse(api_server, configured_db):
    metadata = b'"client_metadata":{"session_id":"reported-session","thread_id":"first","thread_id":"second"}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(b'{"input":"prompt",' + metadata + b'}')
        assert api.post(_COLLECTION, json=request).status_code == 201
        diagnostic = _processed_diagnostic(api, "request-1")
        identity = api.get(diagnostic["links"]["self"]).json()["data"]
        ambiguous = {"state": "ambiguous", "ambiguous_fields": ["thread_id"]}
        assert identity["reported_identity_state"] == ambiguous
        assert identity["reported_identity"] == {"session_id": "reported-session"}
        assert "exchange" not in diagnostic["links"]

        request = _request(b'{"input":"prompt","client_metadata":{"session_id":"known","thread_id":"thread"}}')
        assert api.post(_COLLECTION, json=request | {"id": "paired", "exchange_id": "paired"}).status_code == 201
        sse = (
            b'data: {"type":"response.created","response":{' + metadata + b'}}\n\n'
            b'data: {"type":"response.completed","response":{"client_metadata":{"thread_id":"third"},'
            b'"output":[{"type":"message","content":"usable reply"}]}}\n\n'
        )
        response = _response(sse, content_type="text/event-stream", exchange_id="paired")
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        content = api.get(_content_link(api, process, "response-1")).json()["data"]
        assert content["reported_identity_state"] == ambiguous
        assert content["items"][0]["content"][0]["text"] == "usable reply"
        claims = content["reported_identity_conflicts"]["thread_id"]
        assert [(claim["literal"], claim["source"]["event_index"]) for claim in claims] == [
            ("first", 0), ("second", 0), ("third", 1),
        ]
        assert [claim["source"]["member_occurrence"] for claim in claims[:2]] == [1, 2]
        assert all(claim["source"]["json_pointer"] == "/response/client_metadata/thread_id" for claim in claims)


def test_repeated_metadata_objects_preserve_identity_claims_across_capture_formats(api_server, configured_db):
    metadata = (
        b'"client_metadata":{"session_id":"captured","thread_id":"first"},'
        b'"client_metadata":{"session_id":"captured","thread_id":"second"}'
    )
    prefix = b'{"object":"response","output":[{"type":"message","content":"reply"}],' + metadata
    endings = [
        ("json", "application/json", prefix + b'}', "ready"),
        ("limited", "application/json", prefix + b',"other":' + b'[' * 65 + b'0' + b']' * 65 + b'}', "ready"),
        ("cancelled", "application/json", prefix + b',"other":{', "cancel"),
        ("stream", "text/event-stream", b'data: {"type":"response.completed","response":' + prefix + b'}}\n\n', "ready"),
    ]
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for phase, media_type, body, ending in endings:
            request = _request(b'{"input":"paired","client_metadata":{"session_id":"known","thread_id":"thread"}}')
            assert api.post(_COLLECTION, json=request | {"id": f"pair-{phase}", "exchange_id": phase}).status_code == 201
            response = _response(body, content_type=media_type, id=phase, exchange_id=phase)
            assert api.post(_COLLECTION, json=response).status_code == 201
            control = {"reason": "downstream disconnected"} if ending == "cancel" else {}
            assert api.post(f"{_COLLECTION}/{phase}/{ending}", json=control).status_code == 200
            view = api.get(_content_link(api, process, phase)).json()["data"]
            assert view["reported_identity_state"] == {"state": "ambiguous", "ambiguous_fields": ["thread_id"]}
            assert view["reported_identity"] == {"session_id": "captured"}
            claims = view["reported_identity_conflicts"]["thread_id"]
            assert [claim["literal"] for claim in claims] == ["first", "second"]
            assert [claim["source"]["container_occurrence"] for claim in claims] == [2, 3]
            path = "/response/client_metadata/thread_id" if phase == "stream" else "/client_metadata/thread_id"
            assert [claim["source"]["json_pointer"] for claim in claims] == [path, path]
