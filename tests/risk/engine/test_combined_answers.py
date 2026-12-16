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


def test_a_rule_any_answer_states_written_stays_written() -> None:
    """#420 review 3, 12: two revisions disagreeing on a rule's origin fail closed, written (its outcome refused)."""
    verified = compute.Decision(risk_level="low", enforcement_type="mask", allowed_actions=[], explanation=None,
                                triggered_rules=["X1", "DG-001"], confidence=1.0, policy_version="v1",
                                rule_origins={"X1": "operator", "DG-001": "operator"})
    by_host = compute.Decision(risk_level="low", enforcement_type="mask", allowed_actions=[], explanation=None,
                               triggered_rules=["X1"], confidence=1.0, policy_version="v2",
                               rule_origins={"X1": "written"})
    assert compute._combined(verified, by_host).rule_origins == {"X1": "written", "DG-001": "operator"}
    assert compute._combined(by_host, verified).rule_origins == {"X1": "written", "DG-001": "operator"}


def test_with_written_policies_on_an_answer_from_a_policy_compiled_before_origins_is_not_a_decision(
        monkeypatch) -> None:
    """Self-review of #420 review 3, 12: after an upgrade, OPA may still serve a policy compiled before its decisions
    stated rule_origins (and policy_revision), until the API republishes. A written rule's mask would then read as
    an operator's, pass the gate and be cached: with written policies on, such an answer is not a decision (the
    engine defers it). With them off there is no written rule, and it is taken as before."""
    import pytest
    from sentry.data_rules.opa import OpaDecision, OpaResponseError

    from data_governance.risk import config

    class _Opa:
        def __init__(self, revision):
            self.revision = revision

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="high", enforcement_type="mask", allowed_actions=[], explanation=None,
                               triggered_rules=["DG-001"], confidence=1.0, policy_version="v1",
                               policy_revision=self.revision)

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
        compute._ask(_Opa(None), "ix", {})
    assert compute._ask(_Opa("abc"), "ix", {}).policy_revision == "abc"
    monkeypatch.setattr(config, "WRITTEN_POLICIES", False)
    assert compute._ask(_Opa(None), "ix", {}).enforcement_type == "mask"


def test_with_written_policies_on_a_literal_block_from_a_policy_compiled_before_origins_stands_uncached(
        monkeypatch) -> None:
    """#420 review 4, 1: during the upgrade window, OPA's previous policy states no revision. A literal block
    already determines the verdict, whatever its rules' origins: it is the decision, never discarded for the
    gate's fallback, and not cached, so the next computation asks the republished policy. Any other answer
    without a revision is still deferred."""
    import pytest
    from sentry.data_rules.opa import OpaDecision, OpaResponseError

    from data_governance.risk import config

    class _Opa:
        def __init__(self, enforcement, revision=None, rules=("org/R1",)):
            self.enforcement, self.revision, self.rules = enforcement, revision, list(rules)

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="high", enforcement_type=self.enforcement, allowed_actions=[],
                               explanation=None, triggered_rules=self.rules, confidence=1.0, policy_version="v1",
                               policy_revision=self.revision)

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    block = compute._ask(_Opa("block"), "ix", {})
    assert block.enforcement_type == "block" and not block.cacheable
    assert compute._ask(_Opa("block", rules=["DG-001"]), "ix", {}).enforcement_type == "block"
    for other in ("allow", "quarantine"):
        # An operator's rules only (with a written rule among them it is a refusal: #433 review, 1).
        with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
            compute._ask(_Opa(other, rules=["DG-001"]), "ix", {})
    assert compute._ask(_Opa("block", "abc"), "ix", {}).cacheable
    # Combined with a current answer (a held call), the legacy block keeps the combination uncached.
    current = compute._ask(_Opa("allow", "abc"), "ix", {})
    assert not compute._combined(current, block).cacheable
    monkeypatch.setattr(config, "WRITTEN_POLICIES", False)
    assert compute._ask(_Opa("block"), "ix", {}).cacheable


