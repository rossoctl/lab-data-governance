"""The verdict in tiers of evidence, at the level of the decision record.

- ``sentry.data_rules.opa_input.strictest``: the strictest decision of one snapshot asked tier by tier, and the tier that decided it;
  a later allow never replaces a block, and a lower tier's allow never replaces a full answer the order does not
  rank (none, or a type outside ``ENFORCEMENT_ORDER``), which is restrictive (sentry fails closed on it).
- ``labels.tiers``: what each tier hands the policy; tier 1 leaves out every edge that rests on a crossing, a
  crossing inside one conversation (R7) included.
- The engine asks a lower tier only when its input differs, caches the full evidence's decision only, writes one
  ``interaction_risk_tiers`` row per version (the tier, and ``late`` when the version is stricter than the latest
  earlier one that evidenced the same legs), and counts the late finding. The record is what it was before
  tiers: with inherited labels off, and on with a policy that never relaxes on more evidence.
"""

from __future__ import annotations

import dataclasses
import itertools
import json

import httpx
import psycopg
import pytest

from sentry.classification.verdict import Verdict
from data_governance.processors.leg_ready import metrics
from sentry.data_rules import labels, opa_input as oi
from data_governance.risk import destinations
from data_governance.risk.engine import compute
from data_governance.risk.engine.evidence import Evidence
from sentry.data_rules.opa import OpaClient, OpaDecision, OpaResponseError, OpaTimeoutError


def _d(enforcement: str | None, rule: str = "R") -> oi.PolicyDecision:
    return oi.PolicyDecision("high", enforcement, [], None, [rule], 0.5, "1")


# --- the strictest decision so far ------------------------------------------------------------------


# --- what each tier hands the policy ----------------------------------------------------------------


def _edge(start: int, *, level: str | None = None, origin: str | None = None) -> labels.InheritedEdge:
    return labels.InheritedEdge(trace_id="T", entity_type="SSN", regulatory_tags=("PII",),
                                sensitivity_level="RESTRICTED", match_kind="whole", matched_text="123-45-6789",
                                matched_start=start, matched_end=start + 11, origin_trace_id=origin,
                                crossed_level=level)


INSIDE = _edge(10)
CROSSED = _edge(40, level="value_only", origin="earlier")
R7 = _edge(70, level="corroborated", origin="T")           # a crossing between two calls of this conversation


# --- the engine --------------------------------------------------------------------------------------

CLEAN = Verdict(sensitivity_level="PUBLIC", regulatory_tags=[], contains_identity_bundle=False,
                is_personalized=False, primary_domain=None, findings=[], model_version=1)
LABELLED = dataclasses.replace(CLEAN, sensitivity_level="RESTRICTED", regulatory_tags=["PII"])
_IX = "ix-tiers"


