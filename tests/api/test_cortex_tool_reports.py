"""Tool report association through capture, the PostgreSQL worker and public reads."""

from __future__ import annotations

import json
import time

import httpx

from data_governance.processors.classification import driver as classification
from data_governance.processors.classification.detector import NullDetector
from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_tool_publication import _tool_request


def _capture(api, process, exchange, items, *, thread, instance="producer-1", session="shared", response=False,
             previous_response=None):
    collection = _COLLECTION.replace("producer-1", instance)
    request_id = exchange + "-request"
    body = {"input": "prompt" if response else items}
    if previous_response:
        body["previous_response_id"] = previous_response
    request = _tool_request(body, request_id, session=session, thread=thread) | {"exchange_id": exchange}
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


def _source_tool(api, interaction_id):
    response = api.get(f"{_SOURCE}/interactions/{interaction_id}")
    assert response.status_code == 200, response.text
    document = response.json()
    return document["data"], document["source_facts"][interaction_id], document["change_token"]


def test_report_across_agents_and_restarts_attaches_to_exact_origin(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "origin", [_call()], thread="owner", response=True)
        original, = _native_tools(api)
        history = _capture(api, process, "history", [_output("aborted")], instance="producer-2", thread="reporter")
        current, = _native_tools(api)
        assert current["id"] == original["id"]
        assert current["caller_entity_id"] == original["caller_entity_id"]
        request, returned = current["legs"]
        assert request["leg_type"] == "request" and returned["leg_type"] == "response"
        assert returned["error"] is None
        payload = api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"]
        assert payload == {"outputs": ["aborted"]}
        detail, facts, _ = _source_tool(api, current["id"])
        assert detail == current
        assert facts["links"]["exchange_interaction"].startswith(f"{_SOURCE}/interactions/")
        analysis = api.get(facts["links"]["classification"])
        assert analysis.status_code == 200, analysis.text
        legs = analysis.json()["data"]["legs"]
        assert legs["request"]["payload_hash"] == request["payload_hash"]
        assert legs["response"]["payload_hash"] == returned["payload_hash"]
        assert legs["response"]["readiness"] == {"classified": False, "ready": False}
        proposed, reported = sorted(facts["evidence"]["items"], key=lambda item: item["evidence_kind"])
        assert proposed["origin_leg"] == "response"
        assert proposed["reported_call_id"] == "Exact-7"
        assert proposed["original_caller_entity_id"] == proposed["reporter_entity_id"] == original["caller_entity_id"]
        assert reported["origin_leg"] == "request" and reported["native_leg"] == "response"
        assert reported["reported_call_id"] == "Exact-7"
        assert reported["reporter_display_name"] == "reporter"
        assert reported["original_caller_entity_id"] == original["caller_entity_id"]
        assert reported["reporter_entity_id"] != reported["original_caller_entity_id"]
        assert api.get(reported["links"]["value"]).json()["data"]["value"] == "aborted"
        assert api.get(reported["links"]["item"]).json()["data"]["kind"] == "tool_output"
        history_doc = api.get(history).json()
        related, = [item for item in history_doc["source_facts"][history_doc["data"]["id"]]["evidence"]["items"]
                    if item["evidence_kind"] == "related_report"]
        assert related["links"]["interaction"] == f"{_SOURCE}/interactions/{current['id']}"
        assert related["links"]["reference"] == reported["links"]["reference"]
        classification.drain(0, detector=NullDetector())
        classified = api.get(analysis.json()["links"]["self"]).json()["data"]["legs"]["response"]
        assert classified["status"] == "current"
        assert classified["payload_hash"] == returned["payload_hash"]


