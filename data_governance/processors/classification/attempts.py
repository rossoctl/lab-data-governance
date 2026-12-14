"""Classification attempt evidence shared by native reads and risk policy."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from data_governance import db
from data_governance.processors.native_publication import lock_publication


PUBLICATION_TOKEN_SQL = "encode(sha256(convert_to(p.evidence::text, 'UTF8')), 'hex')"


@dataclass(frozen=True)
class ClassificationFailure:
    attempt_id: str
    reason: str
    model_version: int


def failure_for(tx: db.Transaction, payload_hash: str) -> ClassificationFailure | None:
    row = tx.fetch_one(
        """
        SELECT attempt_id, failure_reason, model_version
        FROM payload_classification_failures WHERE content_hash = %s
        """,
        (payload_hash,),
    )
    return ClassificationFailure(row[0].hex, row[1], row[2]) if row else None


def read_attempt(tx: db.Transaction, payload_hash: str, interaction_id: str, phase: str) -> dict:
    row = tx.fetch_one(
        """
                SELECT a.state, a.attempt_id, prior.attempt_id, prior.failure_reason, prior.model_version,
               a.retry_scope, a.payload_seq
        FROM interaction_payloads p
        JOIN payload_classification_attempts a
          ON a.content_hash = p.content_hash AND a.payload_seq = p.seq AND a.current
        LEFT JOIN payload_classification_attempts prior ON prior.attempt_id = a.retry_of
        WHERE p.content_hash = %s
        """,
        (payload_hash,),
    )
    if row is None:
        return {"processing": "queued"}
    state, attempt_id, previous, reason, model, scope, payload_seq = row
    if (state in {"queued", "running"} and scope and
            (scope["interaction_id"], scope["phase"]) == (interaction_id, phase) and
            source_target(tx, interaction_id, phase) != (*scope["head"], payload_hash, payload_seq)):
        state = "superseded"
    result = {"processing": state, "attempt_id": attempt_id.hex}
    if previous:
        result["last_failure"] = {"attempt_id": previous.hex, "reason": reason, "model_version": model}
    return result


def source_target(tx: db.Transaction, interaction_id: str, phase: str) -> tuple | None:
    return tx.fetch_one(
        f"""
        SELECT p.source_id, p.revision, {PUBLICATION_TOKEN_SQL}, l.payload_hash, b.seq
        FROM capture_publications p
        LEFT JOIN interaction_legs l ON l.interaction_id = p.interaction_id AND l.leg_type = %s
        LEFT JOIN interaction_payloads b ON b.content_hash = l.payload_hash
        WHERE p.interaction_id = %s
        """,
        (phase, interaction_id),
    )


def reprocess(
    source_id: str, interaction_id: str, phase: str, revision: int, token: str, failed_id: UUID,
) -> UUID | Literal[False] | None:
    """Queue a new attempt when the supplied Source head and failed input still match."""
    attempt_id = uuid4()
    with db.transaction() as tx:
        lock_publication(tx, ())
        target = source_target(tx, interaction_id, phase)
        if target is None or target[0] != source_id:
            return None
        _, current_revision, current_token, payload_hash, payload_seq = target
        if (current_revision, current_token) != (revision, token) or payload_seq is None:
            return False
        previous = tx.fetch_one(
            """
            UPDATE payload_classification_attempts a SET current = FALSE
            WHERE a.attempt_id = %s AND a.content_hash = %s AND a.payload_seq = %s
              AND a.current AND a.state = 'failed'
              AND NOT EXISTS (SELECT 1 FROM payload_classifications c WHERE c.content_hash = a.content_hash)
            RETURNING 1
            """,
            (failed_id, payload_hash, payload_seq),
        )
        if previous is None:
            return False
        scope = {"interaction_id": interaction_id, "phase": phase, "head": list(target[:3])}
        tx.execute(
            """
            INSERT INTO payload_classification_attempts
                (attempt_id, content_hash, payload_seq, state, retry_of, retry_scope)
            VALUES (%s, %s, %s, 'queued', %s, %s)
            """,
            (attempt_id, payload_hash, payload_seq, failed_id, Jsonb(scope)),
        )
        tx.execute("SELECT pg_notify('dg_payloads_inserted', '')")
    return attempt_id


def retry_target_is_current(tx: db.Transaction, scope: dict, payload_hash: str, payload_seq: int) -> bool:
    lock_publication(tx, ())
    target = source_target(tx, scope["interaction_id"], scope["phase"])
    return target == (*scope["head"], payload_hash, payload_seq)
