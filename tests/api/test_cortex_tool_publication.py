"""Source-native tool publication through admitted API captures and PostgreSQL."""

from __future__ import annotations

import json
import time

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _native, _native_inspection, _source_facts
from tests.api.test_cortex_sse_content import _event


def _tool_request(body: dict, phase_id="request-1", *, session="first", thread="owner"):
    request = _request(json.dumps(body).encode())
    request["id"] = phase_id
    request["headers"] |= {"X-Codex-Session-Id": [session], "Thread-Id": [thread]}
    return request


def test_declarations_preserve_source_tool_versions_and_requester_availability(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _tool_request({
            "tools": [{
                "type": "namespace", "name": "workspace", "description": "Local files",
                "tools": [{
                    "type": "function", "name": "lookup", "description": "Version one",
                    "parameters": {"type": "object"},
                }],
            }],
            "input": [{
                "type": "additional_tools", "tools": [
                    {"type": "function", "name": "lookup", "namespace": "remote"},
                ],
            }],
        })
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        first = _native(api, "request-1")["data"]
        wrapper, local, remote = first["tool_declarations"]
        assert wrapper["type"] == "namespace" and wrapper["name"] == "workspace"
        assert "entity" not in wrapper["links"]
        wrapper_item = api.get(wrapper["links"]["item"]).json()["data"]
        assert wrapper_item["description"] == "Local files"
        assert local["source"]["namespace_pointers"] == ["/tools/0"]
        assert remote["source"]["json_pointer"] == "/input/0/tools/0"
        assert local["links"]["entity"] != remote["links"]["entity"]
        assert local["requester_id"] == remote["requester_id"] == first["caller"]["id"]

        request = _tool_request({
            "tools": [{
                "type": "function", "name": "lookup", "namespace": "workspace",
                "description": "Version two", "parameters": {"type": "boolean"},
            }],
        }, "peer", session="second", thread="peer-thread") | {"exchange_id": "peer-exchange"}
        assert api.post(_COLLECTION.replace("producer-1", "producer-2"), json=request).status_code == 201
        _content_link(api, process, "peer")
        second = _native(api, "peer")["data"]
        peer, = second["tool_declarations"]
        assert peer["requester_id"] != local["requester_id"]
        assert peer["links"]["entity"] == local["links"]["entity"]
        assert peer["definition_version"] != local["definition_version"]
        assert peer["source"]["capture_id"] != local["source"]["capture_id"]

        tool = api.get(local["links"]["entity"]).json()
        assert tool["data"]["kind"] == "tool"
        evidence = _source_facts(tool)["evidence"]
        assert evidence["count"] == 2
        assert {
            (item["requester_id"], item["definition_version"], item["source"]["capture_id"])
            for item in evidence["items"]
        } == {
            (item["requester_id"], item["definition_version"], item["source"]["capture_id"])
            for item in (local, peer)
        }
        assert {row["id"] for row in api.get("/api/interactions").json()["interactions"]} == {
            first["id"], second["id"],
        }
        assert api.get(local["links"]["entity"].replace("/cortex/", "/foreign/")).status_code == 404



def test_response_proposals_are_distinct_native_calls_with_sourced_inputs(api_server, configured_db):
    response_body = {
        "object": "response",
        "status": "completed",
        "created_at": 1_700_000_000,
        "output": [
            {"type": "function_call", "id": "item-1", "call_id": "duplicate", "namespace": "workspace",
             "name": "lookup", "arguments": '{ "x": [1, false] }', "created_at": 1_700_000_001},
            {"type": "function_call", "id": "item-2", "call_id": "duplicate", "name": "lookup",
             "arguments": '{"x":2}'},
            {"type": "custom_tool_call", "id": "item-3", "name": "undeclared", "input": '{"literal":true}'},
            {"type": "custom_tool_call", "id": "item-4", "name": "  ", "input": "missing target"},
            {"type": "function_call", "id": "item-5", "namespace": 17, "name": "undeclared"},
        ],
    }
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _tool_request({
            "tools": [
                {"type": "namespace", "name": "workspace", "tools": [{"type": "function", "name": "lookup"}]},
                {"type": "function", "name": "lookup", "namespace": "remote"},
            ],
            "input": [
                {"type": "function_call", "call_id": "history", "name": "history", "arguments": "{}"},
            ],
        })
        response = _response(json.dumps(response_body).encode(), content_type="application/json")
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None:
            if "interaction" in _diagnostics(api)["response-1"]["links"]:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("The response was not published")
        initial_exchange = _native(api, "response-1")["data"]
        initial = [_native_inspection(api.get(entry["links"]["interaction"]).json()) for entry in initial_exchange["tool_proposals"]]
        assert initial[0]["caller"]["display_name"] == "Unknown agent"

        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        exchange = _native(api, "response-1")["data"]
        proposals = [
            _native_inspection(api.get(entry["links"]["interaction"]).json()) for entry in exchange["tool_proposals"]
        ]
        assert len(proposals) == 5
        assert [call["id"] for call in proposals] == [call["id"] for call in initial]
        assert len({call["id"] for call in proposals}) == 5
        exact, ambiguous, undeclared, missing, unusable_namespace = proposals
        assert exact["proposal"]["call_id"] == ambiguous["proposal"]["call_id"] == "duplicate"
        assert exact["target"]["links"]["self"] == exchange["tool_declarations"][1]["links"]["entity"]
        assert ambiguous["target"]["display_name"] == "Unknown tool"
        assert missing["target"]["id"] == unusable_namespace["target"]["id"] == ambiguous["target"]["id"]
        assert undeclared["target"]["display_name"] == "undeclared"
        assert all(
            row["evidence_kind"] != "declared"
            for row in _source_facts(api.get(undeclared["target"]["links"]["self"]).json())["evidence"]["items"]
        )
        assert all(call["caller"]["id"] == exchange["caller"]["id"] for call in proposals)
        assert all(call["kind"] == "tool" and call["provenance"] == "proposed" for call in proposals)
        assert exact["proposal"]["source"]["json_pointer"] == "/output/0"
        assert exact["proposal"]["source"]["capture_id"] == exchange["phases"]["response"]["capture_id"]
        assert exact["proposal"]["timing"]["observation"]["clock"] == "dg_capture"
        assert exact["proposal"]["timing"]["supplied"] == [
            {"value": 1_700_000_001, "clock": "provider", "units": "unix_seconds",
             "source": exact["proposal"]["source"] | {"json_pointer": "/output/0/created_at"}},
        ]
        assert exact["execution"] == exact["delivery"] == exact["tool_verdict"] == "unknown"
        assert exact["duration_seconds"] is None
        leg, = exact["legs"].values()
        assert leg["occurred_at"] is None and leg["error"] is None
        assert api.get(leg["links"]["item"]).json()["data"]["provider_item_id"] == "item-1"
        assert api.get(leg["links"]["native_payload"]).json()["content"] == {
            "format": "json", "literal": '{ "x": [1, false] }', "value": {"x": [1, False]},
        }
        assert leg["payload_hash"] == initial[0]["legs"]["request"]["payload_hash"]
        literal_leg = undeclared["legs"]["request"]
        assert api.get(literal_leg["links"]["native_payload"]).json()["content"] == {
            "format": "literal", "literal": '{"literal":true}', "value": None,
        }
        assert unusable_namespace["legs"]["request"]["payload_hash"] is None
        assert unusable_namespace["proposal"]["input_availability"] == "unavailable"
        rows = api.get("/api/interactions").json()["interactions"]
        reported, = [row for row in rows if row["summary"] == "Tool report"]
        assert {row["id"] for row in rows} == {exchange["id"], reported["id"], *(call["id"] for call in proposals)}



def test_stream_call_ids_cannot_collapse_distinct_output_occurrences(api_server, configured_db):
    first = {"type": "function_call", "id": "first", "name": "lookup", "call_id": "same", "arguments": ""}
    second = first | {"id": "second"}
    body = b"".join([
        _event("response.created", response={"output": [], "created_at": 1_700_000_000}),
        _event("response.output_item.added", output_index=3, item=first),
        _event("response.output_item.added", output_index=6, item=second),
        _event("response.function_call_arguments.delta", call_id="same", delta="ambiguous"),
        _event("response.function_call_arguments.done", output_index=3, arguments='{"which":3}'),
        _event("response.function_call_arguments.done", output_index=6, arguments='{"which":6}'),
        _event("response.output_item.done", output_index=7,
               item=first | {"id": "third", "call_id": "x" * 513, "arguments": '{"which":7}'}),
        _event("response.completed", response={"output": []}),
    ])
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_tool_request({"input": "prompt"})).status_code == 201
        assert api.post(_COLLECTION, json=_response(body, content_type="text/event-stream")).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        exchange = _native(api, "response-1")["data"]
        proposals = [_native_inspection(api.get(link["links"]["interaction"]).json()) for link in exchange["tool_proposals"]]
        assert [call["proposal"]["source"]["output_index"] for call in proposals] == [3, 6, 7]
        assert [call["proposal"]["source"]["event_index"] for call in proposals] == [1, 2, 6]
        assert [call["proposal"]["call_id"] for call in proposals] == ["same", "same", None]
        for call in proposals:
            claim, = call["proposal"]["timing"]["response_supplied"]
            assert claim["source"]["event_index"] == 0
            assert claim["source"]["json_pointer"] == "/response/created_at"
        assert {
            api.get(call["legs"]["request"]["links"]["native_payload"]).json()["content"]["value"]["which"]
            for call in proposals
        } == {3, 6, 7}


def test_proposal_retains_full_source_value_when_jsonb_cannot_hold_it(api_server, configured_db):
    body = json.dumps({"object": "response", "status": "completed", "output": [
        {"type": "custom_tool_call", "name": "lookup", "call_id": "null-byte", "input": "zero\x00 byte"},
    ]}).encode()
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_response(body, content_type="application/json")).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None:
            diagnostic = _diagnostics(api)["response-1"]
            if diagnostic["interpretation"]["status"] == "complete":
                break
            time.sleep(0.05)
        else:
            raise AssertionError("The response was not published")
        assert diagnostic["native_leg"] is False
        exchange = _native_inspection(api.get(diagnostic["links"]["interaction"]).json())
        assert exchange["native_present"] is False and exchange["legs"] == {}
        proposal, = exchange["tool_proposals"]
        call = _native_inspection(api.get(proposal["links"]["interaction"]).json())
        assert call["proposal"]["input_availability"] == "native_json_unrepresentable"
        assert call["legs"]["request"]["payload_hash"] is None
        assert api.get(call["legs"]["request"]["links"]["raw"]).content == body
