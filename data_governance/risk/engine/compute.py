"""Orchestration + write path for the interaction risk computation engine
(issues #101/#158).

The engine is split at the transaction boundary (issue #158):
``prepare_interaction_risk`` is the compute half — gather evidence, reuse or
refresh the OPA policy decision (``evidence_fingerprint`` comparison), with
NO transaction held across the OPA HTTP round-trip — returning the write
half as a closure that runs inside the CALLER's transaction. The leg-ready
consumer's observer drives that pair per ready leg, so the record write
commits atomically with the stream's cursor advance.
``compute_interaction_risk`` remains the self-contained entry point
(prepare + write in an own transaction):

    gather evidence -> reuse or refresh the OPA policy decision
    (``evidence_fingerprint`` comparison) -> aggregate -> write a new
    ``interaction_risk_records`` version, but only when the computed record
    actually differs from the latest stored one (FR-DAS-014 idempotency).
    A prior version is never mutated (FR-DAS-013/032 immutability).

**Tiers.** The policy is asked per tier of evidence on one snapshot
(:func:`labels.tiers`: classification; with inherited labels on, the labels known
inside the conversation; with the cross switch on too, the crossed labels), and the
record takes :func:`~sentry.data_rules.opa_input.strictest` of them: a later tier never relaxes an earlier
one, and a new snapshot asks every tier again, so a correction of the evidence may.
A lower tier the policy cannot answer never discards a known block (:func:`_decide`).
Each version gets one ``interaction_risk_tiers`` row in the same write: the tier that
decided it, and ``late`` when it is stricter than the latest earlier version that
evidenced the same legs (a finding after the same evidence could have been answered;
counted by ``late_findings_total``). The record itself is what it was before tiers whenever
the policy never relaxes on more evidence (on ``ENFORCEMENT_ORDER``, where an enforcement type
it does not rank, or none, is restrictive, sentry's fail-closed rank: no lower tier's permissive
answer replaces it, and a version going from allow to it is late).

Concurrent recomputes of one interaction are serialized, not retried. Both
writes (the policy decision and the risk record) are a read → compare →
insert, and each runs under :data:`_LOCK_SQL`, a transaction-scoped advisory
lock keyed on the interaction: a second writer waits for the first to
commit, then reads what it committed — the cached decision under the same
evidence fingerprint, or a risk record identical to its own — and writes
nothing. Without the lock the two statements interleave: racers that insert
together collide on ``UNIQUE (interaction_id, version)``, and a racer that
read before the other committed but inserts after it writes an identical
duplicate version, which no retry can see because nothing failed.

The lock is what keeps the split path (issue #158) equivalent to the
self-contained one: a race is settled inside the interaction it concerns, so
the leg-ready observer never sees it and never holds the stream for the
unrelated legs queued behind it. Versions are still allocated in-statement
(``SELECT COALESCE(MAX(version), 0) + 1 ...``), so the unique index remains
the backstop against a writer that bypasses the lock — it fails loudly
instead of double-writing.
"""

from __future__ import annotations

import dataclasses
import functools
import json
from collections.abc import Callable

from sentry.data_rules import labels, opa_input as oi
from sentry.data_rules.opa import OpaClient, OpaError, OpaResponseError
from sentry.data_rules.rego import FALLBACK_RULE_ID, ORIGIN_WRITTEN
from sentry.severity import RISK_LEVEL_ORDER

from data_governance import db
from data_governance.processors.leg_ready import metrics as leg_ready_metrics
from data_governance.risk import config, destinations, refusal
from data_governance.risk.engine.evidence import gather_evidence

__all__ = ["RecordWrite", "compute_interaction_risk", "prepare_early_block", "prepare_interaction_risk"]

# The write half prepare_interaction_risk returns: runs the idempotency-checked
# risk-record insert inside the transaction the CALLER owns (the leg-ready
# consumer's per-leg delivery transaction — issue #158).
RecordWrite = Callable[[db.Transaction], None]

# Serializes the writers of one interaction's risk state until the enclosing
# transaction ends (see the module docstring). Parameter: _lock_key(...).
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"


def _lock_key(interaction_id: str) -> str:
    return f"risk:interaction:{interaction_id}"


_LATEST_DECISION_SQL = (
    "SELECT version, risk_level, enforcement_type, allowed_actions, "
    "explanation, triggered_rules, confidence, policy_version, "
    "evidence_fingerprint, rule_sentences, rule_origins "
    "FROM interaction_policy_decisions WHERE interaction_id = %s "
    "ORDER BY version DESC LIMIT 1"
)

_INSERT_DECISION_SQL = """
INSERT INTO interaction_policy_decisions (
    interaction_id, version, evaluated_at, risk_level, enforcement_type,
    allowed_actions, explanation, triggered_rules, confidence,
    policy_version, evidence_fingerprint, rule_sentences, rule_origins
)
SELECT %(interaction_id)s,
       COALESCE(MAX(version), 0) + 1,
       now(), %(risk_level)s, %(enforcement_type)s, %(allowed_actions)s,
       %(explanation)s, %(triggered_rules)s, %(confidence)s,
       %(policy_version)s, %(evidence_fingerprint)s, %(rule_sentences)s, %(rule_origins)s
  FROM interaction_policy_decisions WHERE interaction_id = %(interaction_id)s
"""

_LATEST_RISK_RECORD_SQL = (
    "SELECT version, risk_level, enforcement_type, policy_event_count, "
    "triggered_rule_ids, legs_evidenced, classification_summary, "
    "opa_policy_versions_used, overall_confidence, trace_id, "
    "parent_interaction_id, caller_entity_id, callee_entity_id, rule_sentences, rule_origins "
    "FROM interaction_risk_records WHERE interaction_id = %s "
    "ORDER BY version DESC LIMIT 1"
)

