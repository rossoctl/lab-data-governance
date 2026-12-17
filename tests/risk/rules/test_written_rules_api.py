"""The rules-write endpoints (issue #394, docs/policy-text-rules.md section 2).

A write is checked, compiled, published to a real OPA and stored, all or
none; the organisation's rules and each agent's are kept apart; the stored
rules are published again at start.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import pytest
from starlette.testclient import TestClient

from data_governance import db
from data_governance.api import build_app
from data_governance.risk import config as risk_config
from data_governance.risk.config import OPA_DECISION_PATH
from sentry.data_rules.opa import OpaClient
from data_governance.risk.rules import written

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
def client(configured_db, opa_client, opa_base_url, monkeypatch, writer_tokens) -> TestClient:
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(risk_config, "OPA_BASE_URL", opa_base_url)
    return TestClient(build_app(publish_written_rules=False), headers=writer_tokens("sentry"))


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


def test_a_policy_opa_lost_is_published_again(client, opa_client):
    # Issue #421: OPA restarted on its own keeps no REST-pushed policy: the policy answers 404 and
    # the decision path no result. The check publishes the stored rules again, recomposed.
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    opa_client.delete("/v1/policies/data_governance")  # OPA restarted with no policy
    assert opa_client.get("/v1/policies/data_governance").status_code == 404
    assert "result" not in opa_client.post(OPA_DECISION_PATH, json={"input": {}}).json()
    assert written.republish_if_missing() is True
    assert _decide(opa_client, _flow()).triggered_rules == ["org/R1"]


def test_a_policy_opa_has_is_left_alone(client, opa_client, monkeypatch):
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    puts: list[str] = []
    import sys

    publish = sys.modules["sentry.store.publish"]
    real = publish.publish_stored
    monkeypatch.setattr(publish, "publish_stored", lambda *a, **kw: (puts.append("published"), real(*a, **kw))[1])
    assert written.republish_if_stale() is False and puts == []


def test_a_policy_opa_serves_that_is_not_stored_is_replaced(client, opa_client):
    """#419's re-review: a write reported as failed whose put back failed too leaves OPA answering 200 with a
    policy that is not stored. The check compares OPA's policy with the stored one and publishes again."""
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    stored = opa_client.get("/v1/policies/data_governance").json()["result"]["raw"]
    other = stored.replace('"org/R1"', '"org/R-not-stored"')
    assert other != stored
    assert opa_client.put("/v1/policies/data_governance", content=other.encode(),
                          headers={"Content-Type": "text/plain"}).status_code == 200
    assert _decide(opa_client, _flow()).triggered_rules == ["org/R-not-stored"]
    assert written.republish_if_stale() is True
    assert _decide(opa_client, _flow()).triggered_rules == ["org/R1"]
    assert written.republish_if_stale() is False


def test_the_watch_publishes_once_opa_lost_its_policy_and_stops_cleanly(client, opa_client):
    import threading

    assert client.put(ORG, json=_write(_rule())).status_code == 200
    stop = threading.Event()
    watch = written.watch_published_policy(stop, period=0.05)
    try:
        opa_client.delete("/v1/policies/data_governance")
        for _ in range(100):
            if opa_client.get("/v1/policies/data_governance").status_code == 200:
                break
            time.sleep(0.05)
        assert _decide(opa_client, _flow()).triggered_rules == ["org/R1"]
    finally:
        stop.set()
        watch.join(timeout=5)
    assert not watch.is_alive()


def test_an_unreachable_opa_is_logged_and_checked_again(configured_db, monkeypatch, caplog):
    import logging
    import threading

    monkeypatch.setattr(risk_config, "OPA_BASE_URL", "http://127.0.0.1:9")
    stop = threading.Event()
    with caplog.at_level(logging.WARNING, logger=written.log.name):
        watch = written.watch_published_policy(stop, period=0.05)
        for _ in range(100):
            if caplog.text.count("checking OPA's policy failed") >= 2:
                break
            time.sleep(0.05)
        stop.set()
        watch.join(timeout=5)
    assert caplog.text.count("checking OPA's policy failed") >= 2, "checked again after a failure"
    assert not watch.is_alive()


def test_a_period_of_zero_starts_no_watch():
    import threading

    assert written.watch_published_policy(threading.Event(), period=0) is None


