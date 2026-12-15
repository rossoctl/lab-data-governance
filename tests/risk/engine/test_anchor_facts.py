"""Gathering an interaction's anchor facts from the database (issue #163).

``gather_evidence`` reads the anchor (request) span's wire facts through
``interaction_spans.role = 'anchor'`` → ``spans.attributes``, plus the
interaction's ``parent_interaction_id``; a non-sidecar anchor (no ``lineage.*``
attributes) and a missing anchor row yield ``anchor=None``. The pure half (the
destination categorisation, ``build_opa_input``'s mapping and the fingerprint)
moved to sentry with its tests (``tests/data_rules/test_anchor_facts.py``,
s-and-p-team/sentry#13).

Real DB via ``configured_db`` (the repo never fakes Postgres).
"""

from __future__ import annotations

import json

import psycopg
from sentry.data_rules import opa_input as oi

from data_governance.risk import destinations
from data_governance.risk.engine.evidence import gather_evidence



# --- gather_evidence reads the anchor span -----------------------------------

_TID = "trace-af-1"


def _insert_interaction(
    conn: psycopg.Connection,
    *,
    interaction_id: str,
    parent_interaction_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO interactions (id, trace_id, parent_interaction_id, "
        "caller_entity_id, callee_entity_id, summary) "
        "VALUES (%s, %s, %s, 'ent-a', 'ent-b', 'did a thing')",
        (interaction_id, _TID, parent_interaction_id),
    )


def _insert_anchor_span(
    conn: psycopg.Connection,
    *,
    interaction_id: str,
    span_id: str,
    attributes: dict,
) -> None:
    conn.execute(
        "INSERT INTO spans (trace_id, span_id, parent_id, kind, name, "
        "started_at, attributes, seq, arrival_seq, observed_at) "
        "VALUES (%s, %s, NULL, 'INTERNAL', 'call', now(), %s::jsonb, "
        "nextval('spans_seq'), currval('spans_seq'), now())",
        (_TID, span_id, json.dumps(attributes)),
    )
    conn.execute(
        "INSERT INTO interaction_spans (interaction_id, trace_id, span_id, "
        "role, leg_type) VALUES (%s, %s, %s, 'anchor', 'request')",
        (interaction_id, _TID, span_id),
    )


def test_gather_reads_anchor_facts_and_parent(configured_db: str) -> None:
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn, interaction_id="ix-parent")
        _insert_interaction(
            conn, interaction_id="ix-anchored", parent_interaction_id="ix-parent"
        )
        _insert_anchor_span(
            conn,
            interaction_id="ix-anchored",
            span_id="span-req-1",
            attributes={
                "lineage.role": "request",
                "lineage.direction": "outbound",
                "lineage.peer.host": "partner.example.com:443",
                "lineage.self.id": "priorauth-intake",
                "url.scheme": "https",
                "url.path": "/ingest",
            },
        )
        conn.commit()

    evidence = gather_evidence("ix-anchored")
    assert evidence.parent_interaction_id == "ix-parent"
    assert evidence.anchor == oi.AnchorFacts(
        direction="outbound",
        peer_host="partner.example.com:443",
        self_id="priorauth-intake",
        url_scheme="https",
        url_path="/ingest",
    )


def test_gather_without_anchor_row_yields_none(configured_db: str) -> None:
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn, interaction_id="ix-bare")
        conn.commit()
    evidence = gather_evidence("ix-bare")
    assert evidence.anchor is None
    assert evidence.parent_interaction_id is None


def test_gather_non_sidecar_anchor_yields_none(configured_db: str) -> None:
    """An anchor row whose span carries no lineage.* facts (a non-sidecar
    derivation) reads as honest absence, not an empty facts object."""
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn, interaction_id="ix-plain")
        _insert_anchor_span(
            conn,
            interaction_id="ix-plain",
            span_id="span-app-1",
            attributes={"http.method": "POST"},
        )
        conn.commit()
    assert gather_evidence("ix-plain").anchor is None


def test_gather_names_the_processing_agents_by_their_own_names(configured_db: str) -> None:
    """A rule's processing_agents names an agent by its pod's verified workload
    identity, namespace.name (lineage.self.namespace, lineage.self.id; #419's
    review S2), never by dg's entity row id; the callee here is a tool host,
    which is no processing agent."""
    with psycopg.connect(configured_db) as conn:
        for eid, kind, key, name, ns in (("ent-a", "agent", "agent:dam/agent-0a1b", "agent-0a1b", "dam"),
                                         ("ent-b", "tool", "tool:api.githubcopilot.com", "api.githubcopilot.com", None)):
            conn.execute(
                "INSERT INTO entities (id, kind, natural_key, display_name, namespace, detected_from, original_seq) "
                "VALUES (%s, %s, %s, %s, %s, 'test', 1)",
                (eid, kind, key, name, ns),
            )
        _insert_interaction(conn, interaction_id="ix-named")
        conn.commit()

    evidence = gather_evidence("ix-named")
    assert evidence.processing_agent_names == ("dam:agent-0a1b",)
    payload = oi.build_opa_input(
        legs=[oi.LegEvidence(leg_type="request", payload_hash=None)],
        span_ids=[],
        classifications={},
        caller_entity_id=evidence.caller_entity_id,
        callee_entity_id=evidence.callee_entity_id,
        processing_agent_names=evidence.processing_agent_names,
        catalogue=destinations.default_catalogue(),
    )
    assert payload["flows"]["request"]["processing_agents"] == [{"agent_name": "dam:agent-0a1b"}]


def test_gather_without_entity_rows_names_no_agent(configured_db: str) -> None:
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn, interaction_id="ix-unnamed")
        conn.commit()
    assert gather_evidence("ix-unnamed").processing_agent_names == ()