_INSERT_RISK_RECORD_SQL = """
INSERT INTO interaction_risk_records (
    interaction_id, trace_id, parent_interaction_id, caller_entity_id,
    callee_entity_id, version, computed_at, risk_level, enforcement_type,
    policy_event_count, triggered_rule_ids, legs_evidenced,
    classification_summary, opa_policy_versions_used, overall_confidence,
    rule_sentences, rule_origins
)
SELECT %(interaction_id)s, %(trace_id)s, %(parent_interaction_id)s,
       %(caller_entity_id)s, %(callee_entity_id)s,
       COALESCE(MAX(version), 0) + 1,
       now(), %(risk_level)s, %(enforcement_type)s, %(policy_event_count)s,
       %(triggered_rule_ids)s, %(legs_evidenced)s,
       %(classification_summary)s, %(opa_policy_versions_used)s,
       %(overall_confidence)s, %(rule_sentences)s, %(rule_origins)s
  FROM interaction_risk_records WHERE interaction_id = %(interaction_id)s
"""

# The decision this version's evidence could have been answered with before it: the
# latest version that evidenced the same legs. A version that adds a leg (the response
# after the request) is a decision on new evidence, not a late finding.
_PREVIOUS_SAME_LEGS_DECISION_SQL = (
    "SELECT enforcement_type FROM interaction_risk_records "
    "WHERE interaction_id = %s AND legs_evidenced = %s "
    "ORDER BY version DESC LIMIT 1"
)

_INSERT_TIER_SQL = (
    "INSERT INTO interaction_risk_tiers (interaction_id, version, tier, late) VALUES (%s, %s, %s, %s)"
)

# An early block is only ever the first answer for the legs it evidences.
_ANY_SAME_LEGS_RECORD_SQL = (
    "SELECT 1 FROM interaction_risk_records WHERE interaction_id = %s AND legs_evidenced = %s LIMIT 1"
)


@dataclasses.dataclass(frozen=True)
class Decision(oi.PolicyDecision):
    """sentry's :class:`~sentry.data_rules.opa_input.PolicyDecision` and the sentences
    that decided it: each fired rule written from a policy's text, by id, to its sentence
    as the policy OPA served stated it (``rule_explanations``; migration 0035). Stored
    with the decision and with the record, so a verdict quotes the words that decided
    the request, never a later policy's."""

    rule_sentences: dict[str, str] = dataclasses.field(default_factory=dict)
    # Each fired rule's origin, by id (OPA's ``rule_origins``: ``operator`` or ``written``;
    # migration 0036), stored with the decision and with the record: the verdict service tells
    # a written rule by it, never by its id (:mod:`data_governance.risk.refusal`).
    rule_origins: dict[str, str] = dataclasses.field(default_factory=dict)
    # The revision of the compiled policy that answered (OPA's ``policy_revision``: a digest of
    # the module, sentry's ``rego.policy_revision``), distinct for two policies that compile
    # differently even when they state one ``policy_version`` (#420 review 3, 3). ``None`` for
    # a policy compiled before it was stated, and for a decision read from the cache.
    policy_revision: str | None = dataclasses.field(default=None, compare=False)
    # Every policy version the decision was made from, when it is more than one: a held
    # call's two answers came from two revisions (a publication between the two requests,
    # asked again once and still different; :func:`_ask_inputs`). Recorded in the record's
    # ``opa_policy_versions_used``. Empty: the one ``policy_version``.
    policy_versions: tuple[str, ...] = ()
    # Whether the decision may be cached (``interaction_policy_decisions``): not when it is
    # only part of the answer (a held call whose second request failed after the verified
    # one blocked) nor when its answers came from two revisions. Either is asked again on
    # the next computation.
    cacheable: bool = dataclasses.field(default=True, compare=False)


def _versions_of(decision: oi.PolicyDecision) -> list[str]:
    """The policy versions *decision* was made from, sorted, each once."""
    versions = getattr(decision, "policy_versions", None) or ()
    if not versions and decision.policy_version:
        versions = (decision.policy_version,)
    return sorted(set(versions))


def _sentences_of(decision: oi.PolicyDecision) -> dict[str, str]:
    return dict(getattr(decision, "rule_sentences", None) or {})


def _origins_of(decision: oi.PolicyDecision) -> dict[str, str]:
    return dict(getattr(decision, "rule_origins", None) or {})


@dataclasses.dataclass(frozen=True)
class _StoredDecision:
    version: int
    decision: oi.PolicyDecision
    evidence_fingerprint: str
    # Whether the row records its rules' origins (migration 0036): a row from before it does not.
    origins_recorded: bool = True


def _row_to_stored_decision(row: tuple) -> _StoredDecision:
    (
        version,
        risk_level,
        enforcement_type,
        allowed_actions,
        explanation,
        triggered_rules,
        confidence,
        policy_version,
        evidence_fingerprint,
        rule_sentences,
        rule_origins,
    ) = row
    return _StoredDecision(
        version=version,
        decision=Decision(
            risk_level=risk_level,
            enforcement_type=enforcement_type,
            allowed_actions=list(allowed_actions or []),
            explanation=explanation,
            triggered_rules=list(triggered_rules or []),
            confidence=float(confidence) if confidence is not None else None,
            policy_version=policy_version,
            rule_sentences=dict(rule_sentences or {}),
            rule_origins=dict(rule_origins or {}),
        ),
        evidence_fingerprint=evidence_fingerprint,
        origins_recorded=rule_origins is not None,
    )


