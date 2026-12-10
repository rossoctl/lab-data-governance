"""Durable, wake-driven classification over the native payload stream."""

from __future__ import annotations

import dataclasses
import json
import logging
import threading
from uuid import UUID, uuid4

from data_governance import db, json_numbers
from data_governance.processors import _driver

from . import metrics, projection, verdict
from .attempts import retry_target_is_current
from .detector import Detector
from .verdict import STUB_MODEL_VERSION

# The durable ``processor_state`` cursor row for this stream. Distinct from
# "interactions" so the two Layer-2 processors keep independent cursors.
PROCESSOR_NAME = "classification"
_LOCK_NAME = "dg_classification_processor"
_LOG = logging.getLogger(__name__)

# Channel the payloads-insert trigger (migration 0007) notifies on. Must match
# the ``pg_notify('dg_payloads_inserted', ...)`` in dg_notify_payloads().
NOTIFY_CHANNEL = "dg_payloads_inserted"

# Consumer-facing leg-readiness channel this processor TAPS (issue #123, ADR-0027).
# A classification write can be the event that makes a payload-bearing leg ready
# (its verdict now exists), and no single table write coincides with "leg became
# ready", so P-classification fires a blind, payload-less notification after each
# classify. The tap is latency-only — the leg-readiness consumer's cursor drain +
# poll backstop are authoritative — so over-firing (a classified payload no leg
# references) is harmless. Must match the ``LEG_READY_CHANNEL`` the leg_ready
# consumer LISTENs on.
LEG_READY_CHANNEL = "dg_interaction_leg_ready"

# How long the loop sleeps between drains when idle (poll backstop). Also the
# max time a LISTEN wait blocks before re-draining. Exposed at module level (not
# just on the spec) because tests monkeypatch it to shrink the backstop; the
# spec reads it at build time. Mirrors the interactions driver.
POLL_SECONDS = 5.0

# How many payloads to pull per drain batch (each is still its own transaction).
_DRAIN_BATCH = 500


@dataclasses.dataclass(frozen=True)
class Payload:
    """One row of the ``interaction_payloads`` stream, as P-classification reads
    it: the content-addressed key, the JSONB ``content`` the classifier projects
    into **Classifiable text**, and the ``seq`` the loop advances the cursor by.
    No **Content kind**: that is a property of each leg that references the
    bytes, not of the bytes (issue #286), and the verdict does not depend on it."""

    content_hash: str
    content: object
    seq: int


def process_payload(
    tx: db.Transaction,
    payload: Payload,
    detector: Detector | None = None,
    model_version: int = STUB_MODEL_VERSION,
) -> None:
    """Classify and write one immutable verdict within the caller's transaction."""
    _write_verdict(tx, payload, _classify(payload, detector, model_version))


def _classify(payload: Payload, detector: Detector | None, model_version: int) -> verdict.Verdict:
    if not projection.is_projectable(payload.content):
        metrics.projection_fallbacks_total.inc()
    return verdict.classify(
        payload.content_hash, payload.content, detector=detector, model_version=model_version,
    )


def _write_verdict(tx: db.Transaction, payload: Payload, v: verdict.Verdict) -> None:
    tx.execute(
        "INSERT INTO payload_classifications "
        "(content_hash, sensitivity_level, regulatory_tags, "
        " contains_identity_bundle, is_personalized, primary_domain, "
        " findings, model_version) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s) "
        "ON CONFLICT (content_hash) DO NOTHING",
        (
            payload.content_hash,
            v.sensitivity_level,
            v.regulatory_tags,
            v.contains_identity_bundle,
            v.is_personalized,
            v.primary_domain,
            json.dumps(v.findings, default=str),
            v.model_version,
        ),
    )
    # Blind leg-readiness tap (issue #123, ADR-0027): this classification write may
    # be what makes a payload-bearing leg ready (its verdict now exists). Fire a
    # payload-less pg_notify in the SAME transaction, so it does NOT fire if the
    # write rolls back (never a false "leg ready"). Over-firing (a classified
    # payload no leg references) is harmless — the leg-readiness consumer re-drains
    # its cursor and finds nothing new; correctness rests on that drain + the poll
    # backstop, not this tap (latency-only, ADR-0015).
    tx.execute("SELECT pg_notify(%s, '')", (LEG_READY_CHANNEL,))
    # One increment per payload the drain processed. Reference the module global
    # (not a bound import) so a test's metrics.make_registry() rebind is picked
    # up. Follows the interactions driver's in-procedure increment convention:
    # on the rare crash-mid-payload rollback the counter can lead the committed
    # rows by one (the re-drain then re-counts), i.e. at-least-once — acceptable
    # for a progress gauge.
    metrics.payloads_classified_total.inc()


