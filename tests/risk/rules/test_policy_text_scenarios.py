"""Every reviewed scenario's probes, decided by a real OPA from the expected rules (issue #394).

No LLM: each scenario's ``expected_rules`` are written as the split would write
them (for its scope, the organisation or one agent), composed and compiled as
a write is (:mod:`data_governance.risk.rules.written`), and published; each
probe's ``opa_input`` is then decided. dg's decision must be the probe's
``expected.dg`` (its outcome, and the rules that fired), and the caller's
rule applied to it (:func:`policy_text.caller_verdict`) its ``expected.caller``.
Only the scenario's rules are in force: no shipped catalogue rule, no other
scenario's.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from data_governance.risk.config import OPA_DECISION_PATH
from data_governance.risk.engine.opa import OpaClient
from data_governance.risk.rules import policy_text, written
from data_governance.risk.rules.rego import FALLBACK_RULE_ID

pytestmark = pytest.mark.opa

FIXTURE = policy_text.load_fixture(Path(__file__).parent / "fixtures" / "policy_text" / "scenarios.json")
SCENARIOS = FIXTURE["scenarios"]


def _write(scenario):
    """The scenario's expected rules as its scope's write, and the
    organisation's (empty for an agent's scenario, so the shipped catalogue
    is not in force)."""
    body = {"policy": {"name": "Security policy", "version": f"scenario-{scenario['id']}"},
            "scope": scenario["scope"], "writer": "fixture", "rules": scenario["expected_rules"],
            "unclear": scenario["expected_unclear"]}
    if scenario["scope"]["kind"] == "organisation":
        return written.check_write(body, scope_kind="organisation"), []
    agent = scenario["scope"]["processing_agents"][0]
    empty = written.check_write({**body, "scope": {"kind": "organisation"}, "rules": [], "unclear": []},
                                scope_kind="organisation")
    return empty, [written.check_write(body, scope_kind="agent", agent_name=agent)]


def _local(rule_key: str) -> str:
    return rule_key.rsplit("/", 1)[-1]


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: f"s{s['id']:02d}")
def test_every_probe_gets_its_expected_outcome(opa_client, scenario):
    org, agents = _write(scenario)
    policy = written.compose(org, agents)
    response = opa_client.put("/v1/policies/data_governance", content=written.compile_composed(policy).encode(),
                              headers={"Content-Type": "text/plain"})
    assert response.status_code == 200, response.text
    sentence_of = {r["rule_id"]: r["source_text"] for r in policy["rules"]}
    opa = OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0)

    failures = []
    for n, probe in enumerate(scenario["probes"]):
        decision = opa.evaluate(interaction_id=f"s{scenario['id']}-{n}", opa_input=probe["opa_input"])
        fired = sorted(_local(k) for k in decision.triggered_rules if k != FALLBACK_RULE_ID)
        got_dg = {"enforcement_type": decision.enforcement_type, "triggered_rules": fired}
        caller = policy_text.caller_verdict(
            decision.enforcement_type, [sentence_of[k] for k in decision.triggered_rules if k in sentence_of])
        if got_dg != probe["expected"]["dg"] or caller != probe["expected"]["caller"]:
            failures.append(f"probe {n} ({probe['says']}): dg {got_dg}, caller {caller}; expected {probe['expected']}")
    assert not failures, "\n".join(failures)


def test_a_refusal_quotes_the_sentence_in_dgs_own_explanation(opa_client):
    scenario = next(s for s in SCENARIOS if s["id"] == 11)
    org, agents = _write(scenario)
    opa_client.put("/v1/policies/data_governance", content=written.compile_composed(written.compose(org, agents)).encode(),
                   headers={"Content-Type": "text/plain"})
    decision = OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0).evaluate(
        interaction_id="s11", opa_input=scenario["probes"][0]["opa_input"])
    assert decision.enforcement_type == "mask"
    assert decision.explanation == scenario["text"]
