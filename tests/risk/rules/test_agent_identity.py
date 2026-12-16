"""An agent is its verified workload identity, ``namespace/name`` (#419's review, S2; data_governance/risk/rules/agents.py).

A policy names an agent as ``namespace/name`` (stored ``namespace:name``), and the engine names a flow's processing
agents from the sidecar's verified identity the same way, so two same-named workloads in two namespaces never share an
exemption. A callee with no verified identity (named by its ``peer.host``, no echo of it seen) is an unknown agent: no
agent-scoped exemption applies to it, while a rule about any agent still does. A policy stored under a bare agent name
matches no agent until it is written again, and the API logs it.
"""

from __future__ import annotations

import dataclasses
import json
import logging

import psycopg
import pytest
from sentry.classification.verdict import Verdict
from sentry.data_rules.opa import OpaClient
from starlette.testclient import TestClient

from data_governance.api import build_app
from data_governance.processors.interactions.procedure import _interaction_id
from data_governance.risk import config, destinations
from data_governance.risk.engine import compute
from data_governance.risk.engine.evidence import gather_evidence
from data_governance.risk.rules import agents, written

from .test_inherited_principal import GHOST, TRACE, _derive, _outbound

pytestmark = pytest.mark.opa

_PII = Verdict(sensitivity_level="CONFIDENTIAL", regulatory_tags=["PII"], contains_identity_bundle=False,
               is_personalized=True, primary_domain="person", findings=[], model_version=1)
_TEXT = "Personal data never goes to GitHub, except from the QA bot."


def _rule(**extra) -> dict:
    return {"rule_id": "R1", "source_text": _TEXT, "data_items": [{"regulatory_tags": ["PII"]}],
            "data_destinations": [{"data_destination_types": ["github"]}],
            "rule_decision": {"enforcement_type": "block", "explanation": _TEXT, "confidence": 1.0}, **extra}


def _body(scope=None, **extra) -> dict:
    return {"policy": {"name": "Security policy", "version": "v1"}, "scope": scope or {"kind": "organisation"},
            "rules": [_rule(**extra)], "unclear": []}


@pytest.fixture()
def client(configured_db, opa_client, opa_base_url, monkeypatch, writer_tokens) -> TestClient:
    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(config, "OPA_BASE_URL", opa_base_url)
    return TestClient(build_app(publish_written_rules=False), headers=writer_tokens("sentry"))


def _pod(namespace: str, name: str) -> dict:
    return {"lineage.self.id": name, "lineage.self.namespace": namespace}


def _decide(opa_client, exchange: str):
    evidence = gather_evidence(_interaction_id(TRACE, exchange))
    evidence = dataclasses.replace(evidence, classifications={"request": _PII})
    opa_input = compute._opa_input(evidence, None, destinations.default_catalogue())
    client = OpaClient(http_client=opa_client, decision_path=config.OPA_DECISION_PATH, max_retries=0)
    return evidence, client.evaluate(interaction_id="s2", opa_input=opa_input)


def test_the_names_translate_at_the_boundary() -> None:
    assert agents.stored("team1/qa-bot") == "team1:qa-bot"
    assert agents.presented("team1:qa-bot") == "team1/qa-bot"
    assert agents.presented("qa-bot") == "qa-bot"                       # bare, stored before #419
    assert agents.presented("team.bot") == "team.bot"                   # dotted, stored before #419: still bare
    assert agents.identity("team1", "qa.bot") == "team1:qa.bot" and agents.presented("team1:qa.bot") == "team1/qa.bot"
    # #420 review 4, 8: the stored form, sentry's, is taken too.
    assert agents.stored("team1:qa-bot") == "team1:qa-bot"
    for refused in ("qa-bot", "a/b/c", "a:b:c", "team1:qa/bot", "team1/qa:bot", "Team1/qa-bot", "Team1:qa-bot",
                    "/qa-bot", ":qa-bot", agents.UNKNOWN_AGENT, 7):
        with pytest.raises(agents.AgentNameRefused):
            agents.stored(refused)
    assert agents.identity(None, "qa-bot") == agents.identity("team1", None) == agents.UNKNOWN_AGENT