def _decision_params(
    *, interaction_id: str, decision: oi.PolicyDecision, evidence_fingerprint: str
) -> dict:
    return {
        "interaction_id": interaction_id,
        "risk_level": decision.risk_level,
        "enforcement_type": decision.enforcement_type,
        "allowed_actions": decision.allowed_actions,
        "explanation": decision.explanation,
        "triggered_rules": decision.triggered_rules,
        "confidence": (
            str(oi.quantize_confidence(decision.confidence))
            if decision.confidence is not None
            else None
        ),
        "policy_version": decision.policy_version,
        "evidence_fingerprint": evidence_fingerprint,
        "rule_sentences": json.dumps(_sentences_of(decision)),
        "rule_origins": json.dumps(_origins_of(decision)),
    }


def _cached_decision(
    tx: db.Transaction, interaction_id: str, fingerprint: str
) -> oi.PolicyDecision | None:
    """The interaction's latest stored decision when it was made from the
    evidence *fingerprint* names, else ``None``. A decision stored before migration 0036 (no
    origins recorded) is never reused: reused, a written rule's mask would count as an
    operator's, and the gate would let it through; OPA is asked again, once."""
    row = tx.fetch_one(_LATEST_DECISION_SQL, (interaction_id,))
    if row is None:
        return None
    stored = _row_to_stored_decision(row)
    if not stored.origins_recorded:
        return None
    return stored.decision if stored.evidence_fingerprint == fingerprint else None


def _opa_input(evidence, inherited: labels.Inherited | None, catalogue: destinations.Catalogue,
               agent_names: tuple[str, ...] | None = None) -> dict:
    """OPA's input for *evidence* at one tier (*inherited*), its destinations resolved
    through *catalogue*: sentry's builder requires one, so every path passes it. Its
    processing agents are *agent_names*, else the evidence's. With *agent_names* (the
    stand-ins of a held call's callee), a rule's ``unless.processing_agents`` still reads the
    verified agents alone (sentry's ``exemption_agent_names``, the flow's
    ``verified_processing_agents``): the stand-in selects the callee's rules, never meets an
    exemption (#419's re-review)."""
    return oi.build_opa_input(
        legs=evidence.legs,
        span_ids=evidence.span_ids,
        classifications=evidence.classifications,
        caller_entity_id=evidence.caller_entity_id,
        callee_entity_id=evidence.callee_entity_id,
        anchor=evidence.anchor,
        inherited=inherited,
        catalogue=catalogue,
        processing_agent_names=evidence.processing_agent_names if agent_names is None else agent_names,
        exemption_agent_names=None if agent_names is None else tuple(evidence.processing_agent_names or ()),
    )


# OPA's inputs for one tier: the flow as verified, and, when the callee is an agent no
# echo identified but its in-cluster destination host names, the same flow with that
# agent standing for the callee (or None).
_Inputs = tuple[dict, "dict | None"]


def _opa_inputs(evidence, inherited: labels.Inherited | None, catalogue: destinations.Catalogue) -> _Inputs:
    verified = _opa_input(evidence, inherited, catalogue)
    names = getattr(evidence, "restrictive_agent_names", None)
    return verified, (None if names is None else _opa_input(evidence, inherited, catalogue, names))


def _combined(verified: oi.PolicyDecision, by_host: oi.PolicyDecision,
              others: tuple[oi.PolicyDecision, ...] = (), *, decides: oi.PolicyDecision | None = None) -> Decision:
    """The two answers of a tier with an unverified callee, as one decision: the stricter
    enforcement (``oi.strictest``; on a tie the verified answer's), the more severe risk level
    (``severity_max``, failing closed on an unknown level), and every rule either answer fired,
    the verified answer's first, with their sentences. The winning answer's explanation,
    actions and confidence are kept, and for a rule both answers fired with different
    sentences (two revisions of the policy), the winning answer's sentence (#420 review 3, 4):
    the quotation is the words of the policy that decided. So a callee's rule that only raises
    the risk level is recorded, and a rule the verified flow fired (one the callee's exemption
    would have dropped) is never lost from the record. Two answers from two policy revisions (a
    publication between the requests) are combined the same way, the stricter of each field,
    and both versions are kept (``policy_versions``); the decision is then not cached.

    *others*: more answers of the same tier, from a revision retry one of whose requests failed
    (:func:`_ask_inputs`), each kept as it arrived: they count as the two do, after the callee's
    answer and before the verified one, so a block any of them gave stands.

    *decides*: the answer whose outcome is the decision's (one of the answers; by default the
    stricter, as above): the callee's refusal when the verified answer is not a decision
    (:func:`_ask_inputs`; overnight r3, 3), the other fields combined as above."""
    answers = [by_host, *others, verified]
    winner = oi.strictest(answers)[0] if decides is None else decides
    fired = list(dict.fromkeys([*verified.triggered_rules, *(r for a in [*others, by_host] for r in a.triggered_rules)]))
    if any(rule != FALLBACK_RULE_ID for rule in fired):
        fired = [rule for rule in fired if rule != FALLBACK_RULE_ID]
    versions = tuple(sorted({v for a in answers for v in _versions_of(a)}))
    sentences: dict[str, str] = {}
    for answer in [*answers, winner]:  # the winner's last: its sentence for an id two answers fired
        sentences.update(_sentences_of(answer))
    # A rule any answer states is written stays written (fail closed: its outcome is refused).
    origins: dict[str, str] = {}
    for answer in answers:
        for rule, origin in _origins_of(answer).items():
            if origins.get(rule) != ORIGIN_WRITTEN:
                origins[rule] = origin
    return Decision(
        risk_level=functools.reduce(lambda a, b: oi.severity_max(a, b, order=RISK_LEVEL_ORDER),
                                    (a.risk_level for a in [verified, by_host, *others])),
        enforcement_type=winner.enforcement_type,
        allowed_actions=winner.allowed_actions,
        explanation=winner.explanation,
        triggered_rules=fired,
        confidence=winner.confidence,
        policy_version=winner.policy_version,
        policy_revision=getattr(winner, "policy_revision", None),
        rule_sentences=sentences,
        rule_origins={rule: origins[rule] for rule in fired if rule in origins},
        policy_versions=versions if len(versions) > 1 else (),
        cacheable=len(versions) <= 1 and _one_revision(answers) and all(getattr(a, "cacheable", True) for a in answers),
    )