class _Policy:
    """Blocks when any item of the request flow carries PII, naming how many items it read: a policy that never
    relaxes on more evidence."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls.append(opa_input)
        items = opa_input["flows"]["request"]["data_items"]
        pii = any("PII" in item["regulatory_tags"] for item in items)
        return OpaDecision(risk_level="high" if pii else "low", enforcement_type="block" if pii else "allow",
                           allowed_actions=[], explanation=None, triggered_rules=[f"items-{len(items)}"],
                           confidence=0.5, policy_version="1")


def _evidence(classification: Verdict = CLEAN, inherited: labels.Inherited | None = None) -> Evidence:
    return Evidence(interaction_id=_IX, trace_id="T", caller_entity_id="a", callee_entity_id="b",
                    legs=[oi.LegEvidence("request", "h")], span_ids=[], classifications={"request": classification},
                    inherited=inherited)


@pytest.fixture()
def interaction(configured_db: str) -> str:
    with psycopg.connect(configured_db) as conn:
        conn.execute("INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary) "
                     "VALUES (%s, 'T', 'a', 'b', 'x')", (_IX,))
        conn.commit()
    return configured_db


def _compute(monkeypatch, evidence: Evidence, policy: _Policy) -> None:
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: evidence)
    compute.compute_interaction_risk(_IX, opa_client=policy)


def _rows(dsn: str) -> list[tuple]:
    with psycopg.connect(dsn) as conn:
        return conn.execute(
            "SELECT r.version, r.enforcement_type, r.triggered_rule_ids, t.tier, t.late "
            "FROM interaction_risk_records r LEFT JOIN interaction_risk_tiers t USING (interaction_id, version) "
            "WHERE r.interaction_id = %s ORDER BY r.version", (_IX,)).fetchall()


@pytest.mark.parametrize("inherited, calls", [
    (None, 1),                                                                          # inherited labels off
    (labels.Inherited(mode="on", by_leg={}), 1),                                        # nothing inherited
    (labels.Inherited(mode="on", by_leg={"request": [INSIDE]}), 2),
    (labels.Inherited(mode="on", cross=True, by_leg={"request": [INSIDE]}), 2),         # tier 2 = tier 1
    (labels.Inherited(mode="on", cross=True, by_leg={"request": [CROSSED]}), 2),        # tier 1 = tier 0
    (labels.Inherited(mode="on", cross=True, by_leg={"request": [INSIDE, CROSSED]}), 3),
])
def test_a_tier_is_asked_only_when_its_input_differs(interaction: str, monkeypatch, inherited, calls) -> None:
    policy = _Policy()
    _compute(monkeypatch, _evidence(inherited=inherited), policy)
    assert len(policy.calls) == calls
    assert len({repr(c) for c in policy.calls}) == calls
    with psycopg.connect(interaction) as conn:     # only the full evidence's decision is cached
        assert conn.execute("SELECT count(*) FROM interaction_policy_decisions").fetchone() == (1,)


def test_tier_1_hands_the_policy_no_crossed_label(interaction: str, monkeypatch) -> None:
    policy = _Policy()
    _compute(monkeypatch, _evidence(inherited=labels.Inherited(mode="on", cross=True,
                                                               by_leg={"request": [INSIDE, CROSSED, R7]})), policy)
    full, zero, one = policy.calls       # the full evidence first (the cached decision), then tiers 0 and 1
    assert [len(c["flows"]["request"]["data_items"]) for c in (zero, one, full)] == [1, 2, 3]
    assert "crossed" not in one["flows"]["request"] and "crossed" in full["flows"]["request"]
    assert [e["start"] for e in one["flows"]["request"]["data_items"][1]["entities"]] == [10]


def test_with_inherited_labels_off_the_record_is_the_policy_s_answer_at_tier_0(interaction: str, monkeypatch) -> None:
    _compute(monkeypatch, _evidence(LABELLED), _Policy())
    assert _rows(interaction) == [(1, "block", ["items-1"], 0, False)]


def test_the_classifier_alone_blocks_at_tier_0_and_the_record_keeps_the_full_evidence_s_rules(
        interaction: str, monkeypatch) -> None:
    """K29's mechanism: a block at tier 0 is decided there, and the record is the one the engine wrote before
    tiers (the full evidence's decision), because the policy never relaxes."""
    inherited = labels.Inherited(mode="on", cross=True, by_leg={"request": [INSIDE, CROSSED]})
    _compute(monkeypatch, _evidence(LABELLED, inherited), _Policy())
    assert _rows(interaction) == [(1, "block", ["items-3"], 0, False)]


def test_a_stricter_version_is_a_late_finding_and_a_relaxed_one_is_not(interaction: str, monkeypatch) -> None:
    """K30's and K25's mechanisms in one history: allow at tier 1; the crossed label blocks at tier 2, late; a
    correction takes it away and the decision relaxes (strictest-so-far holds inside one snapshot only); a new
    block is late again; a block after a block is not."""
    metrics.make_registry()
    unlabelled = dataclasses.replace(INSIDE, regulatory_tags=())       # known inside the conversation, no PII
    conv = labels.Inherited(mode="on", cross=True, by_leg={"request": [unlabelled]})
    crossed = dataclasses.replace(conv, by_leg={"request": [*conv.by_leg["request"], CROSSED]})
    for evidence in (_evidence(inherited=conv), _evidence(inherited=crossed), _evidence(inherited=conv),
                     _evidence(LABELLED, crossed), _evidence(LABELLED, conv)):
        _compute(monkeypatch, evidence, _Policy())
    assert [(v, e, t, late) for v, e, _rules, t, late in _rows(interaction)] == [
        (1, "allow", 2, False), (2, "block", 2, True), (3, "allow", 2, False), (4, "block", 0, True),
        (5, "block", 0, False)]
    assert metrics.late_findings_total._value.get() == 2


def test_an_interaction_with_no_request_leg_has_late_findings_on_its_own_legs(interaction: str,
                                                                              monkeypatch) -> None:
    """A response-only exchange: a version stricter than the one before on the same (response) leg is late."""
    for evidence in (_legs(response=CLEAN), _legs(response=LABELLED), _legs(request=CLEAN)):
        _compute(monkeypatch, evidence, _AnyFlow())
    assert [(e, late) for _v, e, _rules, _t, late in _rows(interaction)] == [
        ("allow", False), ("block", True), ("allow", False)]


class _AnyFlow(_Policy):
    """Blocks when any item of any flow carries PII, as the compiled catalog walks every flow."""

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls.append(opa_input)
        pii = any("PII" in item["regulatory_tags"] for flow in opa_input["flows"].values()
                  for item in flow["data_items"])
        return OpaDecision(risk_level="high" if pii else "low", enforcement_type="block" if pii else "allow",
                           allowed_actions=[], explanation=None, triggered_rules=["any-flow"], confidence=0.5,
                           policy_version="1")


def _legs(**classified: Verdict) -> Evidence:
    return dataclasses.replace(_evidence(), legs=[oi.LegEvidence(leg, f"h-{leg}") for leg in classified],
                               classifications=dict(classified))


@pytest.mark.parametrize("first, then", [
    (_legs(request=CLEAN), _legs(request=CLEAN, response=LABELLED)),      # an ordinary request, then its response
    (_legs(response=CLEAN), _legs(request=LABELLED, response=CLEAN)),     # a response-only allow, then the request
])
def test_a_version_that_adds_a_leg_is_not_a_late_finding(interaction: str, monkeypatch, first, then) -> None:
    """With both switches off: the stricter version decides new evidence, which no earlier decision could have
    answered, so it is not late and the counter stays at 0."""
    metrics.make_registry()
    for evidence in (first, then):
        _compute(monkeypatch, evidence, _AnyFlow())
    assert [(v, e, late) for v, e, _rules, _t, late in _rows(interaction)] == [(1, "allow", False), (2, "block", False)]
    assert metrics.late_findings_total._value.get() == 0


def test_unchanged_evidence_writes_no_version_and_no_tier_row(interaction: str, monkeypatch) -> None:
    for _ in itertools.repeat(None, 2):
        _compute(monkeypatch, _evidence(LABELLED), _Policy())
    assert len(_rows(interaction)) == 1


# --- a lower tier the policy cannot answer -----------------------------------------------------------

BOTH = labels.Inherited(mode="on", cross=True, by_leg={"request": [dataclasses.replace(INSIDE, regulatory_tags=()),
                                                                   CROSSED]})


class _LowerTiersTimeOut(_Policy):
    """Answers the full evidence (asked first when not cached); every lower tier times out."""

    def __init__(self, *, full_answered: bool = True) -> None:
        super().__init__()
        self._full_answered = full_answered

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        if self._full_answered and not self.calls:
            return super().evaluate(interaction_id=interaction_id, opa_input=opa_input)
        self.calls.append(opa_input)
        raise OpaTimeoutError("policy unreachable")


def _cache_the_full_decision(dsn: str, monkeypatch, evidence: Evidence) -> None:
    """A decision cached before: computed once, then its record taken away, so the next computation finds the
    cached full decision and must write a record again."""
    _compute(monkeypatch, evidence, _Policy())
    with psycopg.connect(dsn) as conn:
        conn.execute("DELETE FROM interaction_risk_tiers")
        conn.execute("DELETE FROM interaction_risk_records")
        conn.commit()


def test_a_cached_full_block_stands_when_a_lower_tier_cannot_be_asked(interaction: str, monkeypatch) -> None:
    _cache_the_full_decision(interaction, monkeypatch, _evidence(inherited=BOTH))
    policy = _LowerTiersTimeOut(full_answered=False)
    _compute(monkeypatch, _evidence(inherited=BOTH), policy)
    assert len(policy.calls) == 1                         # the full decision came from the cache
    assert [(e, t, late) for _v, e, _r, t, late in _rows(interaction)] == [("block", 2, False)]


def test_a_fresh_full_block_stands_when_a_lower_tier_cannot_be_asked(interaction: str, monkeypatch) -> None:
    _compute(monkeypatch, _evidence(inherited=BOTH), _LowerTiersTimeOut())
    assert [(e, t) for _v, e, _r, t, _late in _rows(interaction)] == [("block", 2)]


@pytest.mark.parametrize("cached", [False, True])
def test_a_full_allow_is_deferred_when_a_lower_tier_cannot_be_asked(interaction: str, monkeypatch, cached) -> None:
    """The missing tier could still be stricter: the computation raises, as before tiers on a policy failure."""
    conv = labels.Inherited(mode="on", cross=True, by_leg={"request": [dataclasses.replace(INSIDE, regulatory_tags=()),
                                                                       dataclasses.replace(CROSSED, regulatory_tags=())]})
    if cached:
        _cache_the_full_decision(interaction, monkeypatch, _evidence(inherited=conv))
    with pytest.raises(OpaTimeoutError):
        _compute(monkeypatch, _evidence(inherited=conv), _LowerTiersTimeOut(full_answered=not cached))
    assert _rows(interaction) == []


def test_a_full_block_is_recorded_at_the_first_tier_that_has_the_full_evidence(interaction: str, monkeypatch) -> None:
    """The cross switch on and nothing crossed into the leg: tier 1's input is the full evidence's, so the full block
    is known at tier 1 without asking. Tier 0 timing out does not move it to tier 2."""
    inside = labels.Inherited(mode="on", cross=True, by_leg={"request": [INSIDE]})
    _compute(monkeypatch, _evidence(inherited=inside), _LowerTiersTimeOut())
    assert [(e, t) for _v, e, _r, t, _late in _rows(interaction)] == [("block", 1)]


class _InOrder(_Policy):
    """Answers in the order it is asked (the full evidence first, then tier 0, tier 1): a decision named by the
    call, or a timeout for ``None``."""

    def __init__(self, *answers: str | None) -> None:
        super().__init__()
        self._answers = answers

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        answer = self._answers[len(self.calls)]
        self.calls.append(opa_input)
        if answer is None:
            raise OpaTimeoutError("policy unreachable")
        return OpaDecision(risk_level="high", enforcement_type=answer, allowed_actions=[], explanation=None,
                           triggered_rules=[f"call-{len(self.calls)}"], confidence=0.5, policy_version="1")


@pytest.mark.parametrize("full, rules", [("allow", ["call-2"]), ("block", ["call-1"])])
def test_a_lower_tier_that_cannot_be_asked_keeps_the_block_an_earlier_tier_gave(interaction: str, monkeypatch,
                                                                                full, rules) -> None:
    """Three distinct inputs: the full evidence answers, tier 0 blocks, tier 1 times out. The block stands, decided
    at tier 0; among two blocks the full evidence's is carried."""
    policy = _InOrder(full, "block", None)
    _compute(monkeypatch, _evidence(inherited=BOTH), policy)
    assert len(policy.calls) == 3
    assert [(e, r, t) for _v, e, r, t, _late in _rows(interaction)] == [("block", rules, 0)]


# --- an answer the order does not rank ---------------------------------------------------------------

# The operator's catalogue, which the database-free tests hand the engine for its live one.
CATALOGUE = destinations.default_catalogue()
ON = labels.Inherited(mode="on", by_leg={"request": [INSIDE]})
ON_CROSS = labels.Inherited(mode="on", cross=True, by_leg={"request": [INSIDE, CROSSED]})


class _ByTier(_Policy):
    """Answers each tier with ``answers[tier]`` (the tier read off the number of request items), a timeout for
    ``"TIMEOUT"``; ``None`` is a rule that fired with no enforcement type, which the policy schema allows."""

    def __init__(self, *answers: str | None) -> None:
        super().__init__()
        self._answers = answers

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls.append(opa_input)
        tier = len(opa_input["flows"]["request"]["data_items"]) - 1
        answer = self._answers[tier]
        if answer == "TIMEOUT":
            raise OpaTimeoutError("policy unreachable")
        return OpaDecision(risk_level="high", enforcement_type=answer, allowed_actions=[], explanation=None,
                           triggered_rules=[f"t{tier}"], confidence=0.5, policy_version="1")


def _decide(monkeypatch, inherited: labels.Inherited, *answers: str | None) -> tuple[str | None, int, str]:
    """``compute._decide`` with the full evidence's decision asked of the policy, no cache."""
    monkeypatch.setattr(destinations, "current", lambda: CATALOGUE)  # no database: the operator's entries
    monkeypatch.setattr(compute, "_get_or_refresh_decision", lambda *, interaction_id, opa_client, evidence, catalogue:
                        compute._ask(opa_client, interaction_id, compute._opa_input(evidence, evidence.inherited, catalogue)))
    decision, tier = compute._decide(interaction_id=_IX, opa_client=_ByTier(*answers),
                                     evidence=_evidence(inherited=inherited))
    return decision.enforcement_type, tier, decision.triggered_rules[0]


# {lower tier} x {full evidence}: the record, or the error it is deferred with. Before tiers the record was the full
# evidence's answer (the second column); it differs only where the lower tier is stricter on the order.
@pytest.mark.parametrize("lower, full, recorded", [
    ("allow", None, (None, 1, "t1")),
    ("allow", "unranked-type", ("unranked-type", 1, "t1")),
    ("allow", "allow", ("allow", 1, "t1")),
    ("redact", None, ("redact", 1, "t0")),
    ("redact", "unranked-type", ("redact", 1, "t0")),
    ("redact", "allow", ("redact", 1, "t0")),
    ("block", None, ("block", 0, "t0")),
    ("block", "unranked-type", ("block", 0, "t0")),
    ("block", "allow", ("block", 0, "t0")),
    ("TIMEOUT", None, OpaTimeoutError),
    ("TIMEOUT", "unranked-type", OpaTimeoutError),
    ("TIMEOUT", "allow", OpaTimeoutError),
])
def test_a_lower_tier_replaces_the_full_answer_only_when_it_is_stricter_on_the_order(monkeypatch, lower, full,
                                                                                      recorded) -> None:
    if recorded is OpaTimeoutError:
        with pytest.raises(OpaTimeoutError):
            _decide(monkeypatch, ON, lower, full)
        return
    assert _decide(monkeypatch, ON, lower, full) == recorded
    if lower == "allow":
        assert recorded[0] == full                          # what the record was before tiers


@pytest.mark.parametrize("full", [None, "unranked-type"])
def test_a_lower_allow_never_replaces_an_unranked_full_decision(monkeypatch, full) -> None:
    """Three tiers, both lower ones allow: the record is the full evidence's answer, at the highest tier."""
    assert _decide(monkeypatch, ON_CROSS, "allow", "allow", full) == (full, 2, "t2")
    assert _decide(monkeypatch, ON_CROSS, "allow", "unranked-type", full) == (full, 2, "t2")


def test_a_change_from_allow_to_an_unranked_type_or_none_is_late(interaction: str, monkeypatch) -> None:
    """Inherited labels off, one leg, each version a new classification of it. No enforcement type, or one the
    order does not rank, is restrictive (sentry's fail-closed enforcement_rank, after escalate): a version going
    from allow to it is late, as a block after it is; one going from it to allow is not, and neither is the first
    version."""
    metrics.make_registry()
    for version, answer in enumerate((None, "allow", "unranked-type", "allow", None, "block"), start=1):
        _compute(monkeypatch, _evidence(dataclasses.replace(CLEAN, model_version=version)), _ByTier(answer))
    assert [(e, late) for _v, e, _r, _t, late in _rows(interaction)] == [
        (None, False), ("allow", False), ("unranked-type", True), ("allow", False), (None, True), ("block", True)]
    assert metrics.late_findings_total._value.get() == 3


# --- an unusable answer at a lower tier ----------------------------------------------------------------


def _unusable_at_lower_tiers(answers: tuple[str, ...]) -> OpaClient:
    """A real client whose transport answers each tier with ``answers[tier]``; ``"UNUSABLE"`` is a 2xx answer with
    no ``risk_level``, which the client refuses as :class:`OpaResponseError`."""
    def handle(request: httpx.Request) -> httpx.Response:
        items = json.loads(request.content)["input"]["flows"]["request"]["data_items"]
        tier = len(items) - 1
        if answers[tier] == "UNUSABLE":
            return httpx.Response(200, json={"result": {"enforcement_type": "block"}})
        return httpx.Response(200, json={"result": {
            "risk_level": "high", "enforcement_type": answers[tier], "allowed_actions": [], "explanation": None,
            "triggered_rules": [f"t{tier}"], "confidence": 0.5, "policy_version": "1"}})
    return OpaClient(http_client=httpx.Client(base_url="http://opa", transport=httpx.MockTransport(handle)),
                     decision_path="/v1/data/x", max_retries=0)


# The full evidence is asked first, then each lower tier in order. A block answered before the unusable tier, or the
# full evidence's, stands; otherwise the computation is deferred with the error, as on a timeout.
@pytest.mark.parametrize("inherited, answers, recorded", [
    (ON, ("UNUSABLE", "block"), ("block", 1, "t1")),
    (ON, ("UNUSABLE", "allow"), OpaResponseError),
    (ON_CROSS, ("UNUSABLE", "allow", "block"), ("block", 2, "t2")),
    (ON_CROSS, ("UNUSABLE", "block", "allow"), OpaResponseError),     # tier 1 is never asked
    (ON_CROSS, ("allow", "UNUSABLE", "block"), ("block", 2, "t2")),
    (ON_CROSS, ("block", "UNUSABLE", "allow"), ("block", 0, "t0")),
    (ON_CROSS, ("block", "UNUSABLE", "block"), ("block", 0, "t2")),
    (ON_CROSS, ("allow", "UNUSABLE", "allow"), OpaResponseError),
    (ON_CROSS, ("redact", "UNUSABLE", "allow"), OpaResponseError),
])
def test_an_unusable_answer_at_a_lower_tier_keeps_a_known_block(monkeypatch, inherited, answers, recorded) -> None:
    monkeypatch.setattr(destinations, "current", lambda: CATALOGUE)  # no database: the operator's entries
    monkeypatch.setattr(compute, "_get_or_refresh_decision", lambda *, interaction_id, opa_client, evidence, catalogue:
                        compute._ask(opa_client, interaction_id, compute._opa_input(evidence, evidence.inherited, catalogue)))
    client = _unusable_at_lower_tiers(answers)
    if recorded is OpaResponseError:
        with pytest.raises(OpaResponseError):
            compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=inherited))
        return
    decision, tier = compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=inherited))
    assert (decision.enforcement_type, tier, decision.triggered_rules[0]) == recorded


