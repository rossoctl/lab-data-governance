"""Operator control over Source-owned native publications."""

from __future__ import annotations

from uuid import UUID

from data_governance import db
from data_governance.processors.native_publication import lock_publication
from data_governance.processors.trace_lock import lock_traces

from . import agent_messages, publication, store, tool_reports
from .native_identity import lock_exchange, native_id


def retract(source: str, capture_id: UUID) -> dict:
    """Withdraw the exchange containing this phase and keep its capture evidence."""
    with db.transaction() as tx:
        lock_publication(tx, ())
        capture = store.load_input(tx, source, capture_id)
        exchange = (source, capture.instance_id, capture.exchange_id)
        prepared = publication.snapshot(tx, exchange, with_content=False)
        trace = prepared.head[0] if prepared.head else native_id("instance", source, capture.instance_id)
        lock_traces(tx, (trace,))
        lock_exchange(tx, *exchange)
        owner = prepared.interaction_id
        withdrawn = []
        if not prepared.retracted:
            publication.write_publication(tx, exchange, owner, trace, {
                "mapping_version": publication.MAPPING_VERSION,
                "withdrawn": True,
                "retracted": "withdrawn",
            })
            tx.execute("DELETE FROM capture_tool_declarations WHERE publication_id = %s", (owner,))
            if publication.retract_native(tx, owner):
                withdrawn.append(owner)
            withdrawn.extend(tool_reports.retract(tx, source, owner))
            routes = tx.fetch_all(
                "SELECT route_id FROM capture_agent_messages WHERE owner_interaction_id = %s AND route_id IS NOT NULL",
                (owner,),
            )
            withdrawn.extend(agent_messages.refresh(tx, source, {trace}, {route for (route,) in routes}))
        return {
            "source_id": source, "producer_instance_id": capture.instance_id,
            "reported_exchange_id": capture.exchange_id, "interaction_id": owner,
            "withdrawn_interaction_ids": sorted(withdrawn), "status": "withdrawn",
        }


def rebuild(source: str) -> dict:
    """Queue kept capture phases for replay through the regular capture worker."""
    with db.transaction() as tx:
        lock_publication(tx, ())
        tx.execute(
            """
            UPDATE capture_publications p
            SET evidence = jsonb_set(p.evidence, '{retracted}', '"rebuild_requested"'), revision = revision + 1
            WHERE p.source_id = %s AND p.kind = 'llm' AND p.evidence ->> 'retracted' = 'withdrawn'
              AND EXISTS (
                  SELECT 1 FROM capture_inputs i JOIN capture_work w USING (capture_id, input_revision)
                  WHERE (i.source_id, i.instance_id, i.exchange_id) = (p.source_id, p.instance_id, p.exchange_id)
                    AND i.raw_available
              )
            """,
            (source,),
        )
        pending, = tx.fetch_one(
            """
            WITH queued AS (
                UPDATE capture_work w
                SET completed_at = NULL, started_at = NULL, failure_code = NULL, queued_at = clock_timestamp()
                FROM capture_inputs i
                WHERE i.capture_id = w.capture_id AND i.input_revision = w.input_revision
                  AND i.source_id = %s AND i.raw_available AND w.completed_at IS NOT NULL
                RETURNING w.capture_id
            )
            SELECT count(*) FROM queued
            """,
            (source,),
        )
        tx.execute("SELECT pg_notify('capture_work', '')")
        return {"source_id": source, "requeued_capture_phases": pending, "status": "rebuild_requested"}
