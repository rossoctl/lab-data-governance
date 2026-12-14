"""Retain durable parse and classification attempt evidence."""

from alembic import op

revision = "0043_processing_recovery"
down_revision = "0042_capture_agent_messages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capture_work_attempts (
            attempt_id UUID PRIMARY KEY,
            capture_id UUID NOT NULL REFERENCES capture_inputs (capture_id) ON DELETE CASCADE,
            input_revision BIGINT NOT NULL,
            ending TEXT NOT NULL,
            started_at TIMESTAMPTZ NOT NULL,
            completed_at TIMESTAMPTZ NOT NULL,
            failure_code TEXT
        )
    """)
    op.execute("""
        CREATE INDEX capture_work_last_failure
        ON capture_work_attempts (capture_id, input_revision, completed_at DESC, attempt_id)
        WHERE failure_code IS NOT NULL
    """)
    op.execute("""
        INSERT INTO capture_work_attempts
            (attempt_id, capture_id, input_revision, ending, started_at, completed_at, failure_code)
        SELECT gen_random_uuid(), capture_id, input_revision, ending,
               COALESCE(started_at, queued_at), completed_at, failure_code
        FROM capture_work WHERE completed_at IS NOT NULL AND failure_code IS NOT NULL
    """)
    op.execute("""
        CREATE TABLE payload_classification_attempts (
            attempt_id UUID PRIMARY KEY,
            content_hash TEXT NOT NULL,
            payload_seq BIGINT NOT NULL,
            model_version INTEGER,
            state TEXT NOT NULL CHECK (state IN ('queued', 'running', 'failed', 'complete', 'superseded')),
            queued_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            started_at TIMESTAMPTZ,
            completed_at TIMESTAMPTZ,
            failure_reason TEXT CHECK (failure_reason IN ('model_load_failed', 'inference_failed', 'worker_lost')),
            current BOOLEAN NOT NULL DEFAULT TRUE,
            retry_of UUID REFERENCES payload_classification_attempts (attempt_id),
            retry_scope JSONB,
            CHECK ((retry_of IS NULL) = (retry_scope IS NULL)),
            CHECK (state <> 'failed' OR failure_reason IS NOT NULL)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX classification_attempt_current
        ON payload_classification_attempts (content_hash, payload_seq) WHERE current
    """)
    op.execute("""
        CREATE INDEX classification_attempt_work
        ON payload_classification_attempts (state, queued_at, attempt_id)
        WHERE state IN ('queued', 'running') AND current
    """)
    op.execute("""
        CREATE INDEX interaction_legs_payload_hash_idx
        ON interaction_legs (payload_hash) WHERE payload_hash IS NOT NULL
    """)
    op.execute("""
        CREATE VIEW payload_classification_failures AS
        SELECT a.content_hash, a.attempt_id, a.failure_reason, a.model_version
        FROM payload_classification_attempts a
        JOIN interaction_payloads p ON p.content_hash = a.content_hash AND p.seq = a.payload_seq
        WHERE a.current AND a.state = 'failed'
    """)


def downgrade() -> None:
    op.execute("DROP VIEW payload_classification_failures")
    op.drop_index("interaction_legs_payload_hash_idx")
    op.drop_table("payload_classification_attempts")
    op.drop_table("capture_work_attempts")