def test_every_tier_is_decided_on_one_catalogue(monkeypatch) -> None:
    """The catalogue is read once per decision and the full evidence's tier gets that same one: a refresh between
    two reads would decide one interaction against two destination classifications (#419's review, S3)."""
    reads: list[destinations.Catalogue] = []

    def current() -> destinations.Catalogue:
        reads.append(destinations.default_catalogue())
        return reads[-1]

    handed: list[object] = []

    def refresh(*, interaction_id, opa_client, evidence, catalogue=None):
        handed.append(catalogue)
        return compute._ask(opa_client, interaction_id, compute._opa_input(evidence, evidence.inherited, catalogue))

    monkeypatch.setattr(destinations, "current", current)
    monkeypatch.setattr(compute, "_get_or_refresh_decision", refresh)
    compute._decide(interaction_id=_IX, opa_client=_ByTier("allow", "allow", "allow"), evidence=_evidence(inherited=ON_CROSS))
    assert len(reads) == 1
    assert handed == [reads[0]]


# --- what a version's tier is when nothing new is written -----------------------------------------------


class _OnSsn(_Policy):
    """Blocks on an SSN anywhere in the request flow, with one rule id whatever the tier."""

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls.append(opa_input)
        items = opa_input["flows"]["request"]["data_items"]
        ssn = any(e.get("entity_type") == "SSN" for item in items for e in item.get("entities", []))
        return OpaDecision(risk_level="high" if ssn else "low", enforcement_type="block" if ssn else "allow",
                           allowed_actions=[], explanation=None, triggered_rules=["R"], confidence=0.5,
                           policy_version="1")


