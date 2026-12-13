"""Reseed native streams after stopping pre-0034 interactions workers."""

from alembic import op

from data_governance.db.migrations.native_sequences import reseed_sequences

revision = "0045_native_stream_reseed"
down_revision = "0044_source_live"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The installer stops legacy writers before migration. Writers that use
    # database allocation already coordinate through this publication lock.
    op.execute("SELECT dg_lock_native_publication()")
    reseed_sequences()


def downgrade() -> None:
    # Allocations and consumer cursors must stay monotonic across downgrade.
    pass
