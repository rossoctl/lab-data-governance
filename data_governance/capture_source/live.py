"""Current Source invalidations on DG's shared PostgreSQL change hub."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable

import psycopg
from starlette.responses import StreamingResponse

from data_governance import db
from data_governance.change_hub import ChangeHub
from data_governance.risk.config import inherited_labels_mode

from . import native_detail, navigation, observations, store
from .location import Location

PROGRESS = "dg_source_progress"
TRANSITION = "dg_source_transition"
NATIVE = "dg_source_native"
ANALYSIS = "dg_source_analysis"
WORK = "dg_source_work"
CHANNELS = (PROGRESS, TRANSITION, NATIVE, ANALYSIS, WORK)
ANALYSIS_CHANNELS = (ANALYSIS,)
NATIVE_CHANNELS = (NATIVE, TRANSITION)
KEEPALIVE_SECONDS = 15.0
COALESCE_SECONDS = 0.25

_LOG = logging.getLogger(__name__)


async def _stream(hub: ChangeHub, read: Callable[[bool, bool], tuple[dict, str]]) -> AsyncIterator[str]:
    urgent_channels = (*NATIVE_CHANNELS, *ANALYSIS_CHANNELS, WORK)
    wake = hub.subscribe((PROGRESS, *urgent_channels))
    urgent = hub.subscribe(urgent_channels)
    native = hub.subscribe(NATIVE_CHANNELS)
    analysis = hub.subscribe(ANALYSIS_CHANNELS)
    subscriptions = (wake, urgent, native, analysis)
    clock = asyncio.get_running_loop().time
    try:
        previous = None
        previous_priority = None
        check_at = clock()
        progress_at = check_at
        while True:
            try:
                await asyncio.wait_for(wake.wait(), max(0, check_at - clock()))
            except TimeoutError:
                pass

            if wake.is_set() and not urgent.is_set() and clock() < min(progress_at, check_at):
                try:
                    await asyncio.wait_for(urgent.wait(), min(progress_at, check_at) - clock())
                except TimeoutError:
                    pass

            backstop = clock() >= check_at
            check_native = backstop or native.is_set()
            # A change during the snapshot must survive to the next pass.
            check_analysis = backstop or analysis.is_set() or native.is_set()
            for event in subscriptions:
                event.clear()
            current, priority = await asyncio.to_thread(read, check_native, check_analysis)
            sent = False
            if current != previous:
                if priority != previous_priority or clock() >= progress_at:
                    progress_at = clock() + COALESCE_SECONDS
                    previous, previous_priority = current, priority
                    sent = True
                    yield f"event: change\ndata: {json.dumps(current, separators=(',', ':'))}\n\n"
                else:
                    wake.set()
            if backstop and not sent:
                yield ": keepalive\n\n"
            if backstop:
                check_at = clock() + KEEPALIVE_SECONDS
    except psycopg.Error:
        _LOG.warning("Source change stream lost its storage connection")
    finally:
        for event in subscriptions:
            hub.unsubscribe(event)


def response(hub: ChangeHub, read: Callable[[bool, bool], tuple[dict, str]]) -> StreamingResponse:
    return StreamingResponse(
        _stream(hub, read),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def analysis_state(tx: db.Transaction, source: str, interaction: str | None = None) -> tuple:
    """Fingerprint current native analysis rows without reading payload or finding values."""
    row = tx.fetch_one(
        """
        WITH publications AS (
            SELECT interaction_id, trace_id FROM capture_publications
            WHERE source_id = %(source)s AND (%(interaction)s::text IS NULL OR interaction_id = %(interaction)s)
        ), traces AS (
            SELECT DISTINCT trace_id FROM publications
        ), hashes AS (
            SELECT DISTINCT l.payload_hash FROM interaction_legs l JOIN publications p USING (interaction_id)
            WHERE l.payload_hash IS NOT NULL
        ), versions AS (
            SELECT 'classification' AS kind, c.xmin AS revision, c.ctid AS version
            FROM payload_classifications c JOIN hashes h ON h.payload_hash = c.content_hash
            UNION ALL SELECT 'classification-attempt', a.xmin, a.ctid
            FROM payload_classification_attempts a
            JOIN interaction_payloads p ON p.content_hash = a.content_hash AND p.seq = a.payload_seq
            JOIN hashes h ON h.payload_hash = p.content_hash
            WHERE a.current
            UNION ALL SELECT 'lineage', l.xmin, l.ctid FROM lineage_metadata l JOIN publications USING (interaction_id)
            UNION ALL SELECT 'lineage-status', l.xmin, l.ctid FROM lineage_trace_status l JOIN traces USING (trace_id)
            UNION ALL SELECT 'lineage-dirty', l.xmin, l.ctid FROM data_lineage_dirty_traces l JOIN traces USING (trace_id)
            UNION ALL SELECT 'labels', l.xmin, l.ctid FROM leg_inherited_labels l JOIN publications USING (interaction_id)
            UNION ALL SELECT 'label-edges', e.xmin, e.ctid FROM payload_label_edges e JOIN traces USING (trace_id)
            UNION ALL SELECT 'labels-dirty', l.xmin, l.ctid FROM label_lineage_dirty_traces l JOIN traces USING (trace_id)
            UNION ALL SELECT 'risk', r.xmin, r.ctid FROM interaction_risk_records r JOIN publications USING (interaction_id)
            UNION ALL SELECT 'risk-dirty', r.xmin, r.ctid FROM risk_recompute_requests r JOIN publications USING (interaction_id)
        )
        SELECT count(*), COALESCE(bit_xor(hashtextextended(concat_ws('/', kind, revision, version), 0)), 0)
        FROM versions
        """,
        {"source": source, "interaction": interaction},
    )
    return (*row, inherited_labels_mode())


def catalogue_state(
    source: str | None, *, native: bool, analysis: bool,
) -> tuple[tuple[int, int, int], tuple[int, int], tuple[bool, str] | None, tuple | None]:
    with store.read_snapshot() as tx:
        browse = navigation.Browse(tx, source)
        native_state = native_detail.Browse(tx, source).state() if source and native else None
        analysis_summary = analysis_state(tx, source) if source and analysis else None
        return browse.live_state(), browse.registration_state(), native_state, analysis_summary


def exchange_state(
    source: str, location: Location, *, analysis: bool,
) -> tuple[Location | None, dict[str, object], list]:
    with store.read_snapshot() as tx:
        return _exchange_state(tx, source, location, analysis=analysis)


def _exchange_state(
    tx: db.Transaction, source: str, location: Location, *, analysis: bool,
) -> tuple[Location | None, dict[str, object], list]:
    """Read only retained metadata and comparison tokens for this exchange."""
    captures = store.exchange_inputs(tx, source, location.exchange_key, include_metadata=False)
    if not captures:
        return None, {}, []
    current = captures[0].location
    observed_at = observations.now(tx)
    observed_response = next((capture for capture in captures if capture.phase == "response"), captures[0])
    history = []
    transitions = []
    state = {}
    analysis_by_interaction = {}
    for capture in captures:
        capture_id = capture.capture_id.hex
        phase_history = navigation.capture_history(capture, observed_at)
        history.extend(phase_history)
        transition = [
            capture_id, capture.native_leg,
            capture.native_interaction_id, capture.interpretation, capture.processing, capture.permission, capture.raw_available,
            navigation.response_state(capture, observed_at) if capture.phase == "response" else None,
            phase_history, capture.paired_capture_id.hex if capture.paired_capture_id else None,
        ]
        transitions.append(transition)
        state[capture.phase] = [transition, capture.input_revision, capture.updated_at.isoformat(), capture.body_bytes]
        raw_token = f"{capture_id}.{capture.body_bytes}" if capture.raw_available else None
        state[f"{capture.phase}_raw"] = raw_token
        if capture.content_fingerprint and capture.raw_available:
            state[f"{capture.phase}_content"] = [capture_id, capture.content_fingerprint]
        interaction = capture.native_interaction_id
        if analysis and interaction:
            if interaction not in analysis_by_interaction:
                analysis_by_interaction[interaction] = analysis_state(tx, source, interaction)
            state[f"{capture.phase}_analysis"] = analysis_by_interaction[interaction]
    state["metadata"] = [
        navigation.response_state(observed_response, observed_at),
        observations.windows(), history, [capture.phase for capture in captures],
        [(capture.native_leg, capture.native_interaction_id, capture.updated_at.isoformat()) for capture in captures],
    ]
    return current, state, transitions