def test_late_origin_and_collision_replace_current_report_association(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "history", [_output({"answer": True})], thread="reporter")
        unresolved, = _native_tools(api)
        assert unresolved["summary"] == "Tool report"
        assert [leg["leg_type"] for leg in unresolved["legs"]] == ["response"]
        _, facts, before = _source_tool(api, unresolved["id"])
        assert facts["resolution"]["status"] == "unresolved"
        assert facts["caller"]["evidence"]["reason"] == "unknown_original_caller"
        assert facts["target"]["display_name"] == "Unknown tool"
        report_analysis = api.get(facts["links"]["classification"]).json()["data"]["legs"]
        assert set(report_analysis) == {"response"}
        assert report_analysis["response"]["payload_hash"] == unresolved["legs"][0]["payload_hash"]
        report, = facts["evidence"]["items"]
        original_source_links = report["links"]
        _capture(api, process, "first", [_call(item_id="one")], thread="first", response=True)
        first, = _native_tools(api)
        assert first["id"] != unresolved["id"]
        assert [leg["leg_type"] for leg in first["legs"]] == ["request", "response"]
        alias, linked, after = _source_tool(api, unresolved["id"])
        assert alias is None
        assert after != before
        assert linked["resolution"]["status"] == "resolved"
        assert linked["resolution"]["canonical_interaction_id"] == first["id"]
        assert api.get(linked["links"]["canonical_interaction"]).json()["data"]["id"] == first["id"]
        linked_report, = linked["evidence"]["items"]
        assert linked_report["id"] == report["id"]
        assert linked_report["links"]["raw"] == original_source_links["raw"]
        assert linked_report["links"]["value"] == original_source_links["value"]
        _capture(api, process, "second", [_call(item_id="two")], thread="second", response=True)
        tools = _native_tools(api)
        proposals = [row for row in tools if row["summary"] == "Tool proposal"]
        assert len(proposals) == 2
        assert all([leg["leg_type"] for leg in row["legs"]] == ["request"] for row in proposals)
        unassociated, = [row for row in tools if row["summary"] == "Tool report"]
        assert unassociated["id"] == unresolved["id"]
        assert unassociated["legs"][0]["payload_hash"] == unresolved["legs"][0]["payload_hash"]
        current, ambiguous, _ = _source_tool(api, unresolved["id"])
        assert current["id"] == unresolved["id"]
        assert ambiguous["resolution"]["status"] == "ambiguous"
        assert set(ambiguous["resolution"]["candidate_interaction_ids"]) == {row["id"] for row in proposals}
        candidates = [item for item in ambiguous["evidence"]["items"] if item["evidence_kind"] == "candidate_proposal"]
        assert len(candidates) == 2
        assert all(api.get(item["links"]["interaction"]).status_code == 200 for item in candidates)
        _, previously_linked, _ = _source_tool(api, first["id"])
        assert all(item["evidence_kind"] == "proposed" for item in previously_linked["evidence"]["items"])
        assert api.get(original_source_links["raw"]).status_code == 200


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
        _, facts, _ = _source_tool(api, selected["id"])
        reported = [item for item in facts["evidence"]["items"] if item["evidence_kind"] == "reported"]
        assert len(reported) == 6
        repeated = [item for item in reported if "output" in item["variant_hashes"] and
                    api.get(item["links"]["value"]).json()["data"]["value"] is False]
        assert len(repeated) == 2
        assert repeated[0]["variant_hashes"]["output"] == repeated[1]["variant_hashes"]["output"]
        assert {item["reporter_display_name"] for item in repeated} == {"reporter", "other-reporter"}
        error, = [item for item in reported if "error" in item["variant_hashes"]]
        assert api.get(error["links"]["error_value"]).json()["data"]["value"] == {"code": "denied"}
        _capture(api, process, "source-ref", [_output("from second")], thread="reporter",
                 previous_response="second")
        qualified, _, _ = _source_tool(api, other["id"])
        response_leg = qualified["legs"][1]
        assert api.get(f"/api/payloads/{response_leg['payload_hash']}").json()["content"] == {"outputs": ["from second"]}


def test_compatible_history_and_output_only_repeat_share_unresolved_interaction(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "only-output", [_output("same")], thread="first")
        initial, = _native_tools(api)
        _capture(api, process, "reported-input", [_call(), _output("same")], thread="second", instance="producer-2")
        reported, = _native_tools(api)
        assert reported["id"] == initial["id"]
        assert reported["caller_entity_id"] == initial["caller_entity_id"]
        assert [leg["leg_type"] for leg in reported["legs"]] == ["request", "response"]
        assert reported["legs"][1]["payload_hash"] == initial["legs"][0]["payload_hash"]


