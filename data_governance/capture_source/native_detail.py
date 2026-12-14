"""Read Source ownership, native rows and evidence from one snapshot."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from uuid import UUID

from data_governance import db, json_numbers
from data_governance.interaction_order import LegOrderEvent, LegOrderKey, order_legs
from data_governance.retrieval.interactions import EntityView, assemble_interactions

from . import session_interactions, store
from .location import Location
from .native_analysis import entity_lineage_link, interaction_links
from .session_interactions import SESSION_EXCHANGES


def interaction_link(source_id: str, interaction_id: str, session_id: UUID | None = None) -> str:
    root = f"/api/sources/{source_id}"
    if session_id is not None:
        root += f"/sessions/{session_id.hex}"
    return f"{root}/interactions/{interaction_id}"


def entity_link(source_id: str, entity_id: str, session_id: UUID | None = None) -> str:
    root = f"/api/sources/{source_id}"
    if session_id is not None:
        root += f"/sessions/{session_id.hex}"
    return f"{root}/entities/{entity_id}"


_IDENTITY = """
    i.id, i.trace_id, i.caller_entity_id, i.callee_entity_id, i.summary, i.parent_interaction_id
"""
_ENTITIES = "e.id, e.kind::text, e.natural_key, e.display_name, e.detected_from, e.namespace"
_SOURCE_SCOPE = """
    publications AS (SELECT * FROM capture_publications WHERE source_id = %(source)s)
"""
_SESSION_SCOPE = f"""
    session_exchanges AS ({SESSION_EXCHANGES}),
    publications AS (
        SELECT p.* FROM capture_publications p JOIN session_exchanges x
            USING (source_id, instance_id, exchange_id)
    )
"""
_MEMBERS = """
    SELECT entity_id, bool_and(declared) AS declared_only
    FROM (
        SELECT c.entity_id, false AS declared FROM capture_entity_contributions c
        JOIN publications p USING (interaction_id)
        UNION ALL
        SELECT d.entity_id, true FROM capture_tool_declarations d
        JOIN publications p ON p.interaction_id = d.publication_id
        WHERE d.entity_id IS NOT NULL
        UNION ALL
        SELECT r.evidence->'reporter'->>'id', false
        FROM capture_tool_reports r JOIN publications p ON p.interaction_id = r.owner_interaction_id
        WHERE r.active
    ) sightings
    GROUP BY entity_id
