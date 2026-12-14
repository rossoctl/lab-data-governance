"""Source native reads through the public capture API and PostgreSQL worker."""

from urllib.parse import urlsplit

import httpx

from tests.api.test_cortex_capture import _ALLOW, _COLLECTION, _SOURCE, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor


def _publish(api, process, phase_id, model):
    request = _request(f'{{"model":"{model}","input":"prompt"}}'.encode())
    request["headers"] |= {
        "X-Codex-Session-Id": [f"session-{phase_id}"],
        "Thread-Id": ["thread"],
    }
    assert api.post(_COLLECTION, json=request | {"id": phase_id, "exchange_id": phase_id}).status_code == 201
    return _content_link(api, process, phase_id)


def test_source_windows_have_every_endpoint_across_sessions(api_server, configured_db):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "first", "first-model")
        _publish(api, process, "second", "second-model")

        source = api.get(_SOURCE).json()
        interactions_url = source["links"]["interactions"]
        first = api.get(interactions_url, params={"limit": 1}).json()
        second = api.get(first["links"]["next"]).json()
        catalogue = api.get(source["links"]["entities"], params={"limit": 1}).json()
        assert catalogue["page"]["has_more"]
        assert first["change_token"] == second["change_token"] == catalogue["change_token"]

        for window, model in [(first, "second-model"), (second, "first-model")]:
            item, = window["items"]
            detail_link = window["source_facts"][item["id"]]["links"]["detail"]
            assert urlsplit(detail_link).path.startswith(interactions_url + "/")
            match = api.get(window["links"]["entities"]).json()
            assert match["interaction_window"] == window["interaction_window"]
            assert match["change_token"] == window["change_token"]
            assert {entity["id"] for entity in match["items"]} == {item["caller_entity_id"], item["callee_entity_id"]}
            assert next(entity["display_name"] for entity in match["items"] if entity["id"] == item["callee_entity_id"]) == model

        wrong_route = api.get(catalogue["links"]["self"], params={"cursor": first["page"]["next_cursor"]})
        assert wrong_route.status_code == 400

        _publish(api, process, "third", "third-model")
        for url in (first["links"]["entities"], first["links"]["next"], catalogue["links"]["next"]):
            stale = api.get(url)
            assert stale.status_code == 409
            assert stale.json()["error"]["code"] == "read_changed"
            assert stale.json()["change_token"] != first["change_token"]
            assert api.get(stale.json()["links"]["current"]).status_code == 200

def test_source_detail_embeds_evidence_and_pages_original_messages(api_server, configured_db):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "request-1", "asked")
        response = _response(b'{"object":"response","model":"actual","output":[{"type":"message","content":"answer"}]}')
        assert api.post(_COLLECTION, json=response | {"exchange_id": "request-1"}).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        window = api.get(_SOURCE + "/interactions").json()
        item, = window["items"]
        detail_url = window["source_facts"][item["id"]]["links"]["detail"]

        first = api.get(detail_url, params={"evidence_limit": 1}).json()
        assert first["data"] == item
        assert first["change_token"] == window["change_token"]
        first_facts = first["source_facts"][item["id"]]
        evidence = first_facts["evidence"]
        assert evidence["count"] == 2
        request, = evidence["items"]
        assert request["origin_leg"] == "request"
        assert api.get(request["links"]["leg"]).status_code == 200
        assert api.get(first_facts["legs"]["request"]["links"]["native_payload"]).status_code == 200

        second = api.get(first["links"]["evidence_next"]).json()
        second_evidence = second["source_facts"][item["id"]]["evidence"]
        response, = second_evidence["items"]
        assert response["origin_leg"] == "response"
        assert api.get(response["links"]["leg"]).status_code == 200
        assert not second_evidence["page"]["has_more"]
        assert "evidence_next" not in second["links"]


def test_entity_catalogue_counts_participant_evidence(api_server, configured_db):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "first", "shared-model")
        _publish(api, process, "second", "shared-model")

        catalogue = api.get(_SOURCE + "/entities").json()
        model, = [entity for entity in catalogue["items"] if entity["display_name"] == "shared-model"]
        summary = catalogue["source_facts"][model["id"]]
        detail = api.get(summary["links"]["detail"]).json()
        assert summary["evidence_count"] == detail["source_facts"][model["id"]]["evidence"]["count"] == 2


def test_source_only_publication_invalidates_old_native_reads(api_server, configured_db):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "request-1", "asked")
        interactions_url = _SOURCE + "/interactions"
        before = api.get(interactions_url)
        window = before.json()
        oversized = _response(b"x" * 262_145, exchange_id="request-1")
        assert api.post(_COLLECTION, json=oversized).status_code == 201
        unchanged = api.get(interactions_url, headers={"If-None-Match": before.headers["etag"]})
        assert unchanged.status_code == 304
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        after = api.get(interactions_url).json()
        assert after["items"] == window["items"]
        assert after["change_token"] != window["change_token"]
        assert api.get(window["links"]["entities"]).status_code == 409


