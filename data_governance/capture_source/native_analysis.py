"""Read native analysis at the Source publication's current inputs."""

from __future__ import annotations

from dataclasses import asdict
from urllib.parse import urlencode

from data_governance import db
from data_governance.capture_source.analysis_evidence import read_input
from data_governance.processors.classification.attempts import PUBLICATION_TOKEN_SQL, failure_for, read_attempt
from data_governance.processors.leg_ready.driver import one_leg
from data_governance.retrieval.labels import get_leg_labels
from data_governance.retrieval.lineage import get_data_lineage
from data_governance.retrieval.lineage_graph import get_lineage_graph
from data_governance.retrieval.payloads import get_payload
from data_governance.retrieval.risk import get_interaction_risk, get_interaction_risk_history
from data_governance.risk.config import inherited_labels_mode

from . import store


INTERACTION_KINDS = ("classification", "lineage", "labels", "risk")


def interaction_links(source_id: str, interaction_id: str) -> dict:
    base = f"/api/sources/{source_id}/interactions/{interaction_id}/analysis"
    return {kind: f"{base}/{kind}" for kind in INTERACTION_KINDS}


def entity_lineage_link(
    source_id: str, entity_id: str, analysis_scope: str, *, direction: str, data_source: str,
) -> str:
    query = urlencode({"analysis_scope": analysis_scope, "direction": direction, "source": data_source})
    return f"/api/sources/{source_id}/entities/{entity_id}/analysis/lineage?{query}"


def _phases(evidence: dict) -> dict:
    if "phases" in evidence:
        return evidence["phases"]
    proposal = evidence.get("proposal")
    if proposal is None:
        return {}
    return {"request": {"projection": "available", "capture_id": proposal["source"]["capture_id"],
                        "input_revision": proposal["source"]["input_revision"]}}



def _classifications(tx: db.Transaction, source_id: str, interaction_id: str, phases: dict) -> dict:
    result = {}
    for phase in ("request", "response"):
        # A tool leg can aggregate evidence from more than one captured phase.
        evidence = phases.get(phase, {})
        interpretation = evidence.get("interpretation") or {}
        leg = one_leg(tx, interaction_id, phase)
        if leg is None:
            if not evidence:
                continue
            result[phase] = {
                "status": (
                    "failed" if interpretation.get("status") == "failed"
                    else "pending" if evidence["projection"] == "pending"
                    else "unavailable"
                ),
                "reason": evidence.get("projection_reason"),
                "payload_hash": None,
            }
            continue
        payload = get_payload(leg.payload_hash, tx=tx) if leg.payload_hash else None
        verdict = payload.classification if payload else None
        failure = failure_for(tx, leg.payload_hash) if payload and verdict is None else None
        result[phase] = {
            "status": "current" if verdict else "failed" if failure else "pending" if payload else "unavailable",
            "payload_hash": leg.payload_hash,
            "classification": asdict(verdict) if verdict else None,
            "coverage": interpretation.get("coverage"),
            "native_json_omissions": evidence.get("native_json_omissions", 0) if evidence else None,
            "input_revision": evidence.get("input_revision"),
            "capture_id": evidence.get("capture_id"),
            "readiness": {"classified": leg.classified, "ready": leg.ready},
            "links": {"payload": f"/api/payloads/{leg.payload_hash}"} if payload else {},
        }
        if payload:
            attempt = read_attempt(tx, leg.payload_hash, interaction_id, phase)
            if verdict and attempt["processing"] == "queued":
                attempt["processing"] = "complete"
            result[phase].update(attempt)
            if attempt["processing"] == "superseded":
                result[phase]["status"] = "superseded"
        if failure:
            result[phase]["failure"] = asdict(failure)
            result[phase]["links"]["reprocess"] = (
                interaction_links(source_id, interaction_id)["classification"] + f"/{phase}/reprocess"
            )
    return {"legs": result}


def _status(has_result: bool, ready: bool, has_input: bool) -> str:
    if not has_input:
        return "unavailable"
    if not ready:
        return "superseded" if has_result else "pending"
    return "current" if has_result else "pending"