def _same_statement(answers: list[oi.PolicyDecision]) -> bool:
    """Whether every one of *answers* states the same ``policy_version`` and ``policy_revision``
    (an answer that states no revision differs from one that does): asking again could not
    tell them apart any better."""
    return len({(a.policy_version, getattr(a, "policy_revision", None)) for a in answers}) <= 1


def _one_revision(answers: list[oi.PolicyDecision]) -> bool:
    """Whether every one of *answers* is known to come from one compiled policy: the same
    ``policy_version`` and the same, stated, ``policy_revision`` (#420 review 3, 3: a writer can
    replace its rules and keep its policy's name and version, so the version alone does not
    tell two policies apart). Answers that state no revision (a legacy operator policy, with
    written policies off) are never known to be one (#420 review 4, 2: a catalogue replaced
    under the same version between the two requests), so their combination is not cached."""
    return _same_statement(answers) and all(getattr(a, "policy_revision", None) for a in answers)


class LegacyAnswerError(OpaResponseError):
    """:func:`_ask`'s error for an answer that states no ``policy_revision`` and is not a refusal
    (:func:`refusal.legacy_refusal`), with written policies on: not a decision, but another flow of the
    tier, or another tier, may still give a refusal that stands (overnight r2, 2).

    *answer*: that answer, as :func:`_ask` reads it (uncached), so a refusal another flow gives keeps
    its risk level and fired rules (:func:`_ask_inputs`; overnight r3, 3)."""

    def __init__(self, message: str, *, answer: Decision | None = None) -> None:
        super().__init__(message)
        self.answer = answer


def _try_ask(opa_client: OpaClient, interaction_id: str, opa_input: dict) -> Decision | None:
    """:func:`_ask`, or ``None`` when OPA did not answer (an :class:`OpaError`)."""
    try:
        return _ask(opa_client, interaction_id, opa_input)
    except OpaError:
        return None


def _ask_inputs(opa_client: OpaClient, interaction_id: str, inputs: _Inputs) -> oi.PolicyDecision:
    """The decision of one tier (#419's review, S2). With no unverified callee, OPA's answer
    to the flow. With one, the answers to the verified flow and to the flow the callee's
    Service names, combined (:func:`_combined`): that agent's restrictive rules (its blocks,
    a higher risk level) apply to the call, and since the result is never less strict nor
    less severe than the verified flow's answer (the callee unknown), and keeps every rule
    it fired, the callee's exemptions and permissive outcomes never relax it.

    **The second request fails** (an :class:`~sentry.data_rules.opa.OpaError` after the
    verified flow was answered; #419's re-review): a verified refusal stands (a ``block``, or
    any outcome of a written rule, which the verdict service answers as a block:
    :func:`refusal.refuses`, #420 review 3, 2), as the decision, its outcome and sentences
    kept (not cached: the callee's rules may still raise its risk level, so the next
    computation asks again). Any other verified answer is not a decision: the callee's
    restrictive rules were not asked, so the error is raised, and the tier is undecided as
    when the verified request fails (the engine defers it; a gate waiting on it applies its
    configured fallback). Failing closed: the tier is never more permissive than that
    fallback, and an observed refusal is never discarded.

    **Two revisions** (#419's re-review): when the two answers name different
    ``policy_version`` or ``policy_revision`` values (a publication between the requests; the
    revision tells apart two policies that state one version), both are asked again
    once. Each answer is kept as it arrives (#420 review 3, 1): when both are answered and
    state one known revision (:func:`_one_revision`), they are the decision; otherwise (one
    failed, they still differ, or they state no revision: #420 review 5, 1) every answer
    received, the first two
    and whichever of the second two came back, is combined (:func:`_combined`: the stricter of
    each field, every version recorded), not cached, so a block any of them gave stands.

    **The verified answer is not a decision** (:class:`LegacyAnswerError`: in the upgrade window, a
    revision-less answer that is not a refusal; overnight r2, 2): the callee's flow is still asked, and
    when its answer is a refusal (:func:`refusal.refuses`, :func:`refusal.legacy_refusal` for one that
    states no revision) its outcome is the decision, not cached: a literal block the callee's rules give
    is never turned into the gate's fallback. The two answers are combined as :func:`_combined` does,
    the callee's refusal deciding (overnight r3, 3): the more severe risk level, every rule either fired
    (the verified answer's first), with their sentences (the callee's for one both fired). Otherwise (it is not, or the
    request fails) the verified answer's error is raised, as before."""
    verified, by_host = inputs
    try:
        decision = _ask(opa_client, interaction_id, verified)
    except LegacyAnswerError as undecided:
        if by_host is None:
            raise
        refused = _try_ask(opa_client, interaction_id, by_host)
        # _ask answers a revision-less answer only when it is a refusal (legacy_refusal), its origins as
        # that reads them, so refuses() is legacy_refusal for it.
        if refused is None or not refusal.refuses(refused):
            raise
        if undecided.answer is not None:
            refused = _combined(undecided.answer, refused, decides=refused)
        return dataclasses.replace(refused, cacheable=False)
    if by_host is None:
        return decision
    try:
        other = _ask(opa_client, interaction_id, by_host)
    except OpaError:
        if refusal.refuses(decision):
            return dataclasses.replace(decision, cacheable=False)
        raise
    if _same_statement([decision, other]):
        return _combined(decision, other)  # cached only when the revision is known (_one_revision)
    again_verified = _try_ask(opa_client, interaction_id, verified)
    again_by_host = _try_ask(opa_client, interaction_id, by_host)
    # The retries replace the first answers only when they are known to come from one compiled
    # policy (_one_revision): two retries that state one version and no revision (a legacy
    # operator module) may still come from two, so every answer is kept (#420 review 5, 1).
    if again_verified is not None and again_by_host is not None and _one_revision([again_verified, again_by_host]):
        return _combined(again_verified, again_by_host)
    retried = tuple(a for a in (again_by_host, again_verified) if a is not None)
    return dataclasses.replace(_combined(decision, other, retried), cacheable=False)


