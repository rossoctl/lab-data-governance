"""Publish Tool declarations and proposals with Source ownership."""

from alembic import op

revision = "0040_capture_tools"
down_revision = "0038_capture_native_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Keep one exchange owner while allowing distinct derived interactions.
    op.execute("""
        ALTER TABLE capture_publications
        DROP CONSTRAINT capture_publications_source_id_instance_id_exchange_id_key,
        ADD COLUMN kind TEXT NOT NULL DEFAULT 'llm',
        ADD COLUMN owner_interaction_id TEXT REFERENCES capture_publications (interaction_id),
        ADD CONSTRAINT capture_publication_owner
            CHECK ((kind = 'llm') = (owner_interaction_id IS NULL))
    """)
    op.execute("""
        CREATE UNIQUE INDEX capture_llm_exchange
        ON capture_publications (source_id, instance_id, exchange_id) WHERE kind = 'llm'
    """)
    op.execute("""
        CREATE INDEX capture_publications_by_owner
        ON capture_publications (owner_interaction_id) WHERE owner_interaction_id IS NOT NULL
    """)
    op.execute("""
        CREATE TABLE capture_tool_declarations (
            publication_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
            entity_id TEXT REFERENCES entities (id),
            evidence JSONB NOT NULL,
            PRIMARY KEY (publication_id, ordinal)
        )
    """)
    op.execute("""
        CREATE INDEX capture_tool_declarations_entity
        ON capture_tool_declarations (entity_id, publication_id) WHERE entity_id IS NOT NULL
    """)
    op.execute("""
        UPDATE capture_work SET completed_at = NULL, queued_at = clock_timestamp()
        WHERE completed_at IS NOT NULL AND failure_code IS NULL
    """)


def downgrade() -> None:
    op.drop_table("capture_tool_declarations")
    op.execute("""
        DELETE FROM interaction_legs l USING capture_publications p
        WHERE l.interaction_id = p.interaction_id AND p.kind <> 'llm'
    """)
    op.execute("""
        DELETE FROM interactions i USING capture_publications p
        WHERE i.id = p.interaction_id AND p.kind <> 'llm'
    """)
    op.execute("DELETE FROM capture_publications WHERE kind <> 'llm'")
    op.drop_index("capture_publications_by_owner")
    op.drop_index("capture_llm_exchange")
    op.drop_column("capture_publications", "owner_interaction_id")
    op.drop_column("capture_publications", "kind")
    op.create_unique_constraint(
        "capture_publications_source_id_instance_id_exchange_id_key",
        "capture_publications", ["source_id", "instance_id", "exchange_id"],
    )
