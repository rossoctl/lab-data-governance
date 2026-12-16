"""Persist Capture source producer registrations."""

from alembic import op

revision = "0046_source_registration"
down_revision = "0045_native_stream_reseed"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE capture_source_instances (
            source_id text NOT NULL,
            instance_id text NOT NULL,
            display_name text NOT NULL,
            registered_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (source_id, instance_id)
        );
        CREATE INDEX capture_source_instances_latest
            ON capture_source_instances (source_id, registered_at DESC, instance_id);
        CREATE TRIGGER dg_source_read
            AFTER INSERT OR UPDATE ON capture_source_instances
            FOR EACH ROW EXECUTE FUNCTION dg_notify_source_read('dg_source_transition');
    """)


def downgrade() -> None:
    op.execute("DROP TABLE capture_source_instances")