def _fingerprint_agents(evidence) -> tuple[str, ...] | None:
    """The agents the decision cache keys on: the verified names, and the stand-ins after a
    marker no agent name can be, so a resolved callee asks again."""
    names = evidence.processing_agent_names
    restrictive = getattr(evidence, "restrictive_agent_names", None)
    if restrictive is None or names is None:
        return names
    return (*names, "|restrictive|", *restrictive)


def _ask(opa_client: OpaClient, interaction_id: str, opa_input: dict) -> Decision:
    """OPA's decision, with the sentences and the origins of the fired rules OPA states
    (``rule_explanations``, ``rule_origins``, kept for the triggered rules only).

    With written policies on, an answer stating no ``policy_revision`` (a policy compiled by an
    older sentry, served until the API republishes) is a decision only when it is a refusal
    (:func:`refusal.legacy_refusal`: a literal ``block``, or any outcome with a written rule among
    its fired rules, each rule's origin the one the answer states, else read by its id as a record
    stating no origins is), and then an uncached one; any other such answer raises
    :class:`LegacyAnswerError`, an :class:`~sentry.data_rules.opa.OpaResponseError` (deferred, unless
    another flow or tier gives a refusal: :func:`_ask_inputs`, :func:`_decide`)."""
    opa_decision = opa_client.evaluate(interaction_id=interaction_id, opa_input=opa_input)
    legacy = config.WRITTEN_POLICIES and getattr(opa_decision, "policy_revision", None) is None
    stated = getattr(opa_decision, "rule_origins", None) or {}
    said = getattr(opa_decision, "rule_explanations", None) or {}
    origins = stated
    if legacy:
        # The oldest compiler states no origins, and told a written rule by its id's format,
        # which an operator's rule could not take: a rule the answer states no origin for is read
        # so, as a record stating none is, so its written sentences are quoted and a written rule's
        # outcome is refused at the gate. An origin the answer states is kept (sentry stated
        # origins before it stated a revision: #433 review, 5), so an operator's mask stays one.
        origins = refusal.answered_origins(opa_decision.triggered_rules, stated)
    decision = Decision(
        risk_level=opa_decision.risk_level,
        enforcement_type=opa_decision.enforcement_type,
        allowed_actions=opa_decision.allowed_actions,
        explanation=opa_decision.explanation,
        triggered_rules=opa_decision.triggered_rules,
        confidence=opa_decision.confidence,
        policy_version=opa_decision.policy_version,
        policy_revision=getattr(opa_decision, "policy_revision", None),
        rule_sentences={k: said[k] for k in opa_decision.triggered_rules if k in said},
        rule_origins={k: origins[k] for k in opa_decision.triggered_rules if k in origins},
        # A refusal from a policy compiled before rule origins: the decision, but never cached,
        # so the next computation asks the policy the API republishes.
        cacheable=not legacy,
    )
    if legacy and not refusal.legacy_refusal(opa_decision.enforcement_type, opa_decision.triggered_rules, stated):
        # A policy compiled before its decisions stated their rules' origins (and revision): a
        # written rule's mask would read as an operator's and pass the gate, and be cached so.
        # Not a decision: deferred (the gate's fallback) until OPA serves the policy the API
        # publishes at start and its watcher puts back (RISK_WRITTEN_POLICY_CHECK_SECONDS).
        # A literal block is the verdict whatever its rules' origins, and any outcome with a written
        # rule among its fired rules (an operator's allow under first_fires included) is refused at
        # the gate as the stored record would be: either stands, uncached (above; #420 review 4, 1,
        # review 5, 8; #433 review, 1), so the upgrade window never turns a refusal into a fallback.
        raise LegacyAnswerError("OPA serves a policy compiled before rule_origins and policy_revision: "
                                "a written rule could not be told; asked again once the API republishes",
                                answer=decision)
    return decision


def _decide(*, interaction_id: str, opa_client: OpaClient, evidence) -> tuple[oi.PolicyDecision, int]:
    """The decision of one snapshot asked per tier of evidence (:func:`labels.tiers`)
    and the tier that decided it (:func:`~sentry.data_rules.opa_input.strictest`). The highest tier is the
    full evidence, decided as before through the cached decision
    (:func:`_get_or_refresh_decision`); a lower tier is asked only when its input
    differs from the tier below it and from the full evidence, and is not cached.
    With nothing inherited every tier's input is the same: one decision.

    A lower tier the policy cannot answer (:class:`~.opa.OpaError`) never discards a
    block already known: when a lower tier answered so far or the full evidence
    blocks, the decision is taken from those answers by the same rule, the full
    evidence counting at the first tier past them whose input is the full evidence's
    (the highest, unless nothing crossed into the leg). Otherwise it is deferred with
    the error, as before: the missing tier could still be stricter.

    **A lower tier is not decided** (:class:`LegacyAnswerError`; overnight r3, 1): it is passed over
    and the remaining tiers are still asked, so a higher tier's refusal is never lost; a refusal among
    the answers (the full evidence counting) stands, uncached, at the first tier that refuses, and
    otherwise the error is raised (:func:`_tiers_decision`).

    **The full evidence is not decided** (:class:`LegacyAnswerError`: in the upgrade window, a
    revision-less answer that is not a refusal; overnight r2, 2): the lower tiers are still asked
    (a tier whose input is the full evidence's is as undecided), and a refusal any of them gives
    stands, the decision and its tier as :func:`_strictest` takes them from those answers, not
    cached (a lower tier's never is). Otherwise the error is raised, as before."""
    views = labels.tiers(evidence.inherited)
    # One catalogue for every tier: a refresh between two reads would decide one
    # interaction against two destination classifications.
    catalogue = destinations.current()
    inputs = [_opa_inputs(evidence, view, catalogue) for view in views]
    try:
        top = _get_or_refresh_decision(
            interaction_id=interaction_id, opa_client=opa_client, evidence=evidence, catalogue=catalogue
        )
    except LegacyAnswerError as undecided:
        return _tiers_decision(opa_client, interaction_id, inputs, None, undecided)
    return _tiers_decision(opa_client, interaction_id, inputs, top, None)