"""
# Plan both visualizations from the same causal prefix. Retain every endpoint
# of that prefix, then fill the node budget with other session entities.
_FLOW_LEG_LIMIT = 200
_FLOW_ENTITY_LIMIT = 500

# Native projection can leave occurrence times unknown. Use retained capture
# observations for ordering those legs without rewriting the stored timestamps.
_FLOW_LEGS = """
    , report_times AS (
        SELECT r.interaction_id, r.evidence->>'native_leg' AS leg_type,
               min(c.created_at) AS observed_at
        FROM capture_tool_reports r
        JOIN publications owner ON owner.interaction_id = r.owner_interaction_id
        JOIN capture_inputs c ON c.capture_id = (r.evidence #>> '{source,capture_id}')::uuid
        WHERE r.active
        GROUP BY r.interaction_id, r.evidence->>'native_leg'
    )
    SELECT i.id, l.leg_type::text, i.parent_interaction_id,
           COALESCE(l.occurred_at,
                    (p.evidence #>> ARRAY['phases', l.leg_type::text, 'observed_at'])::timestamptz,
                    CASE WHEN l.leg_type = 'request' THEN
                        (p.evidence #>> '{proposal,timing,observation,observed_at}')::timestamptz
                    END,
                    (p.evidence->>'first_observed_at')::timestamptz,
                    r.observed_at),
           l.seq
    FROM publications p
    JOIN interactions i ON i.id = p.interaction_id
    JOIN interaction_legs l ON l.interaction_id = i.id
    LEFT JOIN report_times r ON r.interaction_id = i.id AND r.leg_type = l.leg_type::text
    WHERE NOT (p.evidence ?| ARRAY['retracted', 'withdrawn'])
      AND (l.content_kind IS DISTINCT FROM 'tool_call_result' OR r.interaction_id IS NOT NULL)
"""

_MESSAGE_STATE = f"""
    SELECT capture.capture_id, capture.phase, capture.raw_available,
           context.session_key, context.thread_key, context.exchange_key,
           encode(interpretation.fingerprint, 'hex') AS content_token, capture.cancelled_at
    {store._INPUT_WITH_PAIR}
    WHERE capture.source_id = %(source)s
"""

# Evidence rows are independently addressable contributions to a record.
# Keep the tie-breaker independent of claims that may move after publication.
_EVIDENCE = """
    , messages AS (
        SELECT p.interaction_id, 'phase:' || phase AS evidence_id, phase AS origin_leg,
               phase AS native_leg, 'captured' AS kind, facts
        FROM publications p CROSS JOIN LATERAL jsonb_each(p.evidence->'phases') AS phase(phase, facts)
        UNION ALL
        SELECT p.interaction_id, 'proposal', p.evidence->'proposal'->>'capture_phase',
               'request', 'proposed', p.evidence->'proposal'
        FROM publications p WHERE p.evidence ? 'proposal'
        UNION ALL
        SELECT p.interaction_id, 'agent-message:' || m.occurrence_id, m.evidence->>'capture_phase',
               'request', 'agent_message',
               m.evidence || jsonb_build_object('route_stage', p.evidence #> '{agent_message,stage}')
        FROM publications p JOIN capture_agent_messages m ON m.route_id = p.evidence #>> '{agent_message,route_id}'
        JOIN publications owner ON owner.interaction_id = m.owner_interaction_id
        WHERE NOT (owner.evidence ? 'retracted') AND NOT (p.evidence ? 'withdrawn')
    ), reports AS NOT MATERIALIZED (
        SELECT r.occurrence_id, r.owner_interaction_id, r.reference_id, r.interaction_id, r.active,
               r.evidence - 'reported_target' - 'reporter' - 'direct_item_reference' ||
               jsonb_build_object(
                   'reference_id', r.reference_id,
                   'reported_call_id', r.evidence->'call_id',
                   'reporter_entity_id', r.evidence->'reporter'->'id',
                   'reporter_display_name', r.evidence->'reporter'->'display_name',
                   'reporter_assurance', r.evidence->'reporter'->'evidence'->'assurance',
                   'reporter_reported_identity', r.evidence->'reporter'->'reported_identity',
                   'original_caller_entity_id', i.caller_entity_id,
                   'archived', NOT r.active
               ) AS facts,
               r.evidence->>'capture_phase' AS origin_leg,
               r.evidence->>'native_leg' AS native_leg, r.evidence->'reporter'->>'id' AS reporter
        FROM capture_tool_reports r
        JOIN publications p ON p.interaction_id = r.owner_interaction_id
        LEFT JOIN interactions i ON i.id = r.interaction_id
    ), evidence AS (
        SELECT m.interaction_id AS native_id, m.interaction_id, m.evidence_id,
               m.origin_leg, m.native_leg, m.kind, m.facts, NULL::text AS entity_id
        FROM messages m WHERE %(kind)s = 'interaction' AND m.interaction_id = ANY(%(ids)s)
        UNION ALL
        SELECT p.owner_interaction_id, m.interaction_id, m.evidence_id,
               m.origin_leg, NULL, 'related_proposal', m.facts, NULL
        FROM publications p JOIN messages m USING (interaction_id)
        WHERE %(kind)s = 'interaction' AND p.owner_interaction_id = ANY(%(ids)s)
          AND m.kind = 'proposed' AND NOT (p.evidence ? 'withdrawn')
        UNION ALL
        SELECT occurrence.owner_interaction_id, m.interaction_id, m.evidence_id,
               m.origin_leg, NULL, 'related_agent_message', m.facts, NULL
        FROM messages m JOIN capture_agent_messages occurrence
          ON m.evidence_id = 'agent-message:' || occurrence.occurrence_id
        WHERE %(kind)s = 'interaction' AND m.kind = 'agent_message'
          AND occurrence.owner_interaction_id = ANY(%(ids)s)
        UNION ALL
        SELECT c.entity_id, m.interaction_id, c.role || ':' || m.evidence_id,
               m.origin_leg, m.native_leg, m.kind,
               m.facts || jsonb_build_object('role', c.role, 'facts', c.evidence), NULL
        FROM messages m JOIN capture_entity_contributions c USING (interaction_id)
        WHERE %(kind)s = 'entity' AND c.entity_id = ANY(%(ids)s)
        UNION ALL
        SELECT CASE WHEN %(kind)s = 'interaction' THEN d.publication_id ELSE d.entity_id END,
               d.publication_id, 'declaration:' || d.ordinal, 'request', NULL, 'declared',
               d.evidence, d.entity_id
        FROM capture_tool_declarations d JOIN publications p ON p.interaction_id = d.publication_id
        WHERE CASE WHEN %(kind)s = 'interaction' THEN d.publication_id ELSE d.entity_id END = ANY(%(ids)s)
        UNION ALL
        SELECT r.interaction_id, r.interaction_id, r.occurrence_id, r.origin_leg, r.native_leg,
               'reported', r.facts, r.reporter
        FROM reports r WHERE %(kind)s = 'interaction' AND r.interaction_id = ANY(%(ids)s)
        UNION ALL
        SELECT h.reference_id, COALESCE(r.interaction_id, h.reference_id), r.occurrence_id,
               r.origin_leg, r.native_leg, 'reported', r.facts, r.reporter
        FROM capture_tool_report_references h JOIN reports r USING (occurrence_id)
        WHERE %(kind)s = 'interaction' AND h.reference_id = ANY(%(ids)s)
          AND h.reference_id IS DISTINCT FROM r.interaction_id
        UNION ALL
        SELECT r.owner_interaction_id, COALESCE(r.interaction_id, r.reference_id), r.occurrence_id,
               r.origin_leg, NULL, 'related_report', r.facts, r.reporter
        FROM reports r WHERE %(kind)s = 'interaction' AND r.active AND r.owner_interaction_id = ANY(%(ids)s)
        UNION ALL
        SELECT r.reporter, COALESCE(target.interaction_id, reference.interaction_id, r.owner_interaction_id),
               r.occurrence_id, r.origin_leg, r.native_leg, 'reported', r.facts, r.reporter
        FROM reports r
        LEFT JOIN publications target ON target.interaction_id = r.interaction_id
        LEFT JOIN publications reference ON reference.interaction_id = r.reference_id
        WHERE %(kind)s = 'entity' AND r.active AND r.reporter = ANY(%(ids)s)
        UNION ALL
        SELECT c.entity_id, p.interaction_id, r.occurrence_id, r.origin_leg, r.native_leg,
               'reported', r.facts, r.reporter
        FROM reports r JOIN publications p ON p.interaction_id = r.interaction_id
        JOIN capture_entity_contributions c ON c.interaction_id = p.interaction_id
        WHERE %(kind)s = 'entity' AND r.active AND c.entity_id = ANY(%(ids)s)
          AND c.entity_id IS DISTINCT FROM r.reporter
        UNION ALL
        SELECT p.interaction_id, m.interaction_id, m.evidence_id, m.origin_leg, m.native_leg,
               'candidate_proposal', m.facts, NULL
        FROM publications p
        CROSS JOIN LATERAL jsonb_array_elements_text(p.evidence->'resolution'->'candidate_interaction_ids') c(id)
        JOIN messages m ON m.interaction_id = c.id
        WHERE %(kind)s = 'interaction' AND p.interaction_id = ANY(%(ids)s)
          AND p.evidence->'resolution'->>'status' IN ('ambiguous', 'unavailable') AND m.kind = 'proposed'
    )
"""

_EVIDENCE_ORDER = """
    origin_leg, COALESCE((facts->>'order')::int, (facts->>'ordinal')::int, 0),
    (facts->>'route_stage')::int, interaction_id, evidence_id
"""


@contextmanager
def read_native(source_id: str, session_id: UUID | None = None) -> Iterator[Browse]:
    with store.read_snapshot() as tx:
        yield Browse(tx, source_id, session_id)


class Browse:
    """One repeatable-read snapshot of native publications for a Source or Session."""

    def __init__(self, tx: db.Transaction, source_id: str, session_id: UUID | None = None) -> None:
        self.tx = tx
        self.source_id = source_id
        self.session_id = session_id
        self.params = {"source": source_id, "session": session_id}
        self.publications = _SOURCE_SCOPE if session_id is None else _SESSION_SCOPE

    def state(self) -> tuple[bool, str]:
        exists = ("SELECT FROM capture_inputs WHERE source_id = %(source)s"
                  if self.session_id is None else "SELECT FROM session_exchanges")
        return self.tx.fetch_one(
            f"""
            WITH {self.publications}, message_state AS ({_MESSAGE_STATE}), members AS ({_MEMBERS}), scoped_rows AS (
                SELECT 'publication' AS kind, p.interaction_id AS key,
                       jsonb_build_array(to_jsonb(p), to_jsonb(i), min(first_seen.created_at)) AS value
                FROM publications p LEFT JOIN interactions i ON i.id = p.interaction_id
                LEFT JOIN capture_inputs first_seen ON (first_seen.source_id, first_seen.instance_id, first_seen.exchange_id)
                    = (p.source_id, p.instance_id, p.exchange_id)
                GROUP BY p.interaction_id, to_jsonb(p), to_jsonb(i)
                UNION ALL
                SELECT 'leg', l.interaction_id || ':' || l.leg_type, to_jsonb(l)
                FROM interaction_legs l JOIN publications p USING (interaction_id)
                UNION ALL
                SELECT 'entity', e.id, to_jsonb(e) FROM entities e JOIN members m ON m.entity_id = e.id
                UNION ALL
                SELECT 'contribution', c.interaction_id || ':' || c.role, to_jsonb(c)
                FROM capture_entity_contributions c JOIN publications p USING (interaction_id)
                UNION ALL
                SELECT 'declaration', d.publication_id || ':' || d.ordinal, to_jsonb(d)
                FROM capture_tool_declarations d JOIN publications p ON p.interaction_id = d.publication_id
                UNION ALL
                SELECT 'report', r.occurrence_id, to_jsonb(r) - 'content'
                FROM capture_tool_reports r JOIN publications p ON p.interaction_id = r.owner_interaction_id
                UNION ALL
                SELECT 'agent-message', m.occurrence_id, jsonb_build_array(m.route_id, m.evidence)
                FROM capture_agent_messages m JOIN publications p ON p.interaction_id = m.owner_interaction_id
                UNION ALL
                SELECT 'message', m.capture_id::text, to_jsonb(m) FROM message_state m
                WHERE EXISTS (
                    SELECT FROM publications p
                    CROSS JOIN LATERAL jsonb_each(p.evidence->'phases') AS phase(name, facts)
                    WHERE phase.facts->>'capture_id' = replace(m.capture_id::text, '-', '')
                ) OR EXISTS (
                    SELECT FROM publications p
                    WHERE p.evidence #>> '{{proposal,source,capture_id}}' = replace(m.capture_id::text, '-', '')
                )
            )
            SELECT EXISTS ({exists}),
                   encode(sha256(convert_to(COALESCE(string_agg(
                       encode(sha256(convert_to(jsonb_build_array(kind, key, value)::text, 'UTF8')), 'hex'),
                       '' ORDER BY kind, key), ''), 'UTF8')), 'hex')
            FROM scoped_rows
            """,
            self.params,
        )

    def session_flow(self) -> dict | None:
        """Read matching entities and observed legs independently of catalogue pages."""
        assert self.session_id is not None
        events = self.tx.fetch_all(f"WITH {self.publications}" + _FLOW_LEGS, self.params)
        requests = {iid: parent for iid, leg, parent, *_ in events if leg == "request"}
        predecessors = session_interactions.request_predecessors(self.tx, self.source_id, self.session_id, requests)
        if predecessors is None:
            return None
        order = order_legs(
            LegOrderEvent(iid, leg, parent, at, seq, request_predecessor_id=predecessors.get(iid))
            for iid, leg, parent, at, seq in events
        )
        prefix = order[:_FLOW_LEG_LIMIT]
        steps = set(prefix)
        identities = self.tx.fetch_all(
            f"SELECT {_IDENTITY} FROM interactions i WHERE i.id = ANY(%s) ORDER BY i.id",
            (sorted({key.interaction_id for key in prefix}),),
        )
        interactions = [
            asdict(ix) | {
                "legs": [asdict(leg) for leg in ix.legs if LegOrderKey(ix.id, leg.leg_type) in steps],
            }
            for ix in assemble_interactions(self.tx, identities)
        ]
        endpoints = sorted({entity for row in identities for entity in row[2:4] if entity is not None})
        members = self.tx.fetch_all(
            f"""
            WITH {self.publications}, members AS ({_MEMBERS})
            SELECT {_ENTITIES}, m.declared_only, count(*) OVER ()
            FROM entities e JOIN members m ON m.entity_id = e.id
            ORDER BY (e.id = ANY(%(endpoints)s)) DESC, e.kind::text, e.display_name, e.id
            LIMIT %(limit)s
            """,
            self.params | {"endpoints": endpoints, "limit": _FLOW_ENTITY_LIMIT},
        )
        return {
            "entities": [
                asdict(EntityView(*columns)) | ({"declared_only": True} if declared_only else {})
                for *columns, declared_only, _ in members
            ],
            "interactions": interactions,
            "leg_order": [asdict(key) for key in prefix],
            "coverage": {
                "total_legs": len(order),
                "total_entities": members[0][-1] if members else 0,
            },
        }

    def interactions(self, limit: int, offset: int) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            WITH {self.publications}
            SELECT {_IDENTITY}
            FROM publications p JOIN interactions i ON i.id = p.interaction_id
            LEFT JOIN LATERAL (
                SELECT min(created_at) AS first_observed_at
                FROM capture_inputs c
                WHERE (c.source_id, c.instance_id, c.exchange_id) =
                      (p.source_id, p.instance_id, p.exchange_id)
            ) observed ON true
            ORDER BY COALESCE((p.evidence->>'first_observed_at')::timestamptz,
                              (p.evidence #>> '{{proposal,timing,observation,observed_at}}')::timestamptz,
                              observed.first_observed_at) DESC NULLS LAST, i.id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            self.params | {"limit": limit, "offset": offset},
        )
        return [asdict(item) for item in assemble_interactions(self.tx, rows)]

    def entities(
        self, limit: int | None, offset: int, *, endpoints: set[str] | None = None,
    ) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            WITH {self.publications}, members AS ({_MEMBERS})
            SELECT {_ENTITIES}, m.declared_only FROM entities e JOIN members m ON m.entity_id = e.id
            WHERE (%(ids)s::text[] IS NULL OR e.id = ANY(%(ids)s))
            ORDER BY e.kind::text, e.display_name, e.id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            self.params | {"ids": None if endpoints is None else sorted(endpoints),
             "limit": limit, "offset": offset},
        )
        return [
            asdict(EntityView(*columns)) | ({"declared_only": True} if declared_only else {})
            for *columns, declared_only in rows
        ]

    def counts(self) -> dict:
        entities, interactions = self.tx.fetch_one(
            f"""
            WITH {self.publications}, members AS ({_MEMBERS})
            SELECT (SELECT count(*) FROM members),
                   (SELECT count(*) FROM publications p JOIN interactions i ON i.id = p.interaction_id)
            """,
            self.params,
        )
        return {"entities": entities, "interactions": interactions}

    def facts(self, plural: str, ids: list[str]) -> dict:
        counts = self.tx.fetch_all(
            f"WITH {self.publications}" + _EVIDENCE + "SELECT native_id, count(*) FROM evidence GROUP BY native_id",
            self.params | {"kind": {"entities": "entity", "interactions": "interaction"}[plural], "ids": ids},
        )
        by_id = dict(counts)
        return {
            native_id: {
                "source_id": self.source_id,
                "evidence_count": by_id.get(native_id, 0),
                "links": {"detail": entity_link(self.source_id, native_id, self.session_id) if plural == "entities"
                          else interaction_link(self.source_id, native_id, self.session_id)},
            }
            for native_id in ids
        }

    def detail(self, kind: str, record_id: str) -> tuple[dict | None, dict] | None:
        if kind == "entity":
            rows = self.entities(1, 0, endpoints={record_id})
            return (rows[0], {"id": record_id}) if rows else None
        row = self.tx.fetch_one(
            f"""
            WITH {self.publications}
            SELECT {_IDENTITY}, p.kind, p.revision, p.instance_id, p.exchange_id,
                   p.owner_interaction_id, p.evidence - 'phases' - 'proposal' - 'lookup_key' - 'proposal_payload_hash' - 'occurrence_fingerprint'
            FROM publications p LEFT JOIN interactions i ON i.id = p.interaction_id
            WHERE p.interaction_id = %(record)s
              AND (i.id IS NOT NULL OR p.evidence->>'has_tool_activity' = 'true'
                   OR p.evidence ? 'resolution' OR p.evidence ? 'withdrawn'
                   OR p.evidence->'proposal'->>'raw_availability' = 'removed')
            """,
            self.params | {"record": record_id},
        )
        if row is None:
            return None
        native = asdict(assemble_interactions(self.tx, [row[:6]])[0]) if row[0] is not None else None
        kind, revision, instance, exchange, owner, facts = row[6:]
        participants = self.tx.fetch_all(
            """
            SELECT c.role, e.id, e.kind, e.display_name, c.evidence
            FROM capture_entity_contributions c JOIN entities e ON e.id = c.entity_id
            WHERE c.interaction_id = %s ORDER BY c.role
            """,
            (record_id,),
        )
        facts |= {
            "id": record_id, "kind": kind, "publication_revision": revision,
            "producer_instance_id": instance, "reported_exchange_id": exchange,
            "native_present": native is not None,
        }
        facts["links"] = interaction_links(self.source_id, record_id)
        if owner is not None:
            facts["links"]["exchange_interaction"] = interaction_link(self.source_id, owner)
        if resolution := facts.get("resolution"):
            canonical = resolution["canonical_interaction_id"]
            if canonical and canonical != record_id:
                facts["links"]["canonical_interaction"] = interaction_link(self.source_id, canonical)
            candidates = resolution["candidate_interaction_ids"]
            resolution["candidate_count"] = len(candidates)
            resolution["candidate_interaction_ids"] = candidates[:100]
        if message := facts.get("agent_message"):
            peer_id = message.pop("peer_id")
            message.pop("route_id")
            facts["links"]["route_peer"] = interaction_link(self.source_id, peer_id)
        for role, entity_id, entity_kind, name, evidence in participants:
            facts[role] = {
                "id": entity_id, "kind": entity_kind,
                "display_name": evidence.get("identity", {}).get("agent_name", name),
                "evidence": evidence, "links": {"self": entity_link(self.source_id, entity_id, self.session_id)},
            }
        if native is not None:
            hashes = [leg["payload_hash"] for leg in native["legs"] if leg["payload_hash"]]
            recorded = {
                value for (value,) in self.tx.fetch_all(
                    "SELECT content_hash FROM interaction_payloads WHERE content_hash = ANY(%s)", (hashes,),
                )
            }
            facts["legs"] = {
                leg["leg_type"]: {
                    "links": {"native_payload": f"/api/payloads/{leg['payload_hash']}"}
                    if leg["payload_hash"] in recorded else {},
                }
                for leg in native["legs"]
            }
        return native, facts

    def scoped_evidence_offset(self, previous: Browse, record_id: str, offset: int) -> int | None:
        # Find the old page's first item in the session's sequence. Rows from
        # elsewhere in the Source can affect ordering but never leave this query.
        row = self.tx.fetch_one(
            f"""
            WITH prior_page AS (
                WITH {previous.publications} {_EVIDENCE}
                SELECT interaction_id, evidence_id, kind
                FROM evidence ORDER BY {_EVIDENCE_ORDER}
                LIMIT 1 OFFSET %(offset)s
            ), current_order AS (
                WITH {self.publications} {_EVIDENCE}
                SELECT interaction_id, evidence_id, kind, row_number() OVER (ORDER BY {_EVIDENCE_ORDER}) - 1 AS position
                FROM evidence
            )
            SELECT position FROM current_order JOIN prior_page USING (interaction_id, evidence_id, kind)
            """,
            self.params | {"kind": "interaction", "ids": [record_id], "offset": offset},
        )
        return row[0] if row else None

    def evidence(self, kind: str, record_id: str, limit: int, offset: int) -> tuple[int, list[dict]]:
        parameters = self.params | {"kind": kind, "ids": [record_id], "limit": limit, "offset": offset}
        evidence = f"WITH {self.publications}" + _EVIDENCE
        count = self.tx.fetch_one(evidence + "SELECT count(*) FROM evidence", parameters)[0]
        encoded = self.tx.fetch_all(
            evidence + f"""
            SELECT interaction_id, evidence_id, origin_leg, native_leg, kind, facts::text, entity_id
            FROM evidence
            ORDER BY {_EVIDENCE_ORDER}
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            parameters,
        )
        rows = [
            (interaction_id, evidence_id, origin_leg, native_leg, label, json_numbers.loads(facts), entity_id)
            for interaction_id, evidence_id, origin_leg, native_leg, label, facts, entity_id in encoded
        ]
        capture_ids = {
            UUID(facts.get("capture_id") or facts["source"]["capture_id"])
            for _, _, _, _, _, facts, _ in rows
        }
        messages = self.tx.fetch_all(
            f"SELECT * FROM ({_MESSAGE_STATE}) messages WHERE capture_id = ANY(%(captures)s)",
            {"source": self.source_id, "captures": list(capture_ids)},
        )
        by_capture = {record[0]: record[1:] for record in messages}
        lineage_inputs = {}
        if kind == "entity" and rows:
            lineage_inputs = {
                interaction_id: (trace, natural_key)
                for interaction_id, trace, natural_key in self.tx.fetch_all(
                    f"""
                    WITH {self.publications}
                    SELECT p.interaction_id, p.trace_id, origin.natural_key
                    FROM publications p
                    JOIN interactions i ON i.id = p.interaction_id
                    JOIN entities origin ON origin.id = i.caller_entity_id
                    WHERE p.interaction_id = ANY(%(ids)s)
                      AND (%(session)s::uuid IS NULL OR NOT EXISTS (
                          SELECT FROM capture_publications other WHERE other.trace_id = p.trace_id
                            AND NOT EXISTS (SELECT FROM publications scoped WHERE scoped.interaction_id = other.interaction_id)
                      ))
                    """,
                    self.params | {"ids": list({row[0] for row in rows if "role" in row[5]})},
                )
            }
        items = []
        for interaction_id, evidence_id, origin_leg, native_leg, label, facts, entity_id in rows:
            source = facts.get("source") or {}
            capture_id = facts.get("capture_id") or source["capture_id"]
            diagnostic = f"/api/sources/{self.source_id}/diagnostics/{capture_id}"
            links = {"diagnostic": diagnostic, "interaction": interaction_link(self.source_id, interaction_id)}
            phase, available, session, thread, exchange, content_token, cancelled_at = by_capture.get(
                UUID(capture_id), (origin_leg, False, None, None, None, None, None),
            )
            # Cancel after Ready records a control fact without remapping the leg.
            observation = facts.get("timing", {}).get("observation", facts)
            if cancelled_at is not None and "cancellation_observed_at" in observation:
                observation["cancellation_observed_at"] = cancelled_at.isoformat()
            if entity_id:
                links["entity"] = entity_link(self.source_id, entity_id, self.session_id)
            if "role" in facts and (inputs := lineage_inputs.get(interaction_id)):
                trace, natural_key = inputs
                links["lineage"] = entity_lineage_link(
                    self.source_id, record_id, trace,
                    direction="fanout" if facts["role"] == "caller" else "fanin", data_source=natural_key,
                )
            if available:
                links["raw"] = f"{diagnostic}/raw?prefix_token={capture_id}.{facts['body_bytes']}"
            if session and thread and exchange and (self.session_id is None or self.session_id == session):
                leg = Location(session, thread, exchange).leg(self.source_id, phase)
                links["leg"] = leg
                if content_token and available and not facts.get("archived"):
                    links["content"] = f"{leg}/content?expected_change_token={content_token}"
                    if item_path := facts.get("item_path"):
                        item_id = item_path.rsplit("/", 1)[-1]
                        links["item"] = f"{leg}/content/items/{item_id}?expected_change_token={content_token}"
                    for field, link in (("value_id", "value"), ("error_value_id", "error_value")):
                        if identifier := facts.get(field):
                            links[link] = f"{leg}/values/{identifier}?expected_change_token={content_token}"
            if (reference_id := facts.get("reference_id")) and self.session_id is None:
                links["reference"] = interaction_link(self.source_id, reference_id)
            location = facts.get("value_source") or facts.get("error_source") or source
            items.append({
                **{key: value for key, value in facts.items() if key not in {"item_path", "value_id", "error_value_id"}},
                **({"location": {
                    "kind": "sse" if "event_index" in location else "json_pointer",
                    "pointer": location["json_pointer"],
                    **({"event_index": location["event_index"]} if "event_index" in location else {}),
                }} if "json_pointer" in location else {}),
                "id": evidence_id if facts.get("reference_id") else f"{interaction_id}:{evidence_id}",
                "interaction_id": interaction_id,
                "origin_leg": origin_leg, "native_leg": native_leg, "evidence_kind": label,
                "raw_availability": "retained" if available else "removed",
                "links": links,
            })
        return count, items
