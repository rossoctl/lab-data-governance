"""Wake Source change streams when committed capture and native reads change."""

from alembic import op

revision = "0044_source_live"
down_revision = "0043_processing_recovery"
branch_labels = None
depends_on = None

_NATIVE_TABLES = (
    "capture_interpretations", "capture_publications", "capture_entity_contributions",
    "capture_tool_declarations", "capture_tool_reports", "capture_tool_report_context",
    "capture_tool_report_references", "capture_tool_resolution_history", "capture_agent_messages",
)
_ANALYSIS_TABLES = (
    "payload_classifications", "lineage_metadata", "lineage_trace_status", "data_lineage_dirty_traces",
    "payload_label_edges", "leg_inherited_labels", "label_lineage_dirty_traces",
    "interaction_risk_records", "risk_recompute_requests", "payload_classification_attempts",
)

_WAKE_TABLES = (
    (_NATIVE_TABLES, "dg_source_native"),
    (_ANALYSIS_TABLES, "dg_source_analysis"),
    (("capture_work", "capture_work_attempts"), "dg_source_work"),
)


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION dg_notify_source_input() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP <> 'UPDATE' OR NEW.completed_at IS DISTINCT FROM OLD.completed_at
                OR NEW.cancelled_at IS DISTINCT FROM OLD.cancelled_at
                OR NEW.permission IS DISTINCT FROM OLD.permission
                OR NEW.raw_available IS DISTINCT FROM OLD.raw_available
                OR NEW.observation_history IS DISTINCT FROM OLD.observation_history
            THEN
                PERFORM pg_notify('dg_source_transition', '');
            ELSE
                PERFORM pg_notify('dg_source_progress', '');
            END IF;
            RETURN NULL;
        END
        $$;
        CREATE TRIGGER dg_source_input AFTER INSERT OR UPDATE OR DELETE ON capture_inputs
            FOR EACH ROW EXECUTE FUNCTION dg_notify_source_input();

        CREATE FUNCTION dg_notify_source_read() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM pg_notify(TG_ARGV[0], '');
            RETURN NULL;
        END
        $$;
    """)
    for tables, channel in _WAKE_TABLES:
        for table in tables:
            op.execute(f"""
                CREATE TRIGGER dg_source_read AFTER INSERT OR UPDATE OR DELETE ON {table}
                    FOR EACH STATEMENT EXECUTE FUNCTION dg_notify_source_read('{channel}')
            """)


def downgrade() -> None:
    for tables, _ in _WAKE_TABLES:
        for table in tables:
            op.execute(f"DROP TRIGGER dg_source_read ON {table}")
    op.execute("DROP FUNCTION dg_notify_source_read()")
    op.execute("DROP TRIGGER dg_source_input ON capture_inputs")
    op.execute("DROP FUNCTION dg_notify_source_input()")