def _tiers_decision(opa_client: OpaClient, interaction_id: str, inputs: list[_Inputs],
                    top: oi.PolicyDecision | None, undecided: LegacyAnswerError | None
                    ) -> tuple[oi.PolicyDecision, int]:
    """:func:`_decide`'s decision from the lower tiers and the full evidence's decision *top* (``None``
    when the full evidence is *undecided*). Each lower tier whose input differs from the tier below it
    and from the full evidence's is asked; one whose input is the full evidence's counts as *top*.

    - A lower tier that is not decided (:class:`LegacyAnswerError`, overnight r2, 2) is passed over and
      the remaining tiers are still asked (overnight r3, 1): a higher tier's refusal is never lost.
    - A lower tier the policy cannot answer (any other :class:`OpaError`) stops the asking when *top*
      is known, as before: the full evidence then counts at the first tier past those answered whose
      input is the full evidence's (the highest, unless nothing crossed into the leg). With *top*
      undecided it is passed over, as an undecided tier is.

    With every tier answered, the decision and its tier are :func:`_strictest`'s, as before. Otherwise
    a refusal among the answers (:func:`refusal.refuses`) stands, uncached, the decision and its tier
    as :func:`_strictest` takes them (the first tier that refuses: a revision-less full evidence's
    refusal is recorded at the first lower tier that refuses, overnight r3, 1); with none, the error
    is raised (deferred: a missing tier could still be stricter), never a permissive decision from
    incomplete tiers."""
    answered: dict[int, oi.PolicyDecision] = {}
    error: OpaError | None = undecided
    for k, opa_input in enumerate(inputs[:-1]):
        if opa_input == inputs[-1]:
            if top is None:  # this tier and the ones above it are the full evidence: undecided
                break
            answered[k] = top
        elif k and opa_input == inputs[k - 1]:
            if k - 1 in answered:
                answered[k] = answered[k - 1]
        else:
            try:
                answered[k] = _ask_inputs(opa_client, interaction_id, opa_input)
            except LegacyAnswerError as skipped:
                error = error or skipped
            except OpaError as failed:
                if top is None:
                    continue
                error = failed
                answered[next(j for j in range(k, len(inputs)) if inputs[j] == inputs[-1])] = top
                break
    else:
        if top is not None:
            answered[len(inputs) - 1] = top
    tiers = sorted(answered)
    if not tiers:
        raise error
    decision, at = _strictest([answered[k] for k in tiers])
    if error is None:
        return decision, tiers[at]
    if not refusal.refuses(decision):
        raise error
    if isinstance(decision, Decision):
        decision = dataclasses.replace(decision, cacheable=False)
    return decision, tiers[at]


def _strictest(decisions: list[oi.PolicyDecision]) -> tuple[oi.PolicyDecision, int]:
    """:func:`~sentry.data_rules.opa_input.strictest`, but a refusal is never passed over: when
    the strictest decision is not one the gate refuses (:func:`refusal.refuses`) and another
    tier's is (a written rule's mask beside an operator's quarantine, say), that tier decides,
    the strictest of the refusing ones (#420 review 3, 2: a known refusal always stands).

    **The tier of a refusal** (#420 review 4, 3): whenever the decision is one the gate
    refuses, its tier is the first tier whose answer the gate refuses, as a block's is the
    first tier that blocks: a refusal is the gate's block, decided where it was first known.
    So a written mask at tier 0 is recorded at tier 0 whatever a higher tier answered (an
    operator's allow, quarantine or block). Any other decision keeps sentry's rule (the
    highest tier asked)."""
    decision, tier = oi.strictest(decisions)
    refusing = [k for k, d in enumerate(decisions) if refusal.refuses(d)]
    if not refusing:
        return decision, tier
    if not refusal.refuses(decision):
        decision, _ = oi.strictest([decisions[k] for k in refusing])
    return decision, refusing[0]


def _get_or_refresh_decision(
    *,
    interaction_id: str,
    opa_client: OpaClient,
    evidence,
    catalogue=None,
) -> oi.PolicyDecision:
    """Reuse the cached decision when the evidence fingerprint is unchanged;
    otherwise call OPA and persist a new decision version.

    No transaction is held across the OPA HTTP round-trip (issue #158): the
    cache lookup and the decision insert each run in their own short
    transaction, with the network call in between holding nothing. The
    insert re-checks the cache under the interaction lock first: a concurrent
    recompute that missed the cache at the same moment may have committed
    its decision meanwhile, and when it decided from the same evidence that
    decision is reused and this call's OPA answer discarded.

    The decision insert commits independently of any later risk-record
    write — deliberately: the decision is a cache keyed by evidence
    fingerprint, so if the record write later rolls back (leg re-delivered,
    ADR-0007), the committed decision is simply reused on the retry with no
    second OPA call.
    """
    if catalogue is None:
        catalogue = destinations.current()
    fingerprint = oi.fingerprint(
        evidence.legs,
        evidence.classifications,
        evidence.anchor,
        evidence.inherited,
        caller_entity_id=evidence.caller_entity_id,
        callee_entity_id=evidence.callee_entity_id,
        catalogue=catalogue,
        processing_agent_names=_fingerprint_agents(evidence),
    )

    with db.transaction() as tx:
        cached = _cached_decision(tx, interaction_id, fingerprint)
    if cached is not None:
        return cached

    decision = _ask_inputs(opa_client, interaction_id, _opa_inputs(evidence, evidence.inherited, catalogue))
    if not getattr(decision, "cacheable", True):
        return decision
    with db.transaction() as tx:
        tx.execute(_LOCK_SQL, (_lock_key(interaction_id),))
        cached = _cached_decision(tx, interaction_id, fingerprint)
        if cached is not None:
            return cached
        tx.execute(
            _INSERT_DECISION_SQL,
            _decision_params(
                interaction_id=interaction_id,
                decision=decision,
                evidence_fingerprint=fingerprint,
            ),
        )
    return decision


