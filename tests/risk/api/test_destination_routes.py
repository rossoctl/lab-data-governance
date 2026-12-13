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
def client(configured_db, monkeypatch, writer_tokens) -> TestClient:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    return TestClient(build_app(publish_written_rules=False), headers=writer_tokens("writer-a"))


def _entry(pattern="tool.example", types=("external_api",), category="external", trust="UNTRUSTED_EXTERNAL"):
    return {"host_pattern": pattern, "data_destination_types": list(types),
            "data_destination_category": category, "data_destination_trust_level": trust}


def _resolve(client, host):
    return client.get("/risk/destinations/resolve", params={"host": host}).json()


def test_a_written_entry_decides_a_host_and_reaches_the_engine(client):
    response = client.put("/risk/destinations/writer-a", json={"entries": [_entry()]})
    assert response.status_code == 200, response.text
    # A written entry's types always hold unknown beside its own (sentry 8927b40): a rule on
    # unknown destinations catches a host a writer named as it catches an unnamed one.
    stored = _entry(types=("external_api", "unknown"))
    assert response.json() == {"source": "writer-a", "entries": [{**stored, "source": "writer-a"}]}
    answer = _resolve(client, "tool.example:443")
    assert answer["data_destination"]["data_destination_types"] == ["external_api", "unknown"]
    assert answer["entry"]["source"] == "writer-a"
    assert destinations.current().resolve("tool.example").entry.source == "writer-a"


def test_the_operator_is_not_written_through_the_api(client):
    assert client.put("/risk/destinations/operator", json={"entries": [_entry()]}).status_code == 422
    assert client.delete("/risk/destinations/operator").status_code == 422


def test_resolve_needs_a_host(client):
    assert client.get("/risk/destinations/resolve").status_code == 400


def test_with_written_policies_off_the_engine_ignores_written_entries(client, monkeypatch):
    """#419's review, P2e: an operator who switches written policies off gets the operator's catalogue back; the
    entries written while it was on decide nothing, and destination_entries is not read."""
    assert client.put("/risk/destinations/writer-a", json={"entries": [_entry()]}).status_code == 200
    assert destinations.current().resolve("tool.example").entry.source == "writer-a"
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", False)

    def no_read():
        raise AssertionError("destination_entries read with written policies off")

    monkeypatch.setattr(destinations.store(), "written_entries", no_read)
    resolved = destinations.current().resolve("tool.example")
    assert resolved.entry is None
    assert resolved.destination_fields()["data_destination_types"] == ["unknown"]