def test_an_agent_policy_is_written_with_the_stored_form_in_the_path_and_the_body(client, configured_db) -> None:
    """#420 review 4, 8: sentry names an agent namespace:name, as dg stores it; the endpoint takes that form in the
    path (one segment) and in the body (the scope and each rule's agents), and answers in the displayed form."""
    scope = {"kind": "agent", "processing_agents": ["team1:qa-bot"]}
    response = client.put("/risk/rules/written/agents/team1:qa-bot", json=_body(scope))
    assert response.status_code == 200, response.text
    assert response.json()["scope"] == {"kind": "agent", "processing_agents": ["team1/qa-bot"]}
    assert response.json()["rules"] == ["agent/team1:qa-bot/R1"]
    with psycopg.connect(configured_db) as conn:
        assert conn.execute("SELECT agent_name FROM written_rules WHERE scope_kind = 'agent'").fetchone() == (
            "team1:qa-bot",)
    assert client.get("/risk/rules/written/agents/team1:qa-bot").json() == client.get(
        "/risk/rules/written/agents/team1/qa-bot").json()
    # The two forms mixed (the path's / and the body's :) name one agent.
    response = client.put("/risk/rules/written/agents/team1/qa-bot", json=_body(scope))
    assert response.status_code == 200, response.text
    for path, named in (("team1:qa:bot", "team1:qa-bot"), ("team1:qa-bot", "team1:qa:bot"),
                        ("Team1:qa-bot", "team1:qa-bot")):
        response = client.put(f"/risk/rules/written/agents/{path}",
                              json=_body({"kind": "agent", "processing_agents": [named]}))
        assert response.status_code == 422, (path, named, response.text)


def test_an_agent_policy_is_written_and_read_as_namespace_slash_name(client, configured_db) -> None:
    scope = {"kind": "agent", "processing_agents": ["team1/qa-bot"]}
    response = client.put("/risk/rules/written/agents/team1/qa-bot", json=_body(scope))
    assert response.status_code == 200, response.text
    assert response.json()["scope"] == scope and response.json()["rules"] == ["agent/team1:qa-bot/R1"]
    with psycopg.connect(configured_db) as conn:
        assert conn.execute("SELECT agent_name FROM written_rules WHERE scope_kind = 'agent'").fetchone() == (
            "team1:qa-bot",)
    stored = client.get("/risk/rules/written/agents/team1/qa-bot").json()
    assert stored["scope"] == scope


@pytest.mark.parametrize("path, scope", [
    ("/risk/rules/written/agents/team1/qa-bot", {"kind": "agent", "processing_agents": ["qa-bot"]}),
    ("/risk/rules/written/agents/Team1/qa-bot", {"kind": "agent", "processing_agents": ["Team1/qa-bot"]}),
])
def test_an_agent_not_named_namespace_slash_name_is_refused(client, path, scope) -> None:
    response = client.put(path, json=_body(scope))
    assert response.status_code == 422, response.text
    assert "namespace/name" in response.text


def test_an_exemption_names_agents_as_namespace_slash_name(client) -> None:
    assert client.put("/risk/rules/written/organisation",
                      json=_body(unless={"processing_agents": ["qa-bot"]})).status_code == 422
    assert client.put("/risk/rules/written/organisation",
                      json=_body(unless={"processing_agents": ["team1/qa-bot"]})).status_code == 200
    rule = client.get("/risk/rules/written/organisation").json()["rules"][0]
    assert rule["unless"] == {"processing_agents": ["team1/qa-bot"]}
    (composed,) = [r for r in written.effective_policy()["rules"] if r["rule_id"] == "org/R1"]
    assert composed["unless"] == {"processing_agents": ["team1:qa-bot"]}


def test_same_named_agents_in_two_namespaces_do_not_share_an_exemption(client, opa_client, configured_db) -> None:
    assert client.put("/risk/rules/written/organisation",
                      json=_body(unless={"processing_agents": ["team1/qa-bot"]})).status_code == 200
    spans = [
        _outbound("aaaaaaaaaaaaaaa1", GHOST, "qa-bot", "api.github.com"),
        _outbound("aaaaaaaaaaaaaaa2", GHOST, "qa-bot", "api.github.com"),
    ]
    spans[0][3].update(_pod("team1", "qa-bot"))
    spans[1][3].update(_pod("team2", "qa-bot"))
    _derive(configured_db, spans)
    evidence, decision = _decide(opa_client, "aaaaaaaaaaaaaaa1")
    assert evidence.processing_agent_names == ("team1:qa-bot",) and decision.enforcement_type == "allow"
    evidence, decision = _decide(opa_client, "aaaaaaaaaaaaaaa2")
    assert evidence.processing_agent_names == ("team2:qa-bot",) and decision.enforcement_type == "block"


