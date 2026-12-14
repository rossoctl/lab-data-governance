"""Ordered publication at the native writer and cursor reader boundaries."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from queue import Queue
from time import monotonic, sleep

import pytest
from alembic import command

from data_governance import db, retrieval
from data_governance.db.migrate import _alembic_config
from data_governance.processors.entity_ready import driver as entity_ready
from data_governance.processors.interactions import graph_driver, sidecar
from data_governance.processors.otlp_receiver.write_span import SpanRow, WriteOutcome, write_span

from .test_graph_adapter_db import _load_into_db, _read_trace
from .test_sidecar_write_integration import _SECOND, _T2, _insert_second_trace


def _wait_for_writer(writer: Future[None], writer_pid: int) -> None:
    """Wait until the contender commits or PostgreSQL reports it blocked."""
    deadline = monotonic() + 5
    while not writer.done():
        with db.transaction() as tx:
            blockers = tx.fetch_one("SELECT pg_blocking_pids(%s)", (writer_pid,))[0]
        if blockers:
            return
        assert monotonic() < deadline, "contender neither committed nor blocked"
        sleep(0.01)
    writer.result()


def _stream_pages(tx: db.Transaction) -> tuple[list[tuple], ...]:
    return (
        tx.fetch_all("SELECT seq, id FROM entities WHERE seq > 0 ORDER BY seq"),
        tx.fetch_all("SELECT seq, content_hash FROM interaction_payloads WHERE seq > 0 ORDER BY seq"),
        tx.fetch_all(
            "SELECT seq, interaction_id, leg_type FROM interaction_legs WHERE seq > 0 ORDER BY seq"
        ),
    )


class _RollbackPublication(Exception):
    pass


@pytest.mark.parametrize("revision", ["0033_interaction_risk_tiers", "0044_source_live"])
def test_native_entities_reach_the_cursor_after_the_legacy_writer_stops(
    pg_dsn: str, monkeypatch: pytest.MonkeyPatch, revision: str,
) -> None:
    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    config = _alembic_config()
    command.upgrade(config, revision)
    db.close_pool()
    db.configure(pg_dsn)
    delivered: list[entity_ready.Entity] = []
    try:
        # The legacy sidecar interactions worker uses the span sequence directly.
        with db.transaction() as tx:
            tx.execute(
                "INSERT INTO entities (id, kind, natural_key, display_name, project_name, "
                "namespace, detected_from, seq, original_seq) "
                "VALUES ('legacy-entity', 'agent', 'legacy-agent', 'Legacy agent', NULL, NULL, "
                "'sidecar lineage span', 500, 500) "
                "ON CONFLICT (natural_key) DO UPDATE SET display_name = EXCLUDED.display_name, "
                "namespace = EXCLUDED.namespace, detected_from = EXCLUDED.detected_from"
            )
        cursor = entity_ready.drain(0, delivered.append)
        assert [entity.id for entity in delivered] == ["legacy-entity"]

        command.upgrade(config, "head")
        trace_id = _load_into_db("travel_agent_I")
        with db.transaction() as tx:
            graph_driver.process_span(tx, _read_trace(trace_id)[0])

        delivered.clear()
        assert entity_ready.drain(cursor, delivered.append) > cursor
        assert delivered and all(entity.id != "legacy-entity" for entity in delivered)
    finally:
        db.close_pool()


@pytest.mark.parametrize("rollback", [False, True], ids=["commit", "rollback"])
def test_cursor_does_not_pass_an_uncommitted_native_publication(
    configured_db: str, rollback: bool,
) -> None:
    graph_trace = _load_into_db("travel_agent_I")
    graph_span = _read_trace(graph_trace)[0]
    _insert_second_trace(configured_db, start_seq=10_000)

    pid: Queue[int] = Queue()

    def publish_graph() -> None:
        with db.transaction() as tx:
            tx.execute("SET LOCAL statement_timeout = '10s'")
            pid.put(tx.fetch_one("SELECT pg_backend_pid()")[0])
            graph_driver.process_span(tx, graph_span)

    prior = retrieval.get_interactions_feed(since_seq=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            with db.transaction() as tx:
                sidecar.derive_trace(tx, _T2)
                first_pages = _stream_pages(tx)
                contender = pool.submit(publish_graph)
                _wait_for_writer(contender, pid.get(timeout=5))
                during = retrieval.get_interactions_feed(since_seq=prior.next_seq)
                with db.transaction() as reader:
                    reader.execute("SET LOCAL statement_timeout = '3s'")
                    visible_while_paused = _stream_pages(reader)
                if rollback:
                    raise _RollbackPublication
        except _RollbackPublication:
            pass
        contender.result(timeout=5)

    assert during == prior
    assert visible_while_paused == ([], [], [])
    after = retrieval.get_interactions_feed(since_seq=during.next_seq)
    assert {ix.trace_id for ix in after.interactions} == (
        {graph_trace} if rollback else {_T2, graph_trace}
    )
    assert after.next_seq > prior.next_seq
    with db.transaction() as tx:
        committed_pages = _stream_pages(tx)
    for first, committed in zip(first_pages, committed_pages, strict=True):
        assert first and committed
        assert len({row[0] for row in committed}) == len(committed)
        if rollback:
            assert committed[0][0] > first[-1][0]
        else:
            assert committed[:len(first)] == first
            assert len(committed) > len(first)


@pytest.fixture
def partial_sidecar_request(configured_db: str) -> SpanRow:
    span_id, parent, kind, attributes = _SECOND[0]
    span = SpanRow(
        trace_id=_T2, span_id=span_id, parent_id=parent, name="sidecar request",
        kind=kind, started_at=datetime(2026, 12, 10, tzinfo=timezone.utc),
        ended_at=None, error=None, status_message=None, service_name="authbridge",
        attributes=attributes, events=None, links=None, scope=None,
        resource_attributes=None, otlp=None,
    )
    assert write_span(span) == WriteOutcome.INSERTED
    return span


def _finalize_request(span: SpanRow) -> None:
    finalized = replace(
        span, ended_at=span.started_at,
        attributes={**span.attributes, "input.value": "corrected input"},
    )
    assert write_span(finalized) == WriteOutcome.FINALIZED


def test_finalized_span_corrects_leg_in_place(partial_sidecar_request: SpanRow) -> None:
    with db.transaction() as tx:
        sidecar.derive_trace(tx, _T2)
    prior = retrieval.get_interactions_feed(since_seq=0)
    (original,) = prior.interactions
    (original_leg,) = original.legs

    _finalize_request(partial_sidecar_request)
    with db.transaction() as tx:
        sidecar.derive_trace(tx, _T2)
    (corrected,) = retrieval.get_interactions(_T2).interactions
    (corrected_leg,) = corrected.legs

    assert corrected.id == original.id
    assert corrected_leg.seq == original_leg.seq
    assert corrected_leg.payload_hash != original_leg.payload_hash
    feed = retrieval.get_interactions_feed(since_seq=prior.next_seq)
    assert feed.interactions == []
    assert feed.next_seq == prior.next_seq
    with db.transaction() as tx:
        payloads = tx.fetch_all("SELECT seq, content FROM interaction_payloads ORDER BY seq")
    assert [body for _, body in payloads] == [
        partial_sidecar_request.attributes["input.value"], "corrected input",
    ]
    assert payloads[0][0] < payloads[1][0]


def test_sidecar_rechecks_spans_after_waiting_for_publication(
    partial_sidecar_request: SpanRow,
) -> None:
    graph_trace = _load_into_db("travel_agent_I")
    graph_span = _read_trace(graph_trace)[0]
    pid: Queue[int] = Queue()

    def publish_sidecar() -> None:
        with db.transaction() as tx:
            tx.execute("SET LOCAL statement_timeout = '10s'")
            pid.put(tx.fetch_one("SELECT pg_backend_pid()")[0])
            sidecar.derive_trace(tx, _T2)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with db.transaction() as tx:
            graph_driver.process_span(tx, graph_span)
            contender = pool.submit(publish_sidecar)
            _wait_for_writer(contender, pid.get(timeout=5))
            _finalize_request(partial_sidecar_request)
        contender.result(timeout=5)

    (interaction,) = retrieval.get_interactions(_T2).interactions
    (leg,) = interaction.legs
    with db.transaction() as tx:
        body = tx.fetch_one(
            "SELECT content FROM interaction_payloads WHERE content_hash = %s", (leg.payload_hash,),
        )
    assert body == ("corrected input",)
