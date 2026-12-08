"""Stream-agnostic cursor-driven drain/poll/LISTEN-wake loop (issue #75).

Extracted verbatim (behaviour-preserving) from the P-interactions driver so a
second Layer-2 processor — P-classification (CONTEXT.md) — reuses the proven
loop rather than copying it. The loop knows nothing about spans, interactions,
or payloads: it is parameterized by a :class:`StreamSpec` that supplies the four
stream-specific things — the NOTIFY channel, the ``processor_state`` cursor row
name, a batch-fetch function, and a per-item process function — plus a small
``item_seq`` accessor so the loop can advance the cursor generically.

The loop drains a source table by ``seq`` and processes each item end-to-end.
Each item is handled in ONE transaction that runs the stream's per-item
procedure AND advances the durable cursor (``processor_state``) — together, so a
crash mid-item commits nothing and the restart re-processes from the same cursor
(ADR-0007 recovery; the per-item procedure is expected to be idempotent). This
"one item, one transaction, cursor advances with the write" contract is the
load-bearing invariant every consumer inherits.

The loop wakes on two signals (issue #71): a Postgres ``LISTEN`` notification on
the stream's channel (fired by an insert trigger when new rows land), and a
periodic poll timeout as the backstop. Both lead to the same action — drain
whatever is past the cursor — so the notification carries no payload and its
count is irrelevant. Correctness depends only on the poll backstop; the
``LISTEN`` wake just removes latency. If the listen connection cannot be opened
or drops mid-run, the loop falls back to pure polling and still makes progress.
"""

from __future__ import annotations

import dataclasses
import logging
import threading
from collections.abc import Callable
from typing import Any, Generic, TypeVar

from data_governance import db

log = logging.getLogger(__name__)

# The stream's item type. Opaque to the loop: it fetches items via the spec's
# ``fetch_batch``, hands each to ``process_item``, and reads its seq via
# ``item_seq`` to advance the cursor.
T = TypeVar("T")

# Loop defaults, shared by every stream unless the spec overrides them. A drain
# batch is a read-ahead window; each item within it is still its own
# transaction, so batch size trades round-trips against memory, not atomicity.
DEFAULT_POLL_SECONDS = 5.0
DEFAULT_BATCH_SIZE = 500


@dataclasses.dataclass(frozen=True)
class StreamSpec(Generic[T]):
    """Everything the shared loop needs to drive one processor's stream.

    Attributes:
        notify_channel: the Postgres ``LISTEN`` channel the source table's insert
            trigger notifies on (low-latency wake; the poll backstop is the
            correctness guarantee, so the channel only removes latency).
        processor_name: the ``processor_state.processor_name`` cursor row for this
            stream. The loop reads and advances ``last_processed_seq`` under it.
        fetch_batch: ``(tx, cursor, limit) -> list[item]`` — the items with
            ``seq > cursor`` in ascending ``seq`` order, at most ``limit`` of
            them. Runs in its own short read transaction (not the per-item one).
        process_item: ``(tx, item) -> None`` — the stream's per-item procedure,
            run inside the per-item transaction the loop owns. Must be idempotent
            (a crash re-processes the last item from the same cursor). Must NOT
            advance the cursor itself — the loop does that in the same ``tx``.
        item_seq: ``item -> int`` — the item's ``seq``, used to advance the
            cursor after ``process_item`` succeeds.
        poll_seconds: idle sleep between drains / max LISTEN wait per iteration.
        batch_size: how many items to read per drain batch.
    """

    notify_channel: str
    processor_name: str
    fetch_batch: Callable[[db.Transaction, int, int], list[T]]
    process_item: Callable[[db.Transaction, T], None]
    item_seq: Callable[[T], int]
    poll_seconds: float = DEFAULT_POLL_SECONDS
    batch_size: int = DEFAULT_BATCH_SIZE


def read_cursor(tx: db.Transaction, processor_name: str) -> int:
    """Read the durable cursor for *processor_name* (0 if the row is absent)."""
    row = tx.fetch_one(
        "SELECT last_processed_seq FROM processor_state WHERE processor_name = %s",
        (processor_name,),
    )
    return int(row[0]) if row else 0


