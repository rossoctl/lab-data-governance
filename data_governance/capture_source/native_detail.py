"""Read Source ownership, native rows and evidence from one snapshot."""

from __future__ import annotations

from data_governance import db

from .native_analysis import entity_lineage_link, interaction_links


def interaction_link(source_id: str, interaction_id: str) -> str:
    return f"/api/sources/{source_id}/interactions/{interaction_id}"


def _entity_link(source_id: str, entity_id: str) -> str:
    return f"/api/sources/{source_id}/entities/{entity_id}"


def interaction(source_id: str, interaction_id: str) -> dict | None:
    with db.transaction() as tx:
        tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        head = tx.fetch_one(
            """
            SELECT p.revision, p.evidence, p.instance_id, p.exchange_id, i.summary
            FROM capture_publications p JOIN interactions i ON i.id = p.interaction_id
            WHERE p.source_id = %s AND p.interaction_id = %s
            """,
            (source_id, interaction_id),
        )
        if head is None:
            return None
        participants = tx.fetch_all(
            """
            SELECT c.role, e.id, e.kind, e.display_name, c.evidence
            FROM capture_entity_contributions c JOIN entities e ON e.id = c.entity_id
            WHERE c.interaction_id = %s
            """,
            (interaction_id,),
        )
        rows = tx.fetch_all(
            """
            SELECT l.leg_type, l.payload_hash, l.content_kind, l.occurred_at, l.error
            FROM interaction_legs l WHERE l.interaction_id = %s ORDER BY l.leg_type
            """,
            (interaction_id,),
        )

    revision, evidence, instance, exchange, summary = head
    phases = evidence["phases"]
    for phase in phases.values():
        url = f"/api/sources/{source_id}/diagnostics/{phase['capture_id']}"
        phase["links"] = {"diagnostic": url}
        if phase["raw_availability"] == "retained":
            phase["links"]["raw"] = f"{url}/raw?prefix_token={phase['capture_id']}.{phase['body_bytes']}"
    return {
        "id": interaction_id,
        "kind": "llm",
        "links": interaction_links(source_id, interaction_id),
        "summary": summary,
        "publication_revision": revision,
        "producer_instance_id": instance,
        "reported_exchange_id": exchange,
        **evidence,
        **{
            role: {
                "id": entity_id, "kind": kind,
                "display_name": facts.get("identity", {}).get("agent_name", name),
                "evidence": facts, "links": {"self": _entity_link(source_id, entity_id)},
            }
            for role, entity_id, kind, name, facts in participants
        },
        "legs": {
            phase: {
                "payload_hash": payload_hash, "content_kind": content_kind,
                "occurred_at": at.isoformat() if at else None, "error": error,
                "evidence": phases[phase],
                "links": phases[phase]["links"] | {"payload": f"/api/payloads/{payload_hash}"},
            }
            for phase, payload_hash, content_kind, at, error in rows
        },
    }


def entity(source_id: str, entity_id: str) -> dict | None:
    with db.transaction() as tx:
        rows = tx.fetch_all(
            """
            SELECT e.kind, e.display_name, p.interaction_id, p.revision, p.trace_id,
                   c.role, c.evidence, caller.natural_key, count(*) OVER ()
            FROM capture_entity_contributions c
            JOIN entities e ON e.id = c.entity_id
            JOIN capture_publications p USING (interaction_id)
            JOIN interactions i ON i.id = p.interaction_id
            JOIN entities caller ON caller.id = i.caller_entity_id
            WHERE p.source_id = %s AND c.entity_id = %s
            ORDER BY p.interaction_id, c.role LIMIT 100
            """,
            (source_id, entity_id),
        )
    if not rows:
        return None
    kind, name, *_, count = rows[0]
    return {
        "id": entity_id, "kind": kind, "display_name": name, "evidence_count": count,
        "evidence": [
            {
                "interaction_id": interaction_id, "publication_revision": revision, "role": role,
                "facts": facts,
                "links": {
                    "interaction": interaction_link(source_id, interaction_id),
                    "lineage": entity_lineage_link(
                        source_id, entity_id, analysis_scope,
                        direction="fanout" if role == "caller" else "fanin", data_source=data_source,
                    ),
                },
            }
            for _, _, interaction_id, revision, analysis_scope, role, facts, data_source, _ in rows
        ],
    }