def test_the_sentences_quoted_are_the_decision_s_own():
    """The verdict quotes the sentences stored with the decision (#419's review, P2b), each once, in the order the
    rules fired; a shipped rule quotes none, whatever is stored beside it."""
    said = {"org/R1": "Email addresses must never be posted to GitHub.", "org/R2": "SSNs stay inside.",
            "DG-001": "not a written rule", "org/legacy": "an operator's rule"}
    origins = {"org/R1": "written", "org/R2": "written", "DG-001": "operator", "org/legacy": "operator"}
    assert written.quoted(["org/R2", "DG-001", "org/R1", "org/R2", "org/legacy"], said, origins) == [
        "SSNs stay inside.", "Email addresses must never be posted to GitHub."]
    assert written.quoted(["DG-001"], said, origins) == []
    assert written.quoted(["org/R1"], {}, origins) == []
    # By its origin, never its id (#420 review 3, 12); with no origins (None: a record from dg main, before 0036)
    # every rule is an operator's, and none is quoted.
    assert written.quoted(["X1"], {"X1": "Said."}, {"X1": "written"}) == ["Said."]
    assert written.quoted(["org/R1"], said, None) == []


def test_the_store_is_built_once_per_catalogue():
    """#419's review, S4: not a new store (and its cache of checked rows) on every call."""
    assert written.store() is written.store()


def test_without_the_switch_the_endpoints_are_not_mounted(configured_db, monkeypatch):
    monkeypatch.setattr(risk_config, "WRITTEN_POLICIES", False)
    assert TestClient(build_app()).put(ORG, json=_write(_rule())).status_code in (404, 405)




def test_the_start_up_publish_waits_for_a_writer_holding_the_lock(configured_db, monkeypatch):
    # A write holds sentry's advisory lock (LOCK_KEY) from its read to its publish; sentry's
    # publish_stored, which dg's calls, composes and publishes under the same lock (the store's
    # publish_composed), so it never publishes an older policy over a write that commits meanwhile.
    import importlib
    import threading

    import psycopg
    from sentry.store.postgres import LOCK_KEY

    # The module, not sentry.store's function of the same name.
    sentry_publish = importlib.import_module("sentry.store.publish")

    published: list[str] = []
    monkeypatch.setattr(sentry_publish, "publish", lambda rego, opa, policy_id: published.append(policy_id))
    with psycopg.connect(configured_db, autocommit=True) as writer:
        writer.execute("SELECT pg_advisory_lock(%s)", (LOCK_KEY,))
        thread = threading.Thread(target=written.publish_stored)
        thread.start()
        thread.join(1.0)
        assert thread.is_alive() and not published, "published while a writer held the lock"
        writer.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))
        thread.join(10.0)
    assert not thread.is_alive() and published == [risk_config.OPA_POLICY_ID]


# --- the installer's check with written policies on (#420's re-review, 13) ------------------------------


def test_the_installer_s_check_compares_opa_with_the_stored_policy(client, opa_client):
    """deploy/component.py check_policy with written policies on: OPA's policy is the API's stored one."""
    from data_governance.risk.rules import written as w
    from sentry.store import PublishFailed

    assert client.put(ORG, json=_write(_rule())).status_code == 200
    assert w.verify_published(wait_seconds=0) == w._sha256(w.store().composed().rego)
    opa_client.delete("/v1/policies/data_governance")
    with pytest.raises(PublishFailed, match="differs from the API's stored policy"):
        w.verify_published(wait_seconds=0)
    w.publish_stored()
    assert opa_client.put("/v1/policies/from_disk", content=b"package data_governance\nx := 1\n",
                          headers={"Content-Type": "text/plain"}).status_code == 200
    try:
        with pytest.raises(PublishFailed, match="also loads module"):
            w.verify_published(wait_seconds=0)
    finally:
        opa_client.delete("/v1/policies/from_disk")