def _normalized_latest_record(row: tuple | None) -> dict | None:
    if row is None:
        return None
    (
        _version,
        risk_level,
        enforcement_type,
        policy_event_count,
        triggered_rule_ids,
        legs_evidenced,
        classification_summary,
        opa_policy_versions_used,
        overall_confidence,
        trace_id,
        parent_interaction_id,
        caller_entity_id,
        callee_entity_id,
        rule_sentences,
        rule_origins,
    ) = row
    return {
        "trace_id": trace_id,
        "parent_interaction_id": parent_interaction_id,
        "caller_entity_id": caller_entity_id,
        "callee_entity_id": callee_entity_id,
        "risk_level": risk_level,
        "enforcement_type": enforcement_type,
        "policy_event_count": policy_event_count,
        "triggered_rule_ids": sorted(triggered_rule_ids or []),
        "legs_evidenced": list(legs_evidenced or []),
        "classification_summary": classification_summary,
        "opa_policy_versions_used": sorted(opa_policy_versions_used or []),
        "overall_confidence": (
            str(overall_confidence) if overall_confidence is not None else None
        ),
        "rule_sentences": dict(rule_sentences or {}),
        "rule_origins": None if rule_origins is None else dict(rule_origins),
    }


def _record_params(
    *,
    interaction_id: str,
    trace_id: str,
    parent_interaction_id: str | None,
    caller_entity_id: str | None,
    callee_entity_id: str | None,
    legs: list[oi.LegEvidence],
    classifications: dict,
    decision: oi.PolicyDecision,
    inherited: labels.Inherited | None = None,
) -> tuple[dict, dict]:
    """Build the params dict for both the insert and the idempotency
    comparison, returned together so callers can't drift them apart.

    ``triggered_rule_ids`` carries catalog rules only: the compiled bundle's
    fallback decision reports :data:`FALLBACK_RULE_ID` in ``triggered_rules``
    to say "nothing fired", and storing that sentinel would make every clean
    interaction count as a rule firing downstream (the metrics rules-fired /
    top-rules queries unnest this column; alerts name rules from it). The
    decision cache (``interaction_policy_decisions``) keeps OPA's answer
    verbatim — this is the one place the sentinel is interpreted.

    ``policy_event_count`` follows from the same list: a record carries the
    rules of the one decision it keeps (the full evidence's, cached, or a lower
    tier's, asked again on every computation when its input differs, never cached) — 1 when a
    catalog rule fired, 0 when only the fallback did (#222's definition: a
    policy event is an evaluation that returned at least one triggered rule).
    """
    legs_evidenced = oi.legs_evidenced(legs)
    classification_summary = oi.classification_summary(classifications, inherited)
    confidence = oi.quantize_confidence(decision.confidence)
    fired_rule_ids = [r for r in decision.triggered_rules if r != FALLBACK_RULE_ID]
    policy_event_count = 1 if fired_rule_ids else 0
    normalized = {
        "trace_id": trace_id,
        "parent_interaction_id": parent_interaction_id,
        "caller_entity_id": caller_entity_id,
        "callee_entity_id": callee_entity_id,
        "risk_level": decision.risk_level,
        "enforcement_type": decision.enforcement_type,
        "policy_event_count": policy_event_count,
        "triggered_rule_ids": sorted(fired_rule_ids),
        "legs_evidenced": legs_evidenced,
        "classification_summary": (
            json.loads(json.dumps(classification_summary, sort_keys=True, default=str))
        ),
        "opa_policy_versions_used": _versions_of(decision),
        "overall_confidence": str(confidence) if confidence is not None else None,
        "rule_sentences": _sentences_of(decision),
        "rule_origins": _origins_of(decision),
    }
    params = {
        "interaction_id": interaction_id,
        "trace_id": trace_id,
        "parent_interaction_id": parent_interaction_id,
        "caller_entity_id": caller_entity_id,
        "callee_entity_id": callee_entity_id,
        "risk_level": decision.risk_level,
        "enforcement_type": decision.enforcement_type,
        "policy_event_count": policy_event_count,
        "triggered_rule_ids": fired_rule_ids,
        "legs_evidenced": legs_evidenced,
        "classification_summary": json.dumps(classification_summary, default=str),
        "opa_policy_versions_used": _versions_of(decision),
        "overall_confidence": str(confidence) if confidence is not None else None,
        "rule_sentences": json.dumps(_sentences_of(decision)),
        "rule_origins": json.dumps(_origins_of(decision)),
    }
    return params, normalized


