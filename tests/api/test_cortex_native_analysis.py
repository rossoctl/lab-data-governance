"""Capture-to-analysis behavior through the public Source reads."""

import json

import httpx

from data_governance.processors.classification import driver as classification
from data_governance.processors.classification.detector import NullDetector
from tests.api.test_cortex_capture import _COLLECTION, _request
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _native


def test_classification_and_readiness_follow_the_current_native_payload(api_server, configured_db):
    tail = "Final selected sentence."
    body = json.dumps({
        "model": "fixture-model", "instructions": "Read once",
        "input": "A bounded public example. " * 140 + tail,
    }).encode("ascii")

    class RecordingDetector(NullDetector):
        def detect(self, text):
            assert "Read once" in text and tail in text
            assert text.count("A bounded public example.") == 140
            return super().detect(text)

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(body)
        request["headers"] |= {"X-Codex-Session-Id": ["analysis"], "Thread-Id": ["fixture"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        content_url = _content_link(api, process)
        phase_url = content_url.removesuffix("/content")
        response = _native(api, "request-1")
        native = response["data"]
        analysis_url = response["links"]["classification"]
        pending = api.get(analysis_url).json()["data"]["legs"]["request"]
        assert pending["status"] == "pending"
        assert pending["payload_hash"] == native["legs"]["request"]["payload_hash"]
        assert pending["readiness"]["classified"] is False
        capture = api.get(phase_url).json()
        assert capture["data"]["interpretation"]["analysis"] == "pending"

        classification.drain(0, detector=RecordingDetector())

        current = api.get(analysis_url).json()["data"]["legs"]["request"]
        assert current["status"] == "current"
        assert current["readiness"]["classified"] is True
        assert api.get(phase_url).json()["data"]["interpretation"]["analysis"] == "current"
        assert api.get(phase_url, params={"expected_change_token": capture["change_token"]}).status_code == 409
        assert current["classification"] == api.get(native["legs"]["request"]["links"]["native_payload"]).json()["classification"]
        assert current["classification"]["sensitivity_level"] == "PUBLIC"
        assert current["coverage"] == native["legs"]["request"]["evidence"]["interpretation"]["coverage"]
        assert api.get(analysis_url.replace("/cortex/", "/foreign/")).status_code == 404


def test_scoped_lineage_and_risk_are_superseded_until_correction_is_processed(api_server, configured_db, monkeypatch):
    from data_governance.processors.data_lineage import driver as data_lineage
    from data_governance.processors.label_lineage import driver as label_lineage
    from data_governance.processors.leg_ready import driver as readiness
    from data_governance.risk.engine.compute import compute_interaction_risk
    from data_governance.risk.engine.observer import make_risk_observer
    from data_governance.risk.engine.opa import OpaDecision
    from tests.api.test_cortex_capture import _response

    class ExternalSharingPolicy:
        def evaluate(self, *, interaction_id, opa_input):
            flow = opa_input["flows"]["request"]
            assert flow["event_type"] == "external_sharing"
            assert flow["data_destinations"][0]["data_destination_url"] == "https://provider.invalid/v1/responses"
            assert "accessing_user" not in flow
            return OpaDecision("critical", "block", ["redact"], "Fixture Block", ["DG-fixture"], 1.0, "fixture")

    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    observer = make_risk_observer(ExternalSharingPolicy())
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        request = _request(b'{"model":"asked","input":"A bounded public example."}')
        request["headers"] |= {"X-Codex-Session-Id": ["analysis"], "Thread-Id": ["fixture"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        envelope = _native(api, "request-1")
        detail = envelope["data"]
        links = envelope["links"]
        assert api.get(links["risk"]).json()["data"]["status"] == "pending"
        class_cursor = classification.drain(0, detector=NullDetector())
        data_cursor = data_lineage.drain(0)
        label_cursor = label_lineage.drain(0)
        ready_cursor = readiness.drain(0, observer)

        current = api.get(links["risk"]).json()["data"]
        assert current["status"] == "current"
        assert current["result"]["enforcement_type"] == "block"
        assert current["result"]["classification_summary"]["capture_input"]["payload_hashes"] == {
            "request": detail["legs"]["request"]["payload_hash"],
        }
        graphs = {kind: api.get(links[kind]).json()["data"] for kind in ("lineage", "labels")}
        assert graphs["lineage"]["status"] == "current"
        assert graphs["lineage"]["result"]["legs"][0]["lineage"]["data_sources"]
        assert graphs["labels"]["status"] == "current"
        assert graphs["labels"]["result"]["legs"][0]["found"]["sensitivity_level"] == "PUBLIC"
        caller = api.get(detail["caller"]["links"]["self"]).json()
        caller_facts = caller["source_facts"][caller["data"]["id"]]
        graph_url = caller_facts["evidence"]["items"][0]["links"]["lineage"]
        graph_read = api.get(graph_url)
        graph = graph_read.json()["data"]
        assert graph["status"] == "current"
        assert {item["interaction_id"] for item in graph["result"]["legs"]} == {detail["id"]}
        pinned_graph = api.get(graph_url + "&expected_change_token=" + graph_read.json()["change_token"])
        assert pinned_graph.status_code == 200
        assert pinned_graph.json() == graph_read.json()
        assert api.get(pinned_graph.url, headers={"If-None-Match": graph_read.headers["etag"]}).status_code == 304
        stale_graph = api.get(graph_url + "&expected_change_token=obsolete")
        assert stale_graph.status_code == 409
        assert stale_graph.json()["links"]["current"] == graph_url
        assert api.get(graph_url.replace("/cortex/", "/foreign/")).status_code == 404

        assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"

        response = _response(b'{"object":"response","model":"actual","output":[{"type":"message","content":"A public answer."}]}')
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")
        corrected = api.get(links["risk"]).json()["data"]
        assert corrected["status"] == "superseded"
        assert corrected["result"] is None
        assert corrected["last_version"] == current["result"]["version"]
        assert api.get(links["lineage"]).json()["data"]["status"] == "superseded"
        assert api.get(links["labels"]).json()["data"]["status"] == "superseded"

        # Record the corrected exchange before classification so there is a
        # continuation to pin while readiness commits a newer risk version.
        compute_interaction_risk(detail["id"], opa_client=ExternalSharingPolicy())
        history_url = links["risk"] + "/history"
        pending = api.get(history_url, params={"limit": 1}).json()
        stale_url = pending["links"]["next"]
        assert api.get(stale_url).status_code == 200

        classification.drain(class_cursor, detector=NullDetector())
        data_lineage.drain(data_cursor)
        label_lineage.drain(label_cursor)
        readiness.drain(ready_cursor, observer)
        new = api.get(links["risk"]).json()
        assert new["data"]["status"] == "current"
        assert new["data"]["result"]["version"] > corrected["last_version"]
        assert new["data"]["result"]["classification_summary"]["capture_input"]["facts"]["model"]["value"] == "actual"
        history = api.get(new["links"]["history"]).json()["items"]
        assert history[0] == current["result"]
        assert history[-1] == new["data"]["result"]

        history_url = new["links"]["history"]
        first = api.get(history_url, params={"limit": 1}).json()
        next_url = first["links"]["next"]
        second = api.get(next_url)
        assert second.status_code == 200, second.text
        assert second.json()["items"] == [history[1]]
        assert second.json()["change_token"] == first["change_token"]
        query = next_url.split("?", 1)[1]
        wrong_interaction = history_url.replace(detail["id"], "0" * 32)
        wrong_route = history_url.removesuffix("/history")
        for new_scope in (wrong_interaction, wrong_route):
            invalid = api.get(f"{new_scope}?{query}")
            assert invalid.status_code == 400 and invalid.json()["error"]["code"] == "invalid_page"
        foreign = history_url.replace("/cortex/", "/foreign/")
        assert api.get(f"{foreign}?{query}").status_code == 404

        assert len(history) == 3
        stale = api.get(stale_url)
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "read_changed"
        assert stale.json()["links"]["current"] == history_url
