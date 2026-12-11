"""The rules-write endpoints (issue #394, docs/policy-text-rules.md section 2).

A write is checked, compiled, published to a real OPA and stored, all or
none; the organisation's rules and each agent's are kept apart; the stored
rules are published again at start.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Iterator

import httpx
import pytest
from starlette.testclient import TestClient

from data_governance import db
from data_governance.api import build_app
from data_governance.risk import config as risk_config
from data_governance.risk.config import OPA_DECISION_PATH
from data_governance.risk.engine.opa import OpaClient
from data_governance.risk.rules import catalog, written
from data_governance.risk.rules.rego import FALLBACK_RULE_ID

pytestmark = pytest.mark.opa

ORG = "/risk/rules/written/organisation"


def _agent_path(name: str) -> str:
    return f"/risk/rules/written/agents/{name}"


@pytest.fixture()
def configured_db(migrated_dsn: str) -> Iterator[str]:
    db.close_pool()
    db.configure(migrated_dsn)
    try:
        yield migrated_dsn
    finally:
        db.close_pool()


@pytest.fixture()
def client(configured_db, opa_client, opa_base_url, monkeypatch) -> TestClient:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(risk_config, "OPA_BASE_URL", opa_base_url)
    return TestClient(build_app(publish_written_rules=False))


def _rule(rule_id="R1", text="Email addresses must never be posted to GitHub.", **fields):
    rule = {
        "rule_id": rule_id,
        "source_text": text,
        "data_items": [{"list_of_entities": ["EMAIL"]}],
        "data_destinations": [{"data_destination_types": ["github"]}],
        "rule_decision": {"enforcement_type": "block", "explanation": text, "confidence": 1.0},
    }
    rule.update(fields)
    return rule


def _write(*rules, scope=None, unclear=(), version="v1"):
    return {"policy": {"name": "Security policy", "version": version},
            "scope": scope or {"kind": "organisation"}, "writer": "sentry",
            "rules": list(rules), "unclear": list(unclear)}


def _agent_scope(name):
    return {"kind": "agent", "processing_agents": [name]}


def _flow(entity="EMAIL", types=("github",), category="external", trust="UNTRUSTED_EXTERNAL", agent=None):
    flow = {
        "event_type": "external_sharing",
        "data_items": [{"list_of_entities": [entity], "regulatory_tags": ["PII"],
                        "classification_level": "CONFIDENTIAL", "entities": []}],
        "data_destinations": [{"data_destination_name": "h", "data_destination_types": list(types),
                               "data_destination_categories": [category],
                               "data_destination_trust_level": trust,
                               "data_destination_trust_level_category": "UNTRUSTED"}],
        "requested_actions": ["send"],
    }
    if agent:
        flow["processing_agents"] = [{"agent_name": agent}]
    return {"flows": {"request": flow}}


def _decide(opa_client, opa_input):
    return OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0).evaluate(
        interaction_id="t", opa_input=opa_input)


def test_a_write_is_compiled_published_and_stored(client, opa_client):
    response = client.put(ORG, json=_write(_rule(), unclear=[{"text": "Be careful.", "reason": "no outcome"}]))
    assert response.status_code == 200, response.text
    assert response.json() == {
        "policy": {"name": "Security policy", "version": "v1"}, "scope": {"kind": "organisation"},
        "writer": "sentry", "rules": ["org/R1"], "unclear": [{"text": "Be careful.", "reason": "no outcome"}],
    }
    decision = _decide(opa_client, _flow())
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["org/R1"]
    assert decision.explanation == "Email addresses must never be posted to GitHub."
    stored = client.get(ORG).json()
    assert stored["rules"][0]["rule_id"] == "R1" and stored["unclear"][0]["text"] == "Be careful."


def test_once_written_the_organisations_rules_replace_the_shipped_catalogue(client, opa_client):
    """DG-001 would block an email to Slack (untrusted external)."""
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    assert _decide(opa_client, _flow(types=("slack",))).triggered_rules == [FALLBACK_RULE_ID]


def test_until_then_the_shipped_catalogue_applies_with_the_agents_rules(client, opa_client):
    response = client.put(_agent_path("qa-signoff"), json=_write(_rule(), scope=_agent_scope("qa-signoff")))
    assert response.status_code == 200, response.text
    assert response.json()["rules"] == ["agent/qa-signoff/R1"]
    assert _decide(opa_client, _flow(types=("slack",))).triggered_rules == ["DG-001"]
    assert set(_decide(opa_client, _flow(agent="qa-signoff")).triggered_rules) == {"DG-001", "agent/qa-signoff/R1"}
    assert _decide(opa_client, _flow(agent="issue-workbench")).triggered_rules == ["DG-001"]


def test_a_write_replaces_its_scopes_rules(client, opa_client):
    assert client.put(ORG, json=_write(_rule("R1"), _rule("R2", data_items=[{"list_of_entities": ["SSN"]}]))).status_code == 200
    assert client.put(ORG, json=_write(_rule("R3", data_items=[{"list_of_entities": ["SSN"]}]), version="v2")).status_code == 200
    assert _decide(opa_client, _flow()).triggered_rules == [FALLBACK_RULE_ID]
    assert _decide(opa_client, _flow(entity="SSN")).triggered_rules == ["org/R3"]
    assert client.get(ORG).json()["policy"]["version"] == "v2"
    assert client.put(ORG, json=_write(version="v3")).status_code == 200
    assert _decide(opa_client, _flow(entity="SSN")).triggered_rules == [FALLBACK_RULE_ID]


def test_the_organisation_and_each_agent_are_kept_apart(client, opa_client):
    assert client.put(_agent_path("qa-signoff"), json=_write(_rule(), scope=_agent_scope("qa-signoff"))).status_code == 200
    assert client.put(_agent_path("support-bot"), json=_write(
        _rule(data_items=[{"list_of_entities": ["SSN"]}]), scope=_agent_scope("support-bot"))).status_code == 200
    assert client.put(ORG, json=_write()).status_code == 200
    assert _decide(opa_client, _flow(agent="qa-signoff")).triggered_rules == ["agent/qa-signoff/R1"]
    assert _decide(opa_client, _flow(entity="SSN", agent="support-bot")).triggered_rules == ["agent/support-bot/R1"]
    assert _decide(opa_client, _flow(entity="SSN", agent="qa-signoff")).triggered_rules == [FALLBACK_RULE_ID]
    assert client.get(_agent_path("qa-signoff")).json()["scope"] == _agent_scope("qa-signoff")
    assert client.get(_agent_path("nobody")).status_code == 404


@pytest.mark.parametrize("bad,reason", [
    ({"data_items": [{"list_of_entities": ["NOT_AN_ENTITY"]}]}, "NOT_AN_ENTITY"),
    ({"rule_decision": {"enforcement_type": "warn", "explanation": "x", "confidence": 1}}, "enforcement_type"),
    ({"source_text": ""}, "source_text"),
    ({"scope": [{"action_type": "send", "count": 1, "time_span": 1}]}, "does not use scope"),
    ({"processing_agents": [{"agent_name": "qa-signoff"}]}, "processing_agents"),
    ({"data_destinations": [{"data_destination_types": ["github"]}, {"data_destination_types": ["slack"]}]},
     "at most one"),
])
def test_a_bad_rule_refuses_the_whole_write(client, opa_client, bad, reason):
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    response = client.put(ORG, json=_write(_rule("R9", data_items=[{"list_of_entities": ["SSN"]}]),
                                           _rule("R10", **bad), version="v2"))
    assert response.status_code == 422, response.text
    assert reason in response.json()["detail"] and response.json()["errors"]
    assert client.get(ORG).json()["policy"]["version"] == "v1"
    assert _decide(opa_client, _flow()).triggered_rules == ["org/R1"]
    assert _decide(opa_client, _flow(entity="SSN")).triggered_rules == [FALLBACK_RULE_ID]


@pytest.mark.parametrize("body", [
    _write(_rule(), scope={"kind": "agent", "processing_agents": ["qa-signoff"]}),
    {**_write(_rule()), "policy": {"name": "p"}},
    {**_write(_rule()), "unclear": [{"text": "x"}]},
    {**_write(_rule()), "extra": 1},
    _write(_rule("R1"), _rule("R1")),
])
def test_a_malformed_write_is_refused(client, body):
    response = client.put(ORG, json=body)
    assert response.status_code == 422, response.text
    assert client.get(ORG).status_code == 404


def test_a_body_that_is_not_json_is_a_bad_request(client):
    assert client.put(ORG, content=b"{").status_code == 400


def test_a_write_opa_does_not_take_changes_nothing(client, monkeypatch):
    monkeypatch.setattr(risk_config, "OPA_BASE_URL", "http://127.0.0.1:9")
    response = client.put(ORG, json=_write(_rule()))
    assert response.status_code == 502, response.text
    assert client.get(ORG).status_code == 404


def test_the_stored_rules_are_published_again_at_start(client, opa_client, opa_base_url, monkeypatch):
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    opa_client.delete("/v1/policies/data_governance")  # OPA restarted with no policy
    with TestClient(build_app()):  # the API restarted: its start publishes
        for _ in range(50):
            if opa_client.get("/v1/policies/data_governance").status_code == 200:
                break
            time.sleep(0.1)
    assert _decide(opa_client, _flow()).triggered_rules == ["org/R1"]


def test_the_sentences_of_fired_rules(client):
    assert client.put(ORG, json=_write(_rule(), _rule("R2", text="SSNs stay inside."))).status_code == 200
    assert written.sentences(["org/R2", "DG-001", "org/R1", "org/R2"]) == [
        "SSNs stay inside.", "Email addresses must never be posted to GitHub."]
    assert written.sentences(["DG-001"]) == []


def test_without_the_switch_the_endpoints_are_not_mounted(configured_db, monkeypatch):
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", False)
    assert TestClient(build_app()).put(ORG, json=_write(_rule())).status_code in (404, 405)


def test_compose_keys_rules_and_sets_the_sentence_as_explanation():
    org = written.check_write(_write(_rule(rule_decision={"enforcement_type": "mask", "explanation": "other",
                                                          "confidence": 1})), scope_kind="organisation")
    agent = written.check_write(_write(_rule(), scope=_agent_scope("bot")), scope_kind="agent", agent_name="bot")
    policy = written.compose(org, [agent])
    assert [r["rule_id"] for r in policy["rules"]] == ["org/R1", "agent/bot/R1"]
    assert policy["rules"][0]["rule_decision"]["explanation"] == "Email addresses must never be posted to GitHub."
    assert policy["rules"][1]["processing_agents"] == [{"agent_name": "bot"}]
    shipped = written.compose(None, [])
    assert shipped["rules"] == copy.deepcopy(catalog.load_rules_source())["rules"]


def test_the_start_up_publish_waits_for_a_writer_holding_the_lock(configured_db, monkeypatch):
    # A write holds the advisory lock from its read to its publish; publish_stored takes the same
    # lock, so it never publishes an older policy over a write that commits meanwhile.
    import threading

    import psycopg

    published: list[str] = []
    monkeypatch.setattr(written, "_publish", lambda rego, base_url=None: published.append(rego))
    with psycopg.connect(configured_db, autocommit=True) as writer:
        writer.execute("SELECT pg_advisory_lock(%s)", (written._LOCK_KEY,))
        thread = threading.Thread(target=written.publish_stored)
        thread.start()
        thread.join(1.0)
        assert thread.is_alive() and not published, "published while a writer held the lock"
        writer.execute("SELECT pg_advisory_unlock(%s)", (written._LOCK_KEY,))
        thread.join(10.0)
    assert not thread.is_alive() and len(published) == 1