def _fetch_batch(tx: db.Transaction, cursor: int, limit: int) -> list[Payload]:
    rows = tx.fetch_all(
        "SELECT content_hash, content::text, seq "
        "FROM interaction_payloads WHERE seq > %s ORDER BY seq ASC LIMIT %s",
        (cursor, limit),
    )
    return [Payload(content_hash=r[0], content=json_numbers.loads(r[1]), seq=int(r[2])) for r in rows]


def _spec() -> _driver.StreamSpec[Payload]:
    return _driver.StreamSpec(
        notify_channel=NOTIFY_CHANNEL,
        processor_name=PROCESSOR_NAME,
        fetch_batch=_fetch_batch,
        process_item=process_payload,
        item_seq=lambda payload: payload.seq,
        poll_seconds=POLL_SECONDS,
        batch_size=_DRAIN_BATCH,
    )


def read_cursor(tx: db.Transaction) -> int:
    return _driver.read_cursor(tx, PROCESSOR_NAME)


class ModelLoadFailed(Exception):
    """The classifier could not load its configured model."""


def _advance(tx: db.Transaction, seq: int | None) -> None:
    if seq is not None and seq > read_cursor(tx):
        _driver.advance_cursor(tx, PROCESSOR_NAME, seq)


def _claim(tx: db.Transaction, payload: Payload, cursor_seq: int | None, model_version: int) -> UUID | None:
    # The priority verdict worker also locks this row before deciding whether
    # to infer. The two paths then see each other's committed head or verdict.
    tx.execute(
        "SELECT 1 FROM interaction_payloads WHERE content_hash = %s AND seq = %s FOR UPDATE",
        (payload.content_hash, payload.seq),
    )
    # The explicit model-refresh runbook can clear verdicts and reset the cursor.
    # Keep its previous successful attempt as history and allow the new scan.
    tx.execute(
        """
        UPDATE payload_classification_attempts a SET current = FALSE
        WHERE a.content_hash = %s AND a.payload_seq = %s AND a.current AND a.state = 'complete'
          AND NOT EXISTS (SELECT 1 FROM payload_classifications c WHERE c.content_hash = a.content_hash)
        """,
        (payload.content_hash, payload.seq),
    )
    attempt = uuid4()
    row = tx.fetch_one(
        """
        INSERT INTO payload_classification_attempts
            (attempt_id, content_hash, payload_seq, model_version, state, started_at)
        SELECT %s, p.content_hash, p.seq, %s, 'running', clock_timestamp()
        FROM interaction_payloads p
        WHERE p.content_hash = %s AND p.seq = %s
          AND NOT EXISTS (SELECT 1 FROM payload_classifications c WHERE c.content_hash = p.content_hash)
        ON CONFLICT (content_hash, payload_seq) WHERE current DO NOTHING
        RETURNING attempt_id
        """,
        (attempt, model_version, payload.content_hash, payload.seq),
    )
    if row is None:
        _advance(tx, cursor_seq)
        return None
    return attempt


def _finish(
    tx: db.Transaction,
    payload: Payload,
    attempt: UUID,
    result: verdict.Verdict | None,
    reason: str | None,
    cursor_seq: int | None,
) -> None:
    active = tx.fetch_one(
        """
        SELECT retry_of, retry_scope FROM payload_classification_attempts
        WHERE attempt_id = %s AND current AND state = 'running'
        """,
        (attempt,),
    )
    if active is None:
        raise db.LockLost("Classification attempt is no longer owned by this worker")
    previous, scope = active
    current_target = scope is None or retry_target_is_current(tx, scope, payload.content_hash, payload.seq)
    exists = tx.fetch_one(
        "SELECT 1 FROM interaction_payloads WHERE content_hash = %s AND seq = %s FOR KEY SHARE",
        (payload.content_hash, payload.seq),
    )
    if exists is None or not current_target:
        state = "superseded"
    elif reason:
        state = "failed"
    else:
        assert result is not None
        state = "complete"
    row = tx.fetch_one(
        """
        UPDATE payload_classification_attempts
        SET state = %s, failure_reason = %s, completed_at = clock_timestamp(),
            current = %s
        WHERE attempt_id = %s AND current AND state = 'running'
        RETURNING 1
        """,
        (state, reason, state != "superseded", attempt),
    )
    if row is None:
        raise db.LockLost("Classification attempt is no longer owned by this worker")
    if state == "superseded" and previous is not None:
        tx.execute("UPDATE payload_classification_attempts SET current = TRUE WHERE attempt_id = %s", (previous,))
    if result is not None and state == "complete":
        _write_verdict(tx, payload, result)
        if previous is not None:
            refresh_dependents(tx, payload.content_hash)
    elif state == "failed":
        refresh_dependents(tx, payload.content_hash)
        tx.execute("SELECT pg_notify(%s, '')", (LEG_READY_CHANNEL,))
    _advance(tx, cursor_seq)


