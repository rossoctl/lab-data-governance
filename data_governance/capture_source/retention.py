"""Explicit cleanup of one Cortex exchange selected by capture incarnation."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

from data_governance import db, json_numbers
from data_governance.processors.leg_ready import driver as readiness
from data_governance.processors.native_publication import lock_publication
from data_governance.processors.risk.trace_trigger import driver as trace_risk
from data_governance.risk.config import inherited_labels_mode

from . import observations, store
from .interpretation import reported_identity_conflicts
from .native_identity import ExchangeIdentity, lock_exchange
from .protocol import MAX_DECISION_WAIT_SECONDS, CaptureError

# Cortex can follow its decision wait with a two-second detached Cancel.
_CANCEL_GRACE_SECONDS = 2
_CONTROL_GRACE_SECONDS = MAX_DECISION_WAIT_SECONDS + _CANCEL_GRACE_SECONDS

_RELATED = """
    WITH related AS (
        SELECT interaction_id, trace_id
        FROM capture_publications
        WHERE interaction_id = %(owner)s OR owner_interaction_id = %(owner)s
        UNION
        SELECT p.interaction_id, p.trace_id
        FROM capture_tool_reports r JOIN capture_publications p
            ON p.interaction_id IN (r.interaction_id, r.reference_id)
        WHERE r.owner_interaction_id = %(owner)s AND r.active
        UNION
        SELECT p.interaction_id, p.trace_id
        FROM capture_agent_messages m JOIN capture_publications p
            ON p.evidence #>> '{agent_message,route_id}' = m.route_id
        WHERE m.owner_interaction_id = %(owner)s
    ), traces AS (SELECT DISTINCT trace_id FROM related)