def test_two_answers_stating_one_version_and_no_revision_are_never_cached(monkeypatch) -> None:
    """#420 review 4, 2: with written policies off, a legacy operator policy states no revision. Two answers with one
    version and no revision may still come from two catalogues (one replaced under the same version between the two
    requests): their combination is the decision, but never cached. With one stated revision it is cached, and the
    same version and revision are not asked again."""
    from sentry.data_rules.opa import OpaDecision

    from data_governance.risk import config

    class _Opa:
        def __init__(self, revision):
            self.revision, self.calls = revision, 0

        def evaluate(self, *, interaction_id, opa_input):
            self.calls += 1
            return OpaDecision(risk_level="low", enforcement_type="allow", allowed_actions=[], explanation=None,
                               triggered_rules=["0000"], confidence=1.0, policy_version="v1",
                               policy_revision=self.revision)

    monkeypatch.setattr(config, "WRITTEN_POLICIES", False)
    legacy = _Opa(None)
    combined = compute._ask_inputs(legacy, "ix", ({"verified": 1}, {"by_host": 1}))
    assert combined.enforcement_type == "allow" and not combined.cacheable
    assert legacy.calls == 2, "asking again cannot reveal a revision no answer states"
    stated = _Opa("abc")
    assert compute._ask_inputs(stated, "ix", ({"verified": 1}, {"by_host": 1})).cacheable and stated.calls == 2
    assert not compute._combined(_answer("allow", {}), _answer("allow", {})).cacheable


def test_a_legacy_block_reads_its_rules_origins_by_their_prefix(monkeypatch) -> None:
    """Self-review of #420 review 4, 1: the previous compiler states no origins; its block's rules are read by their
    keys' prefix, as a record stating none is (review 4, 7), so the record keeps a written rule's sentence quotable."""
    from sentry.data_rules.opa import OpaDecision

    from data_governance.risk import config
    from data_governance.risk.rules import written

    class _Opa:
        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="high", enforcement_type="block", allowed_actions=[], explanation=None,
                               triggered_rules=["org/R1", "DG-001"], confidence=1.0, policy_version="v1",
                               rule_explanations={"org/R1": "Personal data stays inside."})

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    block = compute._ask(_Opa(), "ix", {})
    assert block.rule_origins == {"org/R1": "written", "DG-001": "operator"}
    assert written.quoted(block.triggered_rules, block.rule_sentences, block.rule_origins) == [
        "Personal data stays inside."]


class _Scripted:
    """An OPA that gives *answers* in order, each ``(enforcement, version, revision)``."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def evaluate(self, *, interaction_id, opa_input):
        from sentry.data_rules.opa import OpaDecision

        enforcement, version, revision = self.answers[self.calls]
        self.calls += 1
        rules = ["DG-001"] if enforcement == "block" else ["0000"]
        return OpaDecision(risk_level="high" if enforcement == "block" else "low", enforcement_type=enforcement,
                           allowed_actions=[], explanation=None, triggered_rules=rules, confidence=1.0,
                           policy_version=version, policy_revision=revision)


def test_retries_of_an_unknown_revision_never_replace_an_observed_block(monkeypatch) -> None:
    """#420 review 5, 1: with written policies off, a legacy operator module states a version and no revision. The
    first pair disagrees (v1 blocks, v2 allows); the two retries state v2 and no revision, so they agree in what they
    state, yet are not known to come from one policy: they never replace the first pair. Every answer is combined,
    the block stands, and the decision is not cached."""
    from data_governance.risk import config

    monkeypatch.setattr(config, "WRITTEN_POLICIES", False)
    opa = _Scripted(("block", "v1", None), ("allow", "v2", None), ("allow", "v2", None), ("allow", "v2", None))
    decision = compute._ask_inputs(opa, "ix", ({"verified": 1}, {"by_host": 1}))
    assert opa.calls == 4
    assert decision.enforcement_type == "block" and decision.triggered_rules == ["DG-001"]
    assert decision.policy_versions == ("v1", "v2") and not decision.cacheable


def test_retries_of_one_known_revision_are_the_decision(monkeypatch) -> None:
    """#420 review 5, 1: retries that state one revision come from one compiled policy, the one now served: they are
    the decision, cached."""
    from data_governance.risk import config

    monkeypatch.setattr(config, "WRITTEN_POLICIES", False)
    opa = _Scripted(("block", "v1", "r1"), ("allow", "v2", "r2"), ("allow", "v2", "r2"), ("allow", "v2", "r2"))
    decision = compute._ask_inputs(opa, "ix", ({"verified": 1}, {"by_host": 1}))
    assert decision.enforcement_type == "allow" and decision.cacheable


def test_with_written_policies_on_a_legacy_answer_with_a_written_rules_outcome_is_a_refusal(monkeypatch) -> None:
    """#420 review 5, 8: during the upgrade window OPA's previous policy states no revision nor origins. Its answer
    asking to mask (redact, require approval, escalate) with a rule whose id is a written rule's, by the same test
    as a record stating no origins (refusal.legacy_written_id), is a refusal: the decision, its outcome and sentence
    kept, the rule read as written (so the gate refuses it), and not cached. The same outcome from operator rules
    only (an id no written rule could have had included) is still deferred."""
    import pytest
    from sentry.data_rules.opa import OpaDecision, OpaResponseError

    from data_governance.risk import config, refusal

    class _Opa:
        def __init__(self, enforcement, rules):
            self.enforcement, self.rules = enforcement, rules

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="high", enforcement_type=self.enforcement, allowed_actions=[],
                               explanation=None, triggered_rules=self.rules, confidence=1.0, policy_version="v1",
                               rule_explanations={"org/R1": "Personal data is masked."})

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    for outcome in ("mask", "redact", "require_approval", "escalate"):
        for rules in (["org/R1"], ["DG-001", "agent/bot/R2"], ["agent/team1:qa-bot/R1"]):
            decision = compute._ask(_Opa(outcome, rules), "ix", {})
            assert decision.enforcement_type == outcome and not decision.cacheable
            assert refusal.refuses(decision), (outcome, rules)
        decision = compute._ask(_Opa(outcome, ["org/R1"]), "ix", {})
        assert decision.rule_origins == {"org/R1": "written"}
        assert decision.rule_sentences == {"org/R1": "Personal data is masked."}
        for rules in (["DG-001"], ["org/platform/retention"], ["agent/Team1:bot/R2"]):
            with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
                compute._ask(_Opa(outcome, rules), "ix", {})
    for outcome in ("allow", "quarantine"):
        with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
            compute._ask(_Opa(outcome, ["DG-001", "org/platform/retention"]), "ix", {})


def test_a_legacy_answer_is_judged_by_its_complete_fired_rule_list(monkeypatch) -> None:
    """#433 review, 1: under first_fires an older catalogue can answer an operator's allow (or quarantine, or warn)
    while a written rule also fired. The record of that answer blocks at the gate; so does the live answer: it is a
    refusal, its outcome and sentence kept, uncached, never deferred to the gate's fallback."""
    from sentry.data_rules.opa import OpaDecision

    from data_governance.risk import config, refusal

    class _Opa:
        def __init__(self, enforcement):
            self.enforcement = enforcement

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="low", enforcement_type=self.enforcement, allowed_actions=[],
                               explanation="an operator's allow", triggered_rules=["DG-001", "org/R1"],
                               confidence=1.0, policy_version="v1",
                               rule_explanations={"org/R1": "Personal data is masked."})

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    for outcome in ("allow", "quarantine", "warn"):
        decision = compute._ask(_Opa(outcome), "ix", {})
        assert decision.enforcement_type == outcome and not decision.cacheable
        assert refusal.refuses(decision)
        assert decision.rule_origins == {"DG-001": "operator", "org/R1": "written"}
        assert decision.rule_sentences == {"org/R1": "Personal data is masked."}
        assert decision.explanation == "an operator's allow"


