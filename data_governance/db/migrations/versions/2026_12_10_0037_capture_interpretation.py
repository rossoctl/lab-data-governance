"""Versioned current Cortex content and durable processor attempts."""

from alembic import op

revision = "0037_capture_interpretation"
down_revision = "0035_cortex_capture_inputs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE capture_work
            ADD COLUMN attempt_owner UUID,
            ADD COLUMN started_at TIMESTAMPTZ,
            ADD COLUMN completed_at TIMESTAMPTZ,
            ADD COLUMN failure_code TEXT
    """)
    op.drop_index("capture_work_queue")
    op.execute("""
        CREATE INDEX capture_work_queue ON capture_work (queued_at, capture_id)
        WHERE attempt_owner IS NULL AND completed_at IS NULL
    """)
    op.execute("""
        CREATE TABLE capture_interpretations (
            capture_id UUID PRIMARY KEY REFERENCES capture_inputs (capture_id) ON DELETE CASCADE,
            input_revision BIGINT NOT NULL,
            ending TEXT NOT NULL CHECK (ending IN ('complete', 'partial')),
            schema_version INTEGER NOT NULL,
            parser_version TEXT NOT NULL,
            mapping_version TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('complete', 'partial', 'unsupported', 'failed', 'limited', 'unavailable')),
            projection TEXT NOT NULL,
            analysis TEXT NOT NULL,
            session_key UUID,
            thread_key UUID,
            exchange_key UUID,
            content BYTEA NOT NULL
        )
    """)
    op.execute("""
        CREATE INDEX capture_interpretations_location
        ON capture_interpretations (session_key, thread_key, exchange_key)
        WHERE exchange_key IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_table("capture_interpretations")
    op.drop_index("capture_work_queue")
    op.execute("CREATE INDEX capture_work_queue ON capture_work (queued_at, capture_id)")
    op.execute("""
        ALTER TABLE capture_work
            DROP COLUMN failure_code,
            DROP COLUMN completed_at,
            DROP COLUMN started_at,
            DROP COLUMN attempt_owner
    """)
