"""Evidence gathering — the DB-reading I/O shell for the interaction risk
computation engine (issue #101).

Reads everything :mod:`sentry.data_rules.opa_input`'s pure
functions need for one interaction: its identity row, its legs (in ``seq``
order — the same cursor order ``leg_ready/driver.py`` drains in), the span
set evidencing it, and — per leg with a payload — the joined classification
verdict from ``payload_classifications`` (keyed by ``content_hash``, mirroring
the existing ``leg_ready/driver.py`` join on ``payload_hash``).

Deliberately returns :class:`~sentry.data_rules.opa_input.LegEvidence` / reuses
:class:`~sentry.data_rules.opa_input.PENDING` / :class:`~sentry.data_rules.opa_input.NO_PAYLOAD` rather than
inventing a parallel shape — this module's whole job is to produce exactly
what ``opa_input`` already consumes.
"""

from __future__ import annotations

import dataclasses
import re

from sentry.classification.verdict import Verdict
from sentry.data_rules import labels, opa_input as oi

from data_governance import db
from data_governance.risk import config
from data_governance.risk.rules import agents

__all__ = ["Evidence", "InteractionNotFoundError", "gather_evidence"]


class InteractionNotFoundError(Exception):
    """No ``interactions`` row exists for the requested id."""


@dataclasses.dataclass(frozen=True)
class Evidence:
    """Everything gathered for one interaction, ready to feed
    :mod:`~sentry.data_rules.opa_input`'s pure functions."""

    interaction_id: str
    trace_id: str
    caller_entity_id: str | None
    callee_entity_id: str | None
    legs: list[oi.LegEvidence]
    span_ids: list[str]
    classifications: dict[str, Verdict | object]
    # Issue #163 additions, defaulted and last so pre-existing construction
    # sites (and tests) remain valid.
    parent_interaction_id: str | None = None
    anchor: oi.AnchorFacts | None = None
    # The label-lineage edges into each leg (RISK_INHERITED_LABELS=on); None
    # when off, so nothing downstream changes shape.
    inherited: labels.Inherited | None = None
    # The names of the agents among the caller and the callee, caller first:
    # each agent entity's own name (its pod's lineage.self.id), which a rule's
    # processing_agents names. None: not read, and the entity ids stand in.
    processing_agent_names: tuple[str, ...] | None = None
    # The same agents with an unverified callee named by the in-cluster Service it
    # was sent to (agents.service_identity), for that agent's restrictive rules
    # only: the engine asks the policy with these too and keeps the stricter
    # answer (compute._decide), so the callee's block rules fire while its
    # exemptions and permissive outcomes never apply. None: no such callee.
    restrictive_agent_names: tuple[str, ...] | None = None


_INTERACTION_SQL = (
    "SELECT id, trace_id, caller_entity_id, callee_entity_id, "
    "parent_interaction_id "
    "FROM interactions WHERE id = %s"
)

# The interaction's anchor (request) span, as the sidecar interactions
# algorithm assigns it (interaction_spans.role = 'anchor'; exactly one per
# sidecar-derived interaction). Its attributes carry the wire facts issue
# #163 feeds into the OPA input: destination host, scheme/path, direction,
# validated principal. Ordered by seq for determinism should a non-sidecar
# derivation ever write more than one anchor row.
_ANCHOR_SQL = (
    "SELECT s.span_id, s.attributes "
    "FROM interaction_spans isp "
    "JOIN spans s ON s.trace_id = isp.trace_id AND s.span_id = isp.span_id "
    "WHERE isp.interaction_id = %s AND isp.role = 'anchor' "
    "ORDER BY s.seq ASC LIMIT 1"
)