"""


@dataclass(frozen=True)
class _Phase:
    capture_id: UUID
    raw_available: bool
    phase: str
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    decision_timeout_ms: int | None
    processed_at: datetime | None

    @property
    def ended_at(self) -> datetime | None:
        return self.completed_at or self.cancelled_at


def _analysis_pending(tx: db.Transaction, owner: str) -> bool:
    return tx.fetch_one(
        _RELATED + """
        SELECT EXISTS (
            SELECT 1 FROM related r
            JOIN interaction_legs l USING (interaction_id)
            LEFT JOIN interaction_payloads b ON b.content_hash = l.payload_hash
            LEFT JOIN payload_classifications c ON c.content_hash = l.payload_hash
            LEFT JOIN payload_classification_failures f ON f.content_hash = l.payload_hash
            LEFT JOIN payload_classification_attempts a
                ON (a.content_hash, a.payload_seq) = (b.content_hash, b.seq) AND a.current
            WHERE l.seq > %(ready_cursor)s OR a.state IN ('queued', 'running')
                OR (b.content_hash IS NOT NULL AND c.content_hash IS NULL AND f.content_hash IS NULL)
            UNION ALL
            SELECT 1 FROM risk_recompute_requests q JOIN related USING (interaction_id)
            WHERE q.base_recompute OR (%(labels_on)s AND q.labels_pending)
            UNION ALL
            SELECT 1 FROM data_lineage_dirty_traces JOIN traces USING (trace_id)
            UNION ALL
            SELECT 1 FROM label_lineage_dirty_traces JOIN traces USING (trace_id)
            UNION ALL
            SELECT 1 FROM trace_risk_recompute_requests JOIN traces USING (trace_id)
            UNION ALL
            SELECT 1 FROM interaction_risk_records r JOIN related USING (interaction_id)
            WHERE r.seq > %(trace_cursor)s
        )
        """,
        {
            "owner": owner, "ready_cursor": readiness.read_cursor(tx),
            "trace_cursor": trace_risk.read_cursor(tx), "labels_on": inherited_labels_mode() != "off",
        },
    )[0]


def _metadata_referenced(tx: db.Transaction, owner: str) -> bool:
    return tx.fetch_one(
        _RELATED + """
        SELECT EXISTS (
            SELECT 1 FROM related WHERE interaction_id <> %(owner)s
            UNION ALL
            SELECT 1 FROM interactions WHERE id = %(owner)s OR parent_interaction_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_entity_contributions WHERE interaction_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_tool_declarations WHERE publication_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_tool_reports WHERE owner_interaction_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_tool_report_context WHERE owner_interaction_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_agent_messages m JOIN traces USING (trace_id)
            UNION ALL
            SELECT 1 FROM interaction_risk_records WHERE interaction_id = %(owner)s
            UNION ALL
            SELECT 1 FROM capture_publications WHERE interaction_id = %(owner)s AND evidence ? 'retracted'
        )
        """,
        {"owner": owner},
    )[0]


def _remove_body(tx: db.Transaction, owner: str, capture_id: UUID) -> None:
    interpretation = tx.fetch_one(
        """
        SELECT content, reported_context, encode(fingerprint, 'hex')
        FROM capture_interpretations WHERE capture_id = %s
        """,
        (capture_id,),
    )
    if interpretation:
        content, reported_context, fingerprint = interpretation
        view = json_numbers.loads(content) if content else {}
        # Keep compact metadata for late pairing and existing diagnostics.
        # Content reads use raw_available and never expose this as a view.
        compact = {key: view[key] for key in (
            "reported_identity", "reported_identity_state", "model_claims", "status", "schema_version",
            "parser_version", "mapping_version", "coverage",
        ) if key in view}
        compact["provider"] = {
            key: value for key, value in view.get("provider", {}).items()
            if key in {"status", "timestamps", "sources"}
        }
        identity = compact.get("reported_identity", {})
        claims = view.get("reported_metadata", [])
        conflicts = view.get("reported_identity_conflicts") or reported_identity_conflicts(claims)
        compact["reported_metadata"] = [
            {key: claim[key] for key in ("field", "source", "literal")}
            for claim in claims
            if claim["field"] in conflicts
            or (claim["field"] in identity and claim.get("literal") == identity[claim["field"]])
        ]
        compact["retained_content_fingerprint"] = fingerprint
        retained_context = reported_context or {
            "reported_identity": identity,
            "reported_identity_state": compact.get("reported_identity_state", {
                "state": "known" if {"session_id", "thread_id"} <= identity.keys() else "unknown",
                "ambiguous_fields": [],
            }),
        }
        if conflicts:
            compact["reported_identity_conflicts"] = conflicts
            compact["diagnostics"] = [
                diagnostic for diagnostic in view.get("diagnostics", [])
                if diagnostic["code"] == "conflicting_metadata_claim"
            ]
            retained_context["reported_identity_conflicts"] = conflicts
        tx.execute(
            """
            UPDATE capture_interpretations SET content = %s, reported_context = %s
            WHERE capture_id = %s
            """,
            (json_numbers.dumps(compact).encode("ascii"),
             Jsonb(retained_context), capture_id),
        )
    tx.execute("DELETE FROM capture_chunks WHERE capture_id = %s", (capture_id,))
    tx.execute("UPDATE capture_inputs SET raw_available = FALSE WHERE capture_id = %s", (capture_id,))
    # Tool reports store the normalized native contribution independently of Raw.
    tx.execute(
        """
        UPDATE capture_tool_reports
        SET evidence = evidence || '{"raw_availability":"removed"}'
        WHERE owner_interaction_id = %s AND evidence #>> '{source,capture_id}' = %s
        """,
        (owner, capture_id.hex),
    )
    tx.execute(
        """
        UPDATE capture_agent_messages
        SET content = NULL, evidence = evidence || '{"raw_availability":"removed"}'
        WHERE capture_id = %s
        """,
        (capture_id,),
    )
    tx.execute(
        """
        UPDATE capture_tool_declarations d
        SET evidence = d.evidence || '{"raw_availability":"removed"}'
        WHERE publication_id = %s AND evidence #>> '{source,capture_id}' = %s
        """,
        (owner, capture_id.hex),
    )
    # Availability is derived from the capture row on public evidence reads.
    # Keep native heads and analysis revisions stable.


def clean(source: str, capture_id: UUID, *, metadata: bool = False) -> dict:
    """Remove one phase body or release its unreferenced exchange metadata."""
    with db.transaction() as tx:
        lock_publication(tx, ())
        scope = tx.fetch_one(
            "SELECT instance_id, exchange_id FROM capture_inputs WHERE source_id = %s AND capture_id = %s",
            (source, capture_id),
        )
        if scope is None:
            raise CaptureError("capture_not_found", 404)
        instance_id, exchange_id = scope
        exchange = ExchangeIdentity(source_id=source, instance_id=instance_id, exchange_id=exchange_id)
        lock_exchange(tx, exchange)
        rows = tx.fetch_all(
            """
            SELECT i.capture_id, i.raw_available, i.phase, i.created_at, i.updated_at,
                   i.completed_at, i.cancelled_at, (i.metadata->>'decision_timeout_ms')::bigint,
                   w.completed_at
            FROM capture_inputs i LEFT JOIN capture_work w USING (capture_id, input_revision)
            WHERE (i.source_id, i.instance_id, i.exchange_id) = (%s, %s, %s)
            ORDER BY i.phase FOR UPDATE OF i
            """,
            exchange.parts(),
        )
        captures = [_Phase(*row) for row in rows]
        selected = next(capture for capture in captures if capture.capture_id == capture_id)
        if not metadata and not selected.raw_available:
            return {"captures": 0, "removal": "bodies"}
        if any(capture.ended_at is None for capture in captures):
            raise CaptureError("capture_active", 409)
        if any(capture.raw_available and capture.processed_at is None for capture in captures):
            raise CaptureError("processing_pending", 409)
        observed_at = observations.now(tx)
        if (len(captures) == 1 and selected.phase == "request" and selected.cancelled_at is None
                and observations.missing_deadline(selected.created_at) > observed_at):
            raise CaptureError("capture_active", 409)
        owner = exchange.interaction_id
        if _analysis_pending(tx, owner):
            raise CaptureError("processing_pending", 409)
        if metadata:
            for capture in captures:
                ended_at = capture.ended_at
                assert ended_at is not None
                client_window = (capture.decision_timeout_ms or 0) / 1000 + _CANCEL_GRACE_SECONDS
                if ((observed_at - ended_at).total_seconds() < _CONTROL_GRACE_SECONDS
                        or (observed_at - capture.updated_at).total_seconds() < _CANCEL_GRACE_SECONDS
                        or (observed_at - capture.created_at).total_seconds() < client_window):
                    raise CaptureError("capture_active", 409)
            if _metadata_referenced(tx, owner):
                raise CaptureError("capture_referenced", 409)
            tx.execute("DELETE FROM capture_publications WHERE interaction_id = %s", (owner,))
            tx.execute(
                "DELETE FROM capture_inputs WHERE capture_id = ANY(%s)",
                ([capture.capture_id for capture in captures],),
            )
            return {"captures": len(captures), "removal": "metadata"}
        _remove_body(tx, owner, capture_id)
        return {"captures": 1, "removal": "bodies"}