def test_the_installer_s_check_runs_as_the_api_pod_runs_it(client, opa_client, configured_db, opa_base_url):
    """WRITTEN_POLICY_CHECK, as `kubectl exec deployment/data-governance-ui -- python -c` runs it: exit 0 when OPA
    serves the stored policy, non-zero when it does not."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "deploy"))
    try:
        import component
    finally:
        sys.path.pop(0)
    assert client.put(ORG, json=_write(_rule())).status_code == 200
    env = {**os.environ, "DATABASE_URL": configured_db, "RISK_OPA_BASE_URL": opa_base_url}
    code = component.WRITTEN_POLICY_CHECK.replace("written.verify_published()", "written.verify_published(wait_seconds=0)")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "stored policy" in done.stdout
    opa_client.delete("/v1/policies/data_governance")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode != 0 and "differs from the API's stored policy" in done.stderr


# --- every reason across the validation stages (#420's re-review, 12) ------------------------------------


def test_an_invalid_agent_name_never_hides_another_rule_s_schema_error(client):
    bare = _rule()
    bare["unless"] = {"processing_agents": ["qa-bot"]}  # not namespace/name
    schema = _rule()
    schema["rule_id"] = "R2"
    schema["rule_decision"] = {**schema["rule_decision"], "confidence": 7}
    response = client.put(ORG, json=_write(bare, schema))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("namespace/name" in e for e in errors), errors
    assert any(e.startswith("rules/1/rule_decision/confidence") for e in errors), errors


def test_a_shape_error_never_hides_another_rule_s_schema_error(client):
    shape = _rule()
    shape["unknown_field"] = 1
    schema = _rule()
    schema["rule_id"] = "R2"
    schema["rule_decision"] = {**schema["rule_decision"], "confidence": 7}
    response = client.put(ORG, json=_write(shape, schema))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any(e.startswith("rules[0]") for e in errors), errors
    assert any(e.startswith("rules/1/rule_decision/confidence") for e in errors), errors


# --- every reason, the path's agent and one rule's (#420 review 3, 10) ------------------------------------


def test_an_invalid_agent_in_the_path_never_hides_the_body_s_errors(client):
    """The path's agent is refused, and the body is still checked: one 422 with every reason."""
    rule = _rule()
    rule["rule_decision"] = {**rule["rule_decision"], "confidence": 7}
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope=_agent_scope("team1/qa-bot")))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("is not namespace/name" in e for e in errors), errors
    assert any(e.startswith("rules/0/rule_decision/confidence") for e in errors), errors
    assert not any(e.startswith("scope must be") for e in errors), errors
    # A body with no agent in its scope is still checked for its rules.
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope={"kind": "agent"}))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("is not namespace/name" in e for e in errors) and any("confidence" in e for e in errors), errors




def test_an_invalid_agent_in_the_path_never_hides_the_submitted_scope_s_own_error(client):
    """#420 review 4, 11: an invalid URL agent and an agent scope missing its required agent: both errors. The
    submitted scope is validated on its own, apart from whether it agrees with the path, and a rule's error still
    comes back beside them."""
    rule = _rule()
    rule["rule_decision"] = {**rule["rule_decision"], "confidence": 7}
    for scope in ({"kind": "agent"}, {"kind": "agent", "processing_agents": []}, {"kind": "organisation"}):
        response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope=scope))
        assert response.status_code == 422, response.text
        errors = response.json()["errors"]
        assert any("is not namespace/name" in e for e in errors), (scope, errors)
        assert any(e.startswith("scope") for e in errors), (scope, errors)
        assert any(e.startswith("rules/0/rule_decision/confidence") for e in errors), (scope, errors)
    # A valid agent scope is not refused on its own: only the path's error and the rule's.
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope=_agent_scope("team1/qa-bot")))
    errors = response.json()["errors"]
    assert not any(e.startswith("scope") for e in errors), errors


@pytest.mark.parametrize("agents_field, reported", [
    ({"agent_name": "team1:qa-bot"}, True),            # an object where a list is required
    ([{"agent_name": "a:b"}, {"agent_name": "c:d"}], True),  # two agents: wrong for any scope
    ([{"agent_name": "team1:qa-bot", "x": 1}], True),
    ([{"agent_name": "team1:qa-bot"}], False),          # the one shape a scope sets: nothing to compare with
])
def test_with_no_agent_known_a_rules_agents_are_still_held_to_their_shape(client, agents_field, reported):
    """#420 review 5, 13: neither the path nor the scope names a valid agent. A rule's processing_agents is still
    validated for its shape; only the comparison with the unknown agent is skipped."""
    rule = {**_rule(), "processing_agents": agents_field}
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope={"kind": "agent"}))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("is not namespace/name" in e for e in errors), errors
    assert any("rules[0]: processing_agents" in e for e in errors) is reported, errors


@pytest.mark.parametrize("agents_field, said", [
    (None, "rules[0]: processing_agents is set by an agent's scope, and names that agent only, not null"),
    ([{"agent_name": "team1:" + "q" * 300}], "rules[0].processing_agents[0].agent_name: 'team1:qqq"),
])
def test_with_no_agent_known_a_rules_null_or_overlength_agent_is_still_named(client, agents_field, said):
    """#433 review, 12: neither the path nor the scope names a valid agent. An explicit null processing_agents, and a
    list of the scope's shape naming an overlength agent, are still errors of the rule; only the comparison with the
    unknown agent is skipped."""
    rule = {**_rule(), "processing_agents": agents_field}
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope={"kind": "agent"}))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("is not namespace/name" in e for e in errors), errors
    assert any(e.startswith(said) for e in errors), errors
    assert not any("no-agent" in e for e in errors), errors


