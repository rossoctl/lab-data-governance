"""Source native reads through the public capture API and PostgreSQL worker."""

from urllib.parse import urlsplit

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _request, _response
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
