"""Native agent messages through public capture and Source reads."""

from __future__ import annotations

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _native
from tests.api.test_cortex_sse_content import _event
from tests.api.test_cortex_tool_publication import _tool_request


_MESSAGE = {
    "type": "agent_message", "id": "mail-1", "author": "writer", "recipient": "reviewer",
    "content": [
        {"type": "input_text", "text": "Please review"},
        {"type": "encrypted_content", "encrypted_content": "opaque-fixture"},
        {"type": "input_text", "text": "After the tests"},
    ],
}


def test_agent_message_keeps_supplied_part_order_and_opaque_value(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_tool_request({"input": [_MESSAGE]})).status_code == 201
        view = api.get(_content_link(api, process)).json()["data"]
        item, = view["items"]
        assert item["kind"] == "agent_message" and item["provider_item_id"] == "mail-1"
        assert item["author"] == "writer" and item["recipient"] == "reviewer"
        assert item["speaker"] is None
        assert item["source"]["json_pointer"] == "/input/0"
        first, opaque, last = item["content"]
        assert (first["text"], last["text"]) == ("Please review", "After the tests")
        assert opaque["kind"] == "opaque" and opaque["native_type"] == "encrypted_content"
        encrypted, = [value for value in item["values"] if value["kind"] == "opaque"]
        assert encrypted["source_locations"][0]["json_pointer"] == "/input/0/content/1/encrypted_content"
        assert api.get(encrypted["links"]["full_value"]).json()["data"]["value"] == "opaque-fixture"


def _capture(api, process, phase_id, body, *, thread, name, session="first", producer="producer-1"):
    envelope = _tool_request(
        body | {"client_metadata": {"agent_name": name}}, phase_id, thread=thread, session=session,
    ) | {"exchange_id": f"exchange-{phase_id}"}
    assert api.post(_COLLECTION.replace("producer-1", producer), json=envelope).status_code == 201
    _content_link(api, process, phase_id)
    return _native(api, phase_id)


def _facts(reply):
    return reply["source_facts"][reply["data"]["id"]]


def _routes(api, exchange):
    related = [
        row for row in _facts(exchange)["evidence"]["items"] if row["evidence_kind"] == "related_agent_message"
    ]
    return [api.get(row["links"]["interaction"]).json() for row in related]


def test_agent_message_projects_two_forward_requests_and_follows_the_source(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        reviewer = _capture(api, process, "reviewer", {"input": "reviewer context"}, thread="thread-r", name="reviewer")
        report = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="thread-w", name="writer")
        outer, inner = _routes(api, report)
        assert outer["data"]["caller_entity_id"] == report["data"]["caller_entity_id"]
        assert inner["data"]["callee_entity_id"] == reviewer["data"]["caller_entity_id"]
        assert outer["data"]["callee_entity_id"] == inner["data"]["caller_entity_id"]
        assert _facts(outer)["target"]["display_name"] == "agent_message"
        assert _facts(outer)["target"]["kind"] == "tool"
        assert outer["data"]["parent_interaction_id"] is None
        assert inner["data"]["parent_interaction_id"] == outer["data"]["id"]
        assert _facts(outer)["links"]["route_peer"] == inner["links"]["self"]
        assert _facts(inner)["links"]["route_peer"] == outer["links"]["self"]
        for route in (outer, inner):
            facts = _facts(route)
            assert facts["provenance"] == "reported"
            assert facts["execution"] == facts["delivery"] == "unknown"
            assert route["data"]["duration_seconds"] is None
            leg, = route["data"]["legs"]
            assert leg["leg_type"] == "request" and leg["occurred_at"] is None and leg["error"] is None
            occurrence, = facts["evidence"]["items"]
            assert occurrence["provider_item_id"] == "mail-1"
            assert occurrence["source"]["json_pointer"] == "/input/0"
            assert occurrence["native_leg"] == "request"
            assert api.get(occurrence["links"]["item"]).json()["data"]["kind"] == "agent_message"
            payload = api.get(facts["legs"]["request"]["links"]["native_payload"]).json()["content"]
            assert payload == {"content": [
                {"kind": "text", "native_type": "input_text", "text": "Please review"},
                {"kind": "opaque", "native_type": "encrypted_content"},
                {"kind": "text", "native_type": "input_text", "text": "After the tests"},
            ]}
        assert outer["data"]["legs"][0]["payload_hash"] == inner["data"]["legs"][0]["payload_hash"]


