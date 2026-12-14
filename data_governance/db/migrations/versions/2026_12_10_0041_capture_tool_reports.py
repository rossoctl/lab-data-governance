"""Retain exact tool-report occurrences and versioned reference decisions."""

from alembic import op

revision = "0041_capture_tool_reports"
down_revision = "0040_capture_tools"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capture_tool_reports (
            occurrence_id TEXT PRIMARY KEY,
            owner_interaction_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            lookup_key TEXT NOT NULL,
            reference_id TEXT NOT NULL,
            interaction_id TEXT,
            active BOOLEAN NOT NULL DEFAULT true,
            evidence JSONB NOT NULL,
            content BYTEA
        )
    """)
    op.execute("""
        CREATE TABLE capture_tool_report_context (
            capture_id UUID PRIMARY KEY,
            owner_interaction_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            qualifiers JSONB NOT NULL
        )
    """)
    op.execute("CREATE INDEX capture_tool_report_context_by_owner ON capture_tool_report_context (owner_interaction_id)")
    op.execute("CREATE INDEX capture_tool_reports_by_owner ON capture_tool_reports (owner_interaction_id)")
    op.execute("CREATE INDEX capture_tool_reports_by_key ON capture_tool_reports (lookup_key, reference_id) WHERE active")
    op.execute("CREATE INDEX capture_tool_reports_by_interaction ON capture_tool_reports (interaction_id, occurrence_id)")
    op.execute("CREATE INDEX capture_tool_reports_by_reference ON capture_tool_reports (reference_id, occurrence_id)")
    op.execute("""
        CREATE TABLE capture_tool_report_references (
            reference_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            occurrence_id TEXT NOT NULL REFERENCES capture_tool_reports (occurrence_id) ON DELETE CASCADE,
            PRIMARY KEY (reference_id, occurrence_id)
        )
    """)
    op.execute("CREATE INDEX capture_tool_report_reference_occurrence ON capture_tool_report_references (occurrence_id)")
    op.execute("""
        CREATE INDEX capture_tool_publications_by_key
        ON capture_publications ((evidence ->> 'lookup_key'))
        WHERE kind = 'tool'
    """)
    op.execute("""
        CREATE TABLE capture_tool_resolution_history (
            reference_id TEXT NOT NULL REFERENCES capture_publications (interaction_id) ON DELETE CASCADE,
            publication_revision BIGINT NOT NULL,
            resolution JSONB NOT NULL,
            PRIMARY KEY (reference_id, publication_revision)
        )
    """)
    op.execute("""
        UPDATE capture_work SET completed_at = NULL, queued_at = clock_timestamp()
        WHERE completed_at IS NOT NULL AND failure_code IS NULL
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE interaction_legs l SET payload_hash = p.evidence ->> 'proposal_payload_hash'
        FROM capture_publications p
        WHERE l.interaction_id = p.interaction_id AND l.leg_type = 'request'
          AND p.kind = 'tool' AND p.evidence ? 'proposal_payload_hash'
    """)
    op.execute("""
        DELETE FROM interaction_legs l USING capture_publications p
        WHERE l.interaction_id = p.interaction_id AND p.kind = 'tool'
          AND (p.evidence ->> 'provenance' = 'reported' OR l.leg_type = 'response')
    """)
    op.execute("""
        DELETE FROM interactions i USING capture_publications p
        WHERE i.id = p.interaction_id AND p.kind = 'tool' AND p.evidence ->> 'provenance' = 'reported'
    """)
    op.execute("""
        DELETE FROM capture_publications WHERE kind = 'tool' AND evidence ->> 'provenance' = 'reported'
    """)
    op.drop_table("capture_tool_resolution_history")
    op.drop_index("capture_tool_publications_by_key")
    op.drop_table("capture_tool_report_context")
    op.drop_table("capture_tool_report_references")
    op.drop_table("capture_tool_reports")
    op.execute("""
        UPDATE capture_work SET completed_at = NULL, queued_at = clock_timestamp()
        WHERE completed_at IS NOT NULL AND failure_code IS NULL
    """)
