"""Durable capture controls and Source reads through the Layer 1 DB boundary."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from data_governance import db

from .location import Location
from .protocol import CaptureError, CreateEnvelope

_ALLOW = {
    "action": "allow",
    "state": "allowed",
    "reason": "Capture accepted; policy has not been evaluated.",
    "replacement_body_base64": None,
}
_INPUT_COLUMNS = """
    capture_id, source_id, instance_id, phase_id, exchange_id, phase,
    body_bytes, raw_available, input_revision, created_at, updated_at,
    completed_at, cancelled_at, permission
"""


@dataclass(frozen=True)
class CaptureInput:
    capture_id: UUID
    source_id: str
    instance_id: str
    phase_id: str
    exchange_id: str
    phase: str
    body_bytes: int
    raw_available: bool
    input_revision: int
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    cancelled_at: datetime | None
    permission: dict | None
    metadata: dict | None = None
    location: Location | None = None
    interpretation: dict | None = None


def _queue_work(tx: db.Transaction, capture_id: UUID, input_revision: int, ending: str) -> None:
    tx.execute(
        "INSERT INTO capture_work (capture_id, input_revision, ending) VALUES (%s, %s, %s)",
        (capture_id, input_revision, ending),
    )
    tx.execute("SELECT pg_notify('capture_work', '')")


def create(source_id: str, instance_id: str, envelope: CreateEnvelope) -> bool:
    """Commit the input, original body, independent permission and eligible work."""
    metadata = envelope.metadata
    phase_id = metadata["id"]
    complete = metadata["phase"] == "request"
    capture_id = uuid4()
    with db.transaction() as tx:
        row = tx.fetch_one(
            """
            INSERT INTO capture_inputs (
                capture_id, source_id, instance_id, phase_id, exchange_id, phase,
                metadata, envelope_fingerprint, body_bytes, completed_at, permission
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                    CASE WHEN %s THEN clock_timestamp() END, %s)
            ON CONFLICT DO NOTHING
            RETURNING input_revision
            """,
            (
                capture_id, source_id, instance_id, phase_id, metadata["exchange_id"],
                metadata["phase"], Jsonb(metadata), envelope.fingerprint, len(envelope.body),
                complete, Jsonb(_ALLOW) if complete else None,
            ),
        )
        if row is None:
            # The unique constraints also arbitrate overlapping Creates. A new
            # statement sees the committed winner under READ COMMITTED.
            original = tx.fetch_one(
                """
                SELECT envelope_fingerprint
                FROM capture_inputs
                WHERE source_id = %s AND instance_id = %s AND phase_id = %s
                """,
                (source_id, instance_id, phase_id),
            )
            if original is None or original[0] != envelope.fingerprint:
                raise CaptureError("conflicting_create", 409)
            return False
        tx.execute(
            "INSERT INTO capture_chunks (capture_id, ordinal, byte_start, body) VALUES (%s, 0, 0, %s)",
            (capture_id, envelope.body),
        )
        if complete:
            _queue_work(tx, capture_id, row[0], "complete")
    return True


def decision(source_id: str, instance_id: str, phase_id: str) -> dict | None:
    with db.transaction() as tx:
        row = tx.fetch_one(
            """
            SELECT permission FROM capture_inputs
            WHERE source_id = %s AND instance_id = %s AND phase_id = %s
            """,
            (source_id, instance_id, phase_id),
        )
    if row is None:
        raise CaptureError("capture_not_found", 404)
    return row[0]


def cancel(source_id: str, instance_id: str, phase_id: str, fingerprint: str) -> None:
    with db.transaction() as tx:
        row = tx.fetch_one(
            """
            SELECT capture_id, phase, cancel_fingerprint FROM capture_inputs
            WHERE source_id = %s AND instance_id = %s AND phase_id = %s
            FOR UPDATE
            """,
            (source_id, instance_id, phase_id),
        )
        if row is None:
            raise CaptureError("capture_not_found", 404)
        capture_id, phase, previous = row
        if previous == fingerprint:
            return
        if previous is not None or phase != "request":
            raise CaptureError("invalid_capture_transition", 409)
        # Cancellation is an observation distinct from the committed permission.
        tx.execute(
            """
            UPDATE capture_inputs
            SET cancelled_at = clock_timestamp(), updated_at = clock_timestamp(),
                cancel_fingerprint = %s
            WHERE capture_id = %s
            """,
            (fingerprint, capture_id),
        )


def source_catalogue() -> list[dict]:
    with db.transaction() as tx:
        rows = tx.fetch_all(
            """
            SELECT source_id, count(*), count(DISTINCT instance_id),
                   count(DISTINCT (instance_id, exchange_id)), min(created_at), max(updated_at)
            FROM capture_inputs GROUP BY source_id ORDER BY source_id
            """
        )
    return [
        {
            "id": source_id,
            "capture_mode": "capture_only",
            "counts": {"captures": captures, "producer_instances": instances, "exchanges": exchanges},
            "first_observed_at": first.isoformat(),
            "last_observed_at": last.isoformat(),
        }
        for source_id, captures, instances, exchanges, first, last in rows
    ]


def _capture_record(row: tuple) -> CaptureInput:
    *capture_columns, session, thread, exchange, status, projection, analysis = row
    return CaptureInput(
        *capture_columns,
        location=Location(session, thread, exchange) if session else None,
        interpretation={"status": status, "projection": projection, "analysis": analysis} if status else None,
    )


def list_diagnostics(source_id: str, after: UUID | None, limit: int) -> list[CaptureInput]:
    with db.transaction() as tx:
        rows = tx.fetch_all(
            f"""
            SELECT i.*, c.session_key, c.thread_key, c.exchange_key, c.status, c.projection, c.analysis
            FROM (
                SELECT {_INPUT_COLUMNS}, NULL AS metadata
                FROM capture_inputs
                WHERE source_id = %s AND (%s::uuid IS NULL OR capture_id > %s)
                ORDER BY capture_id LIMIT %s
            ) AS i
            LEFT JOIN capture_interpretations AS c USING (capture_id, input_revision)
            ORDER BY i.capture_id
            """,
            (source_id, after, after, limit),
        )
    return [_capture_record(row) for row in rows]


def load_input(tx: db.Transaction, source_id: str, capture_id: UUID) -> CaptureInput:
    row = tx.fetch_one(
        f"""
        SELECT i.*, c.session_key, c.thread_key, c.exchange_key, c.status, c.projection, c.analysis
        FROM (
            SELECT {_INPUT_COLUMNS}, metadata FROM capture_inputs
            WHERE source_id = %s AND capture_id = %s
        ) AS i
        LEFT JOIN capture_interpretations AS c USING (capture_id, input_revision)
        """,
        (source_id, capture_id),
    )
    if row is None:
        raise CaptureError("capture_not_found", 404)
    return _capture_record(row)


def diagnostic(source_id: str, capture_id: UUID) -> CaptureInput:
    with db.transaction() as tx:
        return load_input(tx, source_id, capture_id)


def content(source_id: str, location: Location, phase: str) -> tuple[UUID, dict]:
    with db.transaction() as tx:
        row = tx.fetch_one(
            """
            SELECT i.capture_id, i.raw_available, c.content
            FROM capture_interpretations AS c
            JOIN capture_inputs AS i USING (capture_id, input_revision)
            JOIN capture_work AS w USING (capture_id, input_revision, ending)
            WHERE i.source_id = %s AND c.session_key = %s AND c.thread_key = %s
              AND c.exchange_key = %s AND i.phase = %s
              AND w.completed_at IS NOT NULL
            """,
            (source_id, location.session_key, location.thread_key, location.exchange_key, phase),
        )
    if row is None:
        raise CaptureError("capture_not_found", 404)
    if not row[1]:
        raise CaptureError("content_removed", 410)
    return row[0], json.loads(row[2])


def raw(source_id: str, capture_id: UUID) -> tuple[CaptureInput, bytes]:
    with db.transaction() as tx:
        tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        capture = load_input(tx, source_id, capture_id)
        if not capture.raw_available:
            raise CaptureError("raw_removed", 410)
        chunks = tx.fetch_all(
            "SELECT body FROM capture_chunks WHERE capture_id = %s ORDER BY ordinal",
            (capture_id,),
        )
    return capture, b"".join(row[0] for row in chunks)
