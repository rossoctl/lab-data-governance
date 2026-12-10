"""Operate on Source publications and verify current native reads."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _native


def _maintain(dsn, *arguments):
    result = subprocess.run(
        [sys.executable, "-m", "data_governance.processors.capture", *arguments],
        env=os.environ | {"DATABASE_URL": dsn},
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _wait_for_interaction(api, url):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        reply = api.get(url)
        if reply.status_code == 200 and reply.json()["data"] is not None:
            return reply.json()["data"]
        time.sleep(0.05)
    raise AssertionError("The native interaction was not rebuilt")


def test_retracted_exchange_stays_withdrawn_when_peer_phase_arrives(api_server, configured_db):
    body = b'{"model":"asked","input":"A retained fixture."}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(body)
        request["headers"] |= {"X-Codex-Session-Id": ["maintenance"], "Thread-Id": ["fixture"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        capture = _diagnostics(api)["request-1"]
        original = _native(api, "request-1")
        url = original["links"]["self"]
        payload_hash = original["data"]["legs"]["request"]["payload_hash"]

        operation = _maintain(configured_db, "retract", "cortex", capture["id"])
        assert operation["reported_exchange_id"] == capture["reported_exchange_id"]
        assert operation["withdrawn_interaction_ids"] == [original["data"]["id"]]
        withdrawn = api.get(url).json()
        assert withdrawn["data"] is None
        assert withdrawn["source_facts"][original["data"]["id"]]["withdrawn"] is True
        assert api.get(_SOURCE + "/interactions").json()["items"] == []
        assert "interaction" not in _diagnostics(api)["request-1"]["links"]
        assert _diagnostics(api)["request-1"]["interpretation"]["projection"] == "unavailable"
        assert api.get(capture["links"]["raw"]).content == body
        assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
        assert api.get(f"/api/payloads/{payload_hash}").status_code == 200

        response = _response(b'{"object":"response","model":"actual","output":[{"type":"message","content":"answer"}]}')
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        assert api.get(url).json()["data"] is None
        assert "interaction" not in _diagnostics(api)["response-1"]["links"]

        _maintain(configured_db, "rebuild", "cortex")
        rebuilt = _wait_for_interaction(api, url)
        assert rebuilt["id"] == original["data"]["id"]
        assert [(leg["leg_type"], leg["payload_hash"]) for leg in rebuilt["legs"]][0] == ("request", payload_hash)
        assert [leg["leg_type"] for leg in rebuilt["legs"]] == ["request", "response"]
        assert _diagnostics(api)["response-1"]["links"]["interaction"] == url
        assert api.get(url, params={"expected_change_token": original["change_token"]}).status_code == 409


def test_retracting_tool_evidence_reassociates_the_remaining_reports(api_server, configured_db):
    from tests.api.test_cortex_tool_reports import _call, _capture, _native_tools, _output, _source_tool

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(api, process, "first-report", [_output("shared return")], thread="first-reporter")
        unresolved, = _native_tools(api)
        reference = unresolved["id"]
        return_hash = unresolved["legs"][0]["payload_hash"]
        _capture(api, process, "second-report", [_output("shared return")], thread="second-reporter")
        _capture(api, process, "first-origin", [_call(item_id="one")], thread="owner", response=True)
        proposal, = _native_tools(api)
        _capture(api, process, "second-origin", [_call(item_id="two")], thread="other", response=True)
        original, facts, _ = _source_tool(api, reference)
        assert facts["resolution"]["status"] == "ambiguous"
        assert original["id"] == reference
        candidates = facts["resolution"]["candidate_interaction_ids"]

        diagnostics = _diagnostics(api)
        _maintain(configured_db, "retract", "cortex", diagnostics["second-origin-response"]["id"])
        native, facts, _ = _source_tool(api, reference)
        assert native is None
        assert facts["resolution"] | {"candidate_count": 1} == {
            "status": "resolved", "canonical_interaction_id": proposal["id"],
            "candidate_interaction_ids": [proposal["id"]], "candidate_count": 1,
        }
        canonical = facts["links"]["canonical_interaction"]
        current = api.get(canonical).json()
        assert current["data"]["legs"][-1]["payload_hash"] == return_hash
        assert _source_tool(api, next(candidate for candidate in candidates if candidate != proposal["id"]))[0] is None

        _maintain(configured_db, "retract", "cortex", diagnostics["first-report-request"]["id"])
        current = api.get(canonical).json()
        assert current["data"]["legs"][-1]["payload_hash"] == return_hash
        evidence = current["source_facts"][proposal["id"]]["evidence"]["items"]
        reported, = [item for item in evidence if item["evidence_kind"] == "reported"]
        assert reported["reporter_display_name"] == "second-reporter"
        assert api.get(reported["links"]["value"]).json()["data"]["value"] == "shared return"

        _maintain(configured_db, "rebuild", "cortex")
        _wait_for_interaction(api, _SOURCE + "/interactions/" + reference)
        rebuilt, facts, _ = _source_tool(api, reference)
        assert facts["resolution"]["status"] == "ambiguous"
        assert facts["resolution"]["candidate_interaction_ids"] == candidates
        assert rebuilt["legs"][0]["payload_hash"] == return_hash


def test_agent_route_keeps_the_surviving_occurrence_and_rebuilds_the_same_legs(api_server, configured_db):
    from tests.api.test_cortex_agent_messages import _MESSAGE, _capture, _facts, _routes

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        reviewer = _capture(api, process, "reviewer", {"input": "context"}, thread="r", name="reviewer")
        original = _capture(api, process, "mail", {"input": [_MESSAGE]}, thread="w", name="writer")
        outer, inner = _routes(api, original)
        duplicate = _capture(
            api, process, "duplicate", {"input": [_MESSAGE]}, thread="w", name="writer",
        )
        outer_url, inner_url = (route["links"]["self"] for route in (outer, inner))
        diagnostic = _diagnostics(api)
        shared = api.get(inner_url).json()
        assert shared["data"] == inner["data"]
        assert _facts(shared)["publication_revision"] > _facts(inner)["publication_revision"]
        assert _facts(shared)["evidence"]["count"] == 2
        assert api.get(inner_url, params={"expected_change_token": inner["change_token"]}).status_code == 409
        payload, = shared["data"]["legs"]
        assert shared["data"]["parent_interaction_id"] == outer["data"]["id"]

        _maintain(configured_db, "retract", "cortex", diagnostic["reviewer"]["id"])
        withdrawn_name = api.get(inner_url).json()
        assert withdrawn_name["data"]["callee_entity_id"] != reviewer["data"]["caller_entity_id"]
        assert _facts(withdrawn_name)["target"]["display_name"] == "Unknown agent"
        assert withdrawn_name["data"]["legs"] == [payload]

        _maintain(configured_db, "retract", "cortex", diagnostic["mail"]["id"])
        survivor = api.get(inner_url).json()
        surviving_report, = _facts(survivor)["evidence"]["items"]
        assert surviving_report["source"]["capture_id"] == diagnostic["duplicate"]["id"]
        assert survivor["data"]["legs"] == [payload]
        assert survivor["data"]["parent_interaction_id"] == outer["data"]["id"]
        assert _facts(survivor)["publication_revision"] > _facts(withdrawn_name)["publication_revision"]
        assert api.get(duplicate["links"]["self"]).json()["data"] is not None
        assert api.get(inner_url, params={"expected_change_token": shared["change_token"]}).status_code == 409

        _maintain(configured_db, "retract", "cortex", diagnostic["duplicate"]["id"])
        for url in (outer_url, inner_url):
            gone = api.get(url).json()
            assert gone["data"] is None
            assert all(facts["withdrawn"] for facts in gone["source_facts"].values())
        assert api.get(f"/api/payloads/{payload['payload_hash']}").status_code == 200

        _maintain(configured_db, "rebuild", "cortex")
        _wait_for_interaction(api, original["links"]["self"])
        _wait_for_interaction(api, reviewer["links"]["self"])
        _wait_for_interaction(api, duplicate["links"]["self"])
        rebuilt = api.get(inner_url).json()
        assert rebuilt["data"]["id"] == inner["data"]["id"]
        assert rebuilt["data"]["callee_entity_id"] == reviewer["data"]["caller_entity_id"]
        assert rebuilt["data"]["parent_interaction_id"] == outer["data"]["id"]
        assert _facts(rebuilt)["evidence"]["count"] == 2
        assert rebuilt["data"]["legs"][0]["payload_hash"] == payload["payload_hash"]


def test_late_request_moves_current_rollups_and_fences_prepared_risk(api_server, configured_db, monkeypatch):
    from data_governance import db
    from data_governance.processors.classification import driver as classification
    from data_governance.processors.classification.detector import NullDetector
    from data_governance.processors.data_lineage import driver as data_lineage
    from data_governance.processors.label_lineage import driver as label_lineage
    from data_governance.processors.leg_ready import driver as readiness
    from data_governance.processors.risk.trace_trigger import driver as trace_risk
    from data_governance.risk.engine.compute import prepare_interaction_risk
    from data_governance.risk.engine.observer import make_risk_observer
    from data_governance.risk.engine.opa import OpaDecision

    class Policy:
        def __init__(self, rule):
            self.rule = rule

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision("critical", "block", ["redact"], "Test", [self.rule], 1.0, "test")

    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    observer = make_risk_observer(Policy("current-rule"))
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        response = _response(
            b'{"object":"response","model":"actual","output":[{"type":"message","content":"answer"}]}',
            url="https://response.invalid/response-route",
        )
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None:
            if _diagnostics(api)["response-1"]["links"].get("interaction"):
                break
            time.sleep(0.05)
        else:
            raise AssertionError("Response capture was not published")
        original = _native(api, "response-1")
        detail = original["data"]
        trace = detail["trace_id"]
        class_cursor = classification.drain(0, detector=NullDetector())
        data_cursor = data_lineage.drain(0)
        label_cursor = label_lineage.drain(0)
        ready_cursor = readiness.drain(0, observer)
        trace_cursor = trace_risk.drain(0)
        current_risk = api.get(original["links"]["risk"]).json()
        current_record = current_risk["data"]["result"]
        assert current_record is not None
        assert api.get(f"/risk/traces/{trace}").json()["trace_risk"]["interaction_count"] == 1
        delayed_write = prepare_interaction_risk(detail["id"], opa_client=Policy("obsolete-rule"))

        request = _request(b'{"model":"asked","input":"A current fixture."}')
        request["headers"] |= {"X-Codex-Session-Id": ["maintenance"], "Thread-Id": ["thread"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        moved = _native(api, "request-1")
        new_trace = moved["data"]["trace_id"]
        assert moved["data"]["id"] == detail["id"]
        assert moved["data"]["caller"]["id"] != detail["caller"]["id"]
        assert moved["data"]["target"]["id"] != detail["target"]["id"]
        assert new_trace != trace
        assert api.get(f"/api/traces/{trace}/interactions").json()["interactions"] == []
        assert api.get(moved["links"]["lineage"]).json()["data"]["status"] == "superseded"
        assert api.get(moved["links"]["labels"]).json()["data"]["status"] == "superseded"
        assert api.get(moved["links"]["risk"]).json()["data"]["status"] == "superseded"

        classification.drain(class_cursor, detector=NullDetector())
        data_lineage.drain(data_cursor)
        label_lineage.drain(label_cursor)
        readiness.drain(ready_cursor, observer)
        trace_cursor = trace_risk.drain(trace_cursor)
        corrected = api.get(moved["links"]["risk"]).json()
        assert corrected["data"]["status"] == "current"
        assert corrected["data"]["result"]["trace_id"] == new_trace
        assert api.get(moved["links"]["lineage"]).json()["data"]["status"] == "current"
        assert api.get(moved["links"]["labels"]).json()["data"]["status"] == "current"
        assert api.get(f"/risk/traces/{trace}").json()["trace_risk"]["interaction_count"] == 0
        assert api.get(f"/risk/traces/{new_trace}").json()["trace_risk"]["interaction_count"] == 1

        # Finish an analysis prepared under the old context after its replacement.
        with db.transaction() as tx:
            delayed_write(tx)
        after = api.get(moved["links"]["risk"]).json()
        assert after["data"]["status"] == "current"
        assert after["data"]["result"] == corrected["data"]["result"]
        history = api.get(after["links"]["history"]).json()["items"]
        assert history[0] == current_record
        assert history[-1] == after["data"]["result"]
        assert len(history) == 2


        capture_id = _diagnostics(api)["request-1"]["id"]
        _maintain(configured_db, "retract", "cortex", capture_id)
        trace_cursor = trace_risk.drain(trace_cursor)
        assert api.get(f"/risk/traces/{new_trace}").json()["trace_risk"]["interaction_count"] == 0
        assert api.get(after["links"]["history"]).json()["items"] == history

        _maintain(configured_db, "rebuild", "cortex")
        _wait_for_interaction(api, moved["links"]["self"])
        trace_risk.drain(trace_cursor)
        forest = api.get(f"/risk/traces/{new_trace}").json()
        assert forest["trace_risk"]["interaction_count"] == 0
        item, = forest["interactions"]
        assert item["risk"] is None
        assert api.get(after["links"]["self"]).json()["data"]["status"] == "superseded"


def test_a_waiting_publication_respects_a_concurrent_operator_retraction(api_server, configured_db):
    from contextlib import ExitStack

    from data_governance import db
    from data_governance.processors.native_publication import lock_publication

    def wait_for_advisory_waiter(application):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            with db.transaction() as tx:
                row = tx.fetch_one(
                    """
                    SELECT 1 FROM pg_stat_activity WHERE datname = current_database()
                      AND application_name = %s AND wait_event = 'advisory'
                      AND query = 'SELECT dg_lock_native_publication()'
                    """,
                    (application,),
                )
            if row:
                return
            time.sleep(0.05)
        raise AssertionError(f"{application} did not reach native publication coordination")

    with ExitStack() as stack:
        api = stack.enter_context(httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2))
        query_separator = "&" if "?" in configured_db else "?"
        worker_dsn = configured_db + query_separator + "application_name=capture-publisher"
        worker = stack.enter_context(_processor(worker_dsn))
        request = _request(b'{"model":"test","input":"Capture against a concurrent retraction."}')
        request["headers"] |= {"X-Codex-Session-Id": ["maintenance"], "Thread-Id": ["fixture"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, worker)
        capture = _diagnostics(api)["request-1"]
        interaction = _native(api, "request-1")
        waiting_url = interaction["links"]["self"]
        with db.transaction() as hold:
            lock_publication(hold, ())
            operation = stack.enter_context(subprocess.Popen(
                [sys.executable, "-m", "data_governance.processors.capture", "retract", "cortex", capture["id"]],
                env=os.environ | {"DATABASE_URL": configured_db + query_separator + "application_name=retraction"},
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            ))
            wait_for_advisory_waiter("retraction")
            final = _response(b'{"object":"response","model":"actual","output":[{"type":"message","content":"late answer"}]}')
            assert api.post(_COLLECTION, json=final).status_code == 201
            assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
            wait_for_advisory_waiter("capture-publisher")
            waiting = api.get(waiting_url).json()
            leg, = waiting["data"]["legs"]
            assert leg["leg_type"] == "request"
            assert _diagnostics(api)["request-1"]["links"]["interaction"] == waiting_url
            assert "interaction" not in _diagnostics(api)["response-1"]["links"]

        output, errors = operation.communicate(timeout=8)
        assert operation.returncode == 0, errors
        _content_link(api, worker, "response-1")
        interaction_id = json.loads(output)["interaction_id"]
        assert interaction_id == interaction["data"]["id"]
        withdrawn = api.get(waiting_url).json()
        assert withdrawn["data"] is None
        assert withdrawn["source_facts"][interaction_id]["withdrawn"] is True
        assert "interaction" not in _diagnostics(api)["request-1"]["links"]
        assert "interaction" not in _diagnostics(api)["response-1"]["links"]
        assert api.get(waiting_url, params={"expected_change_token": waiting["change_token"]}).status_code == 409
