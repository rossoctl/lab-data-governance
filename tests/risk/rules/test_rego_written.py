"""Rules written from a policy's text (issue #394, docs/policy-text-rules.md).

The shape of the Rego a written rule compiles to: lists read "any of", the
destination types and trust, the payload's state and ``unless``. Whether it
decides as the contract says is ``test_policy_text_scenarios.py``'s job, in
a real OPA; the cases there are the reviewed scenarios.
"""

from __future__ import annotations

from typing import Any

import pytest

from data_governance.risk.rules import catalog
from data_governance.risk.rules.rego import compile_policy

_DECISION = {"risk_level": "high", "enforcement_type": "block", "allowed_actions": [],
             "explanation": "s", "confidence": 1.0}


def _policy(*rules: dict[str, Any]) -> dict[str, Any]:
    return {"runtime_enforcement_mode": {"unknown_behavior_enforcement_type": "allow"},
            "rule_combining_mode": "most_restrictive", "rules": list(rules)}


def _written(rule_id: str = "org/R1", **fields: Any) -> dict[str, Any]:
    return {"rule_id": rule_id, "source_text": "s", "rule_decision": dict(_DECISION), **fields}


def _compile(*rules: dict[str, Any]) -> str:
    return compile_policy(_policy(*rules), validate=False)


def test_a_written_rules_lists_read_any_of_their_values() -> None:
    rego = _compile(_written(
        data_items=[{"list_of_entities": ["PCN", "CVV"], "regulatory_tags": ["PII"]}],
        data_destinations=[{"data_destination_categories": ["external", "public"],
                            "data_destination_types": ["github"]}],
    ))
    assert 'count([e | some e in ["PCN", "CVV"]; e in _org_R1_item_0.list_of_entities]) > 0' in rego
    assert 'count([t | some t in ["PII"]; t in _org_R1_item_0.regulatory_tags]) > 0' in rego
    assert 'count([c | some c in ["external", "public"]; c in _org_R1_dest_0.data_destination_categories]) > 0' in rego
    assert 'count([y | some y in ["github"]; y in _org_R1_dest_0.data_destination_types]) > 0' in rego
    assert "every " not in rego.split("_rule_decisions")[0]


def test_a_shipped_rules_lists_still_read_all_of_their_values() -> None:
    rule = {"rule_id": "DG-9", "rule_decision": dict(_DECISION),
            "data_items": [{"list_of_entities": ["PN", "SSN"]}]}
    assert 'every e in ["PN", "SSN"] { e in _DG_9_item_0.list_of_entities }' in _compile(rule)


def test_the_shipped_catalogue_compiles_as_it_did() -> None:
    """No shipped rule carries source_text, so none takes the any-of reading
    (the golden file in test_rego_golden.py pins the whole module)."""
    assert not any("source_text" in rule for rule in catalog.load_rules_source()["rules"])


def test_the_trust_category_is_an_equality_clause() -> None:
    rego = _compile(_written(data_destinations=[{"data_destination_trust_level_category": "UNTRUSTED"}]))
    assert '_org_R1_dest_0.data_destination_trust_level_category == "UNTRUSTED"' in rego


def test_the_payload_state_defaults_to_raw() -> None:
    rego = _compile(_written(data_lineage={"transformations": ["RAW"]}))
    assert ('count([x | some x in ["RAW"]; x in object.get(flow, ["data_lineage", "transformations"], '
            '["RAW"])]) > 0') in rego


def test_unless_compiles_to_a_function_the_rule_negates() -> None:
    rego = _compile(_written(unless={"accessing_user_roles": ["tester"], "processing_agents": ["support-bot"]}))
    assert "not _unless_0(flow)" in rego
    assert rego.count("_unless_0(flow) if {") == 2
    assert 'count([r | some r in p.user_roles; r in ["tester"]]) > 0' in rego
    assert 'every a in flow.processing_agents { a.agent_name in ["support-bot"] }' in rego


def test_each_rules_exception_is_its_own_function() -> None:
    rego = _compile(_written("org/R1", unless={"processing_agents": ["a"]}),
                    _written("org/R2", unless={"processing_agents": ["b"]}))
    assert "not _unless_0(flow)" in rego and "not _unless_1(flow)" in rego


def test_a_role_constraint_compiles() -> None:
    rego = _compile(_written(accessing_user={"user_roles": ["tester", "qa"]}))
    assert 'count([r | some r in ["tester", "qa"]; r in flow.accessing_user.user_roles]) > 0' in rego


@pytest.mark.parametrize("unless", [{"agents": ["a"]}])
def test_an_unknown_exception_part_is_refused(unless) -> None:
    with pytest.raises(NotImplementedError, match="unless.agents"):
        _compile(_written(unless=unless))
