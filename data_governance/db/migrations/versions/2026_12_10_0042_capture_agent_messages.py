"""Keep source occurrences of native agent messages and their current routes."""

from alembic import op

revision = "0042_capture_agent_messages"
down_revision = "0041_capture_tool_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capture_agent_messages (
            occurrence_id TEXT PRIMARY KEY,
            owner_interaction_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            capture_id UUID NOT NULL REFERENCES capture_inputs (capture_id),
            trace_id TEXT NOT NULL,
            route_id TEXT,
            observed_at TIMESTAMPTZ NOT NULL,
            evidence JSONB NOT NULL,
            content BYTEA,
            exact_content_hash TEXT
        )
    """)
    op.execute("CREATE INDEX capture_agent_messages_owner ON capture_agent_messages (owner_interaction_id)")
    op.execute("CREATE INDEX capture_agent_messages_trace ON capture_agent_messages (trace_id, observed_at, occurrence_id)")
    op.execute("CREATE INDEX capture_agent_messages_route ON capture_agent_messages (route_id)")
    op.execute("""
        UPDATE capture_work SET completed_at = NULL, queued_at = clock_timestamp()
        WHERE completed_at IS NOT NULL AND failure_code IS NULL
    """)


def downgrade() -> None:
    op.drop_table("capture_agent_messages")
    op.execute("""
        DELETE FROM interaction_legs l USING capture_publications p
        WHERE l.interaction_id = p.interaction_id AND p.evidence ? 'agent_message'
    """)
    op.execute("""
        DELETE FROM interactions i USING capture_publications p
        WHERE i.id = p.interaction_id AND p.evidence ? 'agent_message'
    """)
    op.execute("DELETE FROM capture_publications WHERE evidence ? 'agent_message'")