def test_late_cancel_refreshes_native_phase_and_proposal_evidence(api_server, configured_db):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "request-1", "asked")
        response = _response(
            b'{"object":"response","output":[{"type":"function_call","call_id":"call-1",'
            b'"name":"lookup","arguments":"{}"}]}',
            exchange_id="request-1", content_type="application/json",
        )
        assert api.post(_COLLECTION, json=response).status_code == 201
        review = f"{_COLLECTION}/response-1"
        assert api.post(f"{review}/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")

        catalogue = api.get(_SOURCE + "/interactions").json()
        exchange = next(item for item in catalogue["items"] if item["summary"] == "LLM exchange")
        proposal = next(item for item in catalogue["items"] if item["summary"] == "Tool proposal")
        exchange_url = catalogue["source_facts"][exchange["id"]]["links"]["detail"]
        proposal_url = catalogue["source_facts"][proposal["id"]]["links"]["detail"]

        def observed(response, record, evidence_kind):
            items = response.json()["source_facts"][record["id"]]["evidence"]["items"]
            evidence, = [
                item for item in items
                if item["origin_leg"] == "response" and item["evidence_kind"] == evidence_kind
            ]
            return evidence if evidence_kind == "captured" else evidence["timing"]["observation"]

        before_exchange = api.get(exchange_url)
        before_proposal = api.get(proposal_url)
        phase = observed(before_exchange, exchange, "captured")
        assert phase["transport_complete"] is True
        assert phase["cancellation_observed_at"] is None
        assert observed(before_proposal, proposal, "proposed")["cancellation_observed_at"] is None

        assert api.post(f"{review}/cancel", json={}).status_code == 200
        assert api.get(f"{review}/decision").json() == _ALLOW
        cancelled_at = _diagnostics(api)["response-1"]["cancelled_at"]
        assert cancelled_at is not None

        after_exchange = api.get(exchange_url, headers={"If-None-Match": before_exchange.headers["etag"]})
        assert after_exchange.status_code == 200
        token = after_exchange.json()["change_token"]
        assert token != catalogue["change_token"]
        assert observed(after_exchange, exchange, "captured") == phase | {"cancellation_observed_at": cancelled_at}
        assert after_exchange.json()["data"] == exchange

        after_proposal = api.get(proposal_url, headers={"If-None-Match": before_proposal.headers["etag"]})
        assert after_proposal.status_code == 200
        assert after_proposal.json()["change_token"] == token
        assert observed(after_proposal, proposal, "proposed") == (
            observed(before_proposal, proposal, "proposed") | {"cancellation_observed_at": cancelled_at}
        )
        assert after_proposal.json()["data"] == proposal
        assert api.post(f"{review}/cancel", json={}).status_code == 200
        assert api.get(exchange_url, headers={"If-None-Match": after_exchange.headers["etag"]}).status_code == 304


def test_interaction_window_fits_the_complete_encoded_entity_reply(api_server, configured_db):
    from data_governance import db

    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _publish(api, process, "first", "first-model")
        _publish(api, process, "second", "second-model")
        # Stage large canonical rows at the persistence boundary. The accepted
        # fixture bodies remain small, and multibyte names expand on the wire.
        with db.transaction() as tx:
            tx.execute("UPDATE entities SET display_name = repeat('😀', 180000) WHERE kind = 'llm'")

        interactions_url = _SOURCE + "/interactions"
        first_reply = api.get(interactions_url)
        first_reply.raise_for_status()
        first = first_reply.json()
        assert first["page"]["returned"] == 1
        assert first["page"]["has_more"]
        second = api.get(first["links"]["next"]).json()
        assert second["page"]["returned"] == 1
        assert not second["page"]["has_more"]
        for window in (first, second):
            result = api.get(window["links"]["entities"])
            result.raise_for_status()
            assert len(result.content) <= 4 << 20
            interaction, = window["items"]
            assert {entity["id"] for entity in result.json()["items"]} == {
                interaction["caller_entity_id"], interaction["callee_entity_id"],
            }

        with db.transaction() as tx:
            tx.execute("UPDATE entities SET display_name = repeat('😀', 365000) WHERE kind = 'llm'")
        too_large = api.get(interactions_url)
        assert too_large.status_code == 422
        assert too_large.json()["error"]["code"] == "view_too_large"
        assert too_large.json()["links"]["detail"].startswith(interactions_url + "/")