def advance_cursor(tx: db.Transaction, processor_name: str, seq: int) -> None:
    """Advance the durable cursor to *seq* within *tx*.

    Called by :func:`drain` inside the per-item transaction, so the cursor
    advance commits atomically with the item's derived writes (ADR-0007).
    """
    tx.execute(
        "INSERT INTO processor_state (processor_name, last_processed_seq, updated_at) "
        "VALUES (%s, %s, now()) ON CONFLICT (processor_name) DO UPDATE SET "
        "last_processed_seq = EXCLUDED.last_processed_seq, updated_at = now()",
        (processor_name, seq),
    )


def read_stamp(tx: db.Transaction, processor_name: str) -> tuple[int, Any]:
    """The cursor row's seq and stamp (creating the row at 0 if absent), read
    before the unit of work that :func:`advance_from` fences."""
    tx.execute(
        "INSERT INTO processor_state (processor_name, last_processed_seq, updated_at) "
        "VALUES (%s, 0, now()) ON CONFLICT (processor_name) DO NOTHING",
        (processor_name,),
    )
    row = tx.fetch_one(
        "SELECT last_processed_seq, updated_at FROM processor_state WHERE processor_name = %s",
        (processor_name,),
    )
    return int(row[0]), row[1]


def advance_from(tx: db.Transaction, processor_name: str, expected: int, seq: int, stamp: Any) -> None:
    """Advance the durable cursor from *expected* to *seq* and restamp the row, or
    raise :class:`~data_governance.db.LockLost` if it no longer reads *expected* and
    *stamp*: every fenced unit restamps it, so that is any other write since the
    unit read the stamp (:func:`read_stamp`), including one that left the cursor
    where it was.

    A sole-consumer lock check and the unit's transaction run on different
    connections: a consumer that stalls between them can lose its lock while a
    replacement does the same work. Together the two calls fence the unit from its
    stamp read on: this update holds the cursor row's lock until the unit ends, so a
    :func:`read_stamp` meanwhile waits for that commit, and a unit that finds the row
    written since its read rolls back whole instead of landing an older result and
    moving the cursor backwards. A stall before :func:`read_stamp` is not fenced: the
    stalled unit reads the replacement's stamp, and the row lock orders the two units
    one after the other."""
    if tx.fetch_one(
        "UPDATE processor_state SET last_processed_seq = %s, updated_at = clock_timestamp() "
        "WHERE processor_name = %s AND last_processed_seq = %s AND updated_at = %s RETURNING 1",
        (seq, processor_name, expected, stamp),
    ) is None:
        raise db.LockLost(
            f"{processor_name} cursor row moved from seq {expected}: another writer"
        )


def drain(spec: StreamSpec[T], cursor: int) -> int:
    """Process every item past *cursor*, one transaction per item. Returns the
    new cursor (the seq of the last item processed, or *cursor* if none).

    Each item is processed AND its cursor advance committed in the same
    transaction, so a crash mid-item commits nothing (ADR-0007).
    """
    while True:
        # Read the next batch in its own short transaction; each item is then
        # processed (and the cursor advanced) in its own transaction.
        with db.transaction() as tx:
            batch = spec.fetch_batch(tx, cursor, spec.batch_size)
        if not batch:
            return cursor
        for item in batch:
            with db.transaction() as tx:
                spec.process_item(tx, item)
                advance_cursor(tx, spec.processor_name, spec.item_seq(item))
            cursor = spec.item_seq(item)
        if len(batch) < spec.batch_size:
            return cursor


# A drain function the run machinery calls each wake. Defaults to :func:`drain`
# (the standard monotonic advance-to-max-seq). The leg-readiness consumer passes
# its OWN bespoke contiguous-prefix drain here (issue #123, ADR-0027): it is the
# one stream whose advance is non-monotonic in ``seq``, so it cannot reuse
# :func:`drain`, but it CAN reuse this run/LISTEN/poll wake machinery by supplying
# its drain through this seam. ``(spec, cursor) -> new_cursor``.
DrainFn = Callable[["StreamSpec[T]", int], int]


def _poll_loop(
    spec: StreamSpec[T],
    stop_event: threading.Event,
    cursor: int,
    drain_fn: "DrainFn" = drain,
) -> int:
    """Pure poll-drain loop (the backstop). Sleeps up to ``poll_seconds`` between
    drains. Used when no LISTEN connection is available. Returns the cursor.

    *drain_fn* defaults to :func:`drain`; the leg-readiness consumer passes its
    bespoke contiguous-prefix drain (issue #123)."""
    while not stop_event.is_set():
        cursor = drain_fn(spec, cursor)
        stop_event.wait(timeout=spec.poll_seconds)
    return cursor