def test_only_compatible_native_ids_repeat_and_every_occurrence_stays_inspectable(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "reviewer", {"input": "context"}, thread="r", name="reviewer")
        first = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="w", name="writer")
        original_ids = [route["data"]["id"] for route in _routes(api, first)]

        copied = _capture(
            api, process, "copied", {"input": [_MESSAGE]}, thread="r", name="reviewer", producer="producer-2",
        )
        assert [route["data"]["id"] for route in _routes(api, copied)] == original_ids
        for route in _routes(api, copied):
            occurrences = _facts(route)["evidence"]
            assert occurrences["count"] == 2
            assert len({row["source"]["capture_id"] for row in occurrences["items"]}) == 2
            first_page = api.get(route["links"]["self"], params={"evidence_limit": 1}).json()
            second_page = api.get(first_page["links"]["evidence_next"]).json()
            assert _facts(first_page)["evidence"]["items"] != _facts(second_page)["evidence"]["items"]

        no_id = {key: value for key, value in _MESSAGE.items() if key != "id"}
        reverse = _MESSAGE | {"author": "reviewer", "recipient": "writer"}
        changed_opaque = _MESSAGE | {"content": [
            _MESSAGE["content"][0],
            {"type": "encrypted_content", "encrypted_content": "another-opaque-value"},
            _MESSAGE["content"][2],
        ]}
        later = _capture(
            api, process, "separate", {"input": [no_id, no_id, reverse, changed_opaque]}, thread="w", name="writer",
        )
        separate = _routes(api, later)
        assert len({route["data"]["id"] for route in separate} | set(original_ids)) == 10
        assert all(len(route["data"]["legs"]) == 1 for route in separate)
        assert all(_facts(route)["evidence"]["count"] == 1 for route in separate)
        assert separate[4]["data"]["caller_entity_id"] == copied["data"]["caller_entity_id"]
        assert separate[5]["data"]["callee_entity_id"] == first["data"]["caller_entity_id"]
        assert separate[6]["data"]["legs"][0]["payload_hash"] == separate[0]["data"]["legs"][0]["payload_hash"]

        other_session = _capture(
            api, process, "other", {"input": [_MESSAGE]}, thread="w", name="writer", session="other",
        )
        assert {route["data"]["id"] for route in _routes(api, other_session)}.isdisjoint(original_ids)
        assert _facts(_routes(api, other_session)[1])["target"]["display_name"] == "Unknown agent"


def test_agent_name_resolves_late_and_can_become_ambiguous(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        mail = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="w", name="writer")
        outer, inner = _routes(api, mail)
        assert _facts(inner)["target"]["display_name"] == "Unknown agent"
        unknown_id = inner["data"]["callee_entity_id"]

        reviewer = _capture(api, process, "reviewer", {"input": "context"}, thread="r-1", name="reviewer")
        resolved = api.get(inner["links"]["self"]).json()
        assert resolved["data"]["callee_entity_id"] == reviewer["data"]["caller_entity_id"]
        assert resolved["data"]["parent_interaction_id"] == outer["data"]["id"]

        alias = _capture(api, process, "alias", {"input": "context"}, thread="r-2", name="reviewer")
        ambiguous = api.get(inner["links"]["self"]).json()
        assert ambiguous["data"]["callee_entity_id"] == unknown_id
        assert _facts(ambiguous)["target"]["evidence"]["reason"] == "ambiguous_agent_name"
        assert _facts(ambiguous)["evidence"]["items"][0]["recipient"] == "reviewer"

        direct = _MESSAGE | {"recipient_thread_id": "r-2"}
        explicit = _capture(api, process, "direct", {"input": [direct]}, thread="w", name="writer")
        explicit_outer, explicit_inner = _routes(api, explicit)
        assert explicit_inner["data"]["callee_entity_id"] == alias["data"]["caller_entity_id"]
        assert explicit_outer["data"]["parent_interaction_id"] is None
        assert explicit_inner["data"]["parent_interaction_id"] == explicit_outer["data"]["id"]
        assert _facts(explicit_inner)["evidence"]["items"][0]["claim_sources"]["recipient_thread_id"]["json_pointer"] == (
            "/input/0/recipient_thread_id"
        )


def test_agent_message_sse_keeps_incompatible_reused_ids_at_separate_slots(api_server, configured_db):
    reverse = _MESSAGE | {"author": "reviewer", "recipient": "writer"}
    body = b"".join([
        _event("response.output_item.done", output_index=0, item=_MESSAGE),
        _event("response.output_item.done", output_index=1, item=reverse),
        _event("response.completed", response={"output": []}),
    ])
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        response = _response(body, content_type="text/event-stream")
        request = _tool_request({"input": "history", "client_metadata": {"agent_name": "writer"}})
        assert api.post(_COLLECTION, json=request).status_code == 201
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        exchange = _native(api, "response-1")
        routes = _routes(api, exchange)
        assert len({route["data"]["id"] for route in routes}) == 4
        occurrences = [_facts(route)["evidence"]["items"][0] for route in routes]
        assert [row["source"]["output_index"] for row in occurrences] == [0, 0, 1, 1]
        assert [row["claim_sources"]["author"]["event_index"] for row in occurrences] == [0, 0, 1, 1]