def test_an_unknown_callee_gets_no_agent_exemption_but_rules_about_any_agent_apply(client, opa_client,
                                                                                   configured_db) -> None:
    """team1/qa-bot calls an agent over a2a that no echo identifies (named by its peer.host): the flow names an
    unknown agent beside qa-bot, so the exemption for qa-bot alone is not met and the rule fires."""
    assert client.put("/risk/rules/written/organisation",
                      json=_body(unless={"processing_agents": ["team1/qa-bot"]})).status_code == 200
    span = _outbound("bbbbbbbbbbbbbbb1", GHOST, "qa-bot", "api.github.com", protocol="a2a")
    span[3].update(_pod("team1", "qa-bot"))
    _derive(configured_db, [span])
    evidence, decision = _decide(opa_client, "bbbbbbbbbbbbbbb1")
    assert evidence.processing_agent_names == ("team1:qa-bot", agents.UNKNOWN_AGENT)
    assert decision.enforcement_type == "block" and "org/R1" in decision.triggered_rules


def test_a_dotted_name_stored_before_419_exempts_no_workload(client, opa_client, configured_db) -> None:
    """A pre-#419 exemption naming "team.bot" never equals the identity of workload bot in namespace team
    (team:bot): the rule still fires on that workload's call."""
    with psycopg.connect(configured_db) as conn:
        conn.execute(
            "INSERT INTO written_rules (scope_kind, agent_name, policy_name, policy_version, writer, rules, unclear) "
            "VALUES ('organisation', '', 'p', 'v1', 'sentry', %s::jsonb, '[]'::jsonb)",
            (json.dumps([_rule(unless={"processing_agents": ["team.bot"]})]),))
        conn.commit()
    written.publish_stored()
    span = _outbound("ddddddddddddddd1", GHOST, "bot", "api.github.com")
    span[3].update(_pod("team", "bot"))
    _derive(configured_db, [span])
    evidence, decision = _decide(opa_client, "ddddddddddddddd1")
    assert evidence.processing_agent_names == ("team:bot",)
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["org/R1"]


def test_a_bare_agent_name_stored_before_is_logged_and_matches_nothing(configured_db, caplog) -> None:
    with psycopg.connect(configured_db) as conn:
        conn.execute(
            "INSERT INTO written_rules (scope_kind, agent_name, policy_name, policy_version, writer, rules, unclear) "
            "VALUES ('agent', 'qa-bot', 'p', 'v1', 'sentry', '[]'::jsonb, '[]'::jsonb), "
            "('organisation', '', 'p', 'v1', 'sentry', %s::jsonb, '[]'::jsonb)",
            (json.dumps([_rule(unless={"processing_agents": ["support-bot", "team.bot", "team1:qa-bot"]})]),))
        conn.commit()
    with caplog.at_level(logging.WARNING):
        assert written.log_bare_agent_policies() == ["qa-bot", "support-bot", "team.bot"]
    assert "match no agent" in caplog.text
    assert "team.bot" in caplog.text
    assert agents.identity("team1", "qa-bot") != "qa-bot" and agents.identity("team", "bot") != "team.bot"


# --- a callee no echo identified, at the gate (#419's review, S2 follow-up) --------------------------

_SSN = Verdict(sensitivity_level="RESTRICTED", regulatory_tags=["PII"], contains_identity_bundle=False,
               is_personalized=True, primary_domain="person",
               findings=[{"entity_type": "SSN", "start": 0, "end": 11, "text": "123-45-6789", "domain": "person",
                          "category": "person.govID", "regulatory_tags": ["PII"], "data_type": "DATA",
                          "classification_level": "RESTRICTED"}],
               model_version=1)
_REVIEWER_HOST = "reviewer.team1.svc.cluster.local:8080"
_HELD = "ccccccccccccccc1"


def _ssn_rule(text: str, **extra) -> dict:
    return {"rule_id": "R1", "source_text": text, "data_items": [{"list_of_entities": ["SSN"]}],
            "rule_decision": {"enforcement_type": "block", "explanation": text, "confidence": 1.0}, **extra}


def _write(client, path: str, scope: dict, *rules: dict) -> None:
    body = {"policy": {"name": "Security policy", "version": "v1"}, "scope": scope, "rules": list(rules),
            "unclear": []}
    response = client.put(path, json=body)
    assert response.status_code == 200, response.text


def _held_call(dsn: str, *, echo: bool) -> None:
    """team1/qa-bot sends an SSN to reviewer over a2a, held at its gate: with no echo, dg knows the callee only by
    the Service host it was sent to."""
    call = _outbound(_HELD, GHOST, "qa-bot", _REVIEWER_HOST, protocol="a2a")
    call[3].update(_pod("team1", "qa-bot"))
    spans = [call]
    if echo:
        spans.append(("ccccccccccccccc2", _HELD, "SERVER", {
            "lineage.role": "request", "lineage.direction": "inbound", "lineage.protocol": "a2a",
            "lineage.exchange.id": "ccccccccccccccc2", **_pod("team1", "reviewer"), "a2a.method": "message/send",
            "input.value": "123-45-6789"}))
    _derive(dsn, spans)


