"""`/risk/destinations*` (issue #394, docs/policy-text-rules.md section 3).

Operator entries win, a writer changes only its own entries, and a written
entry is never trusted nor internal; what is written reaches the catalogue
the risk engine reads.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from data_governance.api import build_app
from data_governance.risk import config as risk_config
from data_governance.risk import destinations


@pytest.fixture()
def client(configured_db, monkeypatch) -> TestClient:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    return TestClient(build_app(publish_written_rules=False))


def _entry(pattern="tool.example", types=("external_api",), category="external", trust="UNTRUSTED_EXTERNAL"):
    return {"host_pattern": pattern, "data_destination_types": list(types),
            "data_destination_category": category, "data_destination_trust_level": trust}


def _resolve(client, host):
    return client.get("/risk/destinations/resolve", params={"host": host}).json()


def test_the_catalogue_lists_the_operators_entries(client):
    entries = client.get("/risk/destinations").json()["entries"]
    github = next(e for e in entries if e["host_pattern"] == "*.github.com")
    assert github == {**_entry("*.github.com", ("github",)), "source": "operator"}


def test_a_written_entry_decides_a_host_and_reaches_the_engine(client):
    response = client.put("/risk/destinations/writer-a", json={"entries": [_entry()]})
    assert response.status_code == 200, response.text
    assert response.json() == {"source": "writer-a", "entries": [{**_entry(), "source": "writer-a"}]}
    answer = _resolve(client, "tool.example:443")
    assert answer["data_destination"]["data_destination_types"] == ["external_api"]
    assert answer["entry"]["source"] == "writer-a"
    assert destinations.current().resolve("tool.example").entry.source == "writer-a"


def test_an_operator_entry_wins_over_a_written_one(client):
    assert client.put("/risk/destinations/writer-a", json={"entries": [
        _entry("api.github.com", ("public_endpoint",), "public", "UNTRUSTED_PUBLIC")]}).status_code == 200
    answer = _resolve(client, "api.github.com")
    assert answer["entry"]["source"] == "operator"
    assert answer["data_destination"]["data_destination_types"] == ["github"]


def test_a_writer_replaces_and_removes_only_its_own_entries(client):
    assert client.put("/risk/destinations/writer-a", json={"entries": [_entry("a.example"), _entry("b.example")]}).status_code == 200
    assert client.put("/risk/destinations/writer-b", json={"entries": [_entry("c.example")]}).status_code == 200
    assert client.put("/risk/destinations/writer-a", json={"entries": [_entry("b.example")]}).status_code == 200
    written = {(e["source"], e["host_pattern"]) for e in client.get("/risk/destinations").json()["entries"]
               if e["source"] != "operator"}
    assert written == {("writer-a", "b.example"), ("writer-b", "c.example")}
    assert client.delete("/risk/destinations/writer-b").json() == {"source": "writer-b", "removed": 1}
    assert _resolve(client, "b.example")["entry"]["source"] == "writer-a"
    assert _resolve(client, "c.example")["entry"] is None


@pytest.mark.parametrize("bad,reason", [
    (_entry(trust="TRUSTED_PARTNER"), "never trusted"),
    (_entry(trust="TRUSTED_INTERNAL"), "never trusted"),
    (_entry(category="internal", trust="UNKNOWN"), "external or public"),
    (_entry(types=("competitor",)), "unknown destination type"),
])
def test_a_bad_entry_refuses_the_whole_write(client, bad, reason):
    assert client.put("/risk/destinations/writer-a", json={"entries": [_entry("keep.example")]}).status_code == 200
    response = client.put("/risk/destinations/writer-a", json={"entries": [_entry("new.example"), bad]})
    assert response.status_code == 422, response.text
    assert reason in response.json()["detail"]
    assert _resolve(client, "keep.example")["entry"]["source"] == "writer-a"
    assert _resolve(client, "new.example")["entry"] is None


def test_the_operator_is_not_written_through_the_api(client):
    assert client.put("/risk/destinations/operator", json={"entries": [_entry()]}).status_code == 422
    assert client.delete("/risk/destinations/operator").status_code == 422


@pytest.mark.parametrize("body", [{"entries": {}}, {"rows": []}, [], {"entries": [_entry(), _entry()]}])
def test_a_malformed_write_is_refused(client, body):
    assert client.put("/risk/destinations/writer-a", json=body).status_code == 422


def test_resolve_needs_a_host(client):
    assert client.get("/risk/destinations/resolve").status_code == 400