class _ListenUnavailable(Exception):
    """Internal signal: the LISTEN connection could not be opened, or dropped mid-run.

    Raised only for connection-class failures of the LISTEN side; carries the
    original error as ``__cause__``. Keeps the LISTEN-wake fallback in
    :func:`run` from ever catching a :func:`drain` error (a pool/DB fault),
    which must surface, not be downgraded to poll-only.
    """


def _wake_loop(
    spec: StreamSpec[T],
    stop_event: threading.Event,
    cursor: int,
    dsn: str,
    drain_fn: "DrainFn" = drain,
) -> int:
    """LISTEN-driven drain loop. Returns the cursor when *stop_event* is set.

    Wraps ONLY the LISTEN-connection operations (open + wait) in connection-error
    handling, re-raising those as :class:`_ListenUnavailable`. The drain is called
    outside that boundary, so a pool/DB fault during drain propagates unchanged and
    is never misclassified as a LISTEN-wake failure.

    *drain_fn* defaults to :func:`drain`; the leg-readiness consumer passes its
    bespoke contiguous-prefix drain (issue #123).
    """
    try:
        listen_cm = db.listen(spec.notify_channel, dsn)
        listener = listen_cm.__enter__()
    except Exception as exc:  # noqa: BLE001 — open failure → maybe fall back
        if db.is_connection_error(exc):
            raise _ListenUnavailable(str(exc)) from exc
        raise
    try:
        log.info("%s processor listening on %r", spec.processor_name, spec.notify_channel)
        while not stop_event.is_set():
            # Wake on a notification or the poll timeout; the reason is
            # irrelevant — we always drain. A LISTEN-connection error here
            # becomes _ListenUnavailable so run() can fall back to poll-only.
            try:
                listener.wait(spec.poll_seconds)
            except Exception as exc:  # noqa: BLE001 — wait failure → maybe fall back
                if db.is_connection_error(exc):
                    raise _ListenUnavailable(str(exc)) from exc
                raise
            # Outside the listen-error boundary: drain exceptions propagate.
            cursor = drain_fn(spec, cursor)
    finally:
        listen_cm.__exit__(None, None, None)
    return cursor


def run(
    spec: StreamSpec[T],
    stop_event: threading.Event,
    dsn: str,
    drain_fn: "DrainFn" = drain,
) -> None:
    """Wake-driven drain loop for *spec*. Returns when *stop_event* is set.

    Drains once, then waits for either a ``LISTEN`` notification (low latency)
    or the poll timeout (backstop) before each subsequent drain. *dsn* is the
    libpq URL for the dedicated LISTEN connection (the pool's connections are
    the wrong shape — ADR-0015); the drain itself still uses the pool.

    If the LISTEN connection cannot be opened or drops mid-run, falls back to a
    pure poll loop (:func:`_poll_loop`) for the rest of the run — the poll
    backstop guarantees progress, so a missing/severed NOTIFY only costs
    latency (issue #71).

    *drain_fn* is the drain the loop invokes on each wake; it defaults to
    :func:`drain` (monotonic advance-to-max-seq). The leg-readiness consumer
    passes its bespoke contiguous-prefix drain here (issue #123, ADR-0027) — the
    one stream whose advance is non-monotonic in ``seq`` — so it reuses this whole
    LISTEN/poll wake machinery without duplicating it.
    """
    with db.transaction() as tx:
        cursor = read_cursor(tx, spec.processor_name)
    log.info("%s processor starting at cursor seq=%d", spec.processor_name, cursor)

    # Drain anything already past the cursor before we start waiting, so an item
    # that landed before LISTEN was registered is not stranded until the first
    # poll timeout.
    cursor = drain_fn(spec, cursor)

    # Wake loop, falling back to poll-only if the LISTEN connection is
    # unavailable. Only a LISTEN-connection failure triggers the fallback —
    # drain errors propagate out of run() unchanged (a drain failure is a
    # pool/DB fault, not a LISTEN-wake fault, and must not be misreported as
    # one or silently downgraded to polling).
    try:
        cursor = _wake_loop(spec, stop_event, cursor, dsn, drain_fn)
    except _ListenUnavailable as exc:
        log.warning(
            "LISTEN wake unavailable (%s); falling back to poll-only drain "
            "(every %.0fs). Correctness is unaffected; only latency rises.",
            exc.__cause__,
            spec.poll_seconds,
        )
        cursor = _poll_loop(spec, stop_event, cursor, drain_fn)

    log.info("%s processor stopped at cursor seq=%d", spec.processor_name, cursor)
