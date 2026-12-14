"""A held call's answers combined into one decision (compute._combined; #420 review 3)."""

from __future__ import annotations

from data_governance.risk.engine import compute


def _answer(enforcement: str, sentences: dict[str, str], version: str = "v1") -> compute.Decision:
    return compute.Decision(
        risk_level="high", enforcement_type=enforcement, allowed_actions=[], explanation=None,
        triggered_rules=sorted(sentences), confidence=1.0, policy_version=version, rule_sentences=sentences,
    )


def test_a_rule_both_answers_fired_is_quoted_from_the_winning_answer() -> None:
    """#420 review 3, 4: both revisions fired org/R1 with different wording; the callee's answer blocks, so
    its sentence is the one quoted, never the verified answer's."""
    verified = _answer("mask", {"org/R1": "Old wording.", "org/R2": "Verified only."}, "v1")
    by_host = _answer("block", {"org/R1": "New wording."}, "v2")
    combined = compute._combined(verified, by_host)
    assert combined.enforcement_type == "block"
    assert combined.rule_sentences == {"org/R1": "New wording.", "org/R2": "Verified only."}
    # The verified answer winning: its wording.
    combined = compute._combined(_answer("block", {"org/R1": "Old wording."}), _answer("mask", {"org/R1": "New."}))
    assert combined.rule_sentences == {"org/R1": "Old wording."}


def test_more_answers_count_and_the_strictest_stands() -> None:
    first_verified, first_host = _answer("allow", {}, "v1"), _answer("allow", {}, "v2")
    retried = (_answer("block", {"org/R1": "Kept."}, "v2"),)
    combined = compute._combined(first_verified, first_host, retried)
    assert combined.enforcement_type == "block" and combined.rule_sentences == {"org/R1": "Kept."}
    assert combined.policy_versions == ("v1", "v2") and not combined.cacheable