# The inbound request an outbound call was made under: the nearest inbound
# request span among the outbound request span's ancestors (walked through any
# span between, app or bridge; depth-bounded against a malformed cycle), as dg's
# sidecar records it (lineage.role request, lineage.direction inbound, its
# exchange id its own span id), and only when that span belongs to the
# interaction's parent interaction in the same trace (its anchor, or the callee
# echo a nested call's parent holds). Parameters: trace id, anchor span id,
# trace id, parent interaction id.
_PARENT_INBOUND_SQL = (
    "WITH RECURSIVE up (span_id, parent_id, attributes, depth) AS ("
    "  SELECT s.span_id, s.parent_id, s.attributes, 0 FROM spans s "
    "   WHERE s.trace_id = %s AND s.span_id = %s "
    "  UNION ALL "
    "  SELECT p.span_id, p.parent_id, p.attributes, up.depth + 1 "
    "    FROM up JOIN spans p ON p.trace_id = %s AND p.span_id = up.parent_id "
    "   WHERE up.depth < 256"
    ") "
    "SELECT up.attributes FROM up "
    "WHERE up.depth > 0 "
    "  AND up.attributes->>'lineage.role' = 'request' "
    "  AND up.attributes->>'lineage.direction' = 'inbound' "
    "  AND up.attributes->>'lineage.exchange.id' = up.span_id "
    "ORDER BY up.depth ASC LIMIT 1"
)

_IN_INTERACTION_SQL = (
    "SELECT 1 FROM interaction_spans WHERE interaction_id = %s AND trace_id = %s AND span_id = %s"
)

# The caller's and the callee's kind, name and namespace: a pod's entity is its
# lineage.self.id (display_name) under its lineage.self.namespace; an entity
# named otherwise (a callee by its peer.host) has no namespace.
_ENTITY_NAMES_SQL = (
    "SELECT id, kind, display_name, namespace FROM entities WHERE id = ANY(%s)"
)

_LEGS_SQL = (
    "SELECT leg_type::text, payload_hash, error "
    "FROM interaction_legs WHERE interaction_id = %s ORDER BY seq ASC"
)

_SPAN_IDS_SQL = "SELECT span_id FROM interaction_spans WHERE interaction_id = %s"

_CLASSIFICATION_SQL = (
    "SELECT sensitivity_level, regulatory_tags, contains_identity_bundle, "
    "is_personalized, primary_domain, findings, model_version "
    "FROM payload_classifications WHERE content_hash = %s"
)


def _fetch_legs(tx: db.Transaction, interaction_id: str) -> list[oi.LegEvidence]:
    rows = tx.fetch_all(_LEGS_SQL, (interaction_id,))
    return [
        oi.LegEvidence(leg_type=r[0], payload_hash=r[1]) for r in rows
    ]


def _fetch_span_ids(tx: db.Transaction, interaction_id: str) -> list[str]:
    rows = tx.fetch_all(_SPAN_IDS_SQL, (interaction_id,))
    return [r[0] for r in rows]


def _fetch_classification(tx: db.Transaction, content_hash: str) -> Verdict | None:
    row = tx.fetch_one(_CLASSIFICATION_SQL, (content_hash,))
    if row is None:
        return None
    return Verdict(
        sensitivity_level=row[0],
        regulatory_tags=list(row[1] or []),
        contains_identity_bundle=row[2],
        is_personalized=row[3],
        primary_domain=row[4],
        findings=list(row[5] or []),
        model_version=row[6],
    )


def _str_or_none(value: object) -> str | None:
    """A span attribute as a non-empty string, else ``None`` — a blank or
    non-string value is an absent fact, never a fact of its own."""
    if isinstance(value, str) and value:
        return value
    return None