def test_a_tier_change_with_an_unchanged_record_writes_nothing(interaction: str, monkeypatch) -> None:
    """The SSN moves from the conversation's own label to the crossed one (same tags, levels and counts, so the
    record is unchanged): the block is decided at tier 2 now, and the stored tier stays 1, the tier the version was
    decided at when it was written."""
    dob = dataclasses.replace(INSIDE, entity_type="DOB")
    first = labels.Inherited(mode="on", cross=True,
                             by_leg={"request": [INSIDE, dataclasses.replace(CROSSED, entity_type="DOB")]})
    then = labels.Inherited(mode="on", cross=True, by_leg={"request": [dob, CROSSED]})
    _compute(monkeypatch, _evidence(inherited=first), _OnSsn())
    _decision, tier = compute._decide(interaction_id=_IX, opa_client=_OnSsn(), evidence=_evidence(inherited=then))
    _compute(monkeypatch, _evidence(inherited=then), _OnSsn())
    assert tier == 2
    assert [(v, e, t, late) for v, e, _r, t, late in _rows(interaction)] == [(1, "block", 1, False)]


@pytest.mark.parametrize("inherited, first, again", [
    (None, 1, 0),           # off: the full evidence when it changed, the cache when not
    (ON, 2, 1),             # on: tier 0 asked again on every computation
    (ON_CROSS, 3, 2),       # both switches: tiers 0 and 1 asked again
])
def test_the_policy_is_asked_once_per_tier_and_again_below_the_full_evidence(interaction: str, monkeypatch,
                                                                             inherited, first, again) -> None:
    """A leg computed, then re-delivered with unchanged evidence: one version, and the round trips per computation."""
    p1, p2 = _Policy(), _Policy()
    _compute(monkeypatch, _evidence(inherited=inherited), p1)
    _compute(monkeypatch, _evidence(inherited=inherited), p2)
    assert (len(p1.calls), len(p2.calls)) == (first, again)
    assert len(_rows(interaction)) == 1