def test_output_only_repeat_keeps_first_report_owner_and_original_caller(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        first_exchange = _capture(api, process, "only-output", [_output("same")], thread="first")
        initial, = _native_tools(api)
        _, initial_facts, _ = _source_tool(api, initial["id"])
        assert initial_facts["links"]["exchange_interaction"] == first_exchange

        # This exchange sorts before "only-output" by native ID.
        _capture(api, process, "reported-input", [_output("same")], thread="second", instance="producer-2")
        current, = _native_tools(api)
        _, facts, _ = _source_tool(api, current["id"])
        assert current["id"] == initial["id"]
        assert facts["links"]["exchange_interaction"] == first_exchange
        assert current["caller_entity_id"] == initial["caller_entity_id"]
        assert facts["caller"]["evidence"]["reason"] == "unknown_original_caller"
        assert {item["reporter_display_name"] for item in facts["evidence"]["items"]} == {"first", "second"}
        assert current["legs"][0]["payload_hash"] == initial["legs"][0]["payload_hash"]


def test_cleanup_keeps_conflicts_aliases_and_native_payloads(api_server, configured_db, monkeypatch):
    from uuid import UUID

    from data_governance.capture_source import retention
    from tests.api.test_cortex_retention import _drain_analysis

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "first", [_call(item_id="one")], thread="first", response=True)
        first, = _native_tools(api)
        _capture(api, process, "second", [_call(item_id="two")], thread="second", response=True)
        _capture(api, process, "history", [_output("kept")], thread="reporter")
        report, = [row for row in _native_tools(api) if row["summary"] == "Tool report"]
        _, initial, _ = _source_tool(api, report["id"])
        expected = initial["resolution"]["candidate_interaction_ids"]
        assert len(expected) == 2
        old_value = next(item["links"]["value"] for item in initial["evidence"]["items"]
                         if item["evidence_kind"] == "reported")
        _drain_analysis()
        for phase_id in ("first-response", "history-request"):
            capture_id = UUID(_diagnostics(api)[phase_id]["id"])
            assert retention.clean("cortex", capture_id)["captures"] >= 1

        unchanged, _, _ = _source_tool(api, first["id"])
        assert unchanged["legs"] == first["legs"]
        removed_value = api.get(old_value)
        assert removed_value.status_code == 410
        assert removed_value.json()["error"]["code"] == "content_removed"

        # Reconsider this exact reference family after a new report arrives.
        qualifier = {"type": "item_reference", "id": "one"}
        qualified = _capture(api, process, "qualified", [qualifier, _output("kept")], thread="later")
        selected = api.get(qualified).json()
        (related,) = [
            item for item in selected["source_facts"][selected["data"]["id"]]["evidence"]["items"]
            if item["evidence_kind"] == "related_report"
        ]
        linked = api.get(related["links"]["reference"]).json()
        (qualifier_facts,) = linked["source_facts"].values()
        assert qualifier_facts["resolution"]["status"] == "unavailable"
        assert qualifier_facts["resolution"]["canonical_interaction_id"] != first["id"]
        unresolved, facts, _ = _source_tool(api, report["id"])
        assert unresolved["id"] == report["id"]
        assert unresolved["legs"] == report["legs"]
        assert facts["resolution"]["status"] == "ambiguous"
        assert facts["resolution"]["candidate_interaction_ids"] == expected
        reported, = [item for item in facts["evidence"]["items"] if item["evidence_kind"] == "reported"]
        assert reported["raw_availability"] == "removed"
        assert reported["variant_hashes"]
        assert api.get(reported["links"]["reference"]).status_code == 200
        current, _, _ = _source_tool(api, first["id"])
        assert current["legs"] == first["legs"]


