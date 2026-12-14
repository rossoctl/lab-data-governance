"""Source-native LLM publication through the capture API and PostgreSQL worker."""

from __future__ import annotations

import time
from random import Random
from string import ascii_letters, digits

import httpx

from data_governance import db
from data_governance.processors.native_publication import lock_publication
from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_navigation import _processed_diagnostic


def test_response_first_moves_one_native_interaction_when_request_is_paired(api_server, configured_db):
    response_body = b'{"object":"response","model":"actual","status":"completed","output":[{"type":"message","content":"answer"}]}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        response = _response(response_body, content_type="application/json")
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200

        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None:
            response_capture = _diagnostics(api)["response-1"]
            if response_capture["interpretation"]["status"] == "complete":
                break
            time.sleep(0.05)
        else:
            raise AssertionError("The response was not interpreted")
        interaction_url = response_capture["links"]["interaction"]
        publication = api.get(interaction_url)
        assert publication.status_code == 200
        first = _native_inspection(publication.json())
        assert first["caller"]["display_name"] == "Unknown agent"
        assert list(first["legs"]) == ["response"]
        response_leg = first["legs"]["response"]
        assert response_leg["content_kind"] == "llm_completion"
        original_native, = api.get("/api/interactions").json()["interactions"]
        assert original_native["id"] == first["id"]
        assert original_native["duration_seconds"] is None
        assert response_leg["evidence"]["capture_id"] == response_capture["id"]
        assert response_leg["occurred_at"] is None
        native_payload = api.get(response_leg["links"]["native_payload"]).json()
        assert native_payload["content"]["items"][0]["content"][0]["text"] == "answer"
        assert api.get(response_leg["links"]["raw"]).content == response_body

        request = _request(b'{"model":"asked","input":"prompt"}')
        request["headers"] |= {"X-Codex-Session-Id": ["my-session"], "Thread-Id": ["my-thread"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        request_capture = _diagnostics(api)["request-1"]
        assert request_capture["links"]["interaction"] == interaction_url
        current = _native_inspection(api.get(interaction_url).json())
        assert current["id"] == first["id"]
        assert current["caller"]["id"] != first["caller"]["id"]
        assert current["target"]["display_name"] == "actual"
        assert current["target"]["id"] == first["target"]["id"]
        assert current["model_claims"]["request"][0]["value"] == "asked"
        assert current["model_claims"]["response"][0]["value"] == "actual"
        assert current["legs"]["response"]["payload_hash"] == response_leg["payload_hash"]
        assert current["legs"]["request"]["evidence"]["capture_id"] == request_capture["id"]
        moved_native, = api.get("/api/interactions").json()["interactions"]
        assert moved_native["trace_id"] != original_native["trace_id"]
        assert moved_native["id"] == original_native["id"]
        assert moved_native["caller_entity_id"] == current["caller"]["id"]
        assert moved_native["callee_entity_id"] == current["target"]["id"]
        assert [leg["leg_type"] for leg in moved_native["legs"]] == ["request", "response"]
        assert api.get(f"/api/traces/{original_native['trace_id']}/interactions").json()["interactions"] == []
        assert api.get(current["caller"]["links"]["self"]).status_code == 200
        assert api.get(current["target"]["links"]["self"]).status_code == 200
        assert interaction_url.startswith(_SOURCE + "/interactions/")


def _source_facts(envelope):
    return next(iter(envelope["source_facts"].values()))


def _native_inspection(envelope):
    """Combine the canonical legs and their Source-only metadata for inspection."""
    facts = _source_facts(envelope)
    items = facts["evidence"]["items"]
    phases = {item["origin_leg"]: item for item in items if item["evidence_kind"] == "captured"}
    proposal = next((item for item in items if item["evidence_kind"] == "proposed"), None)
    data = envelope["data"] or {}
    legs = {}
    for leg in data.get("legs", []):
        phase = leg["leg_type"]
        evidence = proposal or phases[phase]
        links = evidence["links"] | facts["legs"][phase]["links"]
        legs[phase] = leg | {"evidence": evidence, "links": links}
    return data | facts | {
        "phases": phases, "legs": legs, "proposal": proposal,
        "tool_declarations": [item for item in items if item["evidence_kind"] == "declared"],
        "tool_proposals": [item for item in items if item["evidence_kind"] == "related_proposal"],
    }


def _native(api, phase_id):
    capture = _diagnostics(api)[phase_id]
    response = api.get(capture["links"]["interaction"])
    assert response.status_code == 200, response.text
    envelope = response.json()
    return envelope | {"data": _native_inspection(envelope)}


def test_blank_reported_models_do_not_establish_an_llm_identity(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for exchange, requested, expected in (
            ("usable", "Asked-Model", "Asked-Model"),
            ("blank", "   ", "Unknown LLM"),
        ):
            request = _request(f'{{"model":"{requested}","input":"prompt"}}'.encode()) | {
                "id": exchange, "exchange_id": exchange,
                "headers": {"X-Codex-Session-Id": ["models"], "Thread-Id": ["thread"]},
            }
            assert api.post(_COLLECTION, json=request).status_code == 201
            _content_link(api, process, exchange)
            response_id = exchange + "-response"
            response = _response(b'{"model":"  ","output":[{"type":"message","content":"result"}]}',
                                 id=response_id, exchange_id=exchange)
            assert api.post(_COLLECTION, json=response).status_code == 201
            assert api.post(f"{_COLLECTION}/{response_id}/ready", json={}).status_code == 200
            _content_link(api, process, response_id)

            record = _native(api, response_id)["data"]
            assert record["target"]["display_name"] == expected
            assert record["model_claims"]["response"][0]["value"] == "  "
            assert record["model_claims"]["request"][0]["value"] == requested
            assert record["effective_model"] == (
                record["model_claims"]["request"][0] if exchange == "usable" else None
            )


def test_response_model_retargets_both_legs_and_canonical_hashes_ignore_capture_scope(api_server, configured_db):
    request_body = b'{"model":"alias","input":"same prompt"}'
    response_body = b'{"object":"response","model":"Final-MODEL","output":[{"type":"message","content":"result"}]}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(request_body)
        request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        initial = _native(api, "request-1")
        assert initial["data"]["target"]["display_name"] == "alias"

        assert api.post(_COLLECTION, json=_response(response_body)).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        retargeted = _native(api, "request-1")
        assert retargeted["data"]["id"] == initial["data"]["id"]
        assert retargeted["data"]["target"]["id"] != initial["data"]["target"]["id"]
        assert retargeted["data"]["target"]["display_name"] == "Final-MODEL"
        assert retargeted["data"]["model_claims"]["request"][0]["source"]["carrier"] == "body"
        assert retargeted["data"]["model_claims"]["response"][0]["source"]["carrier"] == "body"
        assert retargeted["data"]["legs"]["request"]["payload_hash"] == initial["data"]["legs"]["request"]["payload_hash"]
        assert api.get(retargeted["links"]["self"], params={
            "expected_change_token": initial["change_token"],
        }).status_code == 409

        collection = _COLLECTION.replace("producer-1", "producer-2")
        for phase_id, route in (
            ("equivalent", "https://PROVIDER.invalid:443/v1/responses?region=west"),
            ("different-route", "https://provider.invalid/v1/responses/"),
            ("different-port", "https://provider.invalid:8443/v1/responses"),
        ):
            peer = request | {"id": phase_id, "exchange_id": phase_id, "url": route}
            assert api.post(collection, json=peer).status_code == 201
            _content_link(api, process, phase_id)
            item = _native(api, phase_id)["data"]
            assert item["caller"]["id"] == retargeted["data"]["caller"]["id"]
            assert item["id"] != retargeted["data"]["id"]
            assert item["legs"]["request"]["payload_hash"] == initial["data"]["legs"]["request"]["payload_hash"]
            assert item["legs"]["request"]["evidence"]["capture_id"] != initial["data"]["legs"]["request"]["evidence"]["capture_id"]
            target_equal = item["target"]["id"] == initial["data"]["target"]["id"]
            assert target_equal == (phase_id == "equivalent")

        assert api.get(retargeted["links"]["self"].replace("/cortex/", "/foreign/")).status_code == 404


def test_same_retained_raw_reprocesses_to_new_immutable_hash_and_survives_restart(api_server, configured_db):
    body = b'{"instructions":"one","input":"two"}'
    request = _request(body)
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=request).status_code == 201
        with _processor(configured_db, CAPTURE_MAX_ITEMS="1") as process:
            _content_link(api, process)
            limited = _native(api, "request-1")
        original_leg = limited["data"]["legs"]["request"]
        assert original_leg["evidence"]["interpretation"]["status"] == "limited"
        old_payload_url = original_leg["links"]["native_payload"]
        old_payload = api.get(old_payload_url).json()
        assert [item["content"][0]["text"] for item in old_payload["content"]["items"]] == ["one"]

        # Stage a reprocessing attempt through the durable queue. Capture
        # controls intentionally cannot replace an accepted request's Raw.
        with db.transaction() as tx:
            tx.execute("UPDATE capture_work SET completed_at = NULL WHERE completed_at IS NOT NULL")
        with _processor(configured_db) as process:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and process.poll() is None:
                current = _native(api, "request-1")
                if current["change_token"] != limited["change_token"]:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("The retained capture was not published again")
        latest_leg = current["data"]["legs"]["request"]
        assert current["data"]["id"] == limited["data"]["id"]
        assert latest_leg["payload_hash"] != original_leg["payload_hash"]
        assert latest_leg["evidence"]["input_revision"] == original_leg["evidence"]["input_revision"]
        assert latest_leg["evidence"]["interpretation"]["status"] == "complete"
        assert api.get(old_payload_url).json() == old_payload
        new_payload = api.get(latest_leg["links"]["native_payload"]).json()
        assert [item["content"][0]["text"] for item in new_payload["content"]["items"]] == ["one", "two"]
        assert api.get(latest_leg["links"]["raw"]).content == body
        assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"

        with _processor(configured_db) as process:
            # Wait for new unrelated work to confirm the restarted worker ran.
            later = request | {"id": "later", "exchange_id": "later"}
            assert api.post(_COLLECTION, json=later).status_code == 201
            _content_link(api, process, "later")
            later_read = _native(api, "request-1")
            assert later_read["data"] == current["data"]
            assert later_read["change_token"] != current["change_token"]


def _wait_for_publication_lock(process):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        with db.transaction() as tx:
            waiting = tx.fetch_one(
                """
                SELECT EXISTS (
                    SELECT FROM pg_locks
                    WHERE locktype = 'advisory' AND classid = 1684500597 AND objid = 0
                      AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
                      AND NOT granted
                )
                """
            )[0]
        if waiting:
            return
        time.sleep(0.05)
    raise AssertionError("No capture publication reached the shared ordering lock")


def test_publish_rechecks_pair_created_while_waiting_for_ordered_transaction(api_server, configured_db):
    request = _request(b'{"model":"requested","input":"request"}')
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    response_body = b'{"object":"response","model":"actual","output":[{"type":"message","content":"response"}]}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
        db.transaction() as hold_response_work,
    ):
        with db.transaction() as hold_publication:
            lock_publication(hold_publication, ())
            assert api.post(_COLLECTION, json=request).status_code == 201
            _wait_for_publication_lock(process)
            assert "interaction" not in _diagnostics(api)["request-1"]["links"]

            assert api.post(_COLLECTION, json=_response(response_body)).status_code == 201
            assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
            assert api.get(f"{_COLLECTION}/response-1/decision").json()["action"] == "allow"
            hold_response_work.execute(
                """
                SELECT 1 FROM capture_work w JOIN capture_inputs i USING (capture_id)
                WHERE i.phase = 'response' FOR UPDATE OF w
                """
            )

        _content_link(api, process)
        pending = _native(api, "request-1")
        assert list(pending["data"]["legs"]) == ["request"]
        response_phase = pending["data"]["phases"]["response"]
        assert response_phase["projection"] == "pending"
        assert response_phase["ending"] == "complete"
        assert response_phase["capture_id"] == _diagnostics(api)["response-1"]["id"]
        assert api.get(response_phase["links"]["raw"]).content == response_body

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _content_link(api, process, "response-1")
        current = _native(api, "request-1")["data"]
        assert current["id"] == pending["data"]["id"]
        assert current["target"]["display_name"] == "actual"
        assert set(current["legs"]) == {"request", "response"}


def test_attempt_with_superseded_owner_cannot_publish(api_server, configured_db):
    request = _request(b'{"input":"retained request"}')
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api:
        with _processor(configured_db) as process:
            with db.transaction() as hold_publication:
                lock_publication(hold_publication, ())
                assert api.post(_COLLECTION, json=request).status_code == 201
                _wait_for_publication_lock(process)
                with db.transaction() as tx:
                    tx.execute("UPDATE capture_work SET attempt_owner = gen_random_uuid()")

            later = request | {"id": "later", "exchange_id": "later"}
            assert api.post(_COLLECTION, json=later).status_code == 201
            _content_link(api, process, "later")
            old = _diagnostics(api)["request-1"]
            assert old["interpretation"]["status"] == "pending"
            assert "interaction" not in old["links"]

        with _processor(configured_db) as process:
            link = _content_link(api, process)
            failed = api.get(link).json()["data"]
            assert failed["status"] == "failed"
            assert failed["diagnostics"][0]["code"] == "worker_lost"
            assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
            assert "interaction" not in _diagnostics(api)["request-1"]["links"]


def test_limited_response_keeps_usable_request_and_typed_instance_unknowns(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(b'{"input":"useful request"}')
        for instance, phase_id in (
            ("producer-1", "request-1"), ("producer-1", "same-pool"), ("producer-2", "other-pool"),
        ):
            collection = _COLLECTION.replace("producer-1", instance)
            envelope = request | {"id": phase_id, "exchange_id": phase_id}
            assert api.post(collection, json=envelope).status_code == 201
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and process.poll() is None:
                capture = _diagnostics(api)[phase_id]
                if "interaction" in capture["links"]:
                    break
                time.sleep(0.05)
            else:
                raise AssertionError("The available request was not published")

        first = _native(api, "request-1")["data"]
        same_pool = _native(api, "same-pool")["data"]
        other_pool = _native(api, "other-pool")["data"]
        for role, kind in (("caller", "agent"), ("target", "llm")):
            assert first[role]["kind"] == kind
            assert first[role]["evidence"]["assurance"] == "unknown"
            assert first[role]["id"] == same_pool[role]["id"]
            assert first[role]["id"] != other_pool[role]["id"]
        assert first["caller"]["id"] != first["target"]["id"]

        oversized = b"x" * 262_145
        phase_id = "limited"
        response = _response(oversized, id=phase_id, exchange_id="request-1")
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/{phase_id}/ready", json={}).status_code == 200
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline and process.poll() is None:
            current = _native(api, "request-1")["data"]
            if current["publication_revision"] > first["publication_revision"]:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("The paired limited capture did not update its publication")
        assert set(current["legs"]) == {"request"}
        assert current["legs"]["request"]["payload_hash"] == first["legs"]["request"]["payload_hash"]
        evidence = current["phases"]["response"]
        assert evidence["transport_complete"] is True
        assert evidence["projection"] == "unavailable"
        assert evidence["interpretation"]["status"] == "limited"
        assert api.get(evidence["links"]["raw"]).content == oversized


def test_long_admitted_endpoint_remains_an_exact_native_target(api_server, configured_db):
    # An exact route can be larger than PostgreSQL's B-tree index tuple limit.
    # Use a varied fixture so internal compression cannot mask that boundary.
    random = Random(406)
    route = "/responses/" + "".join(random.choices(ascii_letters + digits, k=7000))
    request = _request(b'{"model":"some-model","input":"prompt"}')
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    request["url"] = "https://provider.invalid" + route
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        publication = _native(api, "request-1")["data"]
        assert publication["target"]["evidence"]["endpoint"]["path"] == route
        assert publication["target"]["evidence"]["model"]["value"] == "some-model"


def test_unrepresentable_jsonb_part_keeps_neighbor_and_raw(api_server, configured_db):
    body = (
        b'{"input":[{"type":"message","role":"user","content":['
        b'{"type":"input_text","text":"retained"},'
        b'{"type":"input_text","text":"literal \\u0000 byte"}]}]}'
    )
    request = _request(body)
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        leg = _native(api, "request-1")["data"]["legs"]["request"]
        diagnostic = api.get(leg["links"]["diagnostic"]).json()
        overview = api.get(diagnostic["links"]["content"]).json()
        session = overview["scope"]["session_id"]
        session_metadata = api.get(f"{_SOURCE}/sessions/{session}").json()["data"]
        assert session_metadata["reported_id"] == "session"
        item, = overview["data"]["items"]
        detail = api.get(item["links"]["self"]).json()["data"]
        assert detail["id"] == item["id"]
        stored_value = api.get(detail["values"][1]["links"]["full_value"]).json()["data"]["value"]
        assert stored_value == "literal \x00 byte"

        assert leg["evidence"]["native_json_omissions"] == 1
        payload = api.get(leg["links"]["native_payload"]).json()["content"]
        assert [part["text"] for part in payload["items"][0]["content"]] == ["retained"]
        assert api.get(leg["links"]["raw"]).content == body


def test_blank_reported_identity_preserves_literals_and_uses_instance_unknown(api_server, configured_db):
    metadata = br'"client_metadata":{"session_id":" \t","thread_id":"\n "}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        callers = []
        for instance, phase_id in (("producer-1", "first"), ("producer-2", "second")):
            collection = _COLLECTION.replace("producer-1", instance)
            request = _request(b'{"input":"prompt",' + metadata + b'}')
            assert api.post(collection, json=request | {"id": phase_id, "exchange_id": phase_id}).status_code == 201
            diagnostic = _processed_diagnostic(api, phase_id)
            detail = api.get(diagnostic["links"]["self"]).json()["data"]
            assert detail["reported_identity_state"] == {"state": "unknown", "ambiguous_fields": []}
            assert "exchange" not in diagnostic["links"]
            callers.append(_native(api, phase_id)["data"]["caller"])
        assert all(caller["display_name"] == "Unknown agent" for caller in callers)
        assert callers[0]["id"] != callers[1]["id"]

        request = _request(b'{"input":"prompt","client_metadata":{"session_id":"known","thread_id":"thread"}}')
        assert api.post(_COLLECTION, json=request).status_code == 201
        response = _response(b'{"object":"response","output":[],' + metadata + b'}', content_type="application/json")
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        content = api.get(_content_link(api, process, "response-1")).json()["data"]
        assert content["reported_identity_state"] == {"state": "unknown", "ambiguous_fields": []}
        assert [(claim["field"], claim["literal"], claim["disposition"]) for claim in content["reported_metadata"]] == [
            ("session_id", " \t", "represented"),
            ("thread_id", "\n ", "represented"),
        ]
