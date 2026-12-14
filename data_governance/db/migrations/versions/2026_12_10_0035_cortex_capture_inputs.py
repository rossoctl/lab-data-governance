"""Durable Cortex capture inputs, original bytes and pending work."""

from alembic import op

revision = "0035_cortex_capture_inputs"
down_revision = "0034_native_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capture_inputs (
            capture_id UUID PRIMARY KEY,
            source_id TEXT NOT NULL,
            instance_id TEXT NOT NULL,
            phase_id TEXT NOT NULL,
            exchange_id TEXT NOT NULL,
            phase TEXT NOT NULL CHECK (phase IN ('request', 'response')),
            metadata JSONB NOT NULL,
            envelope_fingerprint TEXT NOT NULL,
            body_bytes INTEGER NOT NULL CHECK (body_bytes >= 0),
            raw_available BOOLEAN NOT NULL DEFAULT TRUE,
            input_revision BIGINT NOT NULL DEFAULT 1,
            created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
            completed_at TIMESTAMPTZ,
            cancelled_at TIMESTAMPTZ,
            cancel_fingerprint TEXT,
            permission JSONB,
            UNIQUE (source_id, instance_id, phase_id),
            UNIQUE (source_id, instance_id, exchange_id, phase)
        )
    """)
    op.execute("CREATE INDEX capture_inputs_source_catalogue ON capture_inputs (source_id, capture_id)")
    op.execute("""
        CREATE TABLE capture_chunks (
            capture_id UUID NOT NULL REFERENCES capture_inputs (capture_id) ON DELETE CASCADE,
            ordinal BIGINT NOT NULL,
            byte_start INTEGER NOT NULL CHECK (byte_start >= 0),
            body BYTEA NOT NULL,
            PRIMARY KEY (capture_id, ordinal)
        )
    """)
    op.execute("""
        CREATE TABLE capture_work (
            capture_id UUID PRIMARY KEY REFERENCES capture_inputs (capture_id) ON DELETE CASCADE,
            input_revision BIGINT NOT NULL,
            ending TEXT NOT NULL CHECK (ending IN ('complete', 'partial')),
            queued_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
        )
    """)
    op.execute("CREATE INDEX capture_work_queue ON capture_work (queued_at, capture_id)")


def downgrade() -> None:
    op.drop_table("capture_work")
    op.drop_table("capture_chunks")
    op.drop_table("capture_inputs")
