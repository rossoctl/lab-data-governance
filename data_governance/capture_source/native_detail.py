"""Read Source ownership, native rows and evidence from one snapshot."""

from __future__ import annotations

from dataclasses import asdict
from uuid import UUID

from data_governance import db
from data_governance.retrieval.interactions import EntityView, assemble_interactions

from . import store
from .location import Location


def interaction_link(source_id: str, interaction_id: str) -> str:
    return f"/api/sources/{source_id}/interactions/{interaction_id}"


def entity_link(source_id: str, entity_id: str) -> str:
    return f"/api/sources/{source_id}/entities/{entity_id}"


_IDENTITY = """
    i.id, i.trace_id, i.caller_entity_id, i.callee_entity_id, i.summary, i.parent_interaction_id
"""
_ENTITIES = "e.id, e.kind::text, e.natural_key, e.display_name, e.detected_from, e.namespace"
_MEMBERS = """
    SELECT c.entity_id FROM capture_entity_contributions c
    JOIN capture_publications p USING (interaction_id) WHERE p.source_id = %(source)s
    UNION
    SELECT d.entity_id FROM capture_tool_declarations d
    JOIN capture_publications p ON p.interaction_id = d.publication_id
    WHERE p.source_id = %(source)s AND d.entity_id IS NOT NULL
"""
_MESSAGE_STATE = f"""
    SELECT capture.capture_id, capture.phase, capture.raw_available,
           context.session_key, context.thread_key, context.exchange_key,
           encode(interpretation.fingerprint, 'hex') AS content_token
    {store._INPUT_WITH_PAIR}
    WHERE capture.source_id = %(source)s
"""

# Evidence rows are independently addressable contributions to a record.
# Keep the tie-breaker independent of claims that may move after publication.
_EVIDENCE = """
    WITH publications AS (
        SELECT interaction_id, owner_interaction_id, evidence
        FROM capture_publications WHERE source_id = %(source)s
    ), messages AS (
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
    ), evidence AS (
        SELECT m.interaction_id AS native_id, m.interaction_id, m.evidence_id,
               m.origin_leg, m.native_leg, m.kind, m.facts, NULL::text AS entity_id
        FROM messages m WHERE %(kind)s = 'interaction' AND m.interaction_id = ANY(%(ids)s)
        UNION ALL
        SELECT p.owner_interaction_id, m.interaction_id, m.evidence_id,
               m.origin_leg, NULL, 'related_proposal', m.facts, NULL
        FROM publications p JOIN messages m USING (interaction_id)
        WHERE %(kind)s = 'interaction' AND p.owner_interaction_id = ANY(%(ids)s)
          AND m.kind = 'proposed'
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
    )
"""


