"""Producer registration and Source reads through the API and PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

from tests.api.test_cortex_capture import _request, _response
from tests.api.test_cortex_named_sources import _api, _live_notice


def _register(api, source, instance, display_name):
    return api.put(f"/api/v1/sources/{source}/instances/{instance}", json={"display_name": display_name})


def _reviews(source, instance):
    return f"/api/v1/sources/{source}/instances/{instance}/reviews"


def test_registration_persists_empty_sources_and_only_admits_registered_pairs(configured_db, monkeypatch):
    monkeypatch.delenv("DG_CORTEX_SOURCE_NAMES", raising=False)
    source = "/api/sources/support"

    with _api(configured_db) as api:
        assert api.get(source).status_code == 404
        assert api.post(_reviews("support", "sender-1"), json=_request()).status_code == 404
        with ThreadPoolExecutor(4) as pool:
            registrations = list(pool.map(lambda _: _register(api, "support", "sender-1", " Support pod "), range(4)))
        assert sorted(reply.status_code for reply in registrations) == [200, 200, 200, 201]
        assert all(reply.json() == {"source_id": "support", "instance_id": "sender-1"} for reply in registrations)
        original = api.get(source).json()
        assert original["data"]["display_name"] == "Support pod"
        assert original["data"]["source_type"] == "cortex"
        assert original["data"]["counts"] == {
            "producer_instances": 1, "captures": 0, "exchanges": 0, "sessions": 0, "threads": 0,
            "entities": 0, "interactions": 0,
        }
        assert original["data"]["first_observed_at"] is original["data"]["last_observed_at"] is None
        assert api.get("/api/sources").json()["items"][0]["id"] == "support"
        for view in ("sessions", "entities", "captures", "interactions", "diagnostics"):
            reply = api.get(original["links"][view])
            assert reply.status_code == 200, view
            assert reply.json()["items"] == []
            assert reply.json()["page"]["returned"] == 0
        assert api.get(original["links"]["captures"]).json()["page"]["total"] == 0
        assert api.get(f"{source}/sessions/{'0' * 32}").status_code == 404
        assert _live_notice(api, source + "/events")["scope"]["source_id"] == "support"
        assert api.get(source, params={"expected_change_token": original["change_token"]}).status_code == 200

    with _api(configured_db) as api:
        assert api.get(source).json() == original
        other_producer = _reviews("support", "alien")
        other_source = _reviews("alien", "sender-1")
        for collection in (other_producer, other_source):
            assert api.post(collection, json=_request()).status_code == 404

        collection = _reviews("support", "sender-1")
        assert api.post(collection, json=_request()).status_code == 201
        assert api.post(collection, json=_request()).status_code == 200
        assert _register(api, "support", "sender-2", "Replacement pod").status_code == 201
        assert _register(api, "support", "sender-1", "Support pod").status_code == 200

        current = api.get(source).json()["data"]
        assert current["display_name"] == "Replacement pod"
        assert current["counts"]["producer_instances"] == 2
        assert current["counts"]["captures"] == current["counts"]["exchanges"] == 1
        assert current["first_observed_at"] is not None and current["last_observed_at"] is not None
        assert api.post(collection, json=_response(b"")).status_code == 201
        assert api.post(_reviews("support", "sender-2"), json=_request()).status_code == 201
        captures = api.get(f"{source}/captures?limit=1").json()
        assert captures["page"]["total"] == 2
        assert api.get(captures["links"]["next"]).json()["page"]["total"] == 2


def test_source_collection_tokens_distinguish_registration_from_an_unknown_source(configured_db):
    root = "/api/sources/token-scope"
    paths = {name: f"{root}/{name}" for name in ("sessions", "captures", "diagnostics")}

    with _api(configured_db) as api:
        missing = {}
        for view, path in paths.items():
            reply = api.get(path)
            assert reply.status_code == 404
            missing[view] = reply.json()["change_token"]

        assert _register(api, "token-scope", "sender", "New Source").status_code == 201
        assert "flow" not in api.get(root).json()["links"]
        assert "flow" not in api.get("/api/sources").json()["items"][0]["links"]
        assert "flow" not in _live_notice(api, root + "/events")["links"]
        empty = {}
        for view, path in paths.items():
            stale = api.get(path, params={"expected_change_token": missing[view]})
            assert stale.status_code == 409
            reply = api.get(path)
            assert reply.status_code == 200
            empty[view] = reply.json()["change_token"]
            assert empty[view] != missing[view]

        assert _register(api, "other-source", "sender", "Other Source").status_code == 201
        for view, path in paths.items():
            assert api.get(path, params={"expected_change_token": empty[view]}).status_code == 200

        collection = _reviews("token-scope", "sender")
        assert api.post(collection, json=_request()).status_code == 201
        another = _request() | {"id": "request-2", "exchange_id": "exchange-2"}
        assert api.post(collection, json=another).status_code == 201
        pages = {view: api.get(paths[view], params={"limit": 1}).json() for view in ("captures", "diagnostics")}
        assert _register(api, "other-source", "another-sender", "Another Pod").status_code == 201
        for page in pages.values():
            continuation = api.get(page["links"]["next"])
            assert continuation.status_code == 200
            assert continuation.json()["change_token"] == page["change_token"]
            assert continuation.json()["page"]["returned"] == 1


def test_catalogue_stream_and_cursor_change_when_a_sender_registers(configured_db, monkeypatch):
    monkeypatch.delenv("DG_CORTEX_SOURCE_NAMES", raising=False)
    with _api(configured_db) as api:
        assert _register(api, "alpha", "sender", "Alpha").status_code == 201
        assert _register(api, "bravo", "sender", "Bravo").status_code == 201
        original = api.get("/api/sources?limit=1").json()
        assert original["items"][0]["id"] == "alpha"
        assert api.get(original["links"]["next"]).json()["items"][0]["id"] == "bravo"
        alpha = _live_notice(api, "/api/sources/alpha/events")
        previous_global = _live_notice(api, "/api/sources/events")

        with api.stream("GET", "/api/sources/events", timeout=4) as stream:
            stream.raise_for_status()
            data = (line for line in stream.iter_lines() if line.startswith("data: "))
            initial = next(data)
            assert _register(api, "charlie", "sender", "Charlie").status_code == 201
            assert next(data) != initial

        assert _register(api, "charlie", "sender", "Charlie renamed").status_code == 200
        assert api.get("/api/sources/charlie").json()["data"]["display_name"] == "Charlie renamed"
        assert _live_notice(api, "/api/sources/alpha/events") == alpha
        assert _live_notice(api, "/api/sources/events") != previous_global
        assert api.get(original["links"]["next"]).status_code == 409
        restored = api.get(original["links"]["next"], params={
            "limit": 1, "cursor": original["page"]["next_cursor"], "restore": "charlie",
        }).json()
        assert restored["items"][0]["id"] == "charlie"
        assert api.get(restored["links"]["current"]).json()["items"][0]["id"] == "charlie"


def test_explicit_names_override_registration_including_the_default_source(configured_db, monkeypatch):
    monkeypatch.setenv("DG_CORTEX_SOURCE_NAMES", '{"cortex": "Explicit Cortex", "support": "Explicit Support"}')
    with _api(configured_db) as api:
        assert api.post(_reviews("cortex", "legacy"), json=_request()).status_code == 201
        assert api.post(_reviews("support", "legacy"), json=_request()).status_code == 201
        for source, name in (("cortex", "Cortex pod"), ("support", "Support pod")):
            assert _register(api, source, "legacy", name).status_code == 201
            data = api.get(f"/api/sources/{source}").json()["data"]
            assert data["counts"]["producer_instances"] == 1
        items = api.get("/api/sources").json()["items"]
        assert {item["id"]: item["display_name"] for item in items} == {
            "cortex": "Explicit Cortex", "support": "Explicit Support",
        }

    monkeypatch.delenv("DG_CORTEX_SOURCE_NAMES")
    with _api(configured_db) as api:
        items = api.get("/api/sources").json()["items"]
        assert {item["id"]: item["display_name"] for item in items} == {
            "cortex": "Cortex pod", "support": "Support pod",
        }
        another = _request() | {"id": "request-2", "exchange_id": "exchange-2"}
        assert api.post(_reviews("support", "legacy"), json=another).status_code == 201
        assert api.post(_reviews("cortex", "another-legacy"), json=another).status_code == 201


def test_registration_rejects_invalid_metadata_without_creating_a_source(configured_db):
    with _api(configured_db) as api:
        for payload in (
            {}, {"display_name": None}, {"display_name": ""}, {"display_name": "   "},
            {"display_name": "a" * 257}, {"display_name": "\0"}, {"display_name": "A", "source_id": "wrong"},
        ):
            reply = api.put("/api/v1/sources/new-source/instances/instance", json=payload)
            assert reply.status_code == 422
        assert _register(api, "events", "instance", "A").status_code == 404
        assert _register(api, "new-source", "invalid%20id", "A").status_code == 422
        assert api.get("/api/sources").json()["items"] == []