# --- the early block ---------------------------------------------------------------------------------
def _early(monkeypatch, evidence: Evidence, policy: _Policy) -> bool:
    """Ask the early question on *evidence* and run its write, if it has one."""
    from data_governance import db
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: evidence)
    write = compute.prepare_early_block(_IX, opa_client=policy)
    if write is not None:
        with db.transaction() as tx:
            write(tx)
    return write is not None


def _cached_decisions(dsn: str) -> int:
    with psycopg.connect(dsn) as conn:
        return conn.execute("SELECT count(*) FROM interaction_policy_decisions WHERE interaction_id = %s",
                            (_IX,)).fetchone()[0]


def test_an_early_block_is_decided_on_the_classification_alone(interaction: str, monkeypatch) -> None:
    """The classifier's own finding blocks: the record is written from tier 0's input (one item, nothing
    inherited read), with its tier row, and the decision cache is not touched."""
    metrics.make_registry()
    policy = _Policy()
    assert _early(monkeypatch, _evidence(LABELLED, ON_CROSS), policy)
    assert _rows(interaction) == [(1, "block", ["items-1"], 0, False)]
    assert len(policy.calls) == 1 and _cached_decisions(interaction) == 0
    assert metrics.early_blocks_total._value.get() == 1


def test_the_early_question_writes_nothing_unless_it_blocks(interaction: str, monkeypatch) -> None:
    """A crossed label would block at tier 2; the classification alone does not: no record, no cached decision."""
    metrics.make_registry()
    policy = _Policy()
    assert not _early(monkeypatch, _evidence(CLEAN, ON_CROSS), policy)
    assert _rows(interaction) == [] and _cached_decisions(interaction) == 0
    assert [len(c["flows"]["request"]["data_items"]) for c in policy.calls] == [1]
    assert metrics.early_blocks_total._value.get() == 0


