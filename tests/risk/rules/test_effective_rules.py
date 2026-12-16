"""The rules served are the rules enforced (#419's review, S6).

With written policies on, OPA decides with the composed policy: once an organisation policy is written its rules
replace the shipped catalogue's, and every agent's rules are added. ``GET /risk/rules``, the risk metrics and the
alerts read that policy, not ``RISK_RULES_SOURCE`` alone; with the switch off they read the catalogue as before.
"""

from __future__ import annotations

import json

import psycopg
import pytest
from starlette.testclient import TestClient

from data_governance.api import build_app
from data_governance.risk import config as risk_config
from data_governance.risk.alerts import generate
from data_governance.risk.metrics import aggregate
from data_governance.risk.rules import catalog


def _rule(rule_id: str, text: str, *, level: str = "critical", category: str = "data_exfiltration",
          agent: str | None = None) -> dict:
    rule = {
        "rule_id": rule_id, "rule_name": f"written_{rule_id}", "rule_categories": [category],
        "rule_sources": [{"document_name": "Security policy", "version": "v1"}], "source_text": text,
        "data_items": [{"regulatory_tags": ["PII"]}], "data_destinations": [{"data_destination_types": ["github"]}],
        "rule_decision": {"risk_level": level, "enforcement_type": "block", "allowed_actions": [],
                          "explanation": text, "confidence": 1.0},
    }
    if agent is not None:
        rule["processing_agents"] = [{"agent_name": agent}]
    return rule


@pytest.fixture()
def written_policy(configured_db: str, monkeypatch) -> str:
    """An organisation policy and one agent's, as stored (what a write leaves)."""
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    with psycopg.connect(configured_db) as conn:
        conn.execute(
            "INSERT INTO written_rules (scope_kind, agent_name, policy_name, policy_version, writer, rules, unclear) "
            "VALUES ('organisation', '', 'Security policy', 'v1', 'sentry', %s::jsonb, '[]'::jsonb), "
            "('agent', 'qa-bot', 'QA policy', 'v1', 'sentry', %s::jsonb, '[]'::jsonb)",
            (json.dumps([_rule("R1", "Personal data never goes to GitHub.")]),
             json.dumps([_rule("R2", "The QA bot sends no personal data to GitHub.", level="high",
                               category="pii_exposure", agent="qa-bot")])),
        )
        conn.commit()
    return configured_db


def _record(dsn: str, iid: str, rules: list[str]) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            "version, computed_at, risk_level, enforcement_type, policy_event_count, triggered_rule_ids, "
            "legs_evidenced) VALUES (%s, 't-1', 'a', 'b', 1, now(), 'critical', 'block', 1, %s, '{request}')",
            (iid, rules),
        )
        conn.commit()


def test_get_risk_rules_serves_the_composed_policy(written_policy: str) -> None:
    client = TestClient(build_app(publish_written_rules=False))
    body = client.get("/risk/rules").json()
    assert [r["rule_id"] for r in body["items"]] == ["agent/qa-bot/R2", "org/R1"]
    assert "DG-001" not in json.dumps(body)
    assert body["catalog_version"].startswith("Security policy@v1")
    assert {i["category"] for i in client.get("/risk/rules/categories").json()["items"]} == {
        "data_exfiltration", "pii_exposure"}


def test_the_metrics_and_the_alerts_name_the_written_rules(written_policy: str) -> None:
    _record(written_policy, "ix-1", ["org/R1", "agent/qa-bot/R2"])
    top = {r.rule_id: r for r in aggregate.get_top_rules()}
    assert top["org/R1"].rule_name == "written_R1" and top["org/R1"].risk_level == "critical"
    assert top["agent/qa-bot/R2"].risk_level == "high"
    assert {c.category for c in aggregate.get_risk_by_category()} == {"data_exfiltration", "pii_exposure"}
    assert aggregate.get_summary().rules_fired.critical == 1
    from data_governance import db

    with db.transaction() as tx:
        assert [r["rule_id"] for r in generate._ranked_rules(tx, ["agent/qa-bot/R2", "org/R1"])] == [
            "org/R1", "agent/qa-bot/R2"]


def test_with_the_switch_off_the_catalogue_is_served(written_policy: str, monkeypatch) -> None:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", False)
    assert catalog.get_rule("org/R1") is None
    assert catalog.get_rule("DG-001") is not None


def test_the_composed_policy_is_filtered_and_sorted_as_the_catalogue_is(written_policy: str) -> None:
    """sentry's own list_rules reads the composed envelope (s-and-p-team/sentry#23): its filters and orders apply."""
    client = TestClient(build_app(publish_written_rules=False))
    items = client.get("/risk/rules", params={"category": "pii_exposure"}).json()["items"]
    assert [r["rule_id"] for r in items] == ["agent/qa-bot/R2"]
    ordered = client.get("/risk/rules", params={"sort": "risk_level_desc"}).json()["items"]
    assert [r["risk_level"] for r in ordered] == ["critical", "high"]
    assert catalog.category_counts() == {"data_exfiltration": 1, "pii_exposure": 1}