def test_a_legacy_answer_keeps_the_origins_it_states(monkeypatch) -> None:
    """#433 review, 5: sentry stated rule_origins before it stated policy_revision. An answer that states origins and
    no revision keeps them: an operator's mask on a rule named org/legacy stays the operator's (not a refusal, so
    deferred, never a written block), and a rule it states written is written whatever its id. Only a rule it states
    no origin for is read by its id. A missing revision still prevents caching."""
    import pytest
    from sentry.data_rules.opa import OpaDecision, OpaResponseError

    from data_governance.risk import config, refusal

    class _Opa:
        def __init__(self, enforcement, rules, origins):
            self.enforcement, self.rules, self.origins = enforcement, rules, origins

        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision(risk_level="high", enforcement_type=self.enforcement, allowed_actions=[],
                               explanation=None, triggered_rules=self.rules, confidence=1.0, policy_version="v1",
                               rule_origins=self.origins)

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
        compute._ask(_Opa("mask", ["org/legacy"], {"org/legacy": "operator"}), "ix", {})
    assert not refusal.legacy_refusal("mask", ["org/legacy"], {"org/legacy": "operator"})

    decision = compute._ask(_Opa("mask", ["DG-001"], {"DG-001": "written"}), "ix", {})
    assert refusal.refuses(decision) and decision.rule_origins == {"DG-001": "written"} and not decision.cacheable

    # A block keeps the origin it states, and the rule it states none for is read by its id.
    decision = compute._ask(_Opa("block", ["org/legacy", "org/R1"], {"org/legacy": "operator"}), "ix", {})
    assert decision.rule_origins == {"org/legacy": "operator", "org/R1": "written"} and not decision.cacheable


def test_the_written_soft_outcomes_are_sentrys() -> None:
    from sentry.data_rules.written import ENFORCEMENT_TYPES

    from data_governance.risk import refusal

    assert set(refusal.WRITTEN_SOFT_OUTCOMES) == set(ENFORCEMENT_TYPES) - {"block"}