@pytest.mark.parametrize("rule_agent, reported", [
    ("team1:" + "r" * 300, True),  # its own error is still named
    ("team1:qa-bot", False),  # a valid rule agent: no mismatch with an agent no one knows
])
def test_an_overlength_scope_agent_is_no_known_agent(client, rule_agent, reported):
    """#433 review 2, 11: with an invalid path, a body scope naming an overlength agent is no agent known (sentry's
    agent_name_ok): the rule's agent is checked as with no scope known, its own error named and no mismatch made up."""
    rule = {**_rule(), "processing_agents": [{"agent_name": rule_agent}]}
    scope = {"kind": "agent", "processing_agents": ["team1/" + "s" * 300]}
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"), json=_write(rule, scope=scope))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    own = [e for e in errors if e.startswith("rules[0].processing_agents[0].agent_name: 'team1:rrr")]
    assert bool(own) is reported, errors
    assert not any("rules[0]" in e and e not in own for e in errors), errors
    assert any(e.startswith("scope.processing_agents[0]: 'team1:sss") for e in errors), errors


def test_an_unknown_member_and_an_invalid_tag_in_one_data_item_are_both_returned(client):
    """#420 review 4, 10 (sentry's written.check_write): the item's recognized fields are still held to the rule
    schema, so the 422 names the unknown member and the invalid regulatory tag."""
    rule = _rule(data_items=[{"regulatory_tags": ["NOT-A-TAG"], "colour": "red"}])
    response = client.put(ORG, json=_write(rule))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("does not use colour" in e for e in errors), errors
    assert any("NOT-A-TAG" in e for e in errors), errors


def test_an_unknown_entity_member_and_an_invalid_category_are_both_returned(client):
    """#420 review 5, 14 (sentry's written.check_write): an entity's category is still held to the rule schema beside
    an unknown member of the entity, so the 422 names both."""
    rule = _rule(data_items=[{"entities": [{"category": "NOT-A-CAT", "colour": "red"}]}])
    response = client.put(ORG, json=_write(rule))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("entities: one entry naming only a category" in e for e in errors), errors
    assert any(e.startswith("rules/0/data_items/0/entities/0/category") and "NOT-A-CAT" in e for e in errors), errors


def test_a_second_entity_and_an_invalid_category_are_both_returned(client):
    """#433 review, 13 (sentry's written.check_write): with two entities, one with an invalid category, the 422 names
    the cardinality and the category."""
    rule = _rule(data_items=[{"entities": [{"category": "finance.pci"}, {"category": "NOT-A-CAT"}]}])
    response = client.put(ORG, json=_write(rule))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("entities: one entry naming only a category" in e for e in errors), errors
    assert any(e.startswith("rules/0/data_items/0/entities/1/category") and "NOT-A-CAT" in e for e in errors), errors


def test_the_revision_opa_reports_is_the_published_module_s(client, opa_client):
    """#420 review 4, 5: sentry's policy_revision of the module dg publishes is the revision OPA's answers state,
    so the documented identifier verifies an unchanged module."""
    from sentry.data_rules.rego import policy_revision

    assert client.put(ORG, json=_write(_rule())).status_code == 200
    rego = written.publish_stored()
    assert _decide(opa_client, _flow()).policy_revision == policy_revision(rego)


def test_independent_errors_in_one_rule_are_all_returned(client):
    """A missing source_text and an unknown regulatory tag in one rule: both named."""
    rule = _rule(data_items=[{"regulatory_tags": ["NOT-A-TAG"]}])
    del rule["source_text"]
    response = client.put(ORG, json=_write(rule))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("source_text" in e for e in errors), errors
    assert any("NOT-A-TAG" in e for e in errors), errors


@pytest.fixture()
def clashing_catalogue(tmp_path, monkeypatch):
    """The operator's catalogue with a rule named agent/team-a:bot/R1: team-a/bot's R1 clashes with it."""
    import copy
    import json

    from sentry.data_rules import catalog as sentry_catalog

    from data_governance.risk.rules import catalog

    source = copy.deepcopy(sentry_catalog.load_rules_source(None))
    source["rules"].append({**copy.deepcopy(source["rules"][0]), "rule_id": "agent/team-a:bot/R1"})
    path = tmp_path / "rules_source.json"
    path.write_text(json.dumps(source))
    monkeypatch.setattr(catalog, "_RULES_SOURCE", path)


