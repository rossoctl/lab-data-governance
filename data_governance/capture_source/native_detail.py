"""Read Source ownership, native rows and evidence from one snapshot."""

from __future__ import annotations

from data_governance import db

from .native_analysis import entity_lineage_link, interaction_links


def interaction_link(source_id: str, interaction_id: str) -> str:
    return f"/api/sources/{source_id}/interactions/{interaction_id}"


def _entity_link(source_id: str, entity_id: str) -> str:
    return f"/api/sources/{source_id}/entities/{entity_id}"


def _source_links(source_id: str, evidence: dict, *, capture_id: str) -> dict:
    url = f"/api/sources/{source_id}/diagnostics/{capture_id}"
    links = {"diagnostic": url}
    if evidence["raw_availability"] == "retained":
        links["raw"] = f"{url}/raw?prefix_token={capture_id}.{evidence['body_bytes']}"
        if evidence.get("item_path"):
            links["item"] = evidence["item_path"]
    return links


def _occurrence(
    source_id: str, evidence: dict, *, entity_id: str | None = None, publication_id: str | None = None,
) -> dict:
    links = _source_links(source_id, evidence, capture_id=evidence["source"]["capture_id"])
    if entity_id:
        links["entity"] = _entity_link(source_id, entity_id)
    if publication_id:
        links["publication"] = interaction_link(source_id, publication_id)
    return {key: value for key, value in evidence.items() if key != "item_path"} | {"links": links}


def interaction(source_id: str, interaction_id: str) -> dict | None:
    with db.transaction() as tx:
        tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        head = tx.fetch_one(
            """
            SELECT p.revision, p.evidence, p.instance_id, p.exchange_id, i.summary,
                   p.kind, p.owner_interaction_id, i.id IS NOT NULL
            FROM capture_publications p LEFT JOIN interactions i ON i.id = p.interaction_id
            WHERE p.source_id = %s AND p.interaction_id = %s
              AND (i.id IS NOT NULL OR p.evidence ->> 'has_tool_activity' = 'true')
            """,
            (source_id, interaction_id),
        )
        if head is None:
            return None
        revision, evidence, instance, exchange, summary, kind, owner, native_present = head
        participants = tx.fetch_all(
            """
            SELECT c.role, e.id, e.kind, e.display_name, c.evidence
            FROM capture_entity_contributions c JOIN entities e ON e.id = c.entity_id
            WHERE c.interaction_id = %s
            """,
            (interaction_id,),
        )
        declarations = tx.fetch_all(
            """
            SELECT entity_id, evidence FROM capture_tool_declarations
            WHERE publication_id = %s ORDER BY ordinal
            """,
            (interaction_id,),
        ) if kind == "llm" else []
        proposals = tx.fetch_all(
            """
            SELECT interaction_id, evidence -> 'proposal' -> 'order'
            FROM capture_publications
            WHERE owner_interaction_id = %s AND kind = 'tool' AND evidence ->> 'provenance' = 'proposed'
            ORDER BY (evidence -> 'proposal' ->> 'order')::int, interaction_id
            """,
            (interaction_id,),
        ) if kind == "llm" else []
        rows = tx.fetch_all(
            """
            SELECT l.leg_type, l.payload_hash, l.content_kind, l.occurred_at, l.error
            FROM interaction_legs l WHERE l.interaction_id = %s ORDER BY l.leg_type
            """,
            (interaction_id,),
        )

    evidence.pop("has_tool_activity", None)
    phases = evidence.get("phases", {})
    for phase in phases.values():
        phase["links"] = _source_links(source_id, phase, capture_id=phase["capture_id"])
    if proposal := evidence.get("proposal"):
        phases = {"request": _occurrence(source_id, proposal)}
        evidence["proposal"] = phases["request"]
    return {
        "id": interaction_id,
        "kind": kind,
        "summary": summary or "LLM exchange",
        "native_present": native_present,
        "links": interaction_links(source_id, interaction_id) | (
            {"exchange_interaction": interaction_link(source_id, owner)} if owner else {}
        ),
        "publication_revision": revision,
        "producer_instance_id": instance,
        "reported_exchange_id": exchange,
        **evidence,
        **({
            "tool_declarations": [_occurrence(source_id, facts, entity_id=entity_id) for entity_id, facts in declarations],
            "tool_proposals": [
                {"id": proposal_id, "order": order, "links": {"interaction": interaction_link(source_id, proposal_id)}}
                for proposal_id, order in proposals
            ],
        } if kind == "llm" else {}),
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
                "links": phases[phase]["links"] | ({"payload": f"/api/payloads/{payload_hash}"} if payload_hash else {}),
            }
            for phase, payload_hash, content_kind, at, error in rows
        },
    }


def entity(source_id: str, entity_id: str) -> dict | None:
    with db.transaction() as tx:
        tx.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        declarations = tx.fetch_all(
            """
            SELECT e.kind, e.display_name, d.publication_id, d.evidence, count(*) OVER ()
            FROM capture_tool_declarations d
            JOIN capture_publications p ON p.interaction_id = d.publication_id
            JOIN entities e ON e.id = d.entity_id
            WHERE p.source_id = %s AND d.entity_id = %s
            ORDER BY d.publication_id, d.ordinal LIMIT 100
            """,
            (source_id, entity_id),
        )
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
    if not rows and not declarations:
        return None
    kind, name, *_ = (rows or declarations)[0]
    count = rows[0][-1] if rows else 0
    return {
        "id": entity_id, "kind": kind, "display_name": name, "evidence_count": count,
        **({
            "availability_count": declarations[0][-1] if declarations else 0,
            "availability": [
                _occurrence(source_id, facts, entity_id=entity_id, publication_id=publication_id)
                | {"publication_id": publication_id}
                for _, _, publication_id, facts, _ in declarations
            ],
        } if kind == "tool" else {}),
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
