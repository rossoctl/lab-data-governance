"""Prepare and fence native LLM publication from an exact exchange's evidence."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import urlsplit
from uuid import UUID

from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.processors.interactions.procedure import _canonical_bytes, _hash_payload
from data_governance.processors.native_publication import lock_publication

from .native_identity import lock_exchange, native_id, natural_key


MAPPING_VERSION = "llm-native-1"
_EXCHANGE_FILTER = "(source_id, instance_id, exchange_id) = (%s, %s, %s)"
_LEG_CONTENT_KIND = {"request": "llm_chat_prompt", "response": "llm_completion"}
_BINARY_REFERENCE_FIELDS = {"input_audio", "file_data", "data"}
_INTERPRETATION_ITEM_FIELDS = {"id", "order", "source", "provenance", "disposition", "match", "availability", "status"}


@dataclass(frozen=True)
class Phase:
    capture_id: UUID
    phase: str
    phase_id: str
    input_revision: int
    raw_available: bool
    body_bytes: int
    created_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    envelope_fingerprint: str
    work_ending: str | None
    interpretation_fingerprint: bytes | None
    metadata: dict | None = field(compare=False)
    content: bytes | None = field(compare=False)


@dataclass(frozen=True)
class Snapshot:
    exchange: tuple[str, str, str]
    phases: tuple[Phase, ...]
    head: tuple[str, int] | None

    @property
    def interaction_id(self) -> str:
        return native_id("llm-interaction", *self.exchange)


@dataclass(frozen=True)
class Participant:
    id: str
    key: str
    kind: str
    display_name: str
    evidence: dict


@dataclass(frozen=True)
class Projection:
    trace_id: str
    caller: Participant
    target: Participant
    evidence: dict
    payloads: dict[str, tuple[str, bytes]]


def snapshot(tx: db.Transaction, exchange: tuple[str, str, str], *, with_content: bool) -> Snapshot:
    rows = tx.fetch_all(
        f"""
        SELECT i.capture_id, i.phase, i.phase_id, i.input_revision, i.raw_available,
               i.body_bytes, i.created_at, i.completed_at, i.cancelled_at, i.envelope_fingerprint,
               w.ending, c.fingerprint, CASE WHEN %s THEN i.metadata END, CASE WHEN %s THEN c.content END
        FROM capture_inputs i
        LEFT JOIN capture_work w USING (capture_id, input_revision)
        LEFT JOIN capture_interpretations c USING (capture_id, input_revision)
        WHERE {_EXCHANGE_FILTER} ORDER BY i.phase
        """,
        (with_content, with_content, *exchange),
    )
    head = tx.fetch_one(
        f"SELECT trace_id, revision FROM capture_publications WHERE {_EXCHANGE_FILTER}", exchange,
    )
    return Snapshot(exchange, tuple(Phase(*row) for row in rows), head)


def fence(tx: db.Transaction, prepared: Snapshot, trace_id: str) -> bool:
    contexts = [trace_id]
    if prepared.head:
        contexts.append(prepared.head[0])
    lock_publication(tx, contexts)
    lock_exchange(tx, *prepared.exchange)
    tx.execute(
        f"SELECT 1 FROM capture_inputs WHERE {_EXCHANGE_FILTER} ORDER BY phase FOR UPDATE",
        prepared.exchange,
    )
    # Every writer of an interpretation locks its capture before the work row.
    # The exchange lock also fences a concurrent Create for a phase that was absent.
    return snapshot(tx, prepared.exchange, with_content=False) == prepared


def _endpoint(url: str) -> dict | None:
    if not url:
        return None
    parts = urlsplit(url)
    return {
        "scheme": parts.scheme,
        "host": parts.hostname,
        "port": parts.port if parts.port is not None else {"https": 443, "http": 80}[parts.scheme],
        "path": parts.path or "/",
    }


def _participant(kind: str, name: str, evidence: dict, *key: str) -> Participant:
    return Participant(native_id(*key), natural_key(*key), kind, name, evidence)


def _payload_item(item: dict) -> tuple[dict | None, int]:
    if item.get("disposition") == "unsupported":
        return None, 0
    selected = {
        key: value for key, value in item.items()
        if key not in _INTERPRETATION_ITEM_FIELDS and key != "content"
    }
    if item.get("kind") == "tool_call":
        selected["input"] = {field: item["input"][field] for field in ("format", "literal", "value")}
    if item.get("kind") == "tool_output":
        selected["output"] = {field: item["output"][field] for field in ("format", "literal", "value")}
    if not _jsonb_text(selected):
        return None, 1
    if "content" not in item:
        return selected, 0
    selected["content"] = []
    omissions = 0
    for part in item["content"]:
        if part.get("disposition") == "unsupported":
            continue
        value = {key: val for key, val in part.items() if key not in {"source", "disposition"}}
        if part.get("kind") == "opaque":
            value.pop("value", None)
            if "reference" in value:
                value["reference"] = {
                    key: val for key, val in value["reference"].items()
                    if key not in _BINARY_REFERENCE_FIELDS
                    and not (key.endswith("_url") and isinstance(val, str) and val[:5].lower() == "data:")
                }
        if _jsonb_text(value):
            selected["content"].append(value)
        else:
            omissions += 1
    return (selected if selected["content"] else None), omissions


def _jsonb_text(value: object) -> bool:
    if isinstance(value, str):
        return "\x00" not in value and all(not 0xD800 <= ord(char) <= 0xDFFF for char in value)
    if isinstance(value, dict):
        return all(_jsonb_text(k) and _jsonb_text(v) for k, v in value.items())
    if isinstance(value, list):
        return all(_jsonb_text(v) for v in value)
    return True


def _payload(view: dict) -> tuple[bytes | None, str | None, int]:
    value = {}
    omissions = 0
    for section in ("context", "items", "tools"):
        selected = []
        for item in view[section]:
            mapped, rejected = _payload_item(item)
            omissions += rejected
            if mapped is not None:
                selected.append(mapped)
        if selected:
            value[section] = selected
    if not value:
        reason = "native_json_unrepresentable" if omissions else "no_meaningful_selected_content"
        return None, reason, omissions
    return _canonical_bytes(value), None, omissions


def _reported_source(phase: Phase, pointer: str) -> dict:
    return {
        "capture_id": phase.capture_id.hex, "input_revision": phase.input_revision,
        "carrier": "capture_envelope", "json_pointer": pointer,
    }


def _phase_evidence(phase: Phase, view: dict | None, reason: str | None, omissions: int) -> dict:
    metadata = phase.metadata or {}
    return {
        "capture_id": phase.capture_id.hex,
        "reported_phase_id": phase.phase_id,
        "input_revision": phase.input_revision,
        "raw_availability": "retained" if phase.raw_available else "removed",
        "body_bytes": phase.body_bytes,
        "observed_at": phase.created_at.isoformat(),
        "eof_observed_at": phase.completed_at.isoformat() if phase.phase == "response" and phase.completed_at else None,
        "cancellation_observed_at": phase.cancelled_at.isoformat() if phase.cancelled_at else None,
        "observation_clock": "dg_capture",
        "ending": phase.work_ending or "open",
        "transport_complete": phase.completed_at is not None,
        "projection": (
            "available" if reason is None else
            "pending" if reason in {"awaiting_interpretation", "capture_open"} else "unavailable"
        ),
        "projection_reason": reason,
        "native_json_omissions": omissions,
        "interpretation": {
            key: view[key] for key in ("status", "schema_version", "parser_version", "mapping_version", "coverage")
        } if view else None,
        "http": {
            field: {"value": metadata[field], "source": _reported_source(phase, "/" + field)}
            for field in ("url", "method", "status_code", "content_type")
            if metadata.get(field)
        },
        "provider_status": (
            {"value": view["provider"]["status"], "source": view["provider"]["sources"].get("status")}
            if view and view["provider"]["status"] != "unknown" else None
        ),
    }


def prepare(prepared: Snapshot, capture_id: UUID, result: dict) -> Projection:
    source, instance, _ = prepared.exchange
    phases = {phase.phase: phase for phase in prepared.phases}
    views = {
        phase: result if record.capture_id == capture_id else json.loads(record.content) if record.content else None
        for phase, record in phases.items()
    }
    request_view = views.get("request") or {}
    identity = request_view.get("reported_identity", {})
    session, thread = identity.get("session_id"), identity.get("thread_id")
    trace_id = native_id("session", source, session) if session else native_id("instance", source, instance)
    if session and thread:
        identity_claims = [
            {"field": claim["field"], "source": claim["source"]}
            for claim in request_view.get("reported_metadata", [])
            if claim["field"] in identity and claim.get("literal") == identity[claim["field"]]
        ]
        caller = _participant(
            "agent", identity.get("agent_name") or thread,
            {"assurance": "reported", "identity": identity, "claims": identity_claims},
            "agent", source, session, thread,
        )
    else:
        caller = _participant("agent", "Unknown agent", {"assurance": "unknown"}, "unknown", source, instance, "agent")

    endpoint = None
    endpoint_source = None
    for phase in ("request", "response"):
        if phase in phases and (endpoint := _endpoint((phases[phase].metadata or {}).get("url", ""))):
            endpoint_source = _reported_source(phases[phase], "/url")
            break
    model_claims = {phase: (views.get(phase) or {}).get("model_claims", []) for phase in ("request", "response")}
    effective = (model_claims["response"] or model_claims["request"] or [None])[0]
    if endpoint and effective:
        model = effective["value"]
        target = _participant(
            "llm", model,
            {"assurance": "reported", "endpoint": endpoint, "endpoint_source": endpoint_source, "model": effective},
            "llm", source, endpoint["scheme"], endpoint["host"], str(endpoint["port"]), endpoint["path"], model,
        )
    else:
        target = _participant("llm", "Unknown LLM", {"assurance": "unknown"}, "unknown", source, instance, "llm")

    payloads = {}
    evidence = {
        "mapping_version": MAPPING_VERSION,
        "phases": {},
        "model_claims": model_claims,
        "effective_model": effective,
        "endpoint": {"value": endpoint, "source": endpoint_source} if endpoint else None,
        "reported_identity": identity,
        "occurrence": "unknown",
        "provider_delivery": "unknown",
    }
    for phase, record in phases.items():
        view = views[phase]
        if not record.raw_available:
            payload, reason, omissions = None, "raw_removed", 0
        elif view and record.work_ending:
            payload, reason, omissions = _payload(view)
        else:
            payload, omissions = None, 0
            reason = "awaiting_interpretation" if record.work_ending else "capture_open"
        if payload is not None:
            payloads[phase] = (_hash_payload(payload), payload)
        evidence["phases"][phase] = _phase_evidence(record, view, reason, omissions)
    return Projection(trace_id, caller, target, evidence, payloads)


def publish(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> None:
    interaction_id = prepared.interaction_id
    tx.execute(
        """
        INSERT INTO capture_publications (interaction_id, source_id, instance_id, exchange_id, trace_id, revision, evidence)
        VALUES (%s, %s, %s, %s, %s, 1, %s)
        ON CONFLICT (interaction_id) DO UPDATE SET
            trace_id = EXCLUDED.trace_id, revision = capture_publications.revision + 1, evidence = EXCLUDED.evidence
        """,
        (interaction_id, *prepared.exchange, projection.trace_id, Jsonb(projection.evidence)),
    )
    tx.execute("DELETE FROM capture_entity_contributions WHERE interaction_id = %s", (interaction_id,))
    if not projection.payloads:
        tx.execute("DELETE FROM interaction_legs WHERE interaction_id = %s", (interaction_id,))
        tx.execute("DELETE FROM interactions WHERE id = %s", (interaction_id,))
        return

    for role, participant in (("caller", projection.caller), ("target", projection.target)):
        tx.execute(
            """
            INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq)
            VALUES (%s, %s, %s, %s, %s, 0)
            ON CONFLICT (id) DO NOTHING
            """,
            (participant.id, participant.kind, participant.key, participant.display_name, prepared.exchange[0]),
        )
        tx.execute(
            """
            INSERT INTO capture_entity_contributions (interaction_id, entity_id, role, evidence)
            VALUES (%s, %s, %s, %s)
            """,
            (interaction_id, participant.id, role, Jsonb(participant.evidence)),
        )
    tx.execute(
        """
        INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary)
        VALUES (%s, %s, %s, %s, 'LLM exchange')
        ON CONFLICT (id) DO UPDATE SET
            trace_id = EXCLUDED.trace_id, caller_entity_id = EXCLUDED.caller_entity_id,
            callee_entity_id = EXCLUDED.callee_entity_id
        """,
        (interaction_id, projection.trace_id, projection.caller.id, projection.target.id),
    )
    for phase in ("request", "response"):
        payload = projection.payloads.get(phase)
        if payload is None:
            tx.execute(
                "DELETE FROM interaction_legs WHERE interaction_id = %s AND leg_type = %s",
                (interaction_id, phase),
            )
            continue
        payload_hash, canonical = payload
        tx.execute(
            """
            INSERT INTO interaction_payloads (content_hash, content, byte_size)
            VALUES (%s, %s::jsonb, %s) ON CONFLICT (content_hash) DO NOTHING
            """,
            (payload_hash, canonical.decode("ascii"), len(canonical)),
        )
        phase_evidence = projection.evidence["phases"][phase]
        provider_status = (phase_evidence["provider_status"] or {}).get("value")
        error = True if provider_status == "failed" else False if provider_status == "completed" else None
        tx.execute(
            """
            INSERT INTO interaction_legs (interaction_id, leg_type, payload_hash, content_kind, error)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (interaction_id, leg_type) DO UPDATE SET
                payload_hash = EXCLUDED.payload_hash, content_kind = EXCLUDED.content_kind, error = EXCLUDED.error
            """,
            (interaction_id, phase, payload_hash, _LEG_CONTENT_KIND[phase], error),
        )

    # Source-only changes can affect downstream analysis even if the native
    # participants, group and payload hashes all compare equal.
    tx.execute(
        """
        SELECT dg_queue_lineage_trace(%s), dg_queue_label_trace(%s),
               dg_queue_interaction_risk(%s), dg_queue_trace_risk(%s)
        """,
        (projection.trace_id, projection.trace_id, interaction_id, projection.trace_id),
    )