def _decide_held(opa_client):
    evidence = dataclasses.replace(gather_evidence(_interaction_id(TRACE, _HELD)), classifications={"request": _SSN})
    client = OpaClient(http_client=opa_client, decision_path=config.OPA_DECISION_PATH, max_retries=0)
    catalogue = destinations.default_catalogue(["*.svc.cluster.local"])
    import unittest.mock as mock

    with mock.patch.object(destinations, "current", lambda: catalogue):
        decision, _tier = compute._decide(interaction_id=_interaction_id(TRACE, _HELD), opa_client=client,
                                          evidence=evidence)
    return evidence, decision


def test_an_unverified_callee_is_named_by_its_service_for_restrictive_rules_only(configured_db) -> None:
    _held_call(configured_db, echo=False)
    evidence = gather_evidence(_interaction_id(TRACE, _HELD))
    assert evidence.processing_agent_names == ("team1:qa-bot", agents.UNKNOWN_AGENT)
    assert evidence.restrictive_agent_names == ("team1:qa-bot", "team1:reviewer")


def test_a_callee_s_block_rule_fires_on_a_held_call_no_echo_identified(client, opa_client, configured_db) -> None:
    """"The reviewer must never receive SSNs": the call to reviewer's Service is blocked by reviewer's rule."""
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"})
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _ssn_rule("The reviewer must never receive SSNs."))
    _held_call(configured_db, echo=False)
    _evidence, decision = _decide_held(opa_client)
    assert decision.enforcement_type == "block"
    assert decision.triggered_rules == ["agent/team1:reviewer/R1"]


def test_a_callee_s_exemption_does_not_apply_to_a_callee_no_echo_identified(client, opa_client, configured_db) -> None:
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"},
           _ssn_rule("SSNs stay with the QA bot and the reviewer.",
                     unless={"processing_agents": ["team1/qa-bot", "team1/reviewer"]}))
    _held_call(configured_db, echo=False)
    _evidence, decision = _decide_held(opa_client)
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["org/R1"]


def test_with_its_echo_the_callee_is_verified_and_its_exemption_applies(client, opa_client, configured_db) -> None:
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"},
           _ssn_rule("SSNs stay with the QA bot and the reviewer.",
                     unless={"processing_agents": ["team1/qa-bot", "team1/reviewer"]}))
    _held_call(configured_db, echo=True)
    evidence, decision = _decide_held(opa_client)
    assert evidence.processing_agent_names == ("team1:qa-bot", "team1:reviewer")
    assert evidence.restrictive_agent_names is None
    assert decision.enforcement_type == "allow"


# --- the two answers of a held call, combined (#419's last review) ----------------------------------


def _rule_at(rule_id: str, text: str, enforcement: str, level: str, **extra) -> dict:
    return {"rule_id": rule_id, "source_text": text, "data_items": [{"list_of_entities": ["SSN"]}],
            "rule_decision": {"enforcement_type": enforcement, "risk_level": level, "explanation": text,
                              "confidence": 1.0}, **extra}


def test_the_callee_s_rule_adds_to_the_verified_answer_and_never_drops_it(client, opa_client, configured_db) -> None:
    """The org's mask/critical R1 exempts the QA bot with the reviewer; the reviewer's own block/medium R2 forbids
    SSNs. On the held call the verified flow (callee unknown) fires R1, the reviewer's flow fires R2 and is exempt
    from R1: the record is block, critical, both rules and both sentences, never R2's answer alone."""
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"},
           _rule_at("R1", "SSNs are masked unless the QA bot hands them to the reviewer.", "mask", "critical",
                    unless={"processing_agents": ["team1/qa-bot", "team1/reviewer"]}))
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _rule_at("R1", "The reviewer must never receive SSNs.", "block", "medium"))
    _held_call(configured_db, echo=False)
    _evidence, decision = _decide_held(opa_client)
    assert (decision.enforcement_type, decision.risk_level) == ("block", "critical")
    assert sorted(decision.triggered_rules) == ["agent/team1:reviewer/R1", "org/R1"]
    assert decision.rule_sentences == {
        "org/R1": "SSNs are masked unless the QA bot hands them to the reviewer.",
        "agent/team1:reviewer/R1": "The reviewer must never receive SSNs."}


def test_on_a_tie_the_callee_s_higher_risk_is_recorded(client, opa_client, configured_db) -> None:
    """Both answers mask: the verified one at low (the org's R1), the reviewer's at critical (its own rule too). The
    record keeps the mask, takes the critical level and names both rules."""
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"},
           _rule_at("R1", "SSNs are masked.", "mask", "low"))
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _rule_at("R1", "SSNs reaching the reviewer are masked, and it is critical.", "mask", "critical"))
    _held_call(configured_db, echo=False)
    _evidence, decision = _decide_held(opa_client)
    assert (decision.enforcement_type, decision.risk_level) == ("mask", "critical")
    assert sorted(decision.triggered_rules) == ["agent/team1:reviewer/R1", "org/R1"]


