"""Retain elapsed-response observations when capture activity resumes."""

from alembic import op

revision = "0039_capture_observations"
down_revision = "0038_capture_native_publication"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE capture_inputs
        ADD COLUMN observation_history JSONB NOT NULL DEFAULT '[]'::jsonb
    """)


def downgrade() -> None:
    op.drop_column("capture_inputs", "observation_history")