def test_late_ready_report_keeps_the_published_route_ids(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _tool_request({"input": "context", "client_metadata": {"agent_name": "writer"}}, thread="w")
        response = _response(
            _event("response.output_item.done", output_index=0, item=_MESSAGE)
            + _event("response.completed", response={"output": []}),
            content_type="text/event-stream",
        )
        assert api.post(_COLLECTION, json=request).status_code == 201
        assert api.post(_COLLECTION, json=response).status_code == 201
        _capture(api, process, "reviewer", {"input": "context"}, thread="r", name="reviewer")
        first_published = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="w", name="writer")
        original_ids = [route["data"]["id"] for route in _routes(api, first_published)]

        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        older = _native(api, "response-1")
        assert [route["data"]["id"] for route in _routes(api, older)] == original_ids


def test_coordination_acknowledgment_is_independent_of_the_recipient_message(api_server, configured_db):
    proposal = {
        "type": "function_call", "id": "tool-item", "call_id": "mail-1", "name": "send_input",
        "arguments": '{"target":"reviewer","message":"Please review"}',
    }
    acknowledgment = {"type": "function_call_output", "call_id": "mail-1", "output": {"accepted": True}}
    reverse = _MESSAGE | {"author": "reviewer", "recipient": "writer"}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _tool_request({"input": "context", "client_metadata": {"agent_name": "writer"}}, thread="w")
        response = _response(
            _event("response.output_item.done", output_index=0, item=proposal)
            + _event("response.completed", response={"output": []}),
            content_type="text/event-stream",
        )
        assert api.post(_COLLECTION, json=request).status_code == 201
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        capture = _capture(
            api, process, "both", {"input": [acknowledgment, reverse]}, thread="r", name="reviewer",
        )
        related, = [row for row in _facts(capture)["evidence"]["items"] if row["evidence_kind"] == "related_report"]
        tool = api.get(related["links"]["interaction"]).json()["data"]
        assert [leg["leg_type"] for leg in tool["legs"]] == ["request", "response"]
        assert tool["parent_interaction_id"] is None
        outer, inner = _routes(api, capture)
        assert outer["data"]["id"] != tool["id"] and inner["data"]["id"] != tool["id"]
        assert outer["data"]["parent_interaction_id"] is None
        assert [leg["leg_type"] for leg in outer["data"]["legs"]] == ["request"]
        assert [leg["leg_type"] for leg in inner["data"]["legs"]] == ["request"]


def test_new_agent_message_cannot_match_by_a_removed_body(api_server, configured_db, monkeypatch):
    from uuid import UUID

    from data_governance.capture_source import retention
    from tests.api.test_cortex_retention import _diagnostic, _drain_analysis, _operator

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "reviewer", {"input": "identity"}, thread="r", name="reviewer")
        first = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="w", name="writer")
        first_routes = _routes(api, first)
        first_ids = {route["data"]["id"] for route in first_routes}
        sibling = _capture(api, process, "mail-copy", {"input": [_MESSAGE]}, thread="w", name="writer")
        assert {route["data"]["id"] for route in _routes(api, sibling)} == first_ids
        _drain_analysis()
        capture = _diagnostic(api, "mail-copy")
        assert retention.clean("cortex", UUID(capture["id"]))["captures"] == 1

        repeated = _capture(api, process, "repeated", {"input": [_MESSAGE]}, thread="w", name="writer")
        repeated_ids = {route["data"]["id"] for route in _routes(api, repeated)}
        assert len(repeated_ids) == 2
        assert repeated_ids.isdisjoint(first_ids)
        original = _diagnostic(api, "mail")
        assert _operator(configured_db, "retract", "cortex", original["id"])["status"] == "withdrawn"
        for route in first_routes:
            current = api.get(route["links"]["self"]).json()
            assert current["data"]["legs"] == route["data"]["legs"]
            facts = _facts(current)
            assert facts["links"]["exchange_interaction"] == sibling["links"]["self"]
            (occurrence,) = facts["evidence"]["items"]
            assert occurrence["raw_availability"] == "removed"


def test_agent_message_with_unsupported_content_has_evidence_without_a_native_leg(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        mail = _MESSAGE | {"content": [{"type": "future-part", "value": 42}]}
        report = _capture(api, process, "mail", {"input": [mail]}, thread="thread-w", name="writer")
        outer, inner = _routes(api, report)
        for route in (outer, inner):
            assert route["data"]["legs"] == []
            occurrence, = _facts(route)["evidence"]["items"]
            item = api.get(occurrence["links"]["item"]).json()["data"]
            assert item["kind"] == "agent_message"