class _Counting:
    def __init__(self) -> None:
        self.calls = 0

    def evaluate(self, *, interaction_id: str, opa_input: dict):
        from sentry.data_rules.opa import OpaDecision

        self.calls += 1
        return OpaDecision(risk_level="low", enforcement_type="allow", allowed_actions=[], explanation=None,
                           triggered_rules=["0000"], confidence=1.0, policy_version="1", policy_revision="r1")


def test_two_calls_differing_only_in_the_callee_s_stand_in_never_share_a_cached_decision(configured_db) -> None:
    _held_call(configured_db, echo=False)
    first = dataclasses.replace(gather_evidence(_interaction_id(TRACE, _HELD)), classifications={"request": _SSN})
    other = dataclasses.replace(first, restrictive_agent_names=("team1:qa-bot", "team1:auditor"))
    assert first.processing_agent_names == other.processing_agent_names
    assert compute._fingerprint_agents(first) != compute._fingerprint_agents(other)
    opa = _Counting()
    catalogue = destinations.default_catalogue(["*.svc.cluster.local"])
    for evidence in (first, first, other):
        compute._get_or_refresh_decision(interaction_id=_interaction_id(TRACE, _HELD), opa_client=opa,
                                         evidence=evidence, catalogue=catalogue)
    assert opa.calls == 4          # two answers for the first stand-in, cached once, two for the other


# --- #419's re-review: the second answer of a held call -----------------------------------------------


def test_a_callee_scoped_restriction_is_not_exempted_by_the_unverified_callee(client, opa_client,
                                                                             configured_db) -> None:
    """The reviewer's own policy blocks SSNs unless every agent is the QA bot or the reviewer. On the held call
    the verified flow (callee unknown) misses the reviewer's scope; the reviewer's flow is in scope, and its
    stand-in must not meet the exemption: the call is blocked by the reviewer's rule."""
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"})
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _ssn_rule("The reviewer receives SSNs only from the QA bot.",
                     unless={"processing_agents": ["team1/qa-bot", "team1/reviewer"]}))
    _held_call(configured_db, echo=False)
    _evidence, decision = _decide_held(opa_client)
    assert decision.enforcement_type == "block"
    assert decision.triggered_rules == ["agent/team1:reviewer/R1"]


def test_with_its_echo_the_callee_scoped_exemption_applies(client, opa_client, configured_db) -> None:
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"})
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _ssn_rule("The reviewer receives SSNs only from the QA bot.",
                     unless={"processing_agents": ["team1/qa-bot", "team1/reviewer"]}))
    _held_call(configured_db, echo=True)
    _evidence, decision = _decide_held(opa_client)
    assert decision.enforcement_type == "allow"


def _by_host(opa_input: dict) -> bool:
    """Whether *opa_input* is the callee's flow: the reviewer, named by its Service, among the agents."""
    return any({"agent_name": "team1:reviewer"} in flow.get("processing_agents", [])
               for flow in opa_input["flows"].values())


class _Scripted:
    """An OPA client answering the verified flow and the callee's flow from two scripts, each a list of
    ``(enforcement, policy_version[, policy_revision])`` or an exception, one per request; the revision is
    ``rev-<version>`` when not given (a policy that states none is never cached: #420 review 4, 2)."""

    def __init__(self, verified: list, by_host: list) -> None:
        self.scripts = {False: list(verified), True: list(by_host)}
        self.asked: list[bool] = []

    def evaluate(self, *, interaction_id: str, opa_input: dict):
        from sentry.data_rules.opa import OpaDecision

        which = _by_host(opa_input)
        self.asked.append(which)
        step = self.scripts[which].pop(0)
        if isinstance(step, Exception):
            raise step
        enforcement, version, *revision = step  # (enforcement, version[, revision])
        rule = ("agent/team1:reviewer/R1" if which else "org/R1") if enforcement == "block" else "0000"
        return OpaDecision(risk_level="high" if enforcement == "block" else "low", enforcement_type=enforcement,
                           allowed_actions=[], explanation=None, triggered_rules=[rule], confidence=1.0,
                           policy_version=version, policy_revision=revision[0] if revision else f"rev-{version}")


def _held_evidence(dsn: str):
    _held_call(dsn, echo=False)
    return dataclasses.replace(gather_evidence(_interaction_id(TRACE, _HELD)), classifications={"request": _SSN})


