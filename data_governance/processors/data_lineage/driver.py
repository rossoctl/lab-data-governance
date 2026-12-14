"""P-data-lineage adapter over the shared cursor-driven driver (issue #117).

The generic drain/poll/LISTEN-wake loop lives in
:mod:`data_governance.processors._driver`; this module supplies the data-lineage
*stream spec* — the ``interaction_legs`` batch-fetch, the per-leg procedure, and
the ``dg_legs_inserted`` channel (migration 0012) / ``data_lineage`` cursor name —
mirroring the P-classification adapter (``processors/classification/driver.py``).

**Re-derive-per-leg.** The shared loop's grain is one item, one transaction; data
lineage's grain is a whole trace (``inbound(i)`` spans every earlier leg of the
trace — ADR-0028 D1). So on each arriving leg we re-derive its ENTIRE trace: read
every leg of the trace with its parent's caller/callee, run the pure traversal
(:func:`traversal.derive_trace_lineage`), upsert every resulting row, all in the one
transaction the loop owns, then let the loop advance the cursor to that leg's seq.
This is the ``interactions/graph_driver.py`` precedent verbatim, and it needs no new
machinery: the derivation is idempotent because the key is deterministic
(``(interaction_id, leg_type)``) and the write is ``ON CONFLICT ... DO UPDATE``, so
re-deriving a trace as its later legs arrive converges rather than duplicating.

The upsert must take the DO UPDATE path (not DO NOTHING): re-derivation genuinely
changes a leg's lineage as its trace fills in, and ``interaction_legs`` rows are
themselves rewritten in place when P-interactions re-derives a trace — which is why
migration 0012's NOTIFY trigger covers UPDATE as well as INSERT. Insert-if-absent
would freeze the first, most partial answer.

**The drain has three arms** (:func:`_drain_spec`, issues #137 and #279). The cursor
arm handles new legs with ``seq > cursor``. The durable dirty-trace queue replays
traces when a parent, endpoint, payload or occurrence time is corrected, or a leg
is deleted, without a new leg ``seq``. It also takes a new leg the cursor may never
offer: one whose supplied ``seq`` (a graph edge ordinal) is at or below the cursor
or another leg's ``seq``. Migration 0026 also queues existing traces for a
causal-order backfill. The stale sweep handles an entity that lands after its leg
was consumed.
All three use the same whole-trace derivation; only the cursor arm advances the
ingestion cursor. Earlier reasons for the non-cursored arms include:

- P-interactions preserves a leg's ``seq`` across a re-derive (replay determinism), so
  a leg **rewritten in place** sits behind the cursor and the 0012 wake finds nothing
  past it — leaving lineage derived from the old payload while the trace still claims
  ``complete``.
- A leg whose **producer entity row had not landed yet** is skipped without a lineage
  row (``traversal`` treats an unknown producer as a skip, not a D6 gap) and the cursor
  advances past it anyway. An entity landing later is not a legs write, so nothing
  wakes us for it.
- A re-derive can **retarget** a leg's caller/callee under an unchanged payload, so the
  stored lineage names the wrong entity.

The queue records corrections directly. :func:`_fetch_stale_traces` additionally
detects missing rows and payload/producer drift, including changes from older
deployments. Its predicates and the queue generation provide crash-safe state
without rewinding the cursor.

**Upserting alone is not enough once a derivation can get SHORTER** (ADR-0028 D6's
absent-payload cutoff, issue #120). So for a leg whose trace has legs to derive,
``process_leg`` writes three things: the upsert above, a delete of the trace's rows
**that this derivation did not produce** (:func:`_delete_stale` — scoped by set
membership, never by ``seq >= stop``), and the trace-level status in
``lineage_trace_status`` (migration 0014). Why the delete exists and why its scoping
must be set membership: ADR-0028 D9. All three writes share the loop's one
transaction, so a trace's metadata and its coverage claim can never disagree. A
trace with no remaining legs has no new derived rows and has any previous status
row removed; absence is how *unknown* is expressed (ADR-0028 D6).

**Trace scoping needs a join.** ``interaction_legs`` has no ``trace_id`` (ADR-0025
puts identity on the parent), so both the arriving leg's trace and the trace's legs
are reached through ``interactions``. Getting that wrong would pull unrelated traces
into one lineage graph — a false cross-trace data-flow claim, which is the one thing
a governance tool must not make (inter-trace lineage is Step II, deferred).

**The matcher is resolved through the public contract only** — one
:func:`data_governance.matching.get_matcher` call per drain, never an import of a
matcher implementation (ADR-0028: lineage does not know how matching decides).

Trade-off, accepted as in the graph driver: re-deriving a trace once per newly
arrived leg is more CPU than an incremental derivation. It is always consistent and
simple; debounce/trace-idle batching is a later optimisation.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import threading

from data_governance import db, json_numbers
from data_governance.matching import Matcher, get_matcher
from data_governance.processors import _driver
from data_governance.processors.trace_lock import lock_trace

from . import traversal
from .traversal import Entity, Leg

log = logging.getLogger(__name__)

# The durable ``processor_state`` cursor row for this stream. Distinct from
# "interactions" and "classification" so all three Layer-2 processors keep
# independent cursors.
PROCESSOR_NAME = "data_lineage"

# Channel the legs-write trigger (migration 0012) notifies on. Must match the
# ``pg_notify('dg_legs_inserted', '')`` in dg_notify_legs().
NOTIFY_CHANNEL = "dg_legs_inserted"

# Idle sleep between drains / max LISTEN wait (poll backstop). Module-level so a
# test can shrink it; the spec reads it at build time.
POLL_SECONDS = 5.0

# How many legs to pull per drain batch (each is still its own transaction).
_DRAIN_BATCH = 500


@dataclasses.dataclass(frozen=True)
class ArrivingLeg:
    """One row of the ``interaction_legs`` stream as this processor reads it: the
    ``trace_id`` (joined in from the parent — the legs table has none) that
    identifies the trace to re-derive, and the ``seq`` the loop advances by."""

    trace_id: str
    seq: int


def load_trace(tx: db.Transaction, trace_id: str) -> tuple[list[Leg], dict[str, Entity]]:
    """Every leg of *trace_id* (with its parent's caller/callee) plus the entities
    they reference, read within the caller's transaction so the re-derivation sees a
    consistent snapshot with the cursor advance.

    The join through ``interactions`` is what scopes the read to one trace and what
    supplies the caller/callee identity the traversal routes on (ADR-0025 keeps both
    on the parent). Parent links and occurrence times also feed the traversal's
    causal ordering; SQL row order has no execution meaning, so the read has no
    ``ORDER BY``.

    The read takes no row locks. A reconciliation deletion of these rows is held
    off by the trace's writer lock, which :func:`process_leg` takes before calling
    this (:mod:`data_governance.processors.trace_lock`). Row locks here would
    deadlock against the reconciler's DELETE, and would rewrite every row of the
    trace on every re-derivation.

    Payload *content* is loaded separately by :func:`load_payloads` — it is needed
    only to feed the matcher, and the default matcher reads neither argument, so
    keeping it out of this read makes the structural half of the derivation
    independently readable (and independently testable).
    """
    rows = tx.fetch_all(
        "SELECT l.interaction_id, l.leg_type::text, l.seq, "
        "       i.caller_entity_id, i.callee_entity_id, l.payload_hash, "
        "       i.parent_interaction_id, l.occurred_at "
        "FROM interaction_legs l "
        "JOIN interactions i ON i.id = l.interaction_id "
        "WHERE i.trace_id = %s",
        (trace_id,),
    )
    legs = [
        Leg(
            interaction_id=r[0],
            leg_type=r[1],
            seq=int(r[2]),
            caller_entity_id=r[3],
            callee_entity_id=r[4],
            payload_hash=r[5],
            parent_interaction_id=r[6],
            occurred_at=r[7],
        )
        for r in rows
    ]
    entity_ids = {leg.caller_entity_id for leg in legs} | {
        leg.callee_entity_id for leg in legs
    }
    entities: dict[str, Entity] = {}
    if entity_ids:
        placeholders = ", ".join(["%s"] * len(entity_ids))
        erows = tx.fetch_all(
            f"SELECT id, natural_key, kind::text FROM entities WHERE id IN ({placeholders})",
            list(entity_ids),
        )
        entities = {
            r[0]: Entity(id=r[0], natural_key=r[1], kind=r[2]) for r in erows
        }
    return legs, entities


def load_payloads(tx: db.Transaction, legs: list[Leg]) -> dict[str, object]:
    """The stored ``content`` of every payload *legs* reference, by ``content_hash``.

    This is what the matcher actually compares (the spec's ``match(payload_a,
    payload_b)`` is over payload content, not over hashes). The default matcher
    reads neither argument, so this read buys nothing today — it exists so that
    swapping in a real, content-reading matcher stays a pure configuration change
    (ADR-0028), rather than requiring a new read here at that point.

    A hash with no ``interaction_payloads`` row simply does not appear in the map;
    the traversal then falls back to the hash itself, which the matching contract
    permits (a payload is opaque to it).
    """
    hashes = {leg.payload_hash for leg in legs if leg.payload_hash is not None}
    if not hashes:
        return {}
    placeholders = ", ".join(["%s"] * len(hashes))
    rows = tx.fetch_all(
        f"SELECT content_hash, content::text FROM interaction_payloads "
        f"WHERE content_hash IN ({placeholders})",
        list(hashes),
    )
    return {payload_hash: json_numbers.loads(content) for payload_hash, content in rows}


def process_leg(tx: db.Transaction, leg: ArrivingLeg, matcher: Matcher) -> None:
    """Re-derive *leg*'s whole trace's data lineage and persist it, within *tx*.

    The caller (the shared loop) owns the transaction and advances the cursor in the
    same *tx*, so the derived writes and the cursor advance commit atomically
    (ADR-0007 recovery). Idempotent: the ``(interaction_id, leg_type)`` key is
    deterministic and the write upserts, so re-deriving converges.

    Three writes, all in *tx* so a trace's metadata and its coverage status can
    never disagree: upsert the derived rows, **delete** any of this trace's rows the
    derivation no longer covers, and upsert the trace's ``complete``/``partial``
    status (ADR-0028 D6, issue #120). Together they make the persisted lineage of a
    trace exactly the derivation's output — no more, so a shrinking derivation
    genuinely shrinks the answer.

    A trace with no legs clears its previous coverage claim, if any: after
    reconciliation deletes its last leg, an old ``complete`` claim is false.

    The trace's writer lock is taken first and held until *tx* ends, so sidecar
    reconciliation cannot delete the trace's legs between this read and the writes
    (:mod:`data_governance.processors.trace_lock`). Every arm of the drain (cursor,
    dirty queue, stale sweep) runs one trace per transaction through here.
    """
    lock_trace(tx, leg.trace_id)
    legs, entities = load_trace(tx, leg.trace_id)
    if not legs:
        # An earlier derivation may have covered legs that were later deleted.
        # The deletion triggers remove those legs' metadata; remove the old
        # coverage claim too. A trace we cannot see must read as unknown, never
        # as complete (ADR-0028 D6 "Reading the status").
        tx.execute("DELETE FROM lineage_trace_status WHERE trace_id = %s", (leg.trace_id,))
        return
    result = traversal.derive_trace_lineage(
        legs,
        entities,
        matcher=matcher,
        payloads=load_payloads(tx, legs),
    )
    seq_by_key = {(item.interaction_id, item.leg_type): item.seq for item in legs}
    hash_by_key = {
        (item.interaction_id, item.leg_type): item.payload_hash for item in legs
    }
    for (interaction_id, leg_type), derived in result.legs.items():
        _upsert(
            tx,
            interaction_id=interaction_id,
            leg_type=leg_type,
            lineage=derived.lineage,
            payload_hash=hash_by_key[(interaction_id, leg_type)],
            seq=seq_by_key[(interaction_id, leg_type)],
        )
    _delete_stale(tx, leg.trace_id, set(result.legs))
    _upsert_status(tx, leg.trace_id, result)


def _delete_stale(
    tx: db.Transaction, trace_id: str, derived_keys: set[traversal.LegKey]
) -> None:
    """Drop *trace_id*'s **stale** lineage rows — those this derivation did not
    produce, left behind by an earlier and longer one.

    Why the delete exists at all (a derivation can shrink, and an upsert is silent
    about rows it is not producing) is ADR-0028 D9. Two things a reader editing this
    function needs on the spot:

    **Do NOT rewrite this as ``seq >= stop``.** A ``seq``-threshold delete would
    spare exactly the rows it must remove. ``seq`` answers "when did this leg first
    appear in the stream", not "where does it sit in this derivation": the cutoff
    moves as payloads arrive and legs are rewritten, so rows written under an earlier,
    longer derivation do not occupy any predictable ``seq`` range relative to the
    current stop. Set membership — "not in ``derived_keys``" — is the only correct
    condition. Delete triggers handle rows whose leg or interaction has vanished
    before this join can see them.

    (A rewritten leg KEEPS its ``seq`` — ``interactions/state.py`` preserves it for
    replay determinism, which is the whole reason :func:`_fetch_stale_traces` has to
    exist. So a ``seq`` threshold would not even reliably separate a rewrite's before
    and after.)

    **Scope through ``interactions``.** ``lineage_metadata`` has no ``trace_id``
    (ADR-0025 keeps identity on the parent), so the join is load-bearing: getting it
    wrong would delete another trace's evidence.
    """
    # The covered set is passed as two parallel TEXT[] arrays rather than an
    # expanded `NOT IN ((%s, %s), ...)`: one placeholder pair regardless of trace
    # size (a long trace would otherwise generate hundreds of parameters), and it
    # degenerates correctly to "delete everything" for an empty prefix — which is a
    # real case, the gap landing on the trace's first leg.
    kept_interaction_ids = [key[0] for key in derived_keys]
    kept_leg_types = [key[1] for key in derived_keys]
    tx.execute(
        "DELETE FROM lineage_metadata m USING interactions i "
        "WHERE i.id = m.interaction_id AND i.trace_id = %s "
        "AND NOT EXISTS ("
        "  SELECT 1 FROM unnest(%s::text[], %s::text[]) AS kept(interaction_id, leg_type)"
        "  WHERE kept.interaction_id = m.interaction_id"
        "    AND kept.leg_type = m.leg_type::text"
        ")",
        (trace_id, kept_interaction_ids, kept_leg_types),
    )


def _upsert_status(
    tx: db.Transaction, trace_id: str, result: traversal.TraceLineage
) -> None:
    """Record whether *trace_id*'s lineage covers the whole trace (ADR-0028 D6).

    One row per trace (PK ``trace_id``), so this upsert is the entire idempotency
    story: the partial→complete transition, when a late payload arrives, is a plain
    overwrite of that single row with no earlier, longer answer left behind to
    shadow it. Why the status is persisted here rather than derived on read:
    ADR-0028 D8 (migration 0014).

    ``stopped_at_seq`` identifies the cutoff leg by its durable ingestion cursor;
    ``prefix_leg_keys`` holds the causal prefix used for missing-row recovery.
    A complete trace writes NULL and an empty prefix. The table's CHECK pairs
    the status with ``stopped_at_seq``.

    Only ever called for a trace that actually derived something. A trace with
    no legs takes :func:`process_leg`'s early return instead, which DELETEs any
    status row an earlier derivation wrote (its legs may since have been
    deleted), so the read reports *unknown* rather than a stale ``complete``.
    """
    tx.execute(
        "INSERT INTO lineage_trace_status "
        "(trace_id, status, stopped_at_seq, prefix_leg_keys) "
        "VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (trace_id) DO UPDATE SET "
        "status = EXCLUDED.status, stopped_at_seq = EXCLUDED.stopped_at_seq, "
        "prefix_leg_keys = EXCLUDED.prefix_leg_keys",
        (
            trace_id,
            str(result.status),
            result.stopped_at_seq,
            [f"{iid}:{leg_type}" for iid, leg_type in result.prefix_leg_keys]
            if result.status == traversal.LineageStatus.PARTIAL else [],
        ),
    )


def _upsert(
    tx: db.Transaction,
    *,
    interaction_id: str,
    leg_type: str,
    lineage: traversal.DataLineage,
    payload_hash: str | None,
    seq: int,
) -> None:
    """Write one ``lineage_metadata`` row, overwriting any previous derivation.

    DO UPDATE rather than DO NOTHING: a re-derivation is the *point* (a trace's
    lineage sharpens as its later legs arrive, and P-interactions rewrites legs in
    place), so an insert-if-absent write would pin the first, most partial answer
    forever.

    The triple is serialized in the metadata's own terms: the source set and the
    entity set as TEXT[], and the ``data_source -> set<transformation>`` map as
    JSONB.

    **Every set is written SORTED, and the sort is serialization only — never
    meaning.** All three of ``data_sources``, ``entities`` and each
    transformation set are unordered per the spec ("the set of entities ... Note:
    this is unordered. In case an order is needed - it will need to be derived from
    the trace using an API"). They are sorted on the way out purely so a
    re-derivation of identical lineage produces byte-identical rows, which is what
    makes idempotency observable; order is insignificant, so pinning it costs
    nothing. A reader must not infer flow order from the array position — the
    derivation cannot supply one, and the array would be lying if it implied one.
    """
    tx.execute(
        "INSERT INTO lineage_metadata (interaction_id, leg_type, data_sources, "
        "source_transformations, entities, payload_hash, seq) "
        "VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s) "
        "ON CONFLICT (interaction_id, leg_type) DO UPDATE SET "
        "data_sources = EXCLUDED.data_sources, "
        "source_transformations = EXCLUDED.source_transformations, "
        "entities = EXCLUDED.entities, "
        "payload_hash = EXCLUDED.payload_hash, "
        "seq = EXCLUDED.seq",
        (
            interaction_id,
            leg_type,
            sorted(lineage.data_sources),
            json.dumps(
                {
                    source: sorted(str(t) for t in transformations)
                    for source, transformations in sorted(
                        lineage.source_transformations.items()
                    )
                }
            ),
            sorted(lineage.entities),
            payload_hash,
            seq,
        ),
    )


def _fetch_batch(tx: db.Transaction, cursor: int, limit: int) -> list[ArrivingLeg]:
    """Legs past *cursor* in ``seq`` order, each carrying its trace id.

    The ``trace_id`` comes from the parent ``interactions`` row (the legs table has
    none), so a leg whose parent is not yet visible is not fetched — it will be
    picked up when the parent lands and the leg is re-announced, or by the poll
    backstop after the parent's own write. That is the correct behaviour: without a
    parent there is no caller/callee and therefore no lineage to derive.
    """
    rows = tx.fetch_all(
        "SELECT i.trace_id, l.seq FROM interaction_legs l "
        "JOIN interactions i ON i.id = l.interaction_id "
        "WHERE l.seq > %s ORDER BY l.seq ASC LIMIT %s",
        (cursor, limit),
    )
    return [ArrivingLeg(trace_id=r[0], seq=int(r[1])) for r in rows]


def _fetch_stale_traces(tx: db.Transaction, cursor: int, limit: int) -> list[str]:
    """Trace ids holding at least one leg whose stored lineage no longer matches what
    the leg would derive today — a different payload, a missing row the cursor has
    already passed, or a retargeted producing entity (issue #137).

    *cursor* is the durable cursor at the time of the sweep. It is read, never
    advanced: it scopes predicate 2 below to legs arm 1 can no longer reach.

    **Why a second arm exists at all.** P-interactions rewrites a leg in place and
    deliberately PRESERVES its ``seq`` (``interactions/state.py`` omits ``seq`` from
    the upsert's ``DO UPDATE SET``, so replay and crash recovery cannot reshuffle
    seqs a consumer already delivered). :func:`_fetch_batch` drains ``seq > cursor``.
    A rewritten leg therefore sits *behind* the cursor: migration 0012's trigger does
    wake us, we drain, we find nothing past the cursor, and the lineage derived from
    the old payload survives — while ``lineage_trace_status`` still says
    ``complete``. Over-reporting is the safe direction for a governance tool; serving
    a stale origin claim as authoritative is not.

    **The predicate is the durable state.** Unlike the cursor arm, nothing records
    that this pass ran. It does not need to: ``lineage_metadata.payload_hash`` is the
    hash the row was derived from, so "stored hash != current hash" both detects the
    staleness and is cleared by fixing it. A crash mid-pass simply leaves the
    condition true and the next wake re-detects it. That is why this arm can safely
    skip the cursor advance that the shared loop's one-item-one-transaction contract
    normally provides.

    ``IS DISTINCT FROM`` rather than ``!=`` because ``payload_hash`` is nullable on
    both sides (an absent payload — ADR-0028 D6): plain ``!=`` is NULL-valued for a
    NULL operand, so a leg that gained or lost its payload would compare as "not
    stale" and never be revisited.

    **Three predicates, not one** — a leg can fall behind the cursor without its
    lineage having been derived at all, and the payload is not the only input a
    re-derive can change:

    1. *Hash drift* — a row exists and was derived from a different payload than the
       leg now carries. The original #137 case above.
    2. *Missing row past the cursor* — the leg was **consumed** (its ``seq`` is at or
       below the cursor, so arm 1 will never offer it again) but produced no
       ``lineage_metadata`` row. ``traversal.derive_trace_lineage`` skips a leg whose
       *producer entity* row has not landed yet — ``entities.get(...) is None``,
       deliberately NOT a D6 payload gap (see
       ``test_an_unknown_producer_is_not_a_payload_gap``) — and the driver then
       advances the cursor past it. The entity arriving later is not itself a legs
       write, so migration 0012's trigger does not fire; without this branch the leg
       has no lineage forever and the trace still reports ``complete``. This is also
       what recovers predicate 2's own precondition: once the entity lands, the leg is
       re-derived and gains the row it never had.

       **A missing row is only evidence of work when it is unexplained.** The
       traversal has THREE legitimate reasons to omit a row, and this branch has to
       except every one of them — a branch that fires on an omission the re-derivation
       cannot repair is an unbounded work loop, re-deriving the same trace on every
       wake forever. Each guard corresponds to one reason:

       - ``l.payload_hash IS NOT NULL`` — D6's absent-payload cutoff. Re-deriving
         cannot invent a payload.
       - ``p.natural_key IS NOT NULL`` — an unknown producer entity, the skip this
         predicate exists to recover. The subtlety: the skip is only *transient* if the
         entity eventually lands, and nothing guarantees it will (there is no FK on
         ``interactions.caller_entity_id``, so a dangling reference is representable).
         While the entity is absent the re-derivation reproduces the same skip, so
         without this guard the trace spins. Excepting it costs nothing: the moment the
         entity lands, ``p`` resolves and the leg is eligible again — the recovery path
         is the join, not a stored flag.
       - Causal-prefix membership in ``s.prefix_leg_keys`` — a row absent after the
         cutoff is expected, while a missing row before it needs replay. The prefix
         includes the cutoff leg, whose late payload can lift the truncation.

       All three are pinned: ``test_a_d6_truncated_trace_is_not_flagged_as_missing_rows``,
       ``test_a_never_arriving_producer_does_not_spin_the_stale_pass``, and
       ``test_a_repaired_payload_lifts_the_cutoff_and_the_trace_completes``.

       **What this predicate therefore does NOT fix.** A leg whose producer never
       arrives keeps no lineage row, and ``_upsert_status`` still records the trace
       ``complete`` (the traversal returns COMPLETE for an unknown-producer skip — see
       ``test_an_unknown_producer_is_not_a_payload_gap``, which pins that as
       deliberate). So the coverage claim over-reports for such a trace. That is a
       pre-existing property of the traversal's status rule, not something arm 2 can
       repair by re-deriving, and changing it means changing what an unknown producer
       *means* for coverage — an ADR-0028 D6 question, not a driver one.
    3. *Producer identity drift* — ``load_trace`` derives from
       ``interactions.caller_entity_id`` / ``callee_entity_id`` and the ``entities``
       row's ``natural_key``, none of which is the payload. P-interactions rewrites
       caller/callee in place under ``ON CONFLICT (id) DO UPDATE``
       (``interactions/state.py``), so a re-derive can retarget a leg to a different
       entity while every ``payload_hash`` stays identical — predicate 1 sees nothing
       and lineage naming the WRONG entity survives as ``complete``.

       The check is that the producing entity's current ``natural_key`` still appears
       in the row it supposedly produced — in ``data_sources`` (an INIT roots there)
       or in ``entities`` (a MERGE passes through there). It is deliberately a
       *containment* test rather than an equality one: the row holds sets, and which
       set the producer lands in is the algebra's business (D3/D11/D12), not this
       predicate's. ``p.natural_key IS NOT NULL`` guards the still-missing-entity case,
       which is predicate 2's to report, not this one's.

       **Known incompleteness**, in increasing order of how much it matters:

       - A retarget between two entities sharing a natural key. Impossible today — it
         is the ``entities`` unique key.
       - A ``kind`` change that alters only memory semantics with the name unchanged
         (``memory.accumulates``, D2). Real but narrow.
       - **A retarget to an entity whose key is ALREADY in the row.** This is the big
         one, and it follows directly from containment being a weaker test than
         equality: retargeting a leg's callee from the llm to the user, on a row whose
         ``data_sources`` already names the user, satisfies the check while the row now
         attributes the payload to the wrong producer. Any retarget *within* a trace's
         existing participant set is invisible here.

       All three need the same thing to close properly: the caller/callee identity the
       row was actually derived from, stored ON the row so the comparison is equality
       against a recorded fact rather than containment against a derived set. That is a
       migration plus a write-path change, so it is recorded on #137 rather than
       half-solved here. What this predicate does catch is a retarget that introduces a
       NEW name, which is the shape a re-derive most often produces (a newly resolved
       entity, a corrected identity) — so it is worth having, not a substitute for the
       real fix.

    Predicate 2 is why the metadata join is a LEFT join with the cursor as its guard,
    rather than the INNER join this function used to carry. The INNER join's stated
    reason was that a row-less leg "still sits ahead of the cursor for the normal arm
    to pick up" — true only for a leg the cursor has not reached. Once consumed, no
    arm was looking at it. The ``l.seq <= %s`` guard is what keeps the two arms from
    racing: a leg still ahead of the cursor is arm 1's, exclusively, exactly as
    before.

    A ``lineage_metadata`` row whose leg was deleted has nothing to compare against
    in this scan. Migration 0026 handles that case at deletion time: the trigger
    removes the row and queues its old trace before the interaction can disappear.

    Returns distinct trace ids, not legs: :func:`process_leg` re-derives a whole
    trace, so two stale legs in one trace are one unit of work. ``LIMIT`` bounds the
    pass — a large backlog is drained across successive wakes rather than
    monopolising one, and the poll backstop guarantees those wakes happen.

    **The ordering is a fairness property, not cosmetics.** Traces are returned oldest
    offending leg first (``ORDER BY min(l.seq)``), NOT by ``trace_id``. Under a
    ``trace_id`` sort the priority is lexicographic and therefore fixed, so any trace
    that repeatedly fails to clear the predicate occupies a ``LIMIT`` slot forever and
    starves every stale trace sorting after it — serving knowingly-wrong lineage while
    the sweep reports work done. The guards above are meant to leave no such trace, but
    the ordering should not be what makes that assumption load-bearing. ``min(l.seq)``
    makes the sweep a queue instead of a ranking. Pinned by
    ``test_a_sticky_trace_does_not_starve_a_stale_one``.

    **Known cost.** No index can serve this predicate: it compares columns across
    tables, so the planner hash-joins ``lineage_metadata`` against
    ``interaction_legs`` and applies the comparisons as join filters (verified with
    EXPLAIN). Cost therefore scales with the size of those tables, not with how much is
    actually stale — and it is paid on EVERY wake, including the overwhelmingly common
    one where nothing is stale at all. Predicates 2 and 3 widened it further: the scan
    is now over ``interaction_legs`` (all legs, not just the ones with metadata) plus a
    lookup of each leg's producing ``entities`` row and two array containment tests per
    row. The dirty-trace queue now handles interaction and leg corrections directly,
    but this scan still catches entities that arrive without another leg write.
    Replacing that remaining scan needs an entity-aware invalidation path.
    """
    rows = tx.fetch_all(
        "SELECT i.trace_id FROM interaction_legs l "
        "JOIN interactions i ON i.id = l.interaction_id "
        "LEFT JOIN lineage_metadata m "
        "  ON m.interaction_id = l.interaction_id AND m.leg_type = l.leg_type "
        # The producing entity, per D1's routing: a request is produced by the
        # caller, a response by the callee. This is the identity the derivation
        # actually consumed, so it is the one to compare against.
        "LEFT JOIN entities p ON p.id = CASE l.leg_type "
        "  WHEN 'request' THEN i.caller_entity_id ELSE i.callee_entity_id END "
        # The trace's D6 status bounds predicate 2 to the causal prefix where a
        # missing row is unexplained. The prefix includes its cutoff leg.
        "LEFT JOIN lineage_trace_status s ON s.trace_id = i.trace_id "
        # Every branch after the first is guarded by `m.interaction_id IS NOT NULL`.
        # Under the LEFT join an absent row makes `m.payload_hash` NULL, and
        # `NULL IS DISTINCT FROM <hash>` is TRUE — so without the guard predicate 1
        # would fire for every row-less leg and swallow predicate 2's cursor
        # threshold, handing arm 2 legs that are still arm 1's. That invariant came
        # free with the old INNER join; with a LEFT join it has to be stated.
        "WHERE (m.interaction_id IS NULL AND l.seq <= %s "
        "       AND l.payload_hash IS NOT NULL "
        "       AND p.natural_key IS NOT NULL "
        "       AND (s.stopped_at_seq IS NULL OR "
        "            (l.interaction_id::text || ':' || l.leg_type::text) "
        "            = ANY(s.prefix_leg_keys))) "
        "   OR (m.interaction_id IS NOT NULL AND ("
        "        m.payload_hash IS DISTINCT FROM l.payload_hash "
        "     OR (p.natural_key IS NOT NULL "
        "         AND NOT (p.natural_key = ANY (m.data_sources) "
        "                  OR p.natural_key = ANY (m.entities)))"
        "   )) "
        # Ordered by the OLDEST offending leg, not by trace_id. A trace that cannot
        # clear the predicate must not permanently occupy a LIMIT slot ahead of one
        # that can: `trace_id` is lexicographic and therefore a fixed priority, so a
        # sticky trace sorting low starves every stale trace after it. Ordering by
        # `min(seq)` makes the sweep a queue — a re-derived trace's legs keep their
        # seq, so it holds its place, but it can no longer block a NEWER problem from
        # being seen, and any residual unfairness self-corrects as legs arrive.
        "GROUP BY i.trace_id ORDER BY min(l.seq) LIMIT %s",
        (cursor, limit),
    )
    return [r[0] for r in rows]


def _redrive_stale(
    spec: _driver.StreamSpec[ArrivingLeg], cursor: int, limit: int
) -> int:
    """Re-derive every trace :func:`_fetch_stale_traces` reports, one transaction per
    trace. Returns how many traces were re-derived.

    Deliberately does NOT touch the durable cursor. A stale leg's ``seq`` is below
    the cursor by definition, so advancing to it would drag the cursor *backwards*
    and re-drain every leg in between on the next wake — unboundedly, and in
    violation of the monotonic advance the other consumers of the shared loop rely
    on. The staleness predicate is this pass's durable state instead (see
    :func:`_fetch_stale_traces`).

    Each trace is re-derived through the spec's own ``process_item``, so the stale
    path and the normal path run *identical* code — including the stale-row delete
    and the status upsert. A rewritten payload can change what every later leg of the
    trace inherits, so re-deriving the whole trace (not just the offending leg) is
    what makes the refreshed answer self-consistent.
    """
    with db.transaction() as tx:
        trace_ids = _fetch_stale_traces(tx, cursor, limit)
    for trace_id in trace_ids:
        with db.transaction() as tx:
            # seq is unused by process_leg (it routes on trace_id alone) and must
            # never reach advance_cursor from here — hence the sentinel 0.
            spec.process_item(tx, ArrivingLeg(trace_id=trace_id, seq=0))
    if trace_ids:
        log.info(
            "data-lineage re-derived %d trace(s) with rewritten legs", len(trace_ids)
        )
    return len(trace_ids)


def _fetch_dirty_traces(tx: db.Transaction, limit: int) -> list[tuple[str, int]]:
    """Read the oldest queued corrections and their current generations.

    A later correction may replace a generation while a trace is being derived.
    The consumer only removes the generation it actually read, so the newer one
    remains queued for another pass.
    """
    rows = tx.fetch_all(
        "SELECT trace_id, generation FROM data_lineage_dirty_traces "
        "ORDER BY generation LIMIT %s",
        (limit,),
    )
    return [(str(trace_id), int(generation)) for trace_id, generation in rows]


def _redrive_dirty(spec: _driver.StreamSpec[ArrivingLeg], limit: int) -> int:
    """Rebuild queued traces without changing the ingestion cursor."""
    with db.transaction() as tx:
        queued = _fetch_dirty_traces(tx, limit)
    for trace_id, generation in queued:
        with db.transaction() as tx:
            spec.process_item(tx, ArrivingLeg(trace_id=trace_id, seq=0))
        # Remove the generation after the derivation commits, in a transaction
        # of its own. It takes no trace lock and holds nothing but this queue
        # row, so it can safely wait behind an interactions writer whose
        # triggers are re-queueing the trace, and the derivation never waits on
        # that row while it holds the trace lock. A crash here causes an
        # idempotent replay; a newer generation survives the conditional delete.
        with db.transaction() as tx:
            tx.execute(
                "DELETE FROM data_lineage_dirty_traces "
                "WHERE trace_id = %s AND generation = %s",
                (trace_id, generation),
            )
    if queued:
        log.info("data-lineage re-derived %d queued trace(s)", len(queued))
    return len(queued)


def _spec(matcher: Matcher | None = None) -> _driver.StreamSpec[ArrivingLeg]:
    """Build the data-lineage stream spec for the shared loop.

    Rebuilt per call so ``POLL_SECONDS`` monkeypatched by a test is picked up.

    *matcher* is resolved ONCE per drain/run through the public
    :func:`~data_governance.matching.get_matcher` and closed over here, so every leg
    of every trace in one run is derived by the same matcher (a mid-drain
    reconfiguration cannot produce a half-and-half trace). Passing an explicit
    matcher is for tests and a future CLI override.
    """
    resolved = matcher if matcher is not None else get_matcher()
    return _driver.StreamSpec(
        notify_channel=NOTIFY_CHANNEL,
        processor_name=PROCESSOR_NAME,
        fetch_batch=_fetch_batch,
        process_item=lambda tx, leg: process_leg(tx, leg, resolved),
        item_seq=lambda leg: leg.seq,
        poll_seconds=POLL_SECONDS,
        batch_size=_DRAIN_BATCH,
    )


def read_cursor(tx: db.Transaction) -> int:
    """Read the data-lineage durable cursor (delegates to the shared loop)."""
    return _driver.read_cursor(tx, PROCESSOR_NAME)


def _drain_spec(spec: _driver.StreamSpec[ArrivingLeg], cursor: int) -> int:
    """Drain new legs, queued trace corrections, then the stale-row sweep.

    The first arm advances the ingestion cursor. The other arms rebuild traces
    without moving it, since their legs may already be behind that cursor. The
    stale sweep receives the post-drain cursor so it can see a leg skipped by the
    first arm on this wake after its producer entity lands.
    """
    cursor = _driver.drain(spec, cursor)
    _redrive_dirty(spec, _DRAIN_BATCH)
    _redrive_stale(spec, cursor, _DRAIN_BATCH)
    return cursor


def drain(cursor: int, matcher: Matcher | None = None) -> int:
    """Process new legs, queued corrections and stale traces.

    Returns the new cursor (the seq of the last leg processed, or *cursor* if none).
    The correction and stale arms never move it — see :func:`_drain_spec`."""
    return _drain_spec(_spec(matcher), cursor)


def run(stop_event: threading.Event, dsn: str, matcher: Matcher | None = None) -> None:
    """Wake-driven drain loop over the ``interaction_legs`` stream. Returns when
    *stop_event* is set. See :func:`_driver.run`.

    Passes :func:`_drain_spec` through ``_driver.run``'s ``drain_fn`` seam so each
    wake also drains corrected traces and the stale-row sweep. Migration 0026
    notifies on causal-input corrections; polling bounds missed notifications."""
    _driver.run(_spec(matcher), stop_event, dsn, drain_fn=_drain_spec)