def test_a_held_calls_verified_answer_not_a_decision_still_asks_the_callees_flow(monkeypatch) -> None:
    """overnight r2, 2 (round-2 repro test_r2_legacy_held_call): in the upgrade window (no policy_revision), a held
    call's verified flow answers an operator's allow, not a decision. The callee's flow is still asked: its literal
    block (a refusal legacy_refusal accepts) is the decision, outcome and sentence kept, not cached. When the callee's
    answer is not a refusal, or its request fails, the verified answer's error is raised, as before."""
    import pytest
    from sentry.data_rules.opa import OpaDecision, OpaResponseError, OpaTimeoutError

    from data_governance.risk import config

    class _Opa:
        def __init__(self, callee: str | None, revision: str | None = None):
            self.callee, self.revision, self.calls = callee, revision, []

        def evaluate(self, *, interaction_id, opa_input):
            self.calls.append(opa_input)
            if "by_host" in opa_input:
                if self.callee is None:
                    raise OpaTimeoutError("timed out")
                return OpaDecision(risk_level="high", enforcement_type=self.callee, allowed_actions=[],
                                   explanation=None, triggered_rules=["DG-009"], confidence=1.0,
                                   policy_version="v1", policy_revision=self.revision,
                                   rule_explanations={"DG-009": "No phone numbers to the callee."})
            return OpaDecision(risk_level="low", enforcement_type="allow", allowed_actions=[], explanation=None,
                               triggered_rules=["0000"], confidence=1.0, policy_version="v1", policy_revision=None)

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    inputs = ({"verified": 1}, {"by_host": 1})
    for revision in (None, "abc"):  # the callee's answer from the previous policy, or the republished one
        opa = _Opa("block", revision)
        decision = compute._ask_inputs(opa, "ix", inputs)
        assert len(opa.calls) == 2
        assert (decision.enforcement_type, decision.triggered_rules) == ("block", ["DG-009"])
        assert decision.rule_sentences == {"DG-009": "No phone numbers to the callee."}
        assert not decision.cacheable
    for callee in ("allow", "quarantine", None):  # not a refusal, or the request fails
        with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
            compute._ask_inputs(_Opa(callee), "ix", inputs)
    with pytest.raises(OpaResponseError, match="compiled before rule_origins"):
        compute._ask_inputs(_Opa("block"), "ix", (inputs[0], None))


def test_a_held_calls_callee_refusal_keeps_the_verified_answers_risk_level_and_rules(monkeypatch) -> None:
    """overnight r3, 3 (round-3 repro test_r3_lower_tier_legacy): in the upgrade window a held call's verified flow
    answers an operator's allow at a critical risk level, not a decision, and the callee's flow a literal block at a
    low one. The block is the decision, combined as _combined combines a held call's answers: the more severe risk
    level, the verified answer's fired rules first, and the callee's sentence for a rule both fired."""
    from sentry.data_rules.opa import OpaDecision

    from data_governance.risk import config

    class _Opa:
        def evaluate(self, *, interaction_id, opa_input):
            if "by_host" in opa_input:
                return OpaDecision(risk_level="low", enforcement_type="block", allowed_actions=[], explanation="no",
                                   triggered_rules=["DG-009", "DG-001"], confidence=0.9, policy_version="v1",
                                   policy_revision=None,
                                   rule_explanations={"DG-009": "No phone numbers.", "DG-001": "Callee's words."})
            return OpaDecision(risk_level="critical", enforcement_type="allow", allowed_actions=[], explanation=None,
                               triggered_rules=["DG-001"], confidence=1.0, policy_version="v1", policy_revision=None,
                               rule_explanations={"DG-001": "Verified words."})

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    decision = compute._ask_inputs(_Opa(), "ix", ({"verified": 1}, {"by_host": 1}))
    assert (decision.enforcement_type, decision.explanation, decision.confidence) == ("block", "no", 0.9)
    assert decision.risk_level == "critical"
    assert decision.triggered_rules == ["DG-001", "DG-009"]
    assert decision.rule_sentences == {"DG-001": "Callee's words.", "DG-009": "No phone numbers."}
    assert not decision.cacheable


def test_combined_decides_by_the_answer_named() -> None:
    """_combined's *decides*: that answer's outcome, the other fields combined as before."""
    verified = _answer("quarantine", {"R1": "verified"})
    callee = _answer("mask", {"R1": "callee", "R2": "callee"})
    decision = compute._combined(verified, callee, decides=callee)
    assert decision.enforcement_type == "mask"
    assert decision.rule_sentences == {"R1": "callee", "R2": "callee"}
    assert compute._combined(verified, callee).enforcement_type == "quarantine"