def _roles_or_none(value: object) -> tuple[str, ...] | None:
    """``lineage.principal.roles`` — the validated caller's realm roles, an
    array attribute or a comma-separated string — as a sorted tuple of
    distinct non-empty names, else ``None``."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list):
        return None
    roles = sorted({r.strip() for r in value if isinstance(r, str) and r.strip()})
    return tuple(roles) or None


def _same_pod(a: dict, b: dict) -> bool:
    """Whether two sidecar spans were recorded by the same pod's sidecar: the same
    ``lineage.self.id`` under the same ``lineage.self.namespace`` (both absent on a
    pre-v1.7 producer's spans)."""
    self_id = _str_or_none(a.get("lineage.self.id"))
    return (
        self_id is not None
        and self_id == _str_or_none(b.get("lineage.self.id"))
        and a.get("lineage.self.namespace") == b.get("lineage.self.namespace")
    )


def _inbound_principal(
    tx: db.Transaction, trace_id: str, anchor_span_id: str, anchor: dict, parent_interaction_id: str | None
) -> dict:
    """The attributes of the inbound request an outbound call acts for, or ``{}``.

    The wire contract puts the validated principal (``lineage.principal.*``, the
    token the sidecar validated) on the inbound request; an outbound request
    carries none of its own that dg may trust. So an outbound call takes the
    principal of the inbound request it was made under (:data:`_PARENT_INBOUND_SQL`):
    in the same trace, recorded by the same pod's sidecar as the outbound call
    (:func:`_same_pod`), and part of the interaction's parent interaction (along
    ``parent_interaction_id``). Anything else is no principal: never a guess."""
    if parent_interaction_id is None:
        return {}
    row = tx.fetch_one(_PARENT_INBOUND_SQL, (trace_id, anchor_span_id, trace_id))
    if row is None:
        return {}
    inbound = row[0] or {}
    if not _same_pod(inbound, anchor):
        return {}
    span_id = inbound.get("lineage.exchange.id")
    if tx.fetch_one(_IN_INTERACTION_SQL, (parent_interaction_id, trace_id, span_id)) is None:
        return {}
    return inbound


# The wire-contract version a producer states on its spans (v1.9.0 on). Absent: a
# producer older than 1.9.0. Its spans state no principal on an outbound request.
CONTRACT_VERSION_KEY = "lineage.contract.version"
_OWN_PRINCIPAL_SINCE = (1, 9, 0)
_VERSION_RE = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
_MALFORMED = object()


def _contract_version(attributes: dict) -> tuple[int, int, int] | None | object:
    """The producer's ``lineage.contract.version`` as a ``(major, minor, patch)``
    tuple, compared numerically (1.10.0 > 1.9.0). ``None`` when the span states
    none (a pre-1.9.0 producer). :data:`_MALFORMED` for a value that is not a
    plain ``MAJOR.MINOR.PATCH`` string: a contract violation."""
    if CONTRACT_VERSION_KEY not in attributes:
        return None
    value = attributes[CONTRACT_VERSION_KEY]
    match = _VERSION_RE.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        return _MALFORMED
    return (int(match[1]), int(match[2]), int(match[3]))


def _outbound_principal(
    tx: db.Transaction, trace_id: str, anchor_span_id: str, anchor: dict, parent_interaction_id: str | None
) -> dict:
    """The attributes carrying the principal an outbound call acts for, or ``{}``.

    From a producer at contract v1.9.0 or later (dg#423) the outbound request
    span carries it itself: the principal the sidecar validated on the inbound
    request this call belongs to, absent when the sidecar tied the call to none.
    dg reads that span only and never walks the parent chain, which the
    application controls (its ``traceparent``), so a reparented call borrows
    nothing. An older producer (no version stated) states none of its own: the
    call keeps the parent-chain inheritance of :func:`_inbound_principal`, with
    the residual risk ``docs/policy-text-rules.md`` records. A malformed version
    is trusted for neither and the call acts for nobody (fail closed)."""
    version = _contract_version(anchor)
    if version is _MALFORMED:
        return {}
    if version is not None and version >= _OWN_PRINCIPAL_SINCE:
        return anchor
    return _inbound_principal(tx, trace_id, anchor_span_id, anchor, parent_interaction_id)


def _fetch_anchor(
    tx: db.Transaction, interaction_id: str, trace_id: str | None = None, parent_interaction_id: str | None = None
) -> oi.AnchorFacts | None:
    """The wire facts of the interaction's anchor (request) span, or ``None``
    when the interaction has no anchor span or the anchor carries none of the
    sidecar's ``lineage.*`` facts (a non-sidecar derivation) — honest
    absence, mirroring the classification sentinels.

    The validated principal (``lineage.principal.sub``, ``.roles``) is the
    anchor's own on an inbound request, where the wire contract puts it. On an
    outbound request it is :func:`_outbound_principal`'s: the span's own from a
    v1.9.0 producer, else the inbound request's the call was made under."""
    row = tx.fetch_one(_ANCHOR_SQL, (interaction_id,))
    if row is None:
        return None
    anchor_span_id, attributes = row[0], row[1] or {}
    direction = _str_or_none(attributes.get("lineage.direction"))
    if direction is not None and direction.lower() == "inbound":
        principal = attributes
    elif trace_id is not None:
        principal = _outbound_principal(tx, trace_id, anchor_span_id, attributes, parent_interaction_id)
    else:
        principal = {}
    facts = oi.AnchorFacts(
        direction=direction,
        peer_host=_str_or_none(attributes.get("lineage.peer.host")),
        self_id=_str_or_none(attributes.get("lineage.self.id")),
        url_scheme=_str_or_none(attributes.get("url.scheme")),
        url_path=_str_or_none(attributes.get("url.path")),
        principal_sub=_str_or_none(principal.get("lineage.principal.sub")),
        principal_roles=_roles_or_none(principal.get("lineage.principal.roles")),
    )
    if facts == oi.AnchorFacts():
        return None
    return facts


# Each leg's edges are pinned to its current trace and payload. Corrections must
# not send old-trace or old-payload edges to OPA while label cleanup is pending.
_INHERITED_SQL = (
    "SELECT e.to_leg_type::text, e.trace_id, e.entity_type, e.regulatory_tags, e.sensitivity_level, "
    "e.match_kind, e.matched_text, e.matched_start, e.matched_end, e.recombined, e.origin_trace_id, "
    "x.level, x.ambiguous "
    "FROM payload_label_edges e "
    "LEFT JOIN label_crossed_edges x ON x.edge_id = e.edge_id "
    "JOIN interactions current_i "
    "  ON current_i.id = e.to_interaction_id AND current_i.trace_id = e.trace_id "
    "JOIN unnest(%s::text[], %s::text[]) AS cur(leg_type, payload_hash) "
    "  ON cur.leg_type = e.to_leg_type::text AND cur.payload_hash = e.to_payload_hash "
    "WHERE e.to_interaction_id = %s "
    "ORDER BY e.to_leg_type, e.matched_start NULLS LAST, e.entity_type, e.edge_id"
)


def _fetch_inherited(
    tx: db.Transaction, interaction_id: str, legs: list[oi.LegEvidence], mode: str, cross: bool = False
) -> labels.Inherited:
    """The label-lineage edges into the interaction's legs at their current
    payloads, each with how surely it was carried when it rests on a crossing — one
    indexed read, made only with the flag on."""
    current = [leg for leg in legs if leg.payload_hash is not None]
    by_leg: dict[str, list[labels.InheritedEdge]] = {}
    rows = tx.fetch_all(_INHERITED_SQL, ([leg.leg_type for leg in current],
                                         [leg.payload_hash for leg in current], interaction_id))
    for r in rows:
        by_leg.setdefault(r[0], []).append(labels.InheritedEdge(
            trace_id=r[1], entity_type=r[2], regulatory_tags=tuple(r[3] or ()), sensitivity_level=r[4],
            match_kind=r[5], matched_text=r[6], matched_start=r[7], matched_end=r[8],
            recombined=bool(r[9]), origin_trace_id=r[10], crossed_level=r[11], ambiguous=bool(r[12]),
        ))
    return labels.Inherited(mode=mode, by_leg=by_leg, cross=cross)


def _gather_classifications(
    tx: db.Transaction, legs: list[oi.LegEvidence]
) -> dict[str, Verdict | object]:
    classifications: dict[str, Verdict | object] = {}
    for leg in legs:
        if leg.payload_hash is None:
            classifications[leg.leg_type] = oi.NO_PAYLOAD
            continue
        verdict = _fetch_classification(tx, leg.payload_hash)
        classifications[leg.leg_type] = (
            verdict if verdict is not None else oi.PENDING
        )
    return classifications


def _fetch_agent_names(
    tx: db.Transaction, caller_entity_id: str | None, callee_entity_id: str | None
) -> tuple[tuple[str, ...], tuple[str, ...] | None]:
    """The names of the agents among the interaction's caller and callee,
    caller first: an entity of kind ``agent``, named by its verified workload
    identity, ``namespace:name`` (:func:`agents.identity`, #419's review S2), so
    two same-named workloads in two namespaces are two agents. An agent with no
    verified identity (a callee named by its ``peer.host``, no echo of it seen;
    a pod whose producer reports no namespace) is :data:`agents.UNKNOWN_AGENT`:
    no policy names it, so no agent-scoped rule or exemption applies to it,
    while a rule about any agent does. A tool host, a user or an LLM endpoint
    is no processing agent.

    Second, the same names with an unverified callee replaced by the agent its
    in-cluster destination host names (:func:`agents.service_identity`: every
    Kubernetes DNS spelling of a Service, a short name in the caller's verified
    namespace), or ``None`` when there is no such callee:
    a held call to a callee no echo identifies still meets that agent's
    restrictive rules (see :attr:`Evidence.restrictive_agent_names`)."""
    ids = [i for i in (caller_entity_id, callee_entity_id) if i is not None]
    if not ids:
        return (), None
    found = {row[0]: (row[1], row[2], row[3]) for row in tx.fetch_all(_ENTITY_NAMES_SQL, (ids,))}
    # The caller's verified namespace, against which a short Service name (``reviewer``) resolves.
    _kind, caller_name, caller_namespace = found.get(caller_entity_id, (None, None, None))
    if agents.identity(caller_namespace, caller_name) == agents.UNKNOWN_AGENT:
        caller_namespace = None
    names: list[str] = []
    restrictive: list[str] = []
    resolved = False
    for entity_id in ids:
        kind, name, namespace = found.get(entity_id, (None, None, None))
        if kind != "agent":
            continue
        agent = agents.identity(namespace, name)
        if agent not in names:
            names.append(agent)
        stand_in = agent
        if agent == agents.UNKNOWN_AGENT and entity_id == callee_entity_id and namespace is None:
            by_host = agents.service_identity(name, caller_namespace)
            if by_host is not None:
                stand_in, resolved = by_host, True
        if stand_in not in restrictive:
            restrictive.append(stand_in)
    return tuple(names), (tuple(restrictive) if resolved else None)


def gather_evidence(interaction_id: str) -> Evidence:
    """Read everything the engine needs for *interaction_id*.

    Raises :class:`InteractionNotFoundError` if no ``interactions`` row
    exists for this id — callers must not aggregate/write against evidence
    that doesn't identify a real interaction.
    """
    mode = config.inherited_labels_mode()
    with db.transaction() as tx:
        row = tx.fetch_one(_INTERACTION_SQL, (interaction_id,))
        if row is None:
            raise InteractionNotFoundError(
                f"no interaction found for id {interaction_id!r}"
            )
        legs = _fetch_legs(tx, interaction_id)
        agent_names, restrictive_names = _fetch_agent_names(tx, row[2], row[3])
        return Evidence(
            interaction_id=row[0],
            trace_id=row[1],
            caller_entity_id=row[2],
            callee_entity_id=row[3],
            parent_interaction_id=row[4],
            legs=legs,
            span_ids=_fetch_span_ids(tx, interaction_id),
            classifications=_gather_classifications(tx, legs),
            anchor=_fetch_anchor(tx, interaction_id, row[1], row[4]),
            inherited=(
                _fetch_inherited(tx, interaction_id, legs, mode, config.cross_conversation())
                if mode != "off" else None
            ),
            processing_agent_names=agent_names,
            restrictive_agent_names=restrictive_names,
        )