def test_new_tool_outputs_join_retained_native_variants_after_cleanup(api_server, configured_db, monkeypatch):
    from tests.api.test_cortex_retention import _drain_analysis, _operator

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        def outputs(interaction):
            returned, = [leg for leg in interaction["legs"] if leg["leg_type"] == "response"]
            payload = api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"]
            values = {json.dumps(value, sort_keys=True) for value in payload["outputs"]}
            assert len(payload["outputs"]) == len(values)
            return values

        _capture(api, process, "origin", [_call(item_id="one")], thread="owner", response=True)
        proposal, = _native_tools(api)
        _capture(api, process, "old-one", [_output("A"), _output("shared")], thread="old-one")
        _capture(api, process, "old-two", [_output(False), _output("shared")], thread="old-two")
        original, facts, _ = _source_tool(api, proposal["id"])
        assert outputs(original) == {'"A"', '"shared"', "false"}
        old_reports = [item for item in facts["evidence"]["items"] if item["evidence_kind"] == "reported"]
        _drain_analysis()
        captures = _diagnostics(api)
        for phase in ("old-one-request", "old-two-request"):
            assert _operator(configured_db, "cleanup", "cortex", captures[phase]["id"])["captures"] == 1
        for item in old_reports:
            assert api.get(item["links"]["value"]).status_code == 410
            assert api.get(item["links"]["raw"]).status_code == 410

        _capture(api, process, "new-one", [_output("B"), _output("shared")], thread="new-one")
        _capture(api, process, "new-two", [_output({"C": None})], thread="new-two")
        current, facts, _ = _source_tool(api, proposal["id"])
        assert outputs(current) == {'"A"', '"B"', '"shared"', "false", '{"C": null}'}
        reports = [item for item in facts["evidence"]["items"] if item["evidence_kind"] == "reported"]
        assert sorted((item["reporter_display_name"], item["raw_availability"]) for item in reports) == [
            ("new-one", "retained"), ("new-one", "retained"), ("new-two", "retained"),
            ("old-one", "removed"), ("old-one", "removed"), ("old-two", "removed"), ("old-two", "removed"),
        ]
        reference = reports[0]["links"]["reference"]
        assert all(item["links"]["reference"] == reference for item in reports)
        assert all("raw" not in item["links"] and "value" not in item["links"]
                   for item in reports if item["raw_availability"] == "removed")

        _capture(api, process, "collision", [_call(item_id="two")], thread="collision", response=True)
        ambiguous = api.get(reference).json()
        assert ambiguous["source_facts"][ambiguous["data"]["id"]]["resolution"]["status"] == "ambiguous"
        assert outputs(ambiguous["data"]) == outputs(current)
        assert all([leg["leg_type"] for leg in row["legs"]] == ["request"]
                   for row in _native_tools(api) if row["summary"] == "Tool proposal")

        _operator(configured_db, "retract", "cortex", captures["old-one-request"]["id"])
        assert outputs(api.get(reference).json()["data"]) == {'"B"', '"shared"', "false", '{"C": null}'}


def test_legacy_cleanup_keeps_nested_numeric_variants_with_their_reports(api_server, configured_db, monkeypatch):
    import psycopg

    from tests.api.test_cortex_retention import _drain_analysis, _operator

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        def outputs(interaction):
            returned, = [leg for leg in interaction["legs"] if leg["leg_type"] == "response"]
            content = api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"]
            return sorted(json.dumps(value, sort_keys=True) for value in content["outputs"])

        _capture(api, process, "origin", [_call(item_id="one")], thread="owner", response=True)
        origin, = _native_tools(api)
        # JSONB expands exponent notation for native numbers. Nearby ignored
        # items mean the reporting projection's item offsets can differ.
        _capture(api, process, "old-first", [
            {"type": "future_item"},
            _output({"nested": [1e20, {"n": -2e22, "exact": 100000000000000000001}]}),
            _output({"unrepresentable": "\x00"}),
            _output([3e21, 4e22]),
        ], thread="old-first")
        _capture(api, process, "old-second", [_output([5e20, 6e21])], thread="old-second")
        old, old_facts, _ = _source_tool(api, origin["id"])
        archived = [
            item for item in old_facts["evidence"]["items"] if item["evidence_kind"] == "reported"
        ]
        expected = [
            {"nested": [10**20, {"n": -2 * 10**22, "exact": 10**20 + 1}]},
            [3 * 10**21, 4 * 10**22],
            [5 * 10**20, 6 * 10**21],
        ]
        assert outputs(old) == sorted(json.dumps(value, sort_keys=True) for value in expected)
        _drain_analysis()
        captures = _diagnostics(api)
        for phase in ("old-first-request", "old-second-request"):
            assert _operator(configured_db, "cleanup", "cortex", captures[phase]["id"])["captures"] == 1
        # Older cleanup persisted this state after deleting the original
        # bytes and parsed view through the same operator interface.
        with psycopg.connect(configured_db) as fixture:
            fixture.execute(
                """UPDATE capture_tool_reports SET content = NULL
                   WHERE evidence->>'raw_availability' = 'removed'"""
            )
        for item in archived:
            assert api.get(item["links"]["value"]).status_code == 410
            assert api.get(item["links"]["raw"]).status_code == 410

        _capture(api, process, "new-output", [_output("B"), _output([5e20, 6e21])], thread="new")
        current, facts, _ = _source_tool(api, origin["id"])
        all_outputs = sorted(json.dumps(value, sort_keys=True) for value in [*expected, "B"])
        assert outputs(current) == all_outputs
        retained = [item for item in facts["evidence"]["items"] if item["raw_availability"] == "removed"]
        assert {item["id"]: item["variant_hashes"] for item in retained} == {
            item["id"]: item["variant_hashes"] for item in archived
        }
        assert all("raw" not in item["links"] and "value" not in item["links"] for item in retained)
        reference = retained[0]["links"]["reference"]

        _capture(api, process, "collision", [_call(item_id="two")], thread="collision", response=True)
        ambiguous = api.get(reference).json()
        assert ambiguous["source_facts"][ambiguous["data"]["id"]]["resolution"]["status"] == "ambiguous"
        assert outputs(ambiguous["data"]) == all_outputs
        _operator(configured_db, "retract", "cortex", captures["old-first-request"]["id"])
        remaining = api.get(reference).json()["data"]
        assert outputs(remaining) == sorted(json.dumps(value) for value in [expected[-1], "B"])
        _capture(api, process, "after-withdrawal", [_output("C")], thread="new")
        assert outputs(api.get(reference).json()["data"]) == sorted(
            json.dumps(value) for value in [expected[-1], "B", "C"]
        )


