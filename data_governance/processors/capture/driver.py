"""Wake-driven, durable capture interpretation worker."""

from __future__ import annotations

import json
import logging
from contextlib import ExitStack
from threading import Event
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.capture_source import publication, store
from data_governance.capture_source.interpretation import (
    MAX_BODY_BYTES,
    Interpreted,
    interpret,
)

_LOG = logging.getLogger(__name__)
_CHANNEL = "capture_work"


def _claim(lock: db.SessionLock, owner: UUID) -> tuple[store.CaptureInput, str, bytes | None] | None:
    with lock.transaction() as tx:
        item = tx.fetch_one(
            """
            SELECT i.source_id, i.capture_id, w.ending
            FROM capture_work AS w JOIN capture_inputs AS i USING (capture_id)
            WHERE w.attempt_owner IS NULL AND w.completed_at IS NULL
              AND w.input_revision = i.input_revision AND i.raw_available
            ORDER BY w.queued_at, w.capture_id
            LIMIT 1 FOR UPDATE OF w SKIP LOCKED
            """
        )
        if item is None:
            return None
        source_id, capture_id, ending = item
        capture = store.load_input(tx, source_id, capture_id)
        tx.execute(
            """
            UPDATE capture_work SET attempt_owner = %s, started_at = clock_timestamp()
            WHERE capture_id = %s
            """,
            (owner, capture_id),
        )
        body = None
        if capture.raw_available and capture.body_bytes <= MAX_BODY_BYTES:
            chunks = tx.fetch_all(
                "SELECT body FROM capture_chunks WHERE capture_id = %s ORDER BY ordinal",
                (capture_id,),
            )
            body = b"".join(chunk for (chunk,) in chunks)
    return capture, ending, body


