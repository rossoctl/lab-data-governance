"""Shared transaction protocol for writers of native entities, legs and payloads."""

from collections.abc import Iterable

from data_governance import db
from data_governance.processors.trace_lock import lock_traces


def lock_publication(tx: db.Transaction, trace_ids: Iterable[str]) -> None:
    """Take publication coordination, then all affected native context locks.

    Call in a READ COMMITTED transaction after preparing the projection and
    before locking or mutating native rows, heads, references or queues. Hold
    the locks through commit. The database defaults allocate each native stream
    sequence under the same publication lock, so later allocations cannot
    become visible while an earlier publication is pending.
    """
    tx.execute("SELECT dg_lock_native_publication()")
    lock_traces(tx, trace_ids)