@pytest.mark.parametrize("answer", ["redact", "unranked-type", None])
def test_the_early_question_releases_only_a_block(interaction: str, monkeypatch, answer) -> None:
    """Any answer but a block could still be made stricter by a later tier: the early question writes nothing."""
    assert not _early(monkeypatch, _evidence(LABELLED, ON_CROSS), _ByTier(answer))
    assert _rows(interaction) == [] and _cached_decisions(interaction) == 0


def test_an_early_block_never_replaces_a_record_of_the_same_legs(interaction: str, monkeypatch) -> None:
    """The full record landed first: the early block, computed on older readiness, writes nothing."""
    metrics.make_registry()
    _compute(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    before = _rows(interaction)
    assert before == [(1, "block", ["items-3"], 0, False)]
    assert _early(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())      # it would block, and has a write
    assert _rows(interaction) == before and metrics.early_blocks_total._value.get() == 0


def test_the_full_computation_follows_an_early_block(interaction: str, monkeypatch) -> None:
    """After the early block the full evidence is computed as ever: a record the labels change is a new version,
    not a late finding (block after block); the same computation again writes nothing."""
    metrics.make_registry()
    assert _early(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    for _ in range(2):
        _compute(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    assert _rows(interaction) == [(1, "block", ["items-1"], 0, False), (2, "block", ["items-3"], 0, False)]
    assert metrics.late_findings_total._value.get() == 0


def test_the_version_after_an_early_block_states_the_tier_its_own_computation_reached(interaction: str,
                                                                                      monkeypatch) -> None:
    """The early block is version 1 at tier 0. The full computation follows and cannot ask the lower tiers: its
    block is recorded at tier 2, not late, and stays there when the policy answers again."""
    metrics.make_registry()
    assert _early(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    _compute(monkeypatch, _evidence(LABELLED, ON_CROSS), _LowerTiersTimeOut())
    _compute(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    assert _rows(interaction) == [(1, "block", ["items-1"], 0, False), (2, "block", ["items-3"], 2, False)]
    assert metrics.late_findings_total._value.get() == 0


def test_the_early_record_carries_the_classification_alone(interaction: str, monkeypatch) -> None:
    """Nothing inherited reaches the early record: its summary is the one of a record with no labels to inherit."""
    assert _early(monkeypatch, _evidence(LABELLED, ON_CROSS), _Policy())
    with psycopg.connect(interaction) as conn:
        (early,) = conn.execute("SELECT classification_summary FROM interaction_risk_records WHERE interaction_id = %s",
                                (_IX,)).fetchone()
    assert early == oi.classification_summary({"request": LABELLED}, None)
    assert early != oi.classification_summary({"request": LABELLED}, ON_CROSS), "the full record's does carry them"


def test_the_early_guard_is_per_set_of_legs(interaction: str, monkeypatch) -> None:
    """A record that evidences only the request does not stop an early block on request and response: an early
    block is the first answer for its legs, not for the exchange."""
    _compute(monkeypatch, _legs(request=CLEAN), _Policy())
    assert _early(monkeypatch, _legs(request=LABELLED, response=CLEAN), _Policy())
    assert [(v, e, t) for v, e, _r, t, _late in _rows(interaction)] == [(1, "allow", 0), (2, "block", 0)]
    assert not _early_wrote(monkeypatch, _legs(request=LABELLED, response=CLEAN)), "and only the first for them"


def _early_wrote(monkeypatch, evidence: Evidence) -> bool:
    from data_governance import db
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: evidence)
    write = compute.prepare_early_block(_IX, opa_client=_Policy())
    with db.transaction() as tx:
        return write(tx)


def test_the_early_write_waits_for_a_full_write_in_flight(interaction: str, monkeypatch) -> None:
    """The schedule the interaction lock is there for: the early write would read "no record" while the full
    record is inserted and not yet committed, and insert its own after. Under the lock it reads only after the
    commit, finds the record and writes nothing."""
    from .interleave import read_between_write_and_commit
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: _evidence(LABELLED, ON_CROSS))
    full = compute.prepare_interaction_risk(_IX, opa_client=_Policy())
    early = compute.prepare_early_block(_IX, opa_client=_Policy())
    errors = read_between_write_and_commit(full, early, read_marker="AND legs_evidenced = %s LIMIT 1",
                                           monkeypatch=monkeypatch)
    assert errors == []
    assert _rows(interaction) == [(1, "block", ["items-3"], 0, False)]


# --- a written rule's refusal, the verdict service's test (#420 review 3, 2) ---------------------------------


class _WrittenMask(_Policy):
    """A written rule asking to mask fires on PII (the verdict service answers it as a block); else allow."""

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls.append(opa_input)
        items = opa_input["flows"]["request"]["data_items"]
        if any("PII" in item["regulatory_tags"] for item in items):
            return OpaDecision(risk_level="high", enforcement_type="mask", allowed_actions=[], explanation=None,
                               triggered_rules=["org/R1"], confidence=1.0, policy_version="1",
                               rule_explanations={"org/R1": "Personal data is masked."},
                               rule_origins={"org/R1": "written"})
        return OpaDecision(risk_level="low", enforcement_type="allow", allowed_actions=[], explanation=None,
                           triggered_rules=["0000"], confidence=1.0, policy_version="1")


class _WrittenMaskLowerTiersTimeOut(_WrittenMask):
    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        if not self.calls:
            return super().evaluate(interaction_id=interaction_id, opa_input=opa_input)
        self.calls.append(opa_input)
        raise OpaTimeoutError("policy unreachable")


def test_a_written_rule_s_mask_stands_when_a_lower_tier_cannot_be_asked(interaction: str, monkeypatch) -> None:
    """A written mask is a refusal (the verdict service answers it as a block): the full evidence's stands, its
    outcome and sentence kept, never deferred to the gate's fallback."""
    _compute(monkeypatch, _evidence(inherited=BOTH), _WrittenMaskLowerTiersTimeOut())
    assert [(e, r) for _v, e, r, _t, _late in _rows(interaction)] == [("mask", ["org/R1"])]
    with psycopg.connect(interaction) as conn:
        said, origins = conn.execute("SELECT rule_sentences, rule_origins FROM interaction_risk_records").fetchone()
    assert said == {"org/R1": "Personal data is masked."} and origins == {"org/R1": "written"}


def test_an_operator_mask_is_still_deferred_when_a_lower_tier_cannot_be_asked(interaction: str, monkeypatch) -> None:
    class _OperatorMask(_WrittenMaskLowerTiersTimeOut):
        def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
            decision = super().evaluate(interaction_id=interaction_id, opa_input=opa_input)
            return dataclasses.replace(decision, rule_origins={"org/R1": "operator"})

    with pytest.raises(OpaTimeoutError):
        _compute(monkeypatch, _evidence(inherited=BOTH), _OperatorMask())


def test_a_refusing_tier_is_never_passed_over_for_a_stricter_one_the_gate_lets_through() -> None:
    written_mask = compute.Decision("high", "mask", [], None, ["org/R1"], 0.5, "1", rule_origins={"org/R1": "written"})
    quarantine = _d("quarantine", "DG-9")
    decision, tier = compute._strictest([written_mask, quarantine])
    assert decision is written_mask and tier == 0
    assert compute._strictest([_d("mask"), quarantine])[0] is quarantine  # an operator's mask: the order decides
    assert compute._strictest([written_mask, _d("block")])[0].enforcement_type == "block"


def test_a_written_refusal_is_recorded_at_one_tier_whatever_answered_above_it() -> None:
    """#420 review 4, 3: a tier-0 written mask followed by an operator allow, quarantine or block: the gate refuses in
    each case, and the refusal's tier is the first tier whose answer the gate refuses (tier 0), as a block's is the
    first tier that blocks."""
    written_mask = compute.Decision("high", "mask", [], None, ["org/R1"], 0.5, "1", rule_origins={"org/R1": "written"})
    for above in ("allow", "quarantine", "redact"):
        decision, tier = compute._strictest([written_mask, _d(above, "DG-9")])
        assert (decision is written_mask, tier) == (True, 0), above
    decision, tier = compute._strictest([written_mask, _d("block", "DG-9")])
    assert (decision.enforcement_type, tier) == ("block", 0)
    decision, tier = compute._strictest([_d("allow"), written_mask, _d("allow")])
    assert (decision is written_mask, tier) == (True, 1)
    assert compute._strictest([_d("redact"), _d("allow")])[1] == 1   # no refusal: sentry's rule, the highest tier
    assert compute._strictest([_d("allow"), _d("block"), _d("block")])[1] == 1


def test_the_early_question_releases_a_written_rule_s_mask(interaction: str, monkeypatch) -> None:
    """The gate's early question: a written mask is released as a refusal, with its outcome; an allow is not."""
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: _evidence(classification=LABELLED))
    write = compute.prepare_early_block(_IX, opa_client=_WrittenMask())
    assert write is not None
    monkeypatch.setattr(compute, "gather_evidence", lambda _iid: _evidence())
    assert compute.prepare_early_block(_IX, opa_client=_WrittenMask()) is None


# --- the full evidence not decided in the upgrade window (overnight r2, 2) ---------------------------


class _LegacyTiers:
    """Answers each tier with ``answers[tier]`` from a policy compiled before revisions (no policy_revision), an
    operator's rule each; ``"UNUSABLE"`` raises :class:`OpaResponseError` as the client does."""

    def __init__(self, answers: tuple[str, ...]) -> None:
        self.answers, self.calls = answers, 0

    def evaluate(self, *, interaction_id: str, opa_input: dict) -> OpaDecision:
        self.calls += 1
        tier = len(opa_input["flows"]["request"]["data_items"]) - 1
        if self.answers[tier] == "UNUSABLE":
            raise OpaResponseError("no risk_level")
        return OpaDecision(risk_level="high", enforcement_type=self.answers[tier], allowed_actions=[],
                           explanation=None, triggered_rules=[f"DG-{tier}"], confidence=0.5, policy_version="1",
                           policy_revision=None, rule_explanations={f"DG-{tier}": f"Tier {tier}'s words."})


# The full evidence (the highest tier) answers an operator's allow, not a decision with written policies on: the lower
# tiers are still asked, and a refusal any gives stands, uncached; otherwise the computation is deferred as before.
@pytest.mark.parametrize("inherited, answers, recorded", [
    (ON, ("block", "allow"), ("block", 0, 0)),
    (ON, ("allow", "allow"), OpaResponseError),
    (ON_CROSS, ("allow", "block", "allow"), ("block", 1, 1)),
    (ON_CROSS, ("block", "allow", "allow"), ("block", 0, 0)),
    (ON_CROSS, ("block", "UNUSABLE", "allow"), ("block", 0, 0)),
    (ON_CROSS, ("UNUSABLE", "block", "allow"), ("block", 1, 1)),       # a tier that cannot be asked is passed over
    (ON_CROSS, ("block", "block", "allow"), ("block", 0, 1)),  # the highest refusing tier's answer, at the first
    (ON_CROSS, ("allow", "UNUSABLE", "allow"), OpaResponseError),
    (ON_CROSS, ("quarantine", "allow", "allow"), OpaResponseError),
    (ON_CROSS, ("allow", "allow", "allow"), OpaResponseError),
])
def test_a_full_evidence_answer_not_a_decision_still_asks_the_lower_tiers(monkeypatch, inherited, answers,
                                                                          recorded) -> None:
    from data_governance.risk import config

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(destinations, "current", lambda: CATALOGUE)  # no database: the operator's entries
    monkeypatch.setattr(compute, "_get_or_refresh_decision", lambda *, interaction_id, opa_client, evidence, catalogue:
                        compute._ask_inputs(opa_client, interaction_id,
                                            compute._opa_inputs(evidence, evidence.inherited, catalogue)))
    client = _LegacyTiers(answers)
    if recorded is OpaResponseError:
        with pytest.raises(OpaResponseError):
            compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=inherited))
        return
    decision, tier = compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=inherited))
    enforcement, at, answered = recorded
    assert (decision.enforcement_type, tier) == (enforcement, at)
    assert decision.triggered_rules == [f"DG-{answered}"]
    assert decision.rule_sentences == {f"DG-{answered}": f"Tier {answered}'s words."}
    assert not decision.cacheable


