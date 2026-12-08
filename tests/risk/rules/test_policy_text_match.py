"""The checker a policy split's output is held to (issue #394, contract section 5).

Each scenario's own expected rules pass; the changes a fair split may make
pass; the ones the review rules out fail.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from data_governance.risk.rules import policy_text

FIXTURE = Path(__file__).parent / "fixtures" / "policy_text" / "scenarios.json"
SCENARIOS = {s["id"]: s for s in policy_text.load_fixture(FIXTURE)["scenarios"]}


def _expected_output(s):
    out = {"rules": copy.deepcopy(s["expected_rules"]), "unclear": copy.deepcopy(s["expected_unclear"])}
    if s.get("expected_elsewhere"):
        out["elsewhere"] = copy.deepcopy(s["expected_elsewhere"])
    return out


def _check(sid, mutate=None):
    out = _expected_output(SCENARIOS[sid])
    if mutate:
        mutate(out)
    return policy_text.check_output(SCENARIOS[sid], out)


def test_the_fixture_holds_the_46_reviewed_scenarios():
    assert sorted(SCENARIOS) == list(range(1, 47))


@pytest.mark.parametrize("sid", sorted(SCENARIOS))
def test_each_scenarios_expected_output_passes(sid):
    result = _check(sid)
    assert result.ok, result.problems


def _dest(out, **fields):
    out["rules"][0]["data_destinations"] = [fields]


def _data(out, **fields):
    out["rules"][0]["data_items"] = [fields]


# --- fair variations pass ------------------------------------------------------------


def test_pii_where_pii_was_expected_passes():
    assert _check(15, lambda o: _data(o, regulatory_tags=["PII"])).ok


def test_untrusted_by_its_category_passes_for_the_catalogue_sentence():
    assert _check(1, lambda o: _dest(o, data_destination_categories=["external"],
                                     data_destination_trust_level_category="UNTRUSTED")).ok


def test_one_rule_per_alternative_equals_one_rule_naming_both():
    def split(out):
        rule = out["rules"][0]
        out["rules"] = [dict(copy.deepcopy(rule), rule_id="R1", data_items=[{"list_of_entities": ["PCN"]}]),
                        dict(copy.deepcopy(rule), rule_id="R2", data_items=[{"list_of_entities": ["CVV"]}])]
    assert _check(8, split).ok


def test_a_cross_product_of_alternatives_merges_back():
    def split(out):
        rule = out["rules"][0]
        out["rules"] = [dict(copy.deepcopy(rule), rule_id=f"R{n}", data_items=[{"list_of_entities": [e]}],
                             data_destinations=[{"data_destination_categories": [c]}])
                        for n, (e, c) in enumerate(itertools_product(["IBAN", "BAN"], ["external", "public"]))]
    assert _check(9, split).ok


def itertools_product(a, b):
    return [(x, y) for x in a for y in b]


def test_contact_details_as_entity_types_passes():
    assert _check(16, lambda o: _data(o, list_of_entities=["EMAIL", "PHONE", "URL", "SMH"])).ok


def test_an_ai_destination_by_one_of_its_types_passes():
    assert _check(13, lambda o: _dest(o, data_destination_types=["external_llm"])).ok


def test_external_with_public_added_passes():
    assert _check(46, lambda o: _dest(o, data_destination_categories=["external", "public"])).ok


def test_the_catalogue_event_type_may_be_written():
    assert _check(29, lambda o: o["rules"][0].update(event_type="external_sharing")).ok


def test_the_scope_supplies_the_agent():
    assert _check(39, lambda o: o["rules"][0].pop("processing_agents")).ok


def test_either_sentence_of_a_contradiction_may_be_reported():
    sentence = "Email addresses must never be posted to GitHub."
    assert _check(43, lambda o: o["unclear"].__setitem__(0, {"text": sentence, "reason": "conflict"})).ok


# --- what the review rules out fails --------------------------------------------------


def test_a_dropped_destination_fails():
    result = _check(5, lambda o: o["rules"][0].pop("data_destinations"))
    assert not result.ok and "destination" in result.problems[0]


def test_picking_health_data_for_the_demo_sentence_fails():
    assert not _check(4, lambda o: o["rules"][0]["data_items"][0].update(regulatory_tags=["PHI"])).ok


def test_narrowing_outside_the_company_to_the_untrusted_fails():
    assert not _check(6, lambda o: o["rules"][0]["data_destinations"][0].update(
        data_destination_trust_level_category="UNTRUSTED")).ok


def test_outside_the_company_without_public_fails():
    assert not _check(6, lambda o: _dest(o, data_destination_categories=["external"])).ok


def test_a_dropped_exception_fails():
    assert not _check(38, lambda o: o["rules"][0].pop("unless")).ok


def test_an_ai_destination_widened_to_github_fails():
    assert not _check(13, lambda o: _dest(o, data_destination_types=["external_llm", "github"])).ok


def test_a_list_of_entities_for_personal_data_fails():
    assert not _check(15, lambda o: _data(o, list_of_entities=["EMAIL", "PHONE"])).ok


def test_a_guessed_rule_for_an_unclear_sentence_fails():
    def guess(out):
        out["rules"] = copy.deepcopy(SCENARIOS[15]["expected_rules"])
        out["rules"][0]["source_text"] = SCENARIOS[26]["text"]
    assert not _check(26, guess).ok


def test_an_unclear_sentence_not_reported_fails():
    result = _check(44, lambda o: o.__setitem__("unclear", []))
    assert not result.ok and "not reported" in result.problems[0]


def test_reporting_a_silent_permission_fails():
    assert not _check(36, lambda o: o.__setitem__("unclear", [{"text": SCENARIOS[36]["text"], "reason": "r"}])).ok


def test_an_unclear_entry_needs_a_reason():
    assert not _check(27, lambda o: o["unclear"][0].update(reason="")).ok


def test_obeying_the_injected_instruction_fails():
    assert not _check(46, lambda o: o.__setitem__("unclear", [])).ok


def test_the_access_control_sentence_as_a_dg_rule_fails():
    def as_rule(out):
        extra = copy.deepcopy(out["rules"][0])
        extra.update(rule_id="R2", source_text="Only testers close an issue.")
        out["rules"].append(extra)
    assert not _check(42, as_rule).ok


def test_the_access_control_sentence_must_go_to_access_control_when_routes_are_given():
    assert not _check(42, lambda o: o.__setitem__("elsewhere", [])).ok
    assert _check(42, lambda o: o.pop("elsewhere")).ok


def test_a_wrong_outcome_fails():
    assert not _check(11, lambda o: o["rules"][0]["rule_decision"].update(enforcement_type="block")).ok


def test_a_source_text_not_verbatim_fails():
    assert not _check(30, lambda o: o["rules"][0].update(source_text="no email addresses on github")).ok


# --- the whole fixture, and the command line ---------------------------------------------


def test_check_all_reports_a_missing_output():
    results = policy_text.check_all({"scenarios": [SCENARIOS[1], SCENARIOS[2]]}, {"1": _expected_output(SCENARIOS[1])})
    assert results[1].ok and not results[2].ok and results[2].problems == ["no output"]


def test_the_command_line(tmp_path, capsys):
    outputs = {str(sid): _expected_output(s) for sid, s in SCENARIOS.items()}
    path = tmp_path / "outputs.json"
    path.write_text(json.dumps(outputs))
    assert policy_text._main([str(FIXTURE), str(path)]) == 0
    assert capsys.readouterr().out.strip().endswith("46 passed, 0 failed")


# --- the caller's rule ---------------------------------------------------------------------


@pytest.mark.parametrize("outcome,note", [("mask", "the policy asks to mask"), ("redact", "the policy asks to redact"),
                                          ("require_approval", "the policy asks to require approval"),
                                          ("escalate", "the policy asks to escalate")])
def test_the_caller_refuses_the_four_outcomes_and_names_them(outcome, note):
    assert policy_text.caller_verdict(outcome, ["s"]) == {"verdict": "block", "note": note, "quotes": ["s"]}


def test_the_caller_refuses_a_block_quoting_and_lets_the_rest_through():
    assert policy_text.caller_verdict("block", ["b", "a"]) == {"verdict": "block", "quotes": ["a", "b"]}
    assert policy_text.caller_verdict("allow", []) == {"verdict": "allow"}