def prepare_interaction_risk(
    interaction_id: str, *, opa_client: OpaClient
) -> RecordWrite:
    """The compute half of the engine, run with NO transaction held across
    the OPA round-trip (issue #158): gather evidence, reuse or refresh the
    policy decision (fingerprint comparison; the refreshed decision commits
    in its own short transaction — see :func:`_get_or_refresh_decision`),
    and return the *write* half as a closure.

    The returned closure runs inside the CALLER's transaction — the
    leg-ready consumer passes its per-leg delivery transaction, so the risk
    record insert commits atomically with the stream's cursor advance
    (ADR-0007: a write failure rolls the cursor back and the leg is
    re-delivered, never silently skipped). The closure re-checks idempotency
    at write time (FR-DAS-014), under the interaction lock so no concurrent
    writer can interleave: identical to the latest stored version ⇒ no
    insert, no NOTIFY. The tier is not compared: a version's tier is the tier
    it was decided at when it was written, and a later computation that
    reaches the same record at another tier writes nothing, so the stored
    tier stays. The lock is held until the caller's transaction ends.

    Raises whatever gathering or deciding raises —
    :class:`~.evidence.InteractionNotFoundError`, the typed
    :class:`~.opa.OpaError` family — the caller owns failure semantics
    (the leg-ready observer maps these onto hold/skip; see
    ``data_governance/risk/engine/observer.py``).
    """
    evidence = gather_evidence(interaction_id)

    decision, tier = _decide(interaction_id=interaction_id, opa_client=opa_client, evidence=evidence)

    params, normalized = _record_params(
        interaction_id=evidence.interaction_id,
        trace_id=evidence.trace_id,
        parent_interaction_id=evidence.parent_interaction_id,
        caller_entity_id=evidence.caller_entity_id,
        callee_entity_id=evidence.callee_entity_id,
        legs=evidence.legs,
        classifications=evidence.classifications,
        decision=decision,
        inherited=evidence.inherited,
    )

    def write(tx: db.Transaction) -> None:
        tx.execute(_LOCK_SQL, (_lock_key(interaction_id),))
        latest_row = tx.fetch_one(_LATEST_RISK_RECORD_SQL, (interaction_id,))
        if _normalized_latest_record(latest_row) == normalized:
            return
        previous = tx.fetch_one(_PREVIOUS_SAME_LEGS_DECISION_SQL, (interaction_id, params["legs_evidenced"]))
        (version,) = tx.fetch_one(_INSERT_RISK_RECORD_SQL + " RETURNING version", params)
        late = previous is not None and oi.stricter(decision.enforcement_type, previous[0])
        tx.execute(_INSERT_TIER_SQL, (interaction_id, version, tier, late))
        if late:
            leg_ready_metrics.late_findings_total.inc()

    return write


def prepare_early_block(interaction_id: str, *, opa_client: OpaClient) -> RecordWrite | None:
    """The early question, for an interaction a gate waits on whose label lineage is
    not ready: the decision on the evidence that is final, released only when it is a
    refusal: a block, or any outcome of a written rule, which the verdict service answers as a
    block (:func:`refusal.refuses`, #420 review 3, 2; the record keeps the outcome and the
    sentences, and the verdict says ``block`` with the ``outcome``). Returns the write of that block, or ``None`` when the policy does not block
    on this evidence (the full computation decides, once label lineage is ready).

    The evidence that is final is tier 0, the classification: a payload is classified
    once. Label rows that exist before label lineage is ready can still be corrected,
    so nothing inherited reaches the policy or the record (the evidence is gathered
    as ever; what is inherited in it is left out). A response leg that exists already
    (the gate gave up at its limit) is evidenced as it stands, classified or pending. A block on it stands whatever the later tiers find
    (:func:`~sentry.data_rules.opa_input.strictest`); any other decision could still be made stricter, so it
    is not written and the gate is not answered.

    The policy is asked once and the answer is not cached, as a lower tier's never
    is: the decision cache keeps the full evidence's answer only.

    The write inserts the record, with its tier row (tier 0, not late), only when no
    version evidences these legs yet, checked under the interaction lock in the
    caller's transaction: an early block is the first answer for its legs and never
    replaces a record of them, whatever was written between this computation and its
    write. The write returns whether it inserted. Raises what
    :func:`prepare_interaction_risk` raises."""
    evidence = gather_evidence(interaction_id)
    decision = _ask_inputs(opa_client, interaction_id, _opa_inputs(evidence, None, destinations.current()))
    if not refusal.refuses(decision):
        return None
    params, _ = _record_params(
        interaction_id=evidence.interaction_id,
        trace_id=evidence.trace_id,
        parent_interaction_id=evidence.parent_interaction_id,
        caller_entity_id=evidence.caller_entity_id,
        callee_entity_id=evidence.callee_entity_id,
        legs=evidence.legs,
        classifications=evidence.classifications,
        decision=decision,
        inherited=None,
    )

    def write(tx: db.Transaction) -> bool:
        tx.execute(_LOCK_SQL, (_lock_key(interaction_id),))
        if tx.fetch_one(_ANY_SAME_LEGS_RECORD_SQL, (interaction_id, params["legs_evidenced"])) is not None:
            return False
        (version,) = tx.fetch_one(_INSERT_RISK_RECORD_SQL + " RETURNING version", params)
        tx.execute(_INSERT_TIER_SQL, (interaction_id, version, 0, False))
        leg_ready_metrics.early_blocks_total.inc()
        return True

    return write


def compute_interaction_risk(interaction_id: str, *, opa_client: OpaClient) -> None:
    """Compute and persist the current risk record for *interaction_id* —
    the self-contained entry point (prepare + write in an own transaction).

    Idempotent: if the freshly-computed record is identical to the latest
    stored version, nothing is written and no NOTIFY fires — including when
    a concurrent recompute of the same interaction got there first (see the
    module docstring: writers are serialized, so the second one sees the
    first one's record and no-ops).
    """
    write = prepare_interaction_risk(interaction_id, opa_client=opa_client)
    with db.transaction() as tx:
        write(tx)