def _revisioned_allow() -> compute.Decision:
    return compute.Decision(risk_level="low", enforcement_type="allow", allowed_actions=[], explanation=None,
                            triggered_rules=["0000"], confidence=1.0, policy_version="1", policy_revision="rev-new",
                            rule_sentences={}, rule_origins={}, cacheable=True)


# The full evidence decided (a cached or revisioned allow), a lower tier not (a revision-less answer that is not a
# refusal): that tier is passed over and the others are still asked (overnight r3, 1). A refusal stands, uncached,
# at the first tier that refuses; with none, the computation is deferred, never a permissive decision.
@pytest.mark.parametrize("answers, recorded", [
    (("allow", "block", "allow"), ("block", 1)),
    (("quarantine", "block", "allow"), ("block", 1)),
    (("block", "allow", "allow"), ("block", 0)),
    (("allow", "allow", "allow"), OpaResponseError),
    (("allow", "quarantine", "allow"), OpaResponseError),
    (("allow", "UNUSABLE", "allow"), OpaResponseError),  # an unusable tier still stops the asking, as before
])
def test_a_lower_tier_not_a_decision_is_passed_over(monkeypatch, answers, recorded) -> None:
    from data_governance.risk import config

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(destinations, "current", lambda: CATALOGUE)
    monkeypatch.setattr(compute, "_get_or_refresh_decision", lambda **_: _revisioned_allow())
    client = _LegacyTiers(answers)
    if recorded is OpaResponseError:
        with pytest.raises(OpaResponseError):
            compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=ON_CROSS))
        return
    decision, tier = compute._decide(interaction_id=_IX, opa_client=client, evidence=_evidence(inherited=ON_CROSS))
    assert (decision.enforcement_type, tier) == recorded
    assert decision.triggered_rules == [f"DG-{tier}"]
    assert not decision.cacheable
    assert client.calls == 2  # both lower tiers asked


@pytest.mark.parametrize("answers, at", [
    (("allow", "block", "block"), 1),  # the first lower tier that refuses, not the full tier
    (("allow", "allow", "block"), 2),  # no lower tier refuses: the full tier
])
def test_a_revision_less_full_refusal_is_recorded_at_the_first_refusing_tier(monkeypatch, answers, at) -> None:
    """overnight r3, 1 (the P3 part): the full evidence's revision-less block is decided (uncached); tier 0's
    revision-less allow is passed over, and tier 1's block is asked, so the refusal is recorded where it was first
    known."""
    from data_governance.risk import config

    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    monkeypatch.setattr(destinations, "current", lambda: CATALOGUE)
    monkeypatch.setattr(compute, "_get_or_refresh_decision", lambda *, interaction_id, opa_client, evidence, catalogue:
                        compute._ask_inputs(opa_client, interaction_id,
                                            compute._opa_inputs(evidence, evidence.inherited, catalogue)))
    decision, tier = compute._decide(interaction_id=_IX, opa_client=_LegacyTiers(answers),
                                     evidence=_evidence(inherited=ON_CROSS))
    assert (decision.enforcement_type, tier) == ("block", at)
    assert not decision.cacheable