def test_late_request_context_withdraws_instance_match_and_preserves_alias(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        body = json.dumps({"object": "response", "output": [_call()]}).encode()
        early = _response(body, content_type="application/json") | {"id": "early-response", "exchange_id": "early"}
        assert api.post(_COLLECTION, json=early).status_code == 201
        assert api.post(f"{_COLLECTION}/early-response/ready", json={}).status_code == 200
        _capture(api, process, "fallback", [_output("fallback")], thread="unknown", session=None)
        original, = [row for row in _native_tools(api) if row["summary"] == "Tool proposal"]
        _, initial, _ = _source_tool(api, original["id"])
        attached, = [item for item in initial["evidence"]["items"] if item["evidence_kind"] == "reported"]
        alias = attached["links"]["reference"]
        assert api.get(alias).json()["links"]["canonical_interaction"].endswith(original["id"])

        _capture(api, process, "early", "paired prompt", thread="owner")
        corrected, facts, _ = _source_tool(api, original["id"])
        assert corrected["trace_id"] != original["trace_id"]
        assert [leg["leg_type"] for leg in corrected["legs"]] == ["request"]
        assert [item["evidence_kind"] for item in facts["evidence"]["items"]] == ["proposed"]
        detached = api.get(alias).json()
        assert detached["data"]["summary"] == "Tool report"
        details = detached["source_facts"][detached["data"]["id"]]
        assert details["resolution"]["status"] == "unresolved"
        retained, = details["evidence"]["items"]
        assert retained["id"] == attached["id"]
        assert retained["links"]["raw"] == attached["links"]["raw"]
        assert api.get(retained["links"]["raw"]).status_code == 200

        _capture(api, process, "session-report", [_output("session")], thread="reporter", instance="producer-2")
        matched, _, _ = _source_tool(api, original["id"])
        assert [leg["leg_type"] for leg in matched["legs"]] == ["request", "response"]
        returned = api.get(f"/api/payloads/{matched['legs'][1]['payload_hash']}").json()["content"]
        assert returned == {"outputs": ["session"]}


def test_conflicting_history_item_never_attaches_return_to_call_id_match(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "proposal", [_call(item_id="item-a")], thread="caller", response=True)
        origin, = _native_tools(api)
        _capture(api, process, "history", [_call(item_id="item-b"), _output("only B")], thread="reporter")
        proposal, report = sorted(_native_tools(api), key=lambda interaction: interaction["summary"])
        assert proposal["id"] == origin["id"]
        assert [leg["leg_type"] for leg in proposal["legs"]] == ["request"]
        _, facts, _ = _source_tool(api, report["id"])
        assert facts["mapping_version"] == "capture-native-6"
        assert facts["resolution"] == {
            "status": "ambiguous",
            "canonical_interaction_id": report["id"],
            "candidate_interaction_ids": [origin["id"]],
            "candidate_count": 1,
        }
        returned = next(leg for leg in report["legs"] if leg["leg_type"] == "response")
        assert api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"] == {"outputs": ["only B"]}


def test_unrelated_previous_response_does_not_invalidate_exact_history_item(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "proposal", [_call(item_id="item-a")], thread="caller", response=True)
        origin, = _native_tools(api)
        _capture(api, process, "history", [_call(item_id="item-a"), _output("from A")],
                 thread="reporter", previous_response="unrelated")
        current, = _native_tools(api)
        assert current["id"] == origin["id"]
        assert current["caller_entity_id"] == origin["caller_entity_id"]
        returned = next(leg for leg in current["legs"] if leg["leg_type"] == "response")
        assert api.get(f"/api/payloads/{returned['payload_hash']}").json()["content"] == {"outputs": ["from A"]}