def _lineage(tx: db.Transaction, trace_id: str, interaction_id: str, kind: str) -> dict:
    data = kind == "lineage"
    ready = True
    if data:
        result = get_data_lineage(trace_id, interaction_id=interaction_id, tx=tx)
        available = any(leg.lineage is not None for leg in result.legs)
    else:
        result = get_leg_labels(trace_id, interaction_id, tx=tx)
        available = tx.fetch_one(
            "SELECT 1 FROM leg_inherited_labels WHERE interaction_id = %s LIMIT 1",
            (interaction_id,),
        ) is not None
        ready = tx.fetch_one(
            """
            SELECT NOT EXISTS (
                SELECT 1 FROM interaction_legs l
                LEFT JOIN leg_inherited_labels m USING (interaction_id, leg_type)
                LEFT JOIN payload_classifications c ON c.content_hash = l.payload_hash
                LEFT JOIN payload_classification_failures f ON f.content_hash = l.payload_hash
                WHERE l.interaction_id = %s AND l.payload_hash IS NOT NULL
                  AND (m.payload_hash IS DISTINCT FROM l.payload_hash OR m.trace_id IS DISTINCT FROM %s
                       OR (c.content_hash IS NULL AND f.content_hash IS NULL))
            )
            """,
            (interaction_id, trace_id),
        )[0]
    dirty = tx.fetch_one(
        """
        SELECT EXISTS (SELECT 1 FROM data_lineage_dirty_traces WHERE trace_id = %s),
               EXISTS (SELECT 1 FROM label_lineage_dirty_traces WHERE trace_id = %s)
        """,
        (trace_id, trace_id),
    )
    status = _status(available, ready and not dirty[0 if data else 1], bool(result.legs))
    return {"status": status, "result": asdict(result) if status == "current" else None}


def _risk(tx: db.Transaction, interaction_id: str, inputs: dict, policy_ready: bool) -> dict:
    record = get_interaction_risk(interaction_id, tx=tx)
    queued = tx.fetch_one(
        """
        SELECT 1 FROM risk_recompute_requests
        WHERE interaction_id = %s AND (base_recompute OR (%s AND labels_pending))
        """,
        (interaction_id, inherited_labels_mode() != "off"),
    ) is not None
    matches = record is not None and (record.classification_summary or {}).get("capture_input") == inputs
    status = _status(record is not None, policy_ready and not queued and matches, bool(inputs["payload_hashes"]))
    return {
        "status": status,
        "result": _risk_record(record) if status == "current" else None,
        "last_version": record.version if record is not None else None,
    }


def _risk_record(record) -> dict:
    return asdict(record) | {"computed_at": record.computed_at.isoformat()}


def interaction(
    source_id: str, interaction_id: str, kind: str, *,
    history: bool = False, after_version: int | None = None, limit: int = 100,
) -> dict | None:
    if kind not in INTERACTION_KINDS or (history and kind != "risk"):
        return None
    with store.read_snapshot() as tx:
        head = tx.fetch_one(
            f"""SELECT revision, evidence, trace_id,
                       CASE WHEN %s THEN {PUBLICATION_TOKEN_SQL} END
                FROM capture_publications p WHERE source_id = %s AND interaction_id = %s""",
            (kind == "classification", source_id, interaction_id),
        )
        if head is None:
            return None
        revision, evidence, trace_id, publication_token = head
        base = {"interaction_id": interaction_id, "publication_revision": revision}
        if history:
            page = get_interaction_risk_history(
                interaction_id, cursor={"version": after_version} if after_version is not None else None,
                limit=limit, tx=tx,
            )
            last_version, = tx.fetch_one(
                "SELECT max(version) FROM interaction_risk_records WHERE interaction_id = %s", (interaction_id,),
            )
            return base | {
                "items": [_risk_record(row) for row in page.items], "next_key": page.next_key,
                "last_version": last_version,
            }
        if kind == "classification":
            return base | {"publication_token": publication_token} | _classifications(
                tx, source_id, interaction_id, _phases(evidence),
            )
        if kind in {"lineage", "labels"}:
            return base | _lineage(tx, trace_id, interaction_id, kind)

        rows = tx.fetch_all(
            "SELECT leg_type, payload_hash FROM interaction_legs WHERE interaction_id = %s ORDER BY leg_type",
            (interaction_id,),
        )
        inputs = read_input(tx, interaction_id, dict(rows))
        policy_ready = all(one_leg(tx, interaction_id, phase).ready for phase, _ in rows)
        return base | {"input": inputs} | _risk(tx, interaction_id, inputs, policy_ready)



def entity(source_id: str, entity_id: str, analysis_scope: str, direction: str, data_source: str) -> dict | None:
    with store.read_snapshot() as tx:
        member = tx.fetch_one(
            """
            SELECT 1 FROM capture_entity_contributions c
            JOIN capture_publications p USING (interaction_id)
            WHERE p.source_id = %s AND p.trace_id = %s AND c.entity_id = %s LIMIT 1
            """,
            (source_id, analysis_scope, entity_id),
        )
        if not member:
            return None
        graph = get_lineage_graph(analysis_scope, entity_id, direction, data_source, tx=tx)
        dirty = tx.fetch_one(
            "SELECT 1 FROM data_lineage_dirty_traces WHERE trace_id = %s", (analysis_scope,),
        ) is not None
        available = graph.status is not None and graph.state != "pending"
        status = _status(available, not dirty, True)
        return {
            "entity_id": entity_id, "analysis_scope": analysis_scope, "status": status,
            "result": asdict(graph) if status == "current" else None,
        }
