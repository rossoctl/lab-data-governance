"""Configured Cortex namespaces through real API, worker and PostgreSQL."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest

from data_governance.api import SpansApiServer, build_app
from tests.api.conftest import _free_port, _wait_port
from tests.api.test_cortex_capture import _COLLECTION, _append, _request, _response
from tests.api.test_cortex_content import _processor

_COLLECTIONS = {
    "cortex": _COLLECTION,
    "support-staging": _COLLECTION.replace("/cortex/", "/support-staging/"),
}


@contextmanager
def _api(dsn):
    server = SpansApiServer(host="127.0.0.1", port=_free_port(), listen_dsn=dsn)
    server.start()
    try:
        _wait_port("127.0.0.1", server.port)
        with httpx.Client(base_url=f"http://127.0.0.1:{server.port}") as client:
            yield client
    finally:
        server.stop(grace=5.0)


def _live_notice(api, path):
    with api.stream("GET", path) as reply:
        assert reply.status_code == 200
        for line in reply.iter_lines():
            if line.startswith("data: "):
                return json.loads(line.removeprefix("data: "))
    raise AssertionError("Expected an initial Source notice")


def _request_diagnostic(api, source_id, process):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        captures = api.get(f"/api/sources/{source_id}/diagnostics").json()["items"]
        request = next(item for item in captures if item["reported_phase_id"] == "request-1")
        response = next(item for item in captures if item["reported_phase_id"] == "response-1")
        if {"interaction", "content"} <= request["links"].keys() and "content" in response["links"]:
            return request, response
        time.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {source_id} publication")


def test_named_sources_isolate_overlapping_capture_and_session_ids(configured_db, monkeypatch):
    names = {"cortex": "Bookshop pilot", "support-staging": "Support staging", "idle": "Unused"}
    monkeypatch.setenv("DG_CORTEX_SOURCE_NAMES", json.dumps(names))
    request_bodies = {}
    published = {}
    with _api(configured_db) as api, _processor(configured_db) as process:
        assert api.get("/api/sources").json()["items"] == []
        assert api.get("/api/sources/idle").status_code == 404
        assert api.get("/api/sources/foreign/events").status_code == 404
        unconfigured = _COLLECTION.replace("/cortex/", "/foreign/")
        assert api.post(unconfigured, json=_request()).json() == {"error": "source_not_found"}
        assert api.get(f"{unconfigured}/request-1/decision").status_code == 404

        for source_id, collection in _COLLECTIONS.items():
            body = json.dumps({"model": "fixture", "input": f"fixture-{source_id}"}).encode()
            request_bodies[source_id] = body
            request = _request(body)
            request["headers"].update({"X-Codex-Session-Id": ["same-session"], "Thread-Id": ["same-thread"]})
            assert api.post(collection, json=request).status_code == 201
            assert api.post(collection, json=request).status_code == 200
            assert api.get(f"{collection}/request-1/decision").json()["action"] == "allow"
            assert api.post(collection, json=_response(b"", status_code=200)).status_code == 201
            assert api.get(f"{collection}/response-1/decision").status_code == 202
            assembled_response = b'{"object":"response","output":[]}'
            review = f"{collection}/response-1"
            assert _append(api, review, assembled_response).status_code == 200
            assert api.post(f"{review}/ready", json={}).status_code == 200
            assert api.get(f"{review}/decision").json()["action"] == "allow"
        # Cancelling the request in one collection cannot change the other.
        assert api.post(f"{_COLLECTION}/request-1/cancel", json={"reason": "synthetic"}).status_code == 200

        for source_id in _COLLECTIONS:
            request, response = _request_diagnostic(api, source_id, process)
            assert request["source_id"] == response["source_id"] == source_id
            assert request["producer_instance_id"] == response["producer_instance_id"] == "producer-1"
            assert request["reported_exchange_id"] == response["reported_exchange_id"] == "exchange-1"
            assert request["paired_capture_id"] == response["id"]
            assert response["paired_capture_id"] == request["id"]
            assert bool(request["cancelled_at"]) == (source_id == "cortex")
            assert api.get(request["links"]["raw"]).content == request_bodies[source_id]
            assert api.get(response["links"]["raw"]).content == assembled_response

            detail = api.get(f"/api/sources/{source_id}").json()
            assert detail["data"]["id"] == source_id
            assert detail["data"]["display_name"] == names[source_id]
            assert detail["data"]["source_type"] == "cortex"
            assert detail["data"]["counts"]["sessions"] == 1
            assert detail["data"]["counts"]["exchanges"] == 1
            session_page = api.get(detail["links"]["sessions"]).json()
            session, = session_page["items"]
            assert session["reported_id"] == "same-session"
            assert session["counts"]["threads"] == session["counts"]["exchanges"] == 1

            read_links = [
                detail["links"]["self"], session["links"]["self"],
                request["links"]["self"], request["links"]["exchange"],
                request["links"]["content"], request["links"]["interaction"], request["links"]["raw"],
            ]
            other = next(key for key in _COLLECTIONS if key != source_id)
            for link in read_links[1:]:
                assert api.get(link.replace(f"/sources/{source_id}/", f"/sources/{other}/", 1)).status_code == 404
            published[source_id] = {link: api.get(link).content for link in read_links[1:]}

        listing = api.get("/api/sources").json()
        assert {item["id"]: item["display_name"] for item in listing["items"]} == {
            "cortex": "Bookshop pilot", "support-staging": "Support staging",
        }
        assert {item["source_type"] for item in listing["items"]} == {"cortex"}
        page = api.get("/api/sources?limit=1").json()
        next_page = page["links"]["next"]
        assert api.get(next_page).json()["page"]["returned"] == 1
        old_global_notice = _live_notice(api, "/api/sources/events")
        old_notice = _live_notice(api, "/api/sources/cortex/events")
        old_support_notice = _live_notice(api, "/api/sources/support-staging/events")
        old_source_token = api.get("/api/sources/cortex").json()["change_token"]

    monkeypatch.setenv("DG_CORTEX_SOURCE_NAMES", json.dumps(names | {"cortex": "Bookshop renamed"}))
    with _api(configured_db) as api:
        assert api.get(next_page).status_code == 409
        assert api.get("/api/sources/cortex", params={"expected_change_token": old_source_token}).status_code == 409
        renamed = api.get("/api/sources/cortex").json()["data"]
        assert (renamed["id"], renamed["display_name"]) == ("cortex", "Bookshop renamed")
        assert _live_notice(api, "/api/sources/events")["tokens"] != old_global_notice["tokens"]
        assert _live_notice(api, "/api/sources/cortex/events")["tokens"]["metadata"] != old_notice["tokens"]["metadata"]
        assert _live_notice(api, "/api/sources/support-staging/events") == old_support_notice
        for source_id, retained_links in published.items():
            for link, expected in retained_links.items():
                reply = api.get(link)
                assert reply.status_code == 200, (source_id, link)
                assert reply.content == expected

    monkeypatch.delenv("DG_CORTEX_SOURCE_NAMES")
    with _api(configured_db) as api:
        retained = api.get("/api/sources/support-staging").json()["data"]
        assert (retained["id"], retained["display_name"]) == ("support-staging", "support-staging")
        assert api.get("/api/sources/cortex").json()["data"]["display_name"] == "Cortex"
        assert _live_notice(api, "/api/sources/support-staging/events")["scope"]["source_id"] == "support-staging"

    result = subprocess.run(
        [sys.executable, "-m", "data_governance.processors.capture", "rebuild", "support-staging"],
        env=os.environ | {"DATABASE_URL": configured_db}, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["source_id"] == "support-staging"


def test_removing_a_source_name_allows_existing_controls_and_paired_phases(configured_db, monkeypatch):
    monkeypatch.setenv("DG_CORTEX_SOURCE_NAMES", '{"support-staging":"Support staging"}')
    collection = _COLLECTIONS["support-staging"]
    request, response = _request(b"first"), _response(b"part one")
    request_only = _request(b"second") | {"id": "request-2", "exchange_id": "request-only"}
    response_only = _response(b"response first") | {"id": "response-3", "exchange_id": "response-only"}
    with _api(configured_db) as api:
        for phase in (request, response, request_only, response_only):
            assert api.post(collection, json=phase).status_code == 201

    monkeypatch.delenv("DG_CORTEX_SOURCE_NAMES")
    with _api(configured_db) as api:
        for phase in (request, response, request_only, response_only):
            assert api.post(collection, json=phase).status_code == 200
        new = _request(b"unrelated") | {"id": "request-new", "exchange_id": "new-exchange"}
        rejected = api.post(collection, json=new)
        assert rejected.status_code == 404 and rejected.json() == {"error": "source_not_found"}
        other_producer = collection.replace("producer-1", "producer-2")
        assert api.post(other_producer, json=request).status_code == 404

        for conflict in (
            request | {"body_base64": ""},
            request | {"exchange_id": "new-exchange"},
            request | {"id": "different-phase"},
        ):
            rejected = api.post(collection, json=conflict)
            assert rejected.status_code == 409 and rejected.json() == {"error": "conflicting_create"}

        late_response = _response(b"later phase") | {"id": "response-2", "exchange_id": "request-only"}
        late_request = _request(b"later phase") | {"id": "request-3", "exchange_id": "response-only"}
        for phase in (late_response, late_request):
            assert api.post(collection, json=phase).status_code == 201
            assert api.post(collection, json=phase).status_code == 200

        review = f"{collection}/response-1"
        assert api.get(f"{review}/decision?wait_seconds=0").status_code == 202
        assert _append(api, review, b"part two").status_code == 200
        assert api.post(f"{review}/ready", json={}).status_code == 200
        assert api.get(f"{review}/decision?wait_seconds=1").json()["action"] == "allow"
        assert _append(api, review, b"part three").status_code == 409
        cancel = {"reason": "synthetic"}
        assert api.post(f"{review}/cancel", json=cancel).status_code == 200
        assert api.post(f"{review}/cancel", json=cancel).status_code == 200
        assert api.post(f"{review}/cancel", json={"reason": "changed"}).status_code == 409
        absent = api.get(f"{collection}/absent/decision")
        assert absent.status_code == 404 and absent.json() == {"error": "capture_not_found"}

        url = "/api/sources/support-staging/diagnostics"
        phases = {item["reported_phase_id"]: item for item in api.get(url).json()["items"]}
        assert len(phases) == 6
        assert phases["response-2"]["paired_capture_id"] == phases["request-2"]["id"]
        assert phases["request-3"]["paired_capture_id"] == phases["response-3"]["id"]
        assert api.get(phases["response-1"]["links"]["raw"]).content == b"part onepart two"


@pytest.mark.parametrize("raw", ["{", "[]", '{"one":null}', '{"one":"  "}', '{"events":"Reserved"}', '{"One":"Case"}'])
def test_api_rejects_invalid_source_names_at_startup(monkeypatch, raw):
    monkeypatch.setenv("DG_CORTEX_SOURCE_NAMES", raw)
    with pytest.raises(ValueError, match="DG_CORTEX_SOURCE_NAMES"):
        build_app()