def _cached_rows(dsn: str) -> int:
    with psycopg.connect(dsn) as conn:
        return conn.execute("SELECT count(*) FROM interaction_policy_decisions WHERE interaction_id = %s",
                            (_interaction_id(TRACE, _HELD),)).fetchone()[0]


def _decide_with(opa, evidence):
    import unittest.mock as mock

    catalogue = destinations.default_catalogue(["*.svc.cluster.local"])
    with mock.patch.object(destinations, "current", lambda: catalogue):
        return compute._decide(interaction_id=_interaction_id(TRACE, _HELD), opa_client=opa, evidence=evidence)


def test_a_verified_block_stands_when_the_callee_s_request_fails(configured_db) -> None:
    from sentry.data_rules.opa import OpaTimeoutError

    evidence = _held_evidence(configured_db)
    opa = _Scripted([("block", "v1")], [OpaTimeoutError("slow")])
    decision, _tier = _decide_with(opa, evidence)
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["org/R1"]
    assert _cached_rows(configured_db) == 0, "only part of the answer: asked again next time, never cached"


def test_a_verified_block_stands_on_the_early_path_when_the_callee_s_request_fails(configured_db,
                                                                                    monkeypatch) -> None:
    from sentry.data_rules.opa import OpaTimeoutError

    evidence = _held_evidence(configured_db)
    monkeypatch.setattr(compute, "gather_evidence", lambda _id: evidence)
    monkeypatch.setattr(destinations, "current", lambda: destinations.default_catalogue(["*.svc.cluster.local"]))
    opa = _Scripted([("block", "v1")], [OpaTimeoutError("slow")])
    assert compute.prepare_early_block(_interaction_id(TRACE, _HELD), opa_client=opa) is not None


def test_any_other_verified_answer_is_undecided_when_the_callee_s_request_fails(configured_db,
                                                                                 monkeypatch) -> None:
    """The callee's restrictive rules were not asked: the tier is undecided (the gate's fallback), never the
    verified allow, which could be more permissive than that fallback."""
    from sentry.data_rules.opa import OpaError, OpaTimeoutError

    evidence = _held_evidence(configured_db)
    with pytest.raises(OpaError):
        _decide_with(_Scripted([("allow", "v1")], [OpaTimeoutError("slow")]), evidence)
    monkeypatch.setattr(compute, "gather_evidence", lambda _id: evidence)
    monkeypatch.setattr(destinations, "current", lambda: destinations.default_catalogue(["*.svc.cluster.local"]))
    with pytest.raises(OpaError):
        compute.prepare_early_block(_interaction_id(TRACE, _HELD),
                                    opa_client=_Scripted([("mask", "v1")], [OpaTimeoutError("slow")]))


def test_two_answers_from_two_revisions_are_asked_again_once(configured_db) -> None:
    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "v1"), ("allow", "v2")], [("block", "v2"), ("block", "v2")])
    decision, _tier = _decide_with(opa, evidence)
    assert opa.asked == [False, True, False, True]
    assert decision.policy_version == "v2" and decision.policy_versions == ()
    assert decision.enforcement_type == "block"
    assert _cached_rows(configured_db) == 1


def test_two_answers_still_from_two_revisions_keep_the_stricter_and_both_versions(configured_db) -> None:
    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "v1"), ("allow", "v1")], [("block", "v2"), ("block", "v2")])
    decision, _tier = _decide_with(opa, evidence)
    assert opa.asked == [False, True, False, True]
    assert decision.enforcement_type == "block" and decision.policy_versions == ("v1", "v2")
    assert _cached_rows(configured_db) == 0
    params, normalized = compute._record_params(
        interaction_id=evidence.interaction_id, trace_id=evidence.trace_id, parent_interaction_id=None,
        caller_entity_id=evidence.caller_entity_id, callee_entity_id=evidence.callee_entity_id, legs=evidence.legs,
        classifications=evidence.classifications, decision=decision)
    assert params["opa_policy_versions_used"] == normalized["opa_policy_versions_used"] == ["v1", "v2"]


def test_two_revisions_asked_again_and_not_answered_keep_the_first_answers(configured_db) -> None:
    from sentry.data_rules.opa import OpaTimeoutError

    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "v1"), OpaTimeoutError("slow")], [("block", "v2"), OpaTimeoutError("slow")])
    decision, _tier = _decide_with(opa, evidence)
    assert decision.enforcement_type == "block" and decision.policy_versions == ("v1", "v2")


