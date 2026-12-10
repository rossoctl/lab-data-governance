"""Own native LLM exchange publications and their participant contributions."""

from alembic import op

revision = "0038_capture_native_publication"
down_revision = "0037_capture_interpretation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE capture_interpretations
        ADD COLUMN fingerprint BYTEA GENERATED ALWAYS AS (sha256(content)) STORED,
        ADD COLUMN reported_context JSONB
    """)
    op.execute("""
        CREATE TABLE capture_publications (
            interaction_id TEXT PRIMARY KEY,
            source_id TEXT NOT NULL,
            instance_id TEXT NOT NULL,
            exchange_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            revision BIGINT NOT NULL CHECK (revision > 0),
            evidence JSONB NOT NULL,
            UNIQUE (source_id, instance_id, exchange_id)
        )
    """)
    op.execute("CREATE INDEX capture_publications_trace ON capture_publications (trace_id)")
    op.execute("""
        CREATE TABLE capture_entity_contributions (
            interaction_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            entity_id TEXT NOT NULL REFERENCES entities (id),
            role TEXT NOT NULL CHECK (role IN ('caller', 'target')),
            evidence JSONB NOT NULL,
            PRIMARY KEY (interaction_id, role)
        )
    """)
    op.execute("CREATE INDEX capture_entities_by_id ON capture_entity_contributions (entity_id, interaction_id)")

    # Keep successful interpretations readable while the worker replays them through the new writer.
    op.execute("""
        UPDATE capture_work SET completed_at = NULL, queued_at = clock_timestamp()
        WHERE completed_at IS NOT NULL AND failure_code IS NULL
    """)


def downgrade() -> None:
    op.drop_column("capture_interpretations", "reported_context")
    op.drop_column("capture_interpretations", "fingerprint")
    op.drop_table("capture_entity_contributions")
    op.execute("""
        DELETE FROM interaction_legs l USING capture_publications p
        WHERE l.interaction_id = p.interaction_id
    """)
    op.execute("DELETE FROM interactions i USING capture_publications p WHERE i.id = p.interaction_id")
    op.drop_table("capture_publications")