def refresh_dependents(tx: db.Transaction, payload_hash: str) -> None:
    """Redrive readers already past legs using this shared payload."""
    tx.execute(
        """
        SELECT dg_queue_label_trace(trace_id) FROM (
            SELECT DISTINCT i.trace_id FROM interaction_legs l
            JOIN interactions i ON i.id = l.interaction_id
            WHERE l.payload_hash = %s ORDER BY i.trace_id
        ) traces
        """,
        (payload_hash,),
    )
    tx.execute(
        """
        SELECT dg_queue_interaction_risk(interaction_id) FROM (
            SELECT DISTINCT interaction_id FROM interaction_legs
            WHERE payload_hash = %s ORDER BY interaction_id
        ) affected
        """,
        (payload_hash,),
    )


def _process_attempt(
    payload: Payload, attempt: UUID, detector: Detector | None, model_version: int,
    lock: db.SessionLock | None, *, cursor_seq: int | None,
) -> None:
    result = None
    reason = None
    try:
        result = _classify(payload, detector, model_version)
    except ModelLoadFailed:
        reason = "model_load_failed"
    except Exception as exc:
        reason = "inference_failed"
        _LOG.warning("Classification failed for %s (%s)", payload.content_hash, type(exc).__name__)
    operation = lock.transaction if lock is not None else db.transaction
    with operation() as tx:
        _finish(tx, payload, attempt, result, reason, cursor_seq)


def _claim_retry(tx: db.Transaction, model_version: int) -> tuple[Payload, UUID] | None:
    row = tx.fetch_one(
        """
        SELECT a.attempt_id, a.content_hash, a.payload_seq, a.retry_scope
        FROM payload_classification_attempts a
        WHERE a.current AND a.state = 'queued'
        ORDER BY a.queued_at, a.attempt_id
        LIMIT 1
        """
    )
    if row is None:
        return None
    attempt, payload_hash, payload_seq, scope = row
    current = retry_target_is_current(tx, scope, payload_hash, payload_seq)
    claimed = tx.fetch_one(
        """
        UPDATE payload_classification_attempts
        SET state = 'running', model_version = %s, started_at = clock_timestamp()
        WHERE attempt_id = %s AND current AND state = 'queued'
        RETURNING 1
        """,
        (model_version, attempt),
    )
    if claimed is None:
        return None
    payload = tx.fetch_one(
        "SELECT content::text FROM interaction_payloads WHERE content_hash = %s AND seq = %s",
        (payload_hash, payload_seq),
    ) if current else None
    if payload is None:
        _finish(tx, Payload(payload_hash, None, payload_seq), attempt, None, None, None)
        return None
    return Payload(payload_hash, json_numbers.loads(payload[0]), payload_seq), attempt


def _recover(lock: db.SessionLock) -> None:
    with lock.transaction() as tx:
        rows = tx.fetch_all(
            """
            SELECT attempt_id, content_hash, payload_seq, retry_of
            FROM payload_classification_attempts WHERE current AND state = 'running'
            """
        )
        for attempt, payload_hash, seq, retry_of in rows:
            _finish(
                tx, Payload(payload_hash, None, seq), attempt, None, "worker_lost",
                seq if retry_of is None else None,
            )


def _drain(
    spec: _driver.StreamSpec[Payload], cursor: int, detector: Detector | None, model_version: int,
    lock: db.SessionLock | None = None, stop: threading.Event | None = None,
) -> int:
    operation = lock.transaction if lock is not None else db.transaction
    while stop is None or not stop.is_set():
        with operation() as tx:
            retry = _claim_retry(tx, model_version)
        if retry is not None:
            payload, attempt = retry
            _process_attempt(payload, attempt, detector, model_version, lock, cursor_seq=None)
            continue
        with db.transaction() as tx:
            batch = spec.fetch_batch(tx, cursor, spec.batch_size)
        if not batch:
            break
        for payload in batch:
            if stop is not None and stop.is_set():
                return cursor
            with operation() as tx:
                attempt = _claim(tx, payload, payload.seq, model_version)
            if attempt is not None:
                _process_attempt(payload, attempt, detector, model_version, lock, cursor_seq=payload.seq)
            cursor = payload.seq
    return cursor


def drain(
    cursor: int,
    detector: Detector | None = None,
    model_version: int = STUB_MODEL_VERSION,
) -> int:
    """Process the payload stream to its current end."""
    return _drain(_spec(), cursor, detector, model_version)


def run(
    stop_event: threading.Event,
    dsn: str,
    detector: Detector | None = None,
    model_version: int = STUB_MODEL_VERSION,
) -> None:
    """Process the native payload stream under a single worker session."""
    try:
        with db.session_lock(_LOCK_NAME, dsn, stop=stop_event) as lock:
            _recover(lock)
            _driver.run(
                _spec(), stop_event, dsn,
                drain_fn=lambda spec, cursor: _drain(spec, cursor, detector, model_version, lock, stop_event),
            )
    except db.LockWaitStopped:
        return
