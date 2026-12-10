"""Publish the two reported forward legs of captured native agent messages."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from itertools import count
from typing import TYPE_CHECKING
from uuid import UUID

from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.processors.interactions.procedure import _canonical_bytes, _hash_payload

from . import publication
from .content_view import item_id
from .native_identity import ExchangeIdentity, native_id

if TYPE_CHECKING:
    from .publication import Participant, Phase, Projection, Snapshot


@dataclass(frozen=True)
class Occurrence:
    id: str
    capture_id: UUID
    observed_at: datetime
    evidence: dict
    content: bytes | None
    exact_content_hash: str | None


def prepare(view: dict, record: Phase) -> tuple[Occurrence, ...]:
    source_id = view["source"]["source_id"]
    messages = []
    for item in (*view["context"], *view["items"]):
        if item["kind"] != "agent_message":
            continue
        index = item["source"].get("output_index")
        slot = f"sse:output-index:{index}" if index is not None else item["id"]
        evidence = publication._item_evidence(view, item, None) | {
            "capture_phase": record.phase,
            "order": item["order"],
            "provider_item_id": item["provider_item_id"],
            "item_path": item_id(item["id"]),
            "author": item["author"],
            "recipient": item["recipient"],
            "author_thread_id": item.get("author_thread_id"),
            "recipient_thread_id": item.get("recipient_thread_id"),
            "claim_sources": item["claim_sources"],
            "content_complete": item["content_complete"],
            "timing": {"observation": {"clock": "dg_capture", "observed_at": record.created_at.isoformat()}},
        }
        selected = [
            {key: value for key, value in part.items() if key in {"kind", "native_type", "text", "value"}}
            for part in item["content"] if part["kind"] in {"text", "opaque"}
        ]
        exact = item["content_complete"] and item["status"] == "complete" and record.work_ending == "complete"
        content_hash = _hash_payload(_canonical_bytes(selected)) if exact else None
        # The source retains opaque values. Native text analysis receives their
        # positions and types so the classifier cannot interpret ciphertext as text.
        public_parts = [{key: value for key, value in part.items() if key != "value"} for part in selected]
        public_parts = [part for part in public_parts if publication._jsonb_representable(part)]
        content = _canonical_bytes({"content": public_parts}) if public_parts else None
        messages.append(Occurrence(
            native_id("agent-message-occurrence", source_id, record.capture_id.hex, slot),
            record.capture_id, record.created_at, evidence, content, content_hash,
        ))
    return tuple(messages)


@dataclass(frozen=True)
class Report:
    occurrence_id: str
    trace_id: str
    previous_route: str | None
    owner: str
    exchange: ExchangeIdentity
    evidence: dict
    content: bytes | None
    exact_content_hash: str | None


class AgentIndex:
    def __init__(self, rows: list[tuple]):
        self.sessions: dict[str, str] = {}
        self.threads: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.names: dict[tuple[str, str], set[str]] = defaultdict(set)
        for trace, identity in rows:
            session, thread = identity.get("session_id"), identity.get("thread_id")
            if session:
                self.sessions[trace] = session
            if session and thread and thread.strip():
                self.threads[trace, thread].append(identity)
                if (name := identity.get("agent_name")) and name.strip():
                    self.names[trace, name].add(thread)

    def resolve(self, report: Report, role: str) -> tuple[Participant, str | None]:
        evidence = report.evidence
        source = report.exchange.source_id
        instance = report.exchange.instance_id
        label = evidence[role]
        explicit = evidence[f"{role}_thread_id"]
        if explicit and not explicit.strip():
            explicit = None
        trace = report.trace_id
        session = self.sessions.get(trace)
        candidates = self.names.get((trace, label), set())
        if session and (explicit or (trace, label) in self.threads or len(candidates) == 1):
            thread = explicit or (label if (trace, label) in self.threads else next(iter(candidates)))
            names = {item["agent_name"] for item in self.threads.get((trace, thread), []) if "agent_name" in item}
            identity = {"session_id": session, "thread_id": thread}
            if len(names) == 1:
                identity["agent_name"] = next(iter(names))
            return publication._participant(
                "agent", identity.get("agent_name", thread), {"assurance": "reported", "identity": identity},
                "agent", source, session, thread,
            ), thread
        reason = "ambiguous_agent_name" if len(candidates) > 1 else "unresolved_agent"
        return publication._participant(
            "agent", "Unknown agent", {"assurance": "unknown", "reason": reason},
            "unknown", source, instance, "agent",
        ), None


def _replace_occurrences(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> set[str]:
    old_rows = tx.fetch_all(
        """
        SELECT occurrence_id, capture_id, route_id FROM capture_agent_messages WHERE owner_interaction_id = %s
        """,
        (prepared.interaction_id,),
    )
    retained = {item.id for item in projection.agent_messages}
    removed = {phase.capture_id for phase in prepared.phases if not phase.raw_available}
    retract = [occurrence for occurrence, capture, _ in old_rows if occurrence not in retained and capture not in removed]
    tx.execute("DELETE FROM capture_agent_messages WHERE occurrence_id = ANY(%s)", (retract,))
    if removed:
        tx.execute(
            """
            UPDATE capture_agent_messages SET content = NULL, trace_id = %s
            WHERE owner_interaction_id = %s AND capture_id = ANY(%s)
            """,
            (projection.trace_id, prepared.interaction_id, list(removed)),
        )
    tx.execute_many(
        """
        INSERT INTO capture_agent_messages (
            occurrence_id, owner_interaction_id, capture_id, trace_id, route_id, observed_at,
            evidence, content, exact_content_hash
        ) VALUES (%s, %s, %s, %s, NULL, %s, %s, %s, %s)
        ON CONFLICT (occurrence_id) DO UPDATE SET
            trace_id = EXCLUDED.trace_id, evidence = EXCLUDED.evidence,
            content = EXCLUDED.content, exact_content_hash = EXCLUDED.exact_content_hash
        """,
        (
            (item.id, prepared.interaction_id, item.capture_id, projection.trace_id, item.observed_at,
             Jsonb(item.evidence), item.content, item.exact_content_hash)
            for item in projection.agent_messages
        ),
    )
    return {route for _, _, route in old_rows if route is not None}


def _correlation(report: Report, author: str | None, recipient: str | None) -> tuple:
    message_id = report.evidence["provider_item_id"]
    if not (message_id and message_id.strip() and report.exact_content_hash):
        return (report.occurrence_id,)
    endpoints = []
    for role, thread in (("author", author), ("recipient", recipient)):
        label = report.evidence[role]
        thread_claim = report.evidence[f"{role}_thread_id"]
        if thread:
            endpoints.append(("thread", thread))
        elif label and label.strip():
            endpoints.append(("unresolved", report.exchange.instance_id, label, thread_claim))
        elif thread_claim and thread_claim.strip():
            endpoints.append(("unresolved-thread", report.exchange.instance_id, thread_claim))
        else:
            return (report.occurrence_id,)
    return (report.trace_id, message_id, report.exact_content_hash, *endpoints)


def _write_route(
    tx: db.Transaction, route: str, batch: list[tuple[Report, Participant, Participant]], states: dict,
) -> None:
    report, author, recipient = batch[0]
    outer, inner = (native_id("agent-message-interaction", route, stage) for stage in ("outer", "inner"))
    tool = publication._tool_participant(report.exchange.source_id, "", "agent_message")
    content = next((item.content for item, _, _ in batch if item.content is not None), None)
    payload = (_hash_payload(content), content) if content else None
    fingerprint = sha256()
    for occurrence, _, _ in batch:
        fingerprint.update(_canonical_bytes([occurrence.occurrence_id, occurrence.evidence]))
    common = {
        "occurrence_fingerprint": fingerprint.hexdigest(),
        "mapping_version": publication.MAPPING_VERSION,
        "provenance": "reported",
        "execution": "unknown",
        "delivery": "unknown",
        "tool_verdict": "unknown",
        "duration_seconds": None,
    }
    for interaction, peer, caller, target, parent, stage in (
        (outer, inner, author, tool, None, 1), (inner, outer, tool, recipient, outer, 2),
    ):
        evidence = common | {
            "agent_message": {
                "route_id": route, "stage": stage, "peer_id": peer, "provider_item_id": report.evidence["provider_item_id"],
            },
            "first_observed_at": report.evidence["timing"]["observation"]["observed_at"],
        }
        if states.get(interaction) == (
            report.trace_id, report.owner, evidence, caller.id, target.id,
            payload[0] if payload else None, payload is not None, caller.evidence, target.evidence,
        ):
            continue
        publication.write_publication(
            tx, report.exchange, interaction, report.trace_id, evidence, kind="tool", owner_interaction_id=report.owner,
        )
        publication.write_interaction(
            tx, report.exchange.source_id, interaction, report.trace_id, caller, target, "Agent message", parent=parent,
        )
        publication.write_leg(tx, interaction, "request", "agent_message", payload)
        publication.refresh_analysis(tx, report.trace_id, interaction)


def publish(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> None:
    previous = _replace_occurrences(tx, prepared, projection)
    traces = {projection.trace_id}
    if prepared.head:
        traces.add(prepared.head[0])
    refresh(tx, prepared.exchange.source_id, traces, previous)


def _replace_withdrawn_owner(tx: db.Transaction, route: str, survivor: Report) -> None:
    interactions = [native_id("agent-message-interaction", route, stage) for stage in ("outer", "inner")]
    replaced = tx.fetch_all(
        """
        UPDATE capture_publications p
        SET owner_interaction_id = %s, instance_id = %s, exchange_id = %s, revision = p.revision + 1
        FROM capture_publications owner
        WHERE p.interaction_id = ANY(%s)
          AND owner.interaction_id = p.owner_interaction_id AND owner.evidence ? 'retracted'
        RETURNING p.trace_id, p.interaction_id
        """,
        (survivor.owner, survivor.exchange.instance_id, survivor.exchange.exchange_id, interactions),
    )
    for trace, interaction in replaced:
        publication.refresh_analysis(tx, trace, interaction)


def refresh(tx: db.Transaction, source: str, traces: set[str], previous: set[str]) -> list[str]:
    rows = tx.fetch_all(
        """
        SELECT m.occurrence_id, m.trace_id, m.route_id, m.owner_interaction_id,
               p.source_id, p.instance_id, p.exchange_id, m.evidence, m.content, m.exact_content_hash
        FROM capture_agent_messages m JOIN capture_publications p ON p.interaction_id = m.owner_interaction_id
        WHERE p.source_id = %s AND m.trace_id = ANY(%s) AND NOT (p.evidence ? 'retracted')
        ORDER BY m.observed_at, m.occurrence_id
        """,
        (source, sorted(traces)),
    )
    agents = AgentIndex(tx.fetch_all(
        """
        SELECT trace_id, evidence->'reported_identity' FROM capture_publications
        WHERE source_id = %s AND trace_id = ANY(%s) AND kind = 'llm' AND evidence ? 'reported_identity'
        """,
        (source, sorted(traces)),
    )) if rows else AgentIndex([])
    reports = [
        Report(
            occurrence, trace, route, owner,
            ExchangeIdentity(source_id=source, instance_id=instance, exchange_id=exchange),
            evidence, content, digest,
        )
        for occurrence, trace, route, owner, source, instance, exchange, evidence, content, digest in rows
    ]
    # Keep published routes whose retained occurrences no longer have bodies.
    # Their hashes and IDs cannot establish equality with a newly seen report.
    protected = {}
    for report in reports:
        if report.previous_route and report.evidence["raw_availability"] == "removed":
            protected.setdefault(report.previous_route, report)
    for route, survivor in protected.items():
        _replace_withdrawn_owner(tx, route, survivor)

    groups = defaultdict(list)
    for report in reports:
        if report.previous_route is not None:
            previous.add(report.previous_route)
        if report.previous_route in protected or report.evidence["raw_availability"] == "removed":
            continue
        author, author_thread = agents.resolve(report, "author")
        recipient, recipient_thread = agents.resolve(report, "recipient")
        groups[_correlation(report, author_thread, recipient_thread)].append((report, author, recipient))

    states = {
        interaction: tuple(state)
        for interaction, *state in tx.fetch_all(
            """
            SELECT p.interaction_id, p.trace_id, p.owner_interaction_id, p.evidence, i.caller_entity_id,
                   i.callee_entity_id, l.payload_hash, l.leg_type IS NOT NULL, caller.evidence, target.evidence
            FROM capture_publications p JOIN interactions i ON i.id = p.interaction_id
            LEFT JOIN interaction_legs l ON l.interaction_id = p.interaction_id AND l.leg_type = 'request'
            JOIN capture_entity_contributions caller ON caller.interaction_id = p.interaction_id AND caller.role = 'caller'
            JOIN capture_entity_contributions target ON target.interaction_id = p.interaction_id AND target.role = 'target'
            WHERE p.source_id = %s AND p.trace_id = ANY(%s) AND p.evidence ? 'agent_message'
            """,
            (source, sorted(traces)),
        )
    } if groups else {}
    used = set(protected)
    for batch in groups.values():
        # Preserve an existing ID even when an earlier capture becomes eligible
        # later. On a split the oldest occurrence keeps the prior ID.
        route = next(
            (item.previous_route for item, _, _ in batch if item.previous_route and item.previous_route not in used),
            None,
        )
        if route is None:
            choices = (native_id("agent-message-route", batch[0][0].occurrence_id, str(n)) for n in count())
            route = next(choice for choice in choices if choice not in previous and choice not in used)
        used.add(route)
        moved = [item.occurrence_id for item, _, _ in batch if item.previous_route != route]
        if moved:
            tx.execute(
                "UPDATE capture_agent_messages SET route_id = %s WHERE occurrence_id = ANY(%s)", (route, moved),
            )
        _write_route(tx, route, batch, states)
    withdrawn = []
    for route in sorted(previous - used):
        for stage in ("inner", "outer"):
            interaction = native_id("agent-message-interaction", route, stage)
            tx.execute(
                """
                UPDATE capture_publications
                SET revision = revision + 1, evidence = evidence || '{"withdrawn":true}'
                WHERE interaction_id = %s AND NOT (evidence ? 'withdrawn')
                """,
                (interaction,),
            )
            if publication.retract_native(tx, interaction):
                withdrawn.append(interaction)
    return withdrawn
