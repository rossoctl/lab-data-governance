"""Adapt publication evidence for native analysis without inventing spans."""

from __future__ import annotations

from dataclasses import asdict

from data_governance import db
from data_governance.processors.classification.attempts import failure_for
from data_governance.processors.native_publication import lock_publication


def reported_facts(evidence: dict, caller: dict | None) -> dict:
    endpoint = evidence.get("endpoint")
    phases = evidence.get("phases", {})
    protocol = (
        {"value": endpoint["value"]["scheme"], "source": endpoint["source"]}
        if endpoint else None
    )
    return {
        "assurance": "reported",
        "provenance": evidence.get("provenance"),
        "protocol": protocol,
        "destination": endpoint,
        "model": evidence.get("effective_model"),
        "identity": caller if caller and caller.get("assurance") == "reported" else None,
        "method": phases.get("request", {}).get("http", {}).get("method"),
        "http_status": phases.get("response", {}).get("http", {}).get("status_code"),
        "provider_status": phases.get("response", {}).get("provider_status"),
    }


def read_input(tx: db.Transaction, interaction_id: str, payload_hashes: dict) -> dict | None:
    row = tx.fetch_one(
        """
        SELECT p.source_id, p.revision, p.evidence, c.evidence
        FROM capture_publications p
        LEFT JOIN capture_entity_contributions c ON c.interaction_id = p.interaction_id AND c.role = 'caller'
        WHERE p.interaction_id = %s
        """,
        (interaction_id,),
    )
    if row is None:
        return None
    source_id, revision, evidence, caller = row
    failures = {}
    for phase, payload_hash in payload_hashes.items():
        failure = failure_for(tx, payload_hash) if payload_hash else None
        if failure:
            failures[phase] = asdict(failure)
    return {
        "source_id": source_id,
        "publication_revision": revision,
        "payload_hashes": payload_hashes,
        "facts": reported_facts(evidence, caller),
        **({"classification_failures": failures} if failures else {}),
    }


def lock_risk_write(tx: db.Transaction, interaction_id: str) -> None:
    """Coordinate a Source risk write before claiming any cursor or correction row."""
    if tx.fetch_one("SELECT 1 FROM capture_publications WHERE interaction_id = %s", (interaction_id,)):
        lock_publication(tx, ())


def current_risk_input(tx: db.Transaction, interaction_id: str, inputs: dict | None) -> bool:
    if inputs is None:
        return True
    lock_publication(tx, ())
    rows = tx.fetch_all(
        "SELECT leg_type::text, payload_hash FROM interaction_legs WHERE interaction_id = %s",
        (interaction_id,),
    )
    return bool(rows) and read_input(tx, interaction_id, dict(rows)) == inputs
