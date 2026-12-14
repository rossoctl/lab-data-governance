"""Prepare and fence native publication from an exact exchange's evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlsplit
from uuid import UUID

from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.json_numbers import canonical_bytes as _canonical_bytes, dumps as dump_json, loads as load_json
from data_governance.processors.interactions.procedure import _hash_payload
from data_governance.processors.native_publication import lock_publication

from . import agent_messages, tool_reports
from .content_view import item_id
from .location import location_for
from .native_identity import ExchangeIdentity, lock_exchange, native_id, natural_key


MAPPING_VERSION = "capture-native-6"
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
    exchange: ExchangeIdentity
    phases: tuple[Phase, ...]
    head: tuple[str, int] | None
    retracted: bool
    retained_declarations: tuple[dict, ...] = field(default=(), compare=False)

    @property
    def interaction_id(self) -> str:
        return self.exchange.interaction_id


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
    declarations: tuple[ToolDeclaration, ...]
    proposals: tuple[ToolProposal, ...]
    tool_reports: tuple[tool_reports.ReportBatch, ...]
    agent_messages: tuple[agent_messages.Occurrence, ...]


@dataclass(frozen=True)
class ToolDeclaration:
    tool: Participant | None
    evidence: dict


@dataclass(frozen=True)
class ToolProposal:
    id: str
    target: Participant
    evidence: dict
    payload: tuple[str, bytes] | None


def snapshot(tx: db.Transaction, exchange: ExchangeIdentity, *, with_content: bool) -> Snapshot:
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
        (with_content, with_content, *exchange.parts()),
    )
    head = tx.fetch_one(
        f"""SELECT trace_id, revision, COALESCE(evidence ->> 'retracted' = 'withdrawn', false)
            FROM capture_publications WHERE kind = 'llm' AND {_EXCHANGE_FILTER}""",
        exchange.parts(),
    )
    phases = tuple(Phase(*row) for row in rows)
    declarations = ()
    if with_content and any(phase.phase == "request" and not phase.raw_available for phase in phases):
        declarations = tuple(evidence for (evidence,) in tx.fetch_all(
            """
            SELECT evidence FROM capture_tool_declarations
            WHERE publication_id = %s AND entity_id IS NOT NULL ORDER BY ordinal
            """,
            (exchange.interaction_id,),
        ))
    return Snapshot(exchange, phases, head[:2] if head else None, bool(head and head[2]), declarations)


def fence(tx: db.Transaction, prepared: Snapshot, trace_id: str) -> bool:
    contexts = [trace_id]
    if prepared.head:
        contexts.append(prepared.head[0])
    lock_publication(tx, contexts)
    lock_exchange(tx, prepared.exchange)
    tx.execute(
        f"SELECT 1 FROM capture_inputs WHERE {_EXCHANGE_FILTER} ORDER BY phase FOR UPDATE",
        prepared.exchange.parts(),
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
        if key not in _INTERPRETATION_ITEM_FIELDS
        and key not in {"content", "timestamps", "claim_sources", "content_complete"}
    }
    if item.get("kind") == "tool_call":
        selected["input"] = {field: item["input"][field] for field in ("format", "literal", "value")}
    if item.get("kind") == "tool_output":
        selected["output"] = {field: item["output"][field] for field in ("format", "literal", "value")}
        if error := item.get("tool_error"):
            selected["tool_error"] = error["value"]
    if not _jsonb_representable(selected):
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
        if _jsonb_representable(value):
            selected["content"].append(value)
        else:
            omissions += 1
    return (selected if selected["content"] else None), omissions


def _jsonb_representable(value: object) -> bool:
    if isinstance(value, Decimal):
        # PostgreSQL jsonb uses numeric, which bounds integer and fractional digits.
        return value.adjusted() < 131072 and value.as_tuple().exponent >= -16383
    if isinstance(value, str):
        return "\x00" not in value and all(not 0xD800 <= ord(char) <= 0xDFFF for char in value)
    if isinstance(value, dict):
        return all(_jsonb_representable(k) and _jsonb_representable(v) for k, v in value.items())
    if isinstance(value, list):
        return all(_jsonb_representable(v) for v in value)
    return True


def _native_timestamps(claims: list[dict]) -> list[dict]:
    return [
        claim if _jsonb_representable(claim["value"])
        else claim | {"value": None, "availability": "native_json_unrepresentable"}
        for claim in claims
    ]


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
            key: view[key] for key in ("status", "schema_version", "parser_version", "mapping_version", "coverage") if key in view
        } if view else None,
        "http": {
            field: {"value": metadata[field], "source": _reported_source(phase, "/" + field)}
            for field in ("url", "method", "status_code", "content_type")
            if metadata.get(field)
        },
        "supplied_timestamps": _native_timestamps(view["provider"].get("timestamps", [])) if view else [],
        "provider_status": (
            {"value": view["provider"]["status"], "source": view["provider"]["sources"].get("status")}
            if view and view["provider"].get("status", "unknown") != "unknown" else None
        ),
    }



def _tool_identity(value: dict) -> tuple[str, str] | None:
    name, namespace = value.get("name"), value.get("namespace")
    if not name or not name.strip() or value.get("namespace_unusable"):
        return None
    return namespace or "", name


def _tool_participant(source: str, namespace: str, name: str) -> Participant:
    return _participant(
        "tool", name, {"assurance": "reported", "namespace": namespace or None, "name": name},
        "tool", source, namespace, name,
    )


def _item_evidence(view: dict, item: dict, leg: str | None) -> dict:
    return {
        "source": item["source"] | {"carrier": "body"},
        "body_bytes": view["source"]["body_bytes"],
        "raw_availability": view["source"]["raw_availability"],
        "parser_version": view["parser_version"],
        "item_path": f"{leg}/content/items/{item_id(item['id'])}" if leg else None,
    }


def _declarations(source: str, caller: Participant, view: dict, leg: str | None) -> tuple[ToolDeclaration, ...]:
    declarations = []
    for ordinal, definition in enumerate(view["tools"]):
        identity = _tool_identity(definition)
        kind = definition.get("type")
        tool = _tool_participant(source, *identity) if identity and kind in {"function", "custom"} else None
        fields = {
            field: definition[field] for field in (
                "type", "name", "namespace", "description", "input_schema", "custom_format", "strict",
            ) if field in definition
        }
        declarations.append(ToolDeclaration(tool, {
            **_item_evidence(view, definition, leg),
            "ordinal": ordinal,
            "type": kind,
            "name": definition.get("name"),
            "namespace": definition.get("namespace"),
            "requester_id": caller.id,
            "definition_version": _hash_payload(_canonical_bytes(fields)),
            "disposition": definition["disposition"],
        }))
    return tuple(declarations)


def _proposal_target(
    source: str, instance: str, tool: dict, visible_namespaces: dict[str, set[str]],
) -> Participant:
    identity = _tool_identity(tool)
    if identity is not None:
        namespace, name = identity
        candidates = visible_namespaces.get(name, set())
        if namespace or "" in candidates or len(candidates) < 2:
            return _tool_participant(source, namespace, name)
        evidence = {"assurance": "unknown", "reason": "ambiguous_namespace", "candidate_namespaces": sorted(candidates)}
    else:
        evidence = {"assurance": "unknown", "reason": "unusable_name_or_namespace"}
    return _participant("tool", "Unknown tool", evidence, "unknown", source, instance, "tool")


def _proposals(
    source: str, instance: str, view: dict, record: Phase,
    declarations: tuple[ToolDeclaration, ...], leg: str | None,
) -> tuple[ToolProposal, ...]:
    visible_namespaces: dict[str, set[str]] = {}
    for declaration in declarations:
        if declaration.tool:
            identity = declaration.tool.evidence
            visible_namespaces.setdefault(identity["name"], set()).add(identity["namespace"] or "")

    proposals = []
    for item in view["items"]:
        if item["kind"] != "tool_call" or item["provenance"] != "proposed":
            continue
        item_input = item["input"]
        selected = {field: item_input[field] for field in ("format", "literal", "value")}
        availability = item_input.get("availability", "supplied" if item_input["literal"] is not None else "unavailable")
        payload = None
        if availability == "supplied":
            if _jsonb_representable(selected):
                canonical = _canonical_bytes(selected)
                payload = (_hash_payload(canonical), canonical)
            else:
                availability = "native_json_unrepresentable"
        proposal = _item_evidence(view, item, leg) | {
            "capture_phase": "response",
            "order": item["order"],
            "call_id": item["call_id"],
            "provider_item_id": item["provider_item_id"],
            "provider_response_id": view["provider"].get("response_id"),
            "reported_tool": item["tool"],
            "input_status": item_input["status"],
            "input_source": item_input.get("source"),
            "input_availability": availability,
            "timing": {
                "observation": {
                    "clock": "dg_capture", "observed_at": record.created_at.isoformat(),
                    "eof_observed_at": record.completed_at.isoformat() if record.completed_at else None,
                    "cancellation_observed_at": record.cancelled_at.isoformat() if record.cancelled_at else None,
                },
                "supplied": _native_timestamps(item.get("timestamps", [])),
                "response_supplied": _native_timestamps(view["provider"].get("timestamps", [])),
            },
        }
        # A filtered or partial interpretation can compact the synthetic output
        # array. Prefer the captured output slot when the stream supplies it.
        output_index = item["source"].get("output_index")
        occurrence = f"sse:output-index:{output_index}" if output_index is not None else item["id"]
        proposals.append(ToolProposal(
            native_id("tool-proposal", source, record.capture_id.hex, occurrence),
            _proposal_target(source, instance, item["tool"], visible_namespaces),
            proposal,
            payload,
        ))
    return tuple(proposals)


def prepare(prepared: Snapshot, capture_id: UUID, result: dict) -> Projection:
    source = prepared.exchange.source_id
    instance = prepared.exchange.instance_id
    phases = {phase.phase: phase for phase in prepared.phases}
    views = {
        phase: result if record.capture_id == capture_id else load_json(record.content) if record.content else None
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
    effective = next((claim for phase in ("response", "request")
                      for claim in model_claims[phase] if claim["value"].strip()), None)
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
    location = location_for(*prepared.exchange.parts(), session, thread)
    declarations = ()
    if request_view and phases["request"].raw_available and phases["request"].work_ending:
        declarations = _declarations(source, caller, request_view, location.leg(source, "request") if location else None)
    elif prepared.retained_declarations:
        declarations = tuple(
            ToolDeclaration(_tool_participant(source, evidence.get("namespace") or "", evidence["name"]), evidence)
            for evidence in prepared.retained_declarations
        )
    proposals = ()
    response = phases.get("response")
    if response and views["response"] and response.raw_available and response.work_ending:
        proposals = _proposals(
            source, instance, views["response"], response, declarations, location.leg(source, "response") if location else None,
        )
    messages = tuple(
        item
        for phase, record in phases.items()
        if views[phase] and record.raw_available and record.work_ending
        for item in agent_messages.prepare(views[phase], record)
    )
    reports = tuple(
        tool_reports.capture_reports(
            source, instance, trace_id, caller, views[phase], record,
            location.leg(source, phase) if location else None,
        )
        for phase, record in phases.items() if record.raw_available and record.work_ending and views[phase]
    )
    evidence["has_tool_activity"] = bool(declarations or proposals or messages or any(batch.reports for batch in reports))
    return Projection(trace_id, caller, target, evidence, payloads, declarations, proposals, reports, messages)


def _publish_participant(tx: db.Transaction, source: str, participant: Participant) -> None:
    tx.execute(
        """
        INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq)
        VALUES (%s, %s, %s, %s, %s, 0)
        ON CONFLICT (id) DO NOTHING
        """,
        (participant.id, participant.kind, participant.key, participant.display_name, source),
    )


def _publish_declarations(
    tx: db.Transaction, source: str, publication_id: str, projection: Projection,
) -> None:
    tx.execute("DELETE FROM capture_tool_declarations WHERE publication_id = %s", (publication_id,))
    if projection.declarations:
        _publish_participant(tx, source, projection.caller)
    tools = {item.tool.id: item.tool for item in projection.declarations if item.tool}
    for tool in tools.values():
        _publish_participant(tx, source, tool)
    tx.execute_many(
        """
        INSERT INTO capture_tool_declarations (publication_id, ordinal, entity_id, evidence)
        VALUES (%s, %s, %s, %s)
        """,
        (
            (publication_id, item.evidence["ordinal"], item.tool.id if item.tool else None, Jsonb(item.evidence))
            for item in projection.declarations
        ),
    )


def write_publication(
    tx: db.Transaction, exchange: ExchangeIdentity, interaction_id: str, trace_id: str, evidence: dict,
    *, kind: str = "llm", owner_interaction_id: str | None = None,
) -> None:
    tx.execute(
        """
        INSERT INTO capture_publications (
            interaction_id, source_id, instance_id, exchange_id, trace_id, revision,
            evidence, kind, owner_interaction_id
        )
        VALUES (%s, %s, %s, %s, %s, 1, %s, %s, %s)
        ON CONFLICT (interaction_id) DO UPDATE SET
            trace_id = EXCLUDED.trace_id, revision = capture_publications.revision + 1, evidence = EXCLUDED.evidence,
            owner_interaction_id = EXCLUDED.owner_interaction_id, instance_id = EXCLUDED.instance_id,
            exchange_id = EXCLUDED.exchange_id
        """,
        (interaction_id, *exchange.parts(), trace_id, Jsonb(evidence, dumps=dump_json), kind, owner_interaction_id),
    )


def write_interaction(
    tx: db.Transaction, source: str, interaction_id: str, trace_id: str,
    caller: Participant, target: Participant, summary: str, *, parent: str | None = None,
) -> None:
    for role, participant in (("caller", caller), ("target", target)):
        _publish_participant(tx, source, participant)
        tx.execute(
            """
            INSERT INTO capture_entity_contributions (interaction_id, entity_id, role, evidence)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (interaction_id, role) DO UPDATE SET
                entity_id = EXCLUDED.entity_id, evidence = EXCLUDED.evidence
            """,
            (interaction_id, participant.id, role, Jsonb(participant.evidence)),
        )
    tx.execute(
        """
        INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary, parent_interaction_id)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO UPDATE SET
            trace_id = EXCLUDED.trace_id, caller_entity_id = EXCLUDED.caller_entity_id,
            callee_entity_id = EXCLUDED.callee_entity_id, summary = EXCLUDED.summary,
            parent_interaction_id = EXCLUDED.parent_interaction_id
        """,
        (interaction_id, trace_id, caller.id, target.id, summary, parent),
    )


def remove_leg(tx: db.Transaction, interaction_id: str, phase: str) -> bool:
    return tx.fetch_one(
        "DELETE FROM interaction_legs WHERE interaction_id = %s AND leg_type = %s RETURNING 1",
        (interaction_id, phase),
    ) is not None


def write_leg(
    tx: db.Transaction, interaction_id: str, phase: str, content_kind: str,
    payload: tuple[str, bytes] | None, *, error: bool | None = None,
) -> None:
    if payload is None:
        remove_leg(tx, interaction_id, phase)
        return
    payload_hash, canonical = payload
    tx.execute(
        """
        INSERT INTO interaction_payloads (content_hash, content, byte_size)
        VALUES (%s, %s::jsonb, %s) ON CONFLICT (content_hash) DO NOTHING
        """,
        (payload_hash, canonical.decode("ascii"), len(canonical)),
    )
    tx.execute(
        """
        INSERT INTO interaction_legs (interaction_id, leg_type, payload_hash, content_kind, error)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (interaction_id, leg_type) DO UPDATE SET
            payload_hash = EXCLUDED.payload_hash, content_kind = EXCLUDED.content_kind, error = EXCLUDED.error
        """,
        (interaction_id, phase, payload_hash, content_kind, error),
    )


def refresh_analysis(tx: db.Transaction, trace_id: str, interaction_id: str) -> None:
    # Source-only changes can affect analysis when native rows compare equal.
    tx.execute(
        """
        SELECT dg_queue_lineage_trace(%s), dg_queue_label_trace(%s),
               dg_queue_interaction_risk(%s), dg_queue_trace_risk(%s)
        """,
        (trace_id, trace_id, interaction_id, trace_id),
    )


def retract_native(tx: db.Transaction, interaction_id: str) -> bool:
    tx.execute("DELETE FROM capture_entity_contributions WHERE interaction_id = %s", (interaction_id,))
    # A surviving Source child loses only its link to the withdrawn parent.
    tx.execute(
        """
        UPDATE interactions i SET parent_interaction_id = NULL
        FROM interactions parent
        JOIN capture_publications owner ON owner.interaction_id = parent.id
        JOIN capture_publications child USING (source_id)
        WHERE parent.id = %s AND i.id = child.interaction_id
          AND i.trace_id = parent.trace_id AND i.parent_interaction_id = parent.id
        """,
        (interaction_id,),
    )
    tx.execute("DELETE FROM interaction_legs WHERE interaction_id = %s", (interaction_id,))
    return tx.fetch_one("DELETE FROM interactions WHERE id = %s RETURNING 1", (interaction_id,)) is not None


def _publish_proposals(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> None:
    owner = prepared.interaction_id
    retained = [proposal.id for proposal in projection.proposals]
    if any(phase.phase == "response" and not phase.raw_available for phase in prepared.phases):
        return
    retracted = tx.fetch_all(
        """
        SELECT interaction_id FROM capture_publications
        WHERE owner_interaction_id = %s AND kind = 'tool' AND NOT (evidence ? 'withdrawn')
          AND evidence ->> 'provenance' = 'proposed' AND NOT (interaction_id = ANY(%s::text[]))
        """,
        (owner, retained),
    )
    for (interaction_id,) in retracted:
        tx.execute(
            """
            UPDATE capture_publications SET revision = revision + 1,
                evidence = evidence || '{"withdrawn":true}'
            WHERE interaction_id = %s
            """,
            (interaction_id,),
        )
        retract_native(tx, interaction_id)
    for proposal in projection.proposals:
        call_id = proposal.evidence["call_id"]
        write_publication(tx, prepared.exchange, proposal.id, projection.trace_id, {
            "mapping_version": MAPPING_VERSION,
            "provenance": "proposed",
            "proposal": proposal.evidence | {
                "reported_call_id": call_id, "original_caller_entity_id": projection.caller.id,
                "reporter_entity_id": projection.caller.id,
            },
            "lookup_key": tool_reports.lookup_key(projection.trace_id, call_id) if call_id else None,
            "proposal_payload_hash": proposal.payload[0] if proposal.payload else None,
            "execution": "unknown",
            "delivery": "unknown",
            "tool_verdict": "unknown",
            "duration_seconds": None,
        }, kind="tool", owner_interaction_id=owner)
        write_interaction(
            tx, prepared.exchange.source_id, proposal.id, projection.trace_id,
            projection.caller, proposal.target, "Tool proposal",
        )
        write_leg(tx, proposal.id, "request", "tool_call_arguments", proposal.payload)
        refresh_analysis(tx, projection.trace_id, proposal.id)


def publish(tx: db.Transaction, prepared: Snapshot, projection: Projection) -> None:
    interaction_id = prepared.interaction_id
    source = prepared.exchange.source_id
    evidence = projection.evidence
    removed = [phase.phase for phase in prepared.phases if not phase.raw_available]
    retained_legs = []
    if removed:
        old = tx.fetch_one("SELECT evidence::text FROM capture_publications WHERE interaction_id = %s", (interaction_id,))
        if old:
            previous = load_json(old[0])
            for phase in removed:
                facts = evidence["phases"][phase]
                if prior := previous.get("phases", {}).get(phase):
                    evidence["phases"][phase] = prior | {
                        "raw_availability": "removed",
                        "cancellation_observed_at": facts["cancellation_observed_at"],
                    }
            evidence["has_tool_activity"] |= previous.get("has_tool_activity", False)
        retained_legs = tx.fetch_all(
            """
            SELECT leg_type FROM interaction_legs
            WHERE interaction_id = %s AND leg_type::text = ANY(%s)
            """,
            (interaction_id, removed),
        )
    write_publication(tx, prepared.exchange, interaction_id, projection.trace_id, evidence)
    if "request" not in removed:
        _publish_declarations(tx, source, interaction_id, projection)
    if projection.payloads or retained_legs:
        write_interaction(tx, source, interaction_id, projection.trace_id, projection.caller, projection.target,
                          "LLM exchange")
        for phase in ("request", "response"):
            if phase in removed:
                continue
            payload = projection.payloads.get(phase)
            if payload is None:
                remove_leg(tx, interaction_id, phase)
                continue
            phase_evidence = projection.evidence["phases"][phase]
            provider_status = (phase_evidence["provider_status"] or {}).get("value")
            error = True if provider_status == "failed" else False if provider_status == "completed" else None
            write_leg(tx, interaction_id, phase, _LEG_CONTENT_KIND[phase], payload, error=error)
        refresh_analysis(tx, projection.trace_id, interaction_id)
    else:
        retract_native(tx, interaction_id)
    previous_origins = tool_reports.origin_keys(tx, interaction_id)
    tool_reports.retain_published_variants(tx, previous_origins)
    _publish_proposals(tx, prepared, projection)
    tool_reports.publish(tx, prepared, projection, previous_origins)
    agent_messages.publish(tx, prepared, projection)
