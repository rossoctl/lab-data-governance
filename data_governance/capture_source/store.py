"""Durable capture controls and Source reads through the Layer 1 DB boundary."""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from data_governance import db, json_numbers

from . import observations
from .location import Location
from .native_identity import ExchangeIdentity, lock_exchange
from .protocol import RESPONSE_BYTES, CaptureError, CreateEnvelope

_ALLOW = {
    "action": "allow",
    "state": "allowed",
    "reason": "Capture accepted; policy has not been evaluated.",
    "replacement_body_base64": None,
}
_DENY_CANCELLED = {
    "action": "deny",
    "state": "cancelled",
    "reason": "The originating exchange ended before capture completed.",
    "replacement_body_base64": None,
}
_INPUT_COLUMNS = """
    capture.capture_id, capture.source_id, capture.instance_id, capture.phase_id,
    capture.exchange_id, capture.phase, capture.body_bytes, capture.raw_available,
    capture.input_revision, capture.created_at, capture.updated_at,
    capture.completed_at, capture.cancelled_at, capture.permission, paired.capture_id,
    capture.observation_history
"""
CAPTURE_PAIR = """
    FROM capture_inputs AS capture
    LEFT JOIN capture_inputs AS paired
        ON paired.source_id = capture.source_id AND paired.instance_id = capture.instance_id
        AND paired.exchange_id = capture.exchange_id AND paired.phase <> capture.phase
"""
# A current request interpretation establishes the location, even when it
# reports no usable session. Only in its absence may the response supply it.
INTERPRETATION_CONTEXT = """
    LEFT JOIN capture_interpretations AS interpretation
        ON interpretation.capture_id = capture.capture_id AND interpretation.input_revision = capture.input_revision
    LEFT JOIN capture_interpretations AS paired_request
        ON capture.phase = 'response' AND paired_request.capture_id = paired.capture_id
        AND paired_request.input_revision = paired.input_revision
    CROSS JOIN LATERAL (
        SELECT COALESCE(paired_request.capture_id, interpretation.capture_id) AS capture_id,
               CASE WHEN paired_request.capture_id IS NULL THEN interpretation.session_key
                    ELSE paired_request.session_key END AS session_key,
               CASE WHEN paired_request.capture_id IS NULL THEN interpretation.thread_key
                    ELSE paired_request.thread_key END AS thread_key,
               CASE WHEN paired_request.capture_id IS NULL THEN interpretation.exchange_key
                    ELSE paired_request.exchange_key END AS exchange_key
    ) AS context
"""
_INPUT_WITH_PAIR = CAPTURE_PAIR + """
    LEFT JOIN capture_work work
        ON work.capture_id = capture.capture_id AND work.input_revision = capture.input_revision
    LEFT JOIN LATERAL (
        SELECT attempt_id, failure_code FROM capture_work_attempts a
        WHERE a.capture_id = capture.capture_id AND a.input_revision = capture.input_revision AND a.failure_code IS NOT NULL
        ORDER BY a.completed_at DESC, a.attempt_id LIMIT 1
    ) AS last_failure ON TRUE
""" + INTERPRETATION_CONTEXT + """
    LEFT JOIN capture_publications AS publication
        ON publication.kind = 'llm' AND publication.source_id = capture.source_id AND publication.instance_id = capture.instance_id
        AND publication.exchange_id = capture.exchange_id
        AND (publication.evidence ? 'retracted' OR
             publication.evidence -> 'phases' -> capture.phase ->> 'capture_id' = replace(capture.capture_id::text, '-', ''))
    LEFT JOIN interactions AS native ON native.id = publication.interaction_id
    LEFT JOIN interaction_legs AS native_leg
        ON native_leg.interaction_id = native.id AND native_leg.leg_type = capture.phase::leg_type
    LEFT JOIN payload_classifications AS native_classification
        ON native_classification.content_hash = native_leg.payload_hash
    LEFT JOIN payload_classification_failures AS native_failure
        ON native_failure.content_hash = native_leg.payload_hash
"""
# A capture can establish a declaration or proposal while its LLM leg
# remains unavailable. Keep the exchange publication reachable in that case.
_SOURCE_INTERACTION_ID = """
    COALESCE(native.id, CASE WHEN publication.evidence ->> 'has_tool_activity' = 'true'
                             THEN publication.interaction_id END)
"""
_ANALYSIS_STATUS = """
    CASE WHEN publication.evidence ? 'retracted' THEN 'unavailable'
         WHEN native_classification.content_hash IS NOT NULL THEN 'current'
         WHEN native_failure.content_hash IS NOT NULL THEN 'failed'
         WHEN native_leg.payload_hash IS NOT NULL THEN 'pending'
         WHEN NOT capture.raw_available THEN 'unavailable'
         ELSE interpretation.analysis END
"""
_PROJECTION_STATUS = """
    CASE WHEN publication.evidence ? 'retracted' THEN 'unavailable' ELSE interpretation.projection END
"""
_PROCESSING_COLUMNS = """
    CASE WHEN NOT capture.raw_available THEN 'unavailable'
         WHEN work.completed_at IS NOT NULL AND work.failure_code IS NOT NULL THEN 'failed'
         WHEN work.completed_at IS NOT NULL THEN 'complete'
         WHEN work.attempt_owner IS NOT NULL THEN 'running'
         WHEN work.capture_id IS NOT NULL THEN 'queued'
         ELSE 'ineligible' END AS processing_state,
    last_failure.attempt_id, last_failure.failure_code
"""
_INTERPRETATION_COLUMNS = f"""
    context.session_key, context.thread_key, context.exchange_key,
    CASE WHEN interpretation.status = 'failed' AND work.completed_at IS NULL AND work.capture_id IS NOT NULL
         THEN NULL ELSE interpretation.status END,
    {_PROJECTION_STATUS}, {_ANALYSIS_STATUS},
    {_SOURCE_INTERACTION_ID}, native_leg.leg_type IS NOT NULL,
    encode(interpretation.fingerprint, 'hex'), {_PROCESSING_COLUMNS}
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
    paired_capture_id: UUID | None
    observation_history: list[dict]
    metadata: dict | None = None
    location: Location | None = None
    interpretation: dict | None = None
    native_interaction_id: str | None = None
    native_leg: bool = False
    content_fingerprint: str | None = None
    processing: dict | None = None

    @property
    def exchange_identity(self) -> ExchangeIdentity:
        return ExchangeIdentity(source_id=self.source_id, instance_id=self.instance_id, exchange_id=self.exchange_id)


def _queue_work(tx: db.Transaction, capture_id: UUID, input_revision: int, ending: str) -> None:
    tx.execute(
        "INSERT INTO capture_work (capture_id, input_revision, ending) VALUES (%s, %s, %s)",
        (capture_id, input_revision, ending),
    )
    tx.execute("SELECT pg_notify('capture_work', '')")


def _envelope_fingerprint(tx: db.Transaction, source_id: str, instance_id: str, phase_id: str) -> str | None:
    row = tx.fetch_one(
        """
        SELECT envelope_fingerprint
        FROM capture_inputs
        WHERE source_id = %s AND instance_id = %s AND phase_id = %s
        """,
        (source_id, instance_id, phase_id),
    )
    return row[0] if row else None


def register_instance(source_id: str, instance_id: str, display_name: str) -> bool:
    """Record a producer once and let it renew the display name it reported."""
    params = {"source": source_id, "instance": instance_id, "name": display_name}
    with db.transaction() as tx:
        created = tx.fetch_one(
            """
            INSERT INTO capture_source_instances (source_id, instance_id, display_name)
            VALUES (%(source)s, %(instance)s, %(name)s)
            ON CONFLICT DO NOTHING RETURNING 1
            """,
            params,
        )
        if created:
            return True
        tx.execute(
            """
            UPDATE capture_source_instances SET display_name = %(name)s
            WHERE source_id = %(source)s AND instance_id = %(instance)s
              AND display_name IS DISTINCT FROM %(name)s
            """,
            params,
        )
        return False


def _registered_instance(tx: db.Transaction, source_id: str, instance_id: str) -> bool:
    return tx.fetch_one(
        "SELECT 1 FROM capture_source_instances WHERE (source_id, instance_id) = (%s, %s)",
        (source_id, instance_id),
    ) is not None


def create(source_id: str, instance_id: str, envelope: CreateEnvelope, *, allow_new_exchange: bool) -> bool:
    """Commit the input, original body, independent permission and eligible work."""
    metadata = envelope.metadata
    phase_id = metadata["id"]
    complete = metadata["phase"] == "request"
    capture_id = uuid4()
    with db.transaction() as tx:
        exchange = ExchangeIdentity(
            source_id=source_id, instance_id=instance_id, exchange_id=metadata["exchange_id"],
        )
        lock_exchange(tx, exchange)
        # Existing exchanges can finish even after the capture Source is
        # removed from the API configuration.
        if not (allow_new_exchange or _registered_instance(tx, source_id, instance_id)) and tx.fetch_one(
            "SELECT 1 FROM capture_inputs WHERE (source_id, instance_id, exchange_id) = (%s, %s, %s) LIMIT 1",
            exchange.parts(),
        ) is None:
            if _envelope_fingerprint(tx, source_id, instance_id, phase_id) is not None:
                raise CaptureError("conflicting_create", 409)
            raise CaptureError("source_not_found", 404)
        accepted_at = observations.now(tx)
        history = [] if complete else _late_response(
            tx, source_id, instance_id, metadata["exchange_id"], accepted_at,
        )
        row = tx.fetch_one(
            """
            INSERT INTO capture_inputs (
                capture_id, source_id, instance_id, phase_id, exchange_id, phase,
                metadata, envelope_fingerprint, body_bytes, created_at, updated_at,
                completed_at, permission, observation_history
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT DO NOTHING
            RETURNING input_revision
            """,
            (
                capture_id, source_id, instance_id, phase_id, metadata["exchange_id"],
                metadata["phase"], Jsonb(metadata), envelope.fingerprint, len(envelope.body),
                accepted_at, accepted_at, accepted_at if complete else None,
                Jsonb(_ALLOW) if complete else None, Jsonb(history),
            ),
        )
        if row is None:
            # The unique constraints also arbitrate overlapping Creates. A new
            # statement sees the committed winner under READ COMMITTED.
            original = _envelope_fingerprint(tx, source_id, instance_id, phase_id)
            if original != envelope.fingerprint:
                raise CaptureError("conflicting_create", 409)
            return False
        tx.execute(
            "INSERT INTO capture_chunks (capture_id, ordinal, byte_start, body) VALUES (%s, 0, 0, %s)",
            (capture_id, envelope.body),
        )
        if complete:
            _queue_work(tx, capture_id, row[0], "complete")
    return True


def _late_response(
    tx: db.Transaction, source_id: str, instance_id: str, exchange_id: str, accepted_at: datetime,
) -> list[dict]:
    row = tx.fetch_one(
        """
        SELECT created_at FROM capture_inputs
        WHERE source_id = %s AND instance_id = %s AND exchange_id = %s AND phase = 'request'
        """,
        (source_id, instance_id, exchange_id),
    )
    if row is None:
        return []
    deadline = observations.missing_deadline(row[0])
    if deadline > accepted_at:
        return []
    return [observations.event("timed_out", deadline), observations.event("late_response", accepted_at)]



@dataclass(frozen=True)
class _CaptureControl:
    capture_id: UUID
    phase: str
    body_bytes: int
    completed_at: datetime | None
    cancel_fingerprint: str | None
    updated_at: datetime
    observation_history: list[dict]

    @property
    def is_open_response(self) -> bool:
        return self.phase == "response" and self.completed_at is None and self.cancel_fingerprint is None

    def end_stall(self, at: datetime, *, resumed: bool = False) -> Jsonb | None:
        deadline = observations.stall_deadline(self.updated_at)
        if not self.is_open_response or deadline > at:
            return None
        events = [observations.event("stalled", deadline)]
        if resumed:
            events.append(observations.event("resumed", at))
        return Jsonb(observations.retain(self.observation_history, *events))


def _lock_control(tx: db.Transaction, source_id: str, instance_id: str, phase_id: str) -> _CaptureControl:
    row = tx.fetch_one(
        """
        SELECT capture_id, phase, body_bytes, completed_at, cancel_fingerprint,
               updated_at, observation_history
        FROM capture_inputs
        WHERE source_id = %s AND instance_id = %s AND phase_id = %s
        FOR UPDATE
        """,
        (source_id, instance_id, phase_id),
    )
    if row is None:
        raise CaptureError("capture_not_found", 404)
    return _CaptureControl(*row)


def append(source_id: str, instance_id: str, phase_id: str, body: bytes) -> None:
    with db.transaction() as tx:
        capture = _lock_control(tx, source_id, instance_id, phase_id)
        if not capture.is_open_response:
            raise CaptureError("invalid_capture_transition", 409)
        length = capture.body_bytes + len(body)
        if length > RESPONSE_BYTES:
            raise CaptureError("capture_limit", 413)
        accepted_at = observations.now(tx)
        # There is no producer chunk ID. Each accepted Append is an occurrence.
        tx.execute(
            """
            INSERT INTO capture_chunks (capture_id, ordinal, byte_start, body)
            SELECT %s, max(ordinal) + 1, %s, %s
            FROM capture_chunks WHERE capture_id = %s
            """,
            (capture.capture_id, capture.body_bytes, body, capture.capture_id),
        )
        tx.execute(
            """
            UPDATE capture_inputs
            SET body_bytes = %s, input_revision = input_revision + 1, updated_at = %s,
                observation_history = COALESCE(%s, observation_history)
            WHERE capture_id = %s
            """,
            (length, accepted_at, capture.end_stall(accepted_at, resumed=True), capture.capture_id),
        )


def ready(source_id: str, instance_id: str, phase_id: str) -> None:
    with db.transaction() as tx:
        capture = _lock_control(tx, source_id, instance_id, phase_id)
        if capture.phase == "response" and capture.completed_at is not None:
            return
        if not capture.is_open_response:
            raise CaptureError("invalid_capture_transition", 409)
        accepted_at = observations.now(tx)
        row = tx.fetch_one(
            """
            UPDATE capture_inputs
            SET completed_at = %s, updated_at = %s, permission = %s,
                input_revision = input_revision + 1,
                observation_history = COALESCE(%s, observation_history)
            WHERE capture_id = %s
            RETURNING input_revision
            """,
            (accepted_at, accepted_at, Jsonb(_ALLOW), capture.end_stall(accepted_at), capture.capture_id),
        )
        _queue_work(tx, capture.capture_id, row[0], "complete")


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
        capture = _lock_control(tx, source_id, instance_id, phase_id)
        if capture.cancel_fingerprint == fingerprint:
            return
        if capture.cancel_fingerprint is not None:
            raise CaptureError("invalid_capture_transition", 409)
        partial = capture.is_open_response
        accepted_at = observations.now(tx)
        # Late cancellation only records abandonment; earlier permission and EOF stand.
        row = tx.fetch_one(
            """
            UPDATE capture_inputs
            SET cancelled_at = %s, updated_at = %s,
                cancel_fingerprint = %s, permission = COALESCE(permission, %s),
                input_revision = input_revision + %s,
                observation_history = COALESCE(%s, observation_history)
            WHERE capture_id = %s
            RETURNING input_revision
            """,
            (accepted_at, accepted_at, fingerprint, Jsonb(_DENY_CANCELLED), int(partial),
             capture.end_stall(accepted_at), capture.capture_id),
        )
        if partial:
            _queue_work(tx, capture.capture_id, row[0], "partial")


def _capture_record(row: tuple) -> CaptureInput:
    (*capture_columns, session, thread, exchange, status, projection, analysis,
     interaction_id, native_leg, content_fingerprint, processing_state, attempt_id, failure_code) = row
    processing = {"state": processing_state}
    if attempt_id:
        processing["last_failure"] = {"attempt_id": attempt_id.hex, "reason": failure_code}
    return CaptureInput(
        *capture_columns,
        location=Location(session, thread, exchange) if session else None,
        interpretation={"status": status, "projection": projection, "analysis": analysis} if status else None,
        native_interaction_id=interaction_id, native_leg=native_leg, content_fingerprint=content_fingerprint,
        processing=processing,
    )


SOURCE_MEMBERSHIP = """
    SELECT 1 FROM capture_inputs WHERE source_id = %(source)s
    UNION ALL
    SELECT 1 FROM capture_source_instances WHERE source_id = %(source)s
"""


def source_exists(source_id: str) -> bool:
    with read_snapshot() as tx:
        exists, = tx.fetch_one(f"SELECT EXISTS ({SOURCE_MEMBERSHIP})", {"source": source_id})
        return exists


def list_diagnostics(tx: db.Transaction, source_id: str, limit: int, offset: int) -> list[CaptureInput]:
    rows = tx.fetch_all(
        f"""
        SELECT {_INPUT_COLUMNS}, NULL AS metadata, {_INTERPRETATION_COLUMNS}
        {_INPUT_WITH_PAIR}
        WHERE capture.source_id = %s
        ORDER BY capture.updated_at DESC, capture.capture_id LIMIT %s OFFSET %s
        """,
        (source_id, limit, offset),
    )
    return [_capture_record(row) for row in rows]


def load_input(tx: db.Transaction, source_id: str, capture_id: UUID) -> CaptureInput:
    row = tx.fetch_one(
        f"""
        SELECT {_INPUT_COLUMNS}, capture.metadata, {_INTERPRETATION_COLUMNS}
        {_INPUT_WITH_PAIR}
        WHERE capture.source_id = %s AND capture.capture_id = %s
        """,
        (source_id, capture_id),
    )
    if row is None:
        raise CaptureError("capture_not_found", 404)
    return _capture_record(row)


def reprocess(source_id: str, capture_id: UUID, revision: int, failed_id: UUID) -> None:
    with db.transaction() as tx:
        capture = load_input(tx, source_id, capture_id)
        lock_exchange(tx, capture.exchange_identity)
        row = tx.fetch_one(
            """
            SELECT raw_available, input_revision FROM capture_inputs
            WHERE source_id = %s AND capture_id = %s FOR UPDATE
            """,
            (source_id, capture_id),
        )
        if row is None:
            raise CaptureError("capture_not_found", 404)
        if not row[0]:
            raise CaptureError("content_removed", 410)
        capture = load_input(tx, source_id, capture_id)
        processing = capture.processing
        if (capture.input_revision != revision or processing["state"] != "failed"
                or processing.get("last_failure", {}).get("attempt_id") != failed_id.hex):
            raise CaptureError("reprocess_input_changed", 409)
        tx.execute(
            """
            UPDATE capture_work
            SET started_at = NULL, completed_at = NULL, failure_code = NULL, queued_at = clock_timestamp()
            WHERE capture_id = %s
            """,
            (capture_id,),
        )
        tx.execute("SELECT pg_notify('capture_work', '')")


@contextmanager
def read_snapshot() -> Iterator[db.Transaction]:
    with db.transaction() as tx:
        tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        yield tx


@dataclass(frozen=True)
class CaptureRead:
    captures: tuple[CaptureInput, ...]
    _tx: db.Transaction

    def observed_at(self) -> datetime:
        return observations.now(self._tx)

    def reported_context(self, capture: CaptureInput) -> dict:
        return reported_context(self._tx, capture)

    def body(self, capture: CaptureInput, start: int, stop: int) -> bytes:
        return raw_bytes(self._tx, capture.capture_id, start, stop)

    def interpretation_content(self, capture: CaptureInput) -> tuple | None:
        return _interpretation_content(self._tx, capture)


@contextmanager
def read_diagnostic(source_id: str, capture_id: UUID) -> Iterator[CaptureRead]:
    with read_snapshot() as tx:
        yield CaptureRead((load_input(tx, source_id, capture_id),), tx)


@contextmanager
def read_exchange(source_id: str, exchange_id: UUID) -> Iterator[CaptureRead]:
    with read_snapshot() as tx:
        yield CaptureRead(tuple(exchange_inputs(tx, source_id, exchange_id)), tx)


@contextmanager
def read_source_capture(identity: ExchangeIdentity) -> Iterator[CaptureRead]:
    with read_snapshot() as tx:
        rows = tx.fetch_all(
            f"""
            SELECT {_INPUT_COLUMNS}, capture.metadata, {_INTERPRETATION_COLUMNS}
            {_INPUT_WITH_PAIR}
            WHERE capture.source_id = %s AND capture.instance_id = %s AND capture.exchange_id = %s
            ORDER BY capture.phase
            """,
            identity.parts(),
        )
        yield CaptureRead(tuple(_capture_record(row) for row in rows), tx)


def source_capture_content(identity: ExchangeIdentity, phase: str) -> tuple[UUID, dict]:
    with read_source_capture(identity) as read:
        if not read.captures:
            raise CaptureError("capture_not_found", 404)
        capture = next((record for record in read.captures if record.phase == phase), None)
        if capture is None:
            raise CaptureError(f"{phase}_not_observed", 404)
        if not capture.raw_available:
            raise CaptureError("content_removed", 410)
        row = read.interpretation_content(capture)
    return capture.capture_id, _readable_content(capture, row)


def diagnostic(source_id: str, capture_id: UUID) -> tuple[CaptureInput, dict, datetime]:
    with read_diagnostic(source_id, capture_id) as read:
        capture, = read.captures
        return capture, read.reported_context(capture), read.observed_at()


def reported_context(tx: db.Transaction, capture: CaptureInput) -> dict:
    if not capture.interpretation:
        return {}
    row = tx.fetch_one(
        """
        SELECT reported_context, CASE WHEN reported_context IS NULL THEN content END
        FROM capture_interpretations WHERE capture_id = %s AND input_revision = %s
        """,
        (capture.capture_id, capture.input_revision),
    )
    if row is None:
        return {}
    metadata, legacy_content = row
    if metadata is not None:
        return metadata
    # Pre-publication interpretations have no metadata companion yet.
    view = json.loads(legacy_content)
    identity, state = view.get("reported_identity"), view.get("reported_identity_state")
    if identity is None:
        return {}
    if state is None:
        # Inputs interpreted before this metadata field was added still have
        # usable reported IDs and their original diagnostics in Content.
        state = {"state": "known" if {"session_id", "thread_id"} <= identity.keys() else "unknown",
                 "ambiguous_fields": []}
    return {"reported_identity": identity, "reported_identity_state": state}


def exchange_inputs(
    tx: db.Transaction, source_id: str, exchange_key: UUID, *, include_metadata: bool = True,
) -> list[CaptureInput]:
    metadata = "capture.metadata" if include_metadata else "NULL"
    rows = tx.fetch_all(
        f"""
        SELECT {_INPUT_COLUMNS}, {metadata}, {_INTERPRETATION_COLUMNS}
        {_INPUT_WITH_PAIR}
        WHERE capture.source_id = %s AND context.exchange_key = %s
        ORDER BY capture.phase
        """,
        (source_id, exchange_key),
    )
    return [_capture_record(row) for row in rows]


def content(source_id: str, location: Location, phase: str) -> tuple[UUID, dict, Location]:
    with read_snapshot() as tx:
        captures = exchange_inputs(tx, source_id, location.exchange_key)
        if not captures:
            raise CaptureError("capture_not_found", 404)
        capture = next((record for record in captures if record.phase == phase), None)
        if capture is None:
            current = captures[0].location
            assert current is not None
            if current != location:
                raise ContextChanged(current)
            raise CaptureError(f"{phase}_not_observed", 404)
        current = capture.location
        assert current is not None
        if not capture.raw_available:
            if current != location:
                raise ContextChanged(current)
            raise CaptureError("content_removed", 410)
        row = _interpretation_content(tx, capture)
    if row is None and current != location:
        raise ContextChanged(current)
    return capture.capture_id, _readable_content(capture, row), current


def _interpretation_content(tx: db.Transaction, capture: CaptureInput) -> tuple | None:
    return tx.fetch_one(
        """
        SELECT c.content FROM capture_interpretations AS c
        WHERE c.capture_id = %s AND c.input_revision = %s
        """,
        (capture.capture_id, capture.input_revision),
    )


def _readable_content(capture: CaptureInput, row: tuple | None) -> dict:
    if row is not None:
        return json_numbers.loads(row[0])
    from .interpretation import interpret

    content = interpret(capture, "pending", None, {}).data
    eligible = bool(capture.completed_at or capture.cancelled_at)
    content.update(status="pending" if eligible else "not_eligible", parsing_eligible=eligible)
    return content


class ContextChanged(Exception):
    def __init__(self, location: Location) -> None:
        self.location = location


def raw_bytes(tx: db.Transaction, capture_id: UUID, start: int, stop: int) -> bytes:
    if start == stop:
        return b""
    chunks = tx.fetch_all(
        """
        SELECT substring(body FROM greatest(0, %(start)s - byte_start)::int + 1
                         FOR (least(octet_length(body), %(stop)s - byte_start)
                              - greatest(0, %(start)s - byte_start))::int)
        FROM capture_chunks
        WHERE capture_id = %(capture_id)s AND byte_start < %(stop)s
          AND byte_start + octet_length(body) > %(start)s
        ORDER BY ordinal
        """,
        {"capture_id": capture_id, "start": start, "stop": stop},
    )
    return b"".join(row[0] for row in chunks)