def test_a_block_from_the_revision_retry_stands_when_its_companion_fails(configured_db) -> None:
    """#420 review 3, 1: the verified retry blocks and the callee's retry fails: the block is kept, never
    lost to the first, permissive pair, and the decision is not cached."""
    from sentry.data_rules.opa import OpaTimeoutError

    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "v1"), ("block", "v2")], [("allow", "v2"), OpaTimeoutError("slow")])
    decision, _tier = _decide_with(opa, evidence)
    assert opa.asked == [False, True, False, True]
    assert decision.enforcement_type == "block" and "org/R1" in decision.triggered_rules
    assert decision.policy_versions == ("v1", "v2")
    assert _cached_rows(configured_db) == 0
    # And the other way round: the callee's retry blocks, the verified retry fails.
    opa = _Scripted([("allow", "v1"), OpaTimeoutError("slow")], [("allow", "v2"), ("block", "v2")])
    decision, _tier = _decide_with(opa, evidence)
    assert decision.enforcement_type == "block" and "agent/team1:reviewer/R1" in decision.triggered_rules


# --- every Kubernetes DNS spelling of the callee's Service (#419's re-review) ---------------------------


@pytest.mark.parametrize("host, caller_namespace, expected", [
    ("reviewer.team1.svc.cluster.local:8080", None, "team1:reviewer"),
    ("reviewer.team1.svc.cluster.local.", None, "team1:reviewer"),
    ("reviewer.team1.svc", None, "team1:reviewer"),
    ("reviewer.team1", None, "team1:reviewer"),
    ("Reviewer.Team1:8080", None, "team1:reviewer"),
    ("reviewer", "team1", "team1:reviewer"),
    ("reviewer:8080", "team1", "team1:reviewer"),
    ("reviewer.team2", "team1", "team2:reviewer"),       # the namespace it names, not the caller's
    ("reviewer", None, None),                            # a short name with no verified caller namespace
    ("api.github.com", "team1", None),
    ("reviewer.team1.svc.example.com", None, None),
    (None, "team1", None),
])
def test_a_service_host_is_resolved_in_every_dns_spelling(host, caller_namespace, expected) -> None:
    assert agents.service_identity(host, caller_namespace) == expected


@pytest.mark.parametrize("host", ["reviewer.team1:8080", "reviewer:8080"])
def test_a_held_call_to_a_shorter_service_spelling_meets_the_callee_s_block(client, opa_client, configured_db,
                                                                            host) -> None:
    """The same workload's restrictive policy applies however the caller spelled its Service: two labels, or
    the short name in the caller's own (verified) namespace."""
    _write(client, "/risk/rules/written/organisation", {"kind": "organisation"})
    _write(client, "/risk/rules/written/agents/team1/reviewer", {"kind": "agent", "processing_agents": ["team1/reviewer"]},
           _ssn_rule("The reviewer must never receive SSNs."))
    call = _outbound(_HELD, GHOST, "qa-bot", host, protocol="a2a")
    call[3].update(_pod("team1", "qa-bot"))
    _derive(configured_db, [call])
    evidence, decision = _decide_held(opa_client)
    assert evidence.restrictive_agent_names == ("team1:qa-bot", "team1:reviewer")
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["agent/team1:reviewer/R1"]


class _WrittenMaskThenFails(_Scripted):
    """The verified flow meets a written rule asking to mask; the callee's request fails."""

    def __init__(self) -> None:
        from sentry.data_rules.opa import OpaTimeoutError

        super().__init__([], [OpaTimeoutError("slow")])

    def evaluate(self, *, interaction_id: str, opa_input: dict):
        from sentry.data_rules.opa import OpaDecision

        if _by_host(opa_input):
            return super().evaluate(interaction_id=interaction_id, opa_input=opa_input)
        self.asked.append(False)
        return OpaDecision(risk_level="high", enforcement_type="mask", allowed_actions=[], explanation=None,
                           triggered_rules=["org/R1"], confidence=1.0, policy_version="v1",
                           rule_explanations={"org/R1": "SSNs are masked."}, rule_origins={"org/R1": "written"})


def test_a_verified_written_refusal_stands_when_the_callee_s_request_fails(configured_db, monkeypatch) -> None:
    """#420 review 3, 2: a written rule's mask is a refusal (the verdict service answers it as a block), so it
    stands as a verified block does, its outcome and sentence kept, on the full and the early path."""
    evidence = _held_evidence(configured_db)
    decision, _tier = _decide_with(_WrittenMaskThenFails(), evidence)
    assert decision.enforcement_type == "mask" and decision.rule_origins == {"org/R1": "written"}
    assert decision.rule_sentences == {"org/R1": "SSNs are masked."}
    assert _cached_rows(configured_db) == 0
    monkeypatch.setattr(compute, "gather_evidence", lambda _id: evidence)
    monkeypatch.setattr(destinations, "current", lambda: destinations.default_catalogue(["*.svc.cluster.local"]))
    assert compute.prepare_early_block(_interaction_id(TRACE, _HELD), opa_client=_WrittenMaskThenFails()) is not None