def _complete(
    lock: db.SessionLock, capture: store.CaptureInput, ending: str, owner: UUID, result: Interpreted,
    *, failure_code: str | None = None,
) -> None:
    exchange = (capture.source_id, capture.instance_id, capture.exchange_id)
    while True:
        with db.transaction() as tx:
            tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            prepared = publication.snapshot(tx, exchange, with_content=True)
        phase = next((phase for phase in prepared.phases if phase.capture_id == capture.capture_id), None)
        if phase is None or not phase.raw_available or (phase.input_revision, phase.raw_available, phase.work_ending) != (
            capture.input_revision, capture.raw_available, ending,
        ):
            with lock.transaction() as tx:
                _record_completion(tx, capture, ending, owner, "input_superseded")
            return
        projection = publication.prepare(prepared, capture.capture_id, result.data)
        state = projection.evidence["phases"][capture.phase]["projection"]
        phase_states = {"projection": state}
        if state == "unavailable":
            phase_states["analysis"] = "unavailable"
        completed = Interpreted(result.data | phase_states, result.location)
        content = json.dumps(completed.data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
        with lock.transaction() as tx:
            if not publication.fence(tx, prepared, projection.trace_id):
                continue
            stored = _store_completion(tx, capture, ending, owner, completed, content, failure_code)
            if stored and not prepared.retracted:
                publication.publish(tx, prepared, projection)
            return


def _store_completion(
    tx: db.Transaction, capture: store.CaptureInput, ending: str, owner: UUID,
    result: Interpreted, content: bytes, failure_code: str | None,
) -> bool:
    location = result.location
    reported_context = Jsonb({
        key: result.data[key] for key in ("reported_identity", "reported_identity_state")
    })
    if not _record_completion(tx, capture, ending, owner, failure_code):
        return False
    tx.execute(
        """
        INSERT INTO capture_interpretations (
            capture_id, input_revision, ending, schema_version, parser_version, mapping_version,
            status, projection, analysis, session_key, thread_key, exchange_key, content, reported_context
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (capture_id) DO UPDATE SET
            input_revision = EXCLUDED.input_revision, ending = EXCLUDED.ending,
            schema_version = EXCLUDED.schema_version, parser_version = EXCLUDED.parser_version,
            mapping_version = EXCLUDED.mapping_version, status = EXCLUDED.status,
            projection = EXCLUDED.projection, analysis = EXCLUDED.analysis, session_key = EXCLUDED.session_key,
            thread_key = EXCLUDED.thread_key, exchange_key = EXCLUDED.exchange_key, content = EXCLUDED.content,
            reported_context = EXCLUDED.reported_context
        """,
        (
            capture.capture_id, capture.input_revision, ending, result.data["schema_version"],
            result.data["parser_version"], result.data["mapping_version"],
            result.data["status"], result.data["projection"], result.data["analysis"],
            location.session_key if location else None, location.thread_key if location else None,
            location.exchange_key if location else None, content, reported_context,
        ),
    )
    return True


def _record_completion(
    tx: db.Transaction, capture: store.CaptureInput, ending: str, owner: UUID, failure_code: str | None,
) -> bool:
    attempt = tx.fetch_one(
        """
        UPDATE capture_work
        SET completed_at = clock_timestamp(), attempt_owner = NULL, failure_code = %s
        WHERE capture_id = %s AND input_revision = %s AND ending = %s
          AND attempt_owner = %s AND completed_at IS NULL
        RETURNING started_at, completed_at
        """,
        (failure_code, capture.capture_id, capture.input_revision, ending, owner),
    )
    if attempt is None:
        return False
    tx.execute(
        """
        INSERT INTO capture_work_attempts
            (attempt_id, capture_id, input_revision, ending, started_at, completed_at, failure_code)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        """,
        (owner, capture.capture_id, capture.input_revision, ending, *attempt, failure_code),
    )
    return True


def _record_interrupted_attempts(lock: db.SessionLock, limits: dict[str, int]) -> None:
    # Acquiring the singleton session lock establishes loss of the previous
    # owner's session. Queued rows have no attempt owner and remain eligible.
    with db.transaction() as tx:
        rows = tx.fetch_all(
            """
            SELECT i.source_id, i.capture_id, w.ending, w.attempt_owner
            FROM capture_work AS w JOIN capture_inputs AS i USING (capture_id, input_revision)
            WHERE w.attempt_owner IS NOT NULL AND w.completed_at IS NULL
            """,
        )
    for source_id, capture_id, ending, owner in rows:
        with db.transaction() as tx:
            capture = store.load_input(tx, source_id, capture_id)
        result = interpret(capture, ending, None, limits, failure_code="worker_lost")
        lock.check()
        _complete(lock, capture, ending, owner, result, failure_code="worker_lost")


def _drain(lock: db.SessionLock, stop: Event, limits: dict[str, int]) -> None:
    while not stop.is_set():
        lock.check()
        owner = uuid4()
        work = _claim(lock, owner)
        if work is None:
            return
        capture, ending, body = work
        error = "incomplete_raw" if body is not None and len(body) != capture.body_bytes else None
        try:
            result = interpret(capture, ending, body, limits, failure_code=error)
        except Exception as exc:
            _LOG.warning("Capture parser failed for %s (%s)", capture.capture_id, type(exc).__name__)
            error = "interpretation_failed"
            result = interpret(capture, ending, None, limits, failure_code=error)
        lock.check()
        _complete(lock, capture, ending, owner, result, failure_code=error)


def run(dsn: str, stop: Event, limits: dict[str, int], *, poll_seconds: float = 2.0) -> None:
    """Drain PostgreSQL work on startup, notification and idle poll."""
    with db.session_lock("dg_capture_processor", dsn, stop=stop) as lock:
        lock.check()
        _record_interrupted_attempts(lock, limits)
        with ExitStack() as session:
            try:
                listener = session.enter_context(db.listen(_CHANNEL, dsn))
            except psycopg.Error as exc:
                if not db.is_connection_error(exc):
                    raise
                listener = None
                _LOG.warning("Capture worker could not subscribe; polling durable work.")
            while not stop.is_set():
                _drain(lock, stop, limits)
                if stop.is_set():
                    break
                if listener is None:
                    stop.wait(poll_seconds)
                    continue
                try:
                    listener.wait(poll_seconds)
                except psycopg.Error as exc:
                    if not db.is_connection_error(exc):
                        raise
                    _LOG.warning("Capture worker subscription interrupted; polling durable work.")
                    session.close()
                    listener = None