class Browse:
    """One repeatable-read snapshot of the Source's native publications."""

    def __init__(self, tx: db.Transaction, source_id: str) -> None:
        self.tx = tx
        self.source_id = source_id

    def state(self) -> tuple[bool, str]:
        return self.tx.fetch_one(
            f"""
            WITH message_state AS ({_MESSAGE_STATE}), members AS ({_MEMBERS}),
            publications AS (
                SELECT p.* FROM capture_publications p WHERE p.source_id = %(source)s
            ), scoped_rows AS (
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
                SELECT 'agent-message', m.occurrence_id, jsonb_build_array(m.route_id, m.evidence)
                FROM capture_agent_messages m JOIN publications p ON p.interaction_id = m.owner_interaction_id
                UNION ALL
                SELECT 'message', m.capture_id::text, to_jsonb(m) FROM message_state m
                WHERE EXISTS (
                    SELECT FROM publications p
                    CROSS JOIN LATERAL jsonb_each(p.evidence->'phases') AS phase(name, facts)
                    WHERE phase.facts->>'capture_id' = replace(m.capture_id::text, '-', '')
                )
            )
            SELECT EXISTS (SELECT FROM capture_inputs WHERE source_id = %(source)s),
                   encode(sha256(convert_to(COALESCE(string_agg(
                       encode(sha256(convert_to(jsonb_build_array(kind, key, value)::text, 'UTF8')), 'hex'),
                       '' ORDER BY kind, key), ''), 'UTF8')), 'hex')
            FROM scoped_rows
            """,
            {"source": self.source_id},
        )

    def interactions(self, limit: int, offset: int) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            SELECT {_IDENTITY}
            FROM capture_publications p JOIN interactions i ON i.id = p.interaction_id
            LEFT JOIN LATERAL (
                SELECT min(created_at) AS first_observed_at
                FROM capture_inputs c
                WHERE (c.source_id, c.instance_id, c.exchange_id) =
                      (p.source_id, p.instance_id, p.exchange_id)
            ) observed ON true
            WHERE p.source_id = %s
            ORDER BY COALESCE((p.evidence->>'first_observed_at')::timestamptz,
                              (p.evidence #>> '{{proposal,timing,observation,observed_at}}')::timestamptz,
                              observed.first_observed_at) DESC NULLS LAST, i.id
            LIMIT %s OFFSET %s
            """,
            (self.source_id, limit, offset),
        )
        return [asdict(item) for item in assemble_interactions(self.tx, rows)]

    def entities(
        self, limit: int | None, offset: int, *, endpoints: set[str] | None = None,
    ) -> list[dict]:
        rows = self.tx.fetch_all(
            f"""
            WITH members AS ({_MEMBERS})
            SELECT {_ENTITIES} FROM entities e JOIN members m ON m.entity_id = e.id
            WHERE (%(ids)s::text[] IS NULL OR e.id = ANY(%(ids)s))
            ORDER BY e.kind::text, e.display_name, e.id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            {"source": self.source_id, "ids": None if endpoints is None else sorted(endpoints),
             "limit": limit, "offset": offset},
        )
        return [asdict(EntityView(*row)) for row in rows]

    def counts(self) -> dict:
        entities, interactions = self.tx.fetch_one(
            f"""
            WITH members AS ({_MEMBERS})
            SELECT (SELECT count(*) FROM members),
                   (SELECT count(*) FROM capture_publications p JOIN interactions i ON i.id = p.interaction_id
                    WHERE p.source_id = %(source)s)
            """,
            {"source": self.source_id},
        )
        return {"entities": entities, "interactions": interactions}

    def facts(self, plural: str, ids: list[str]) -> dict:
        counts = self.tx.fetch_all(
            _EVIDENCE + "SELECT native_id, count(*) FROM evidence GROUP BY native_id",
            {"source": self.source_id, "kind": plural.removesuffix("s"), "ids": ids},
        )
        by_id = dict(counts)
        return {
            native_id: {
                "source_id": self.source_id,
                "evidence_count": by_id.get(native_id, 0),
                "links": {"detail": f"/api/sources/{self.source_id}/{plural}/{native_id}"},
            }
            for native_id in ids
        }

    def detail(self, kind: str, record_id: str) -> tuple[dict | None, dict] | None:
        if kind == "entity":
            rows = self.entities(1, 0, endpoints={record_id})
            return (rows[0], {"id": record_id}) if rows else None
        row = self.tx.fetch_one(
            f"""
            SELECT {_IDENTITY}, p.kind, p.revision, p.instance_id, p.exchange_id,
                   p.owner_interaction_id, p.evidence - 'phases' - 'proposal'
            FROM capture_publications p LEFT JOIN interactions i ON i.id = p.interaction_id
            WHERE p.source_id = %s AND p.interaction_id = %s
              AND (i.id IS NOT NULL OR p.evidence->>'has_tool_activity' = 'true')
            """,
            (self.source_id, record_id),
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
        if owner is not None:
            facts["links"] = {"exchange_interaction": interaction_link(self.source_id, owner)}
        if message := facts.get("agent_message"):
            peer_id = message.pop("peer_id")
            message.pop("route_id")
            facts["links"]["route_peer"] = interaction_link(self.source_id, peer_id)
        for role, entity_id, entity_kind, name, evidence in participants:
            facts[role] = {
                "id": entity_id, "kind": entity_kind,
                "display_name": evidence.get("identity", {}).get("agent_name", name),
                "evidence": evidence, "links": {"self": entity_link(self.source_id, entity_id)},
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

    def evidence(self, kind: str, record_id: str, limit: int, offset: int) -> tuple[int, list[dict]]:
        parameters = {"source": self.source_id, "kind": kind, "ids": [record_id], "limit": limit, "offset": offset}
        count = self.tx.fetch_one(_EVIDENCE + "SELECT count(*) FROM evidence", parameters)[0]
        rows = self.tx.fetch_all(
            _EVIDENCE + """
            SELECT interaction_id, evidence_id, origin_leg, native_leg, kind, facts, entity_id
            FROM evidence
            ORDER BY origin_leg, COALESCE((facts->>'order')::int, (facts->>'ordinal')::int, 0),
                     (facts->>'route_stage')::int, interaction_id, evidence_id
            LIMIT %(limit)s OFFSET %(offset)s
            """,
            parameters,
        )
        capture_ids = {
            UUID(facts.get("capture_id") or facts["source"]["capture_id"])
            for _, _, _, _, _, facts, _ in rows
        }
        messages = self.tx.fetch_all(
            f"SELECT * FROM ({_MESSAGE_STATE}) messages WHERE capture_id = ANY(%(captures)s)",
            {"source": self.source_id, "captures": list(capture_ids)},
        )
        by_capture = {record[0]: record[1:] for record in messages}
        items = []
        for interaction_id, evidence_id, origin_leg, native_leg, label, facts, entity_id in rows:
            source = facts.get("source") or {}
            capture_id = facts.get("capture_id") or source["capture_id"]
            diagnostic = f"/api/sources/{self.source_id}/diagnostics/{capture_id}"
            links = {"diagnostic": diagnostic, "interaction": interaction_link(self.source_id, interaction_id)}
            phase, available, session, thread, exchange, content_token = by_capture.get(
                UUID(capture_id), (origin_leg, False, None, None, None, None),
            )
            if entity_id:
                links["entity"] = entity_link(self.source_id, entity_id)
            if available:
                links["raw"] = f"{diagnostic}/raw?prefix_token={capture_id}.{facts['body_bytes']}"
            if session and thread and exchange:
                leg = Location(session, thread, exchange).leg(self.source_id, phase)
                links["leg"] = leg
                if content_token and available:
                    links["content"] = f"{leg}/content?expected_change_token={content_token}"
                    if item_path := facts.get("item_path"):
                        item_id = item_path.rsplit("/", 1)[-1]
                        links["item"] = f"{leg}/content/items/{item_id}?expected_change_token={content_token}"
            items.append({
                **{key: value for key, value in facts.items() if key != "item_path"},
                "id": f"{interaction_id}:{evidence_id}", "interaction_id": interaction_id,
                "origin_leg": origin_leg, "native_leg": native_leg, "evidence_kind": label,
                "raw_availability": "retained" if available else "removed",
                "links": links,
            })
        return count, items