def test_two_policies_stating_one_version_are_told_apart_by_their_revision(configured_db) -> None:
    """#420 review 3, 3: a publication between the two requests of a policy that keeps its name and version
    (Test@v1 both times) is seen by the revision: both are asked again, and when they still differ the stricter
    combination is kept and not cached."""
    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "Test@v1", "r1"), ("allow", "Test@v1", "r1")],
                    [("block", "Test@v1", "r2"), ("block", "Test@v1", "r2")])
    decision, _tier = _decide_with(opa, evidence)
    assert opa.asked == [False, True, False, True]
    assert decision.enforcement_type == "block"
    assert _cached_rows(configured_db) == 0


def test_two_answers_from_one_revision_are_cached(configured_db) -> None:
    evidence = _held_evidence(configured_db)
    opa = _Scripted([("allow", "Test@v1", "r1")], [("block", "Test@v1", "r1")])
    decision, _tier = _decide_with(opa, evidence)
    assert opa.asked == [False, True]
    assert decision.enforcement_type == "block" and _cached_rows(configured_db) == 1


def test_bare_agent_names_in_the_operator_catalogue_are_logged_at_start(tmp_path, monkeypatch, caplog) -> None:
    """#420 review 5, 12: an operator catalogue (RISK_RULES_SOURCE) naming agents bare compiles, but the engine names
    an agent namespace:name with written policies off or on, so its processing_agents conditions match nothing.
    The API's start logs them, with the namespace:name spelling and the recompile and publish; a catalogue that
    names agents so logs nothing."""
    from starlette.testclient import TestClient

    from data_governance.api import build_app
    from data_governance.risk.rules import catalog

    source = catalog.load_rules_source()
    rule = {**source["rules"][0], "rule_id": "OP-1", "processing_agents": [{"agent_name": "qa-bot"},
                                                                          {"agent_name": "team1:ok"}],
            "unless": {"processing_agents": ["support-bot", "team1:fine"]}}
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({**source, "rules": [*source["rules"], rule]}))
    monkeypatch.setattr(catalog, "_RULES_SOURCE", path)
    for mode in (False, True):
        monkeypatch.setattr(config, "WRITTEN_POLICIES", mode)
        monkeypatch.setattr("data_governance.risk.rules.written.publish_stored_in_background", lambda: None)
        monkeypatch.setattr("data_governance.risk.rules.written.watch_published_policy", lambda _stop: None)
        caplog.clear()
        with caplog.at_level(logging.WARNING), TestClient(build_app()):
            pass
        assert "agent name(s) in processing_agents have no namespace (qa-bot, support-bot)" in caplog.text, mode
        assert "namespace:name" in caplog.text and "recompile and publish" in caplog.text
    assert catalog.log_bare_agent_names() == ["qa-bot", "support-bot"]
    path.write_text(json.dumps(source))
    catalog.reload()
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert catalog.log_bare_agent_names() == []
    assert "have no namespace" not in caplog.text


def test_every_bare_agent_name_is_logged_whole_in_batches(tmp_path, monkeypatch, caplog) -> None:
    """#433 review, 14: the start-up warning is the whole inventory, not a sample: every bare name, whole, 20 to a
    line, the first line naming the count; a name holding a newline is escaped, never a forged log line."""
    from data_governance.risk.rules import catalog

    source = catalog.load_rules_source()
    names = [f"bot-{n:02d}" for n in range(43)] + ["a" * 100, "evil\nrule catalogue forged"]
    rule = {**source["rules"][0], "rule_id": "OP-1", "processing_agents": [{"agent_name": n} for n in names]}
    path = tmp_path / "catalog.json"
    path.write_text(json.dumps({**source, "rules": [*source["rules"], rule]}))
    monkeypatch.setattr(catalog, "_RULES_SOURCE", path)
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert catalog.log_bare_agent_names() == sorted(names)
    lines = [r.getMessage() for r in caplog.records if "no namespace" in r.getMessage()]
    assert len(lines) == 3, lines
    assert "45 agent name(s)" in lines[0] and "the rest on the next 2 line(s)" in lines[0]
    assert "21 to 40 of 45" in lines[1] and "41 to 45 of 45" in lines[2]
    text = "\n".join(lines)
    assert all(n in text for n in names if "\n" not in n)
    assert json.dumps("evil\nrule catalogue forged") in text
    assert not any(line.startswith("rule catalogue forged") for line in caplog.text.splitlines())