def test_dg_reads_the_served_rules_through_sentry_s_public_catalogue_only() -> None:
    import inspect

    assert "_catalog._" not in inspect.getsource(catalog)


def _count_compositions(monkeypatch) -> list[int]:
    from data_governance.risk.rules import written

    monkeypatch.setattr(written, "_COMPOSED", None)
    calls: list[int] = []
    kind = type(written.store())
    real = kind.composed

    def composed(self, conn=None):
        calls.append(1)
        return real(self, conn)

    monkeypatch.setattr(kind, "composed", composed)
    return calls


def test_one_request_composes_once_and_an_unchanged_store_not_again(written_policy: str, monkeypatch) -> None:
    """#419's review, item 5: GET /risk/rules lists the rules and states catalog_version from one composition, and
    the composed policy is kept while the store and the catalogue are unchanged."""
    calls = _count_compositions(monkeypatch)
    client = TestClient(build_app(publish_written_rules=False))
    first = client.get("/risk/rules").json()
    assert len(calls) == 1
    assert client.get("/risk/rules").json() == first and len(calls) == 1
    with psycopg.connect(written_policy) as conn:
        conn.execute("UPDATE written_rules SET policy_version = 'v2' WHERE scope_kind = 'organisation'")
        conn.commit()
    second = client.get("/risk/rules").json()
    assert len(calls) == 2
    assert second["catalog_version"] != first["catalog_version"]


def test_a_store_that_cannot_be_read_is_a_503(written_policy: str, monkeypatch) -> None:
    from data_governance.risk.rules import written

    def unreadable(tx=None):
        raise psycopg.OperationalError("the database is gone")

    monkeypatch.setattr(written, "effective_policy", unreadable)
    response = TestClient(build_app(publish_written_rules=False)).get("/risk/rules")
    assert response.status_code == 503
    assert "gone" not in response.text


def test_an_alert_reads_the_written_rules_in_its_own_transaction(written_policy: str) -> None:
    """#419's re-review: alert generation ranked the rules through a second connection while its transaction was
    open; on a pool of one connection that timed out. It now reads them in the alert's transaction."""
    from data_governance import db
    from data_governance.risk.rules import written

    written._COMPOSED = None  # a composition, not the kept one
    db.close_pool()
    db.configure(written_policy, min_size=1, max_size=1, timeout=3)
    try:
        with db.transaction() as tx:
            ranked = generate._ranked_rules(tx, ["agent/qa-bot/R2", "org/R1"])
        assert [r["rule_id"] for r in ranked] == ["org/R1", "agent/qa-bot/R2"]
        assert ranked[0]["rule_name"] == "written_R1"
    finally:
        db.close_pool()
        db.configure(written_policy)


def test_an_operator_rule_may_take_a_written_rule_s_prefix(tmp_path, monkeypatch) -> None:
    """#420 review 3, 12: an operator's catalogue naming a rule org/legacy loads and is served, written policies off
    (the reserved prefixes of the previous round are gone: a written rule is told by its origin)."""
    envelope = json.loads(json.dumps(catalog.load_rules_source()))
    envelope["rules"][0]["rule_id"] = "org/legacy"
    envelope["rules"][0]["rule_decision"]["enforcement_type"] = "mask"
    path = tmp_path / "rules_source.json"
    path.write_text(json.dumps(envelope))
    monkeypatch.setattr(catalog, "_RULES_SOURCE", path)
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", False)
    assert catalog.load_rules_source()["rules"][0]["rule_id"] == "org/legacy"
    response = TestClient(build_app(publish_written_rules=False)).get("/risk/rules")
    assert response.status_code == 200 and "org/legacy" in response.text


@pytest.mark.parametrize("rules, origins, outcome, verdict", [
    (["DG-001"], {"DG-001": "operator"}, "mask", "mask"),     # an operator rule keeps its outcome
    (["DG-001", "DG-002"], {}, "redact", "redact"),
    (["org/legacy"], {"org/legacy": "operator"}, "mask", "mask"),  # an operator's org/... too
    # A record stating no origins (before 0036, or an older pod): read by the prefix, as the code that wrote it
    # did (#420 review 4, 7); an operator's org/legacy gates as a block then, fail closed.
    (["org/legacy"], None, "mask", "block"),
    (["DG-001"], None, "mask", "mask"),
    # #420 review 5, 9: by the complete format a written rule's id had, not the prefix alone.
    (["org/platform/retention"], None, "mask", "mask"),
    (["agent/bot/R2"], None, "mask", "block"),
    (["org/R1"], {"org/R1": "written"}, "mask", "block"),     # a written rule's soft outcome is a block
    (["agent/team1:bot/R1", "DG-001"], {"agent/team1:bot/R1": "written", "DG-001": "operator"}, "mask", "block"),
    (["R1"], {"R1": "written"}, "allow", "block"),            # by its origin, whatever its id
])
def test_the_verdict_keeps_an_operator_rule_s_outcome(rules, origins, outcome, verdict) -> None:
    from data_governance.risk.api.verdict_routes import _verdict

    assert _verdict(outcome, rules, origins) == verdict