def test_a_collision_and_another_rule_s_shape_error_come_back_in_one_422(client, clashing_catalogue):
    """overnight r3, 2 (round-3 repro test_r3_compile_stage_422): a compile-stage error (a rule id clashing with an
    operator's catalogue rule) is returned beside another rule's write-check error, not only once that is fixed;
    nothing is stored."""
    agent = "team-a/bot"
    bad = _rule("R2", unknown_field=1)
    response = client.put(_agent_path(agent), json=_write(_rule("R1"), bad, scope=_agent_scope(agent)))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any(e.startswith("rules[1]") for e in errors), errors
    assert sum("names a written rule and an operator" in e for e in errors) == 1, errors
    assert client.get(_agent_path(agent)).status_code == 404
    # The collision alone is refused as before, and the clash fixed the write is taken.
    alone = client.put(_agent_path(agent), json=_write(_rule("R1"), scope=_agent_scope(agent)))
    assert alone.status_code == 422 and any("names a written rule" in e for e in alone.json()["errors"])
    assert client.put(_agent_path(agent), json=_write(_rule("R3"), scope=_agent_scope(agent))).status_code == 200


def test_a_collision_comes_back_beside_an_agent_naming_error(client, clashing_catalogue):
    """overnight r3, 2: on the route's own error path (an exempt agent named otherwise than namespace/name), the
    compile stage's reasons for the well-formed rules are returned too."""
    agent = "team-a/bot"
    bare = _rule("R2")
    bare["unless"] = {"processing_agents": ["qa-bot"]}  # not namespace/name
    response = client.put(_agent_path(agent), json=_write(_rule("R1"), bare, scope=_agent_scope(agent)))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("namespace/name" in e for e in errors), errors
    assert any("names a written rule and an operator" in e for e in errors), errors
    assert client.get(_agent_path(agent)).status_code == 404


@pytest.fixture()
def no_agent_clashing_catalogue(tmp_path, monkeypatch):
    """The operator's catalogue with a rule named as the stand-in agent's R1 would be keyed."""
    import copy
    import json

    from sentry.data_rules import catalog as sentry_catalog

    from data_governance.risk.api import written_routes
    from data_governance.risk.rules import catalog

    source = copy.deepcopy(sentry_catalog.load_rules_source(None))
    source["rules"].append({**copy.deepcopy(source["rules"][0]), "rule_id": f"agent/{written_routes._NO_AGENT}/R1"})
    path = tmp_path / "rules_source.json"
    path.write_text(json.dumps(source))
    monkeypatch.setattr(catalog, "_RULES_SOURCE", path)


def test_with_no_agent_known_no_collision_with_the_stand_in_is_made_up(client, no_agent_clashing_catalogue):
    """#433 review 3, P3: neither the path nor the scope names a valid agent, so the body is checked under a stand-in
    agent. A key made from it names no rule the request named: no collision with an operator's rule of that id is
    reported, while the path's error and the rule's own are."""
    bad = _rule("R2", unknown_field=1)
    response = client.put(_agent_path("Not_A_Namespace/qa-bot"),
                          json=_write(_rule("R1"), bad, scope={"kind": "agent"}))
    assert response.status_code == 422, response.text
    errors = response.json()["errors"]
    assert any("is not namespace/name" in e for e in errors), errors
    assert any(e.startswith("rules[1]") for e in errors), errors
    assert not any("names a written rule and an operator" in e for e in errors), errors
    assert not any("no-agent" in e for e in errors), errors


@pytest.mark.parametrize("path", [ORG, "agent"])
def test_an_array_valued_rule_id_is_the_documented_422(client, path):
    """#433 review 3, P2: an array-valued rule_id is refused with the 422 and its errors (sentry's write check), the
    compile stage's enrichment never raising TypeError on it."""
    bad = {**_rule("R2"), "rule_id": ["R2", "R3"]}
    if path == ORG:
        response = client.put(ORG, json=_write(_rule("R1"), bad))
    else:
        response = client.put(_agent_path("team1/qa-bot"), json=_write(_rule("R1"), bad, scope=_agent_scope("team1/qa-bot")))
    assert response.status_code == 422, response.text
    assert any(e.startswith("rules[1]") for e in response.json()["errors"]), response.text
