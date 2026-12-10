"""Tool report association through capture, the PostgreSQL worker and public reads."""

from __future__ import annotations

import json
import time

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _diagnostics, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_tool_publication import _tool_request


def _capture(api, process, exchange, items, *, thread, instance="producer-1", session="shared", response=False):
    collection = _COLLECTION.replace("producer-1", instance)
    request_id = exchange + "-request"
    request = _tool_request(
        {"input": "prompt" if response else items}, request_id, session=session, thread=thread,
    ) | {"exchange_id": exchange}
    if session is None:
        del request["headers"]["X-Codex-Session-Id"]
    assert api.post(collection, json=request).status_code == 201
    if session is not None:
        _content_link(api, process, request_id)
    if response:
        response_id = exchange + "-response"
        body = json.dumps({"object": "response", "id": exchange, "output": items}).encode()
        result = _response(body, content_type="application/json") | {"id": response_id, "exchange_id": exchange}
        assert api.post(collection, json=result).status_code == 201
        assert api.post(f"{collection}/{response_id}/ready", json={}).status_code == 200
        if session is not None:
            _content_link(api, process, response_id)
    phase_id = response_id if response else request_id
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        capture = _diagnostics(api).get(phase_id)
        if capture and "interaction" in capture["links"]:
            return capture["links"]["interaction"]
        time.sleep(0.05)
    raise AssertionError(f"Capture {phase_id} was not published")


def _call(call_id="Exact-7", item_id="native-tool-item"):
    return {"type": "function_call", "id": item_id, "call_id": call_id, "name": "lookup", "arguments": "{}"}


def _output(result, call_id="Exact-7"):
    return {"type": "function_call_output", "call_id": call_id, "output": result}


def _native_tools(api):
    return [row for row in api.get("/api/interactions").json()["interactions"] if row["summary"] in {
        "Tool proposal", "Tool report",
    }]


def test_report_across_agents_and_restarts_attaches_to_exact_origin(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "origin", [_call()], thread="owner", response=True)
        original, = _native_tools(api)
        _capture(api, process, "history", [_output("aborted")], instance="producer-2", thread="reporter")
        current, = _native_tools(api)
        assert current["id"] == original["id"]
        assert current["caller_entity_id"] == original["caller_entity_id"]
        request, returned = current["legs"]
        assert request["leg_type"] == "request" and returned["leg_type"] == "response"
        assert returned["error"] is None
        payload = api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"]
        assert payload == {"outputs": ["aborted"]}


def test_late_origin_and_collision_replace_current_report_association(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "history", [_output({"answer": True})], thread="reporter")
        unresolved, = _native_tools(api)
        assert unresolved["summary"] == "Tool report"
        assert [leg["leg_type"] for leg in unresolved["legs"]] == ["response"]
        _capture(api, process, "first", [_call(item_id="one")], thread="first", response=True)
        first, = _native_tools(api)
        assert first["id"] != unresolved["id"]
        assert [leg["leg_type"] for leg in first["legs"]] == ["request", "response"]
        _capture(api, process, "second", [_call(item_id="two")], thread="second", response=True)
        tools = _native_tools(api)
        proposals = [row for row in tools if row["summary"] == "Tool proposal"]
        assert len(proposals) == 2
        assert all([leg["leg_type"] for leg in row["legs"]] == ["request"] for row in proposals)
        unassociated, = [row for row in tools if row["summary"] == "Tool report"]
        assert unassociated["id"] == unresolved["id"]
        assert unassociated["legs"][0]["payload_hash"] == unresolved["legs"][0]["payload_hash"]


def test_exact_scope_uses_case_session_and_fallback_instance(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "origin", [_call()], thread="owner", response=True)
        original, = _native_tools(api)
        _capture(api, process, "wrong-case", [_output("case", "exact-7")], thread="owner")
        _capture(api, process, "wrong-session", [_output("session")], thread="owner", session="another")
        _capture(api, process, "fallback-origin", [_call()], thread="owner", session=None, response=True)
        _capture(api, process, "fallback-peer", [_output("instance")],
                 thread="owner", session=None, instance="producer-2")
        _capture(api, process, "fallback-report", [_output("local")], thread="owner", session=None)
        current = _native_tools(api)
        origin = next(row for row in current if row["id"] == original["id"])
        assert [leg["leg_type"] for leg in origin["legs"]] == ["request"]
        fallback, = [row for row in current if row["summary"] == "Tool proposal" and row["id"] != origin["id"]]
        assert [leg["leg_type"] for leg in fallback["legs"]] == ["request", "response"]
        assert api.get(f"/api/payloads/{fallback['legs'][1]['payload_hash']}").json()["content"] == {"outputs": ["local"]}
        assert len([row for row in current if row["summary"] == "Tool report"]) == 3


def test_explicit_item_reference_and_typed_output_variants_share_one_return(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "first", [_call(item_id="one")], thread="first", response=True)
        original, = _native_tools(api)
        _capture(api, process, "second", [_call(item_id="two")], thread="second", response=True)
        qualifier = {"type": "item_reference", "id": "one"}
        _capture(api, process, "report", [
            qualifier, _output("aborted"), _output(False), _output(0), _output({"a": [None]}),
            {"type": "function_call_output", "call_id": "Exact-7", "error": {"code": "denied"}},
        ], thread="reporter")
        _capture(api, process, "repeat", [qualifier, _output(False)], thread="other-reporter")
        tools = _native_tools(api)
        assert len(tools) == 2
        selected = next(row for row in tools if row["id"] == original["id"])
        other = next(row for row in tools if row["id"] != original["id"])
        request, returned = selected["legs"]
        assert request["leg_type"] == "request" and returned["leg_type"] == "response"
        assert returned["error"] is None
        contents = api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"]
        possibilities = {json.dumps(value, sort_keys=True) for value in contents["outputs"]}
        assert possibilities == {'"aborted"', "false", "0", '{"a": [null]}'}
        assert contents["errors"] == [{"code": "denied"}]
        assert len(other["legs"]) == 1


def test_compatible_history_and_output_only_repeat_share_unresolved_interaction(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "only-output", [_output("same")], thread="first")
        initial, = _native_tools(api)
        _capture(api, process, "reported-input", [_call(), _output("same")], thread="second")
        reported, = _native_tools(api)
        assert reported["id"] == initial["id"]
        assert reported["caller_entity_id"] == initial["caller_entity_id"]
        assert [leg["leg_type"] for leg in reported["legs"]] == ["request", "response"]
        assert reported["legs"][1]["payload_hash"] == initial["legs"][0]["payload_hash"]
