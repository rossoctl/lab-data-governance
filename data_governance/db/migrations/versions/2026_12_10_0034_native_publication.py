"""Order native stream allocation through publication commit.

Revision ID: 0034_native_publication
Revises: 0033_interaction_risk_tiers
Create Date: 2026-12-10
"""

from alembic import op

from data_governance.db.migrations.native_sequences import STREAMS, reseed_sequences

revision = "0034_native_publication"
down_revision = "0033_interaction_risk_tiers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "LOCK TABLE entities, interaction_payloads, interaction_legs IN ACCESS EXCLUSIVE MODE"
    )
    # The two-int advisory namespace 1684500597 is ASCII "dgpu".
    op.execute(
        """
        CREATE FUNCTION dg_lock_native_publication() RETURNS void
        LANGUAGE sql VOLATILE AS $$
            SELECT pg_advisory_xact_lock(1684500597, 0)
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION dg_next_native_seq(stream regclass) RETURNS bigint
        LANGUAGE plpgsql VOLATILE AS $$
        BEGIN
            PERFORM dg_lock_native_publication();
            RETURN nextval(stream);
        END
        $$
        """
    )
    reseed_sequences()
    for table, sequence, _ in STREAMS:
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN seq SET DEFAULT dg_next_native_seq('{sequence}')"
        )


def downgrade() -> None:
    for table, sequence, _ in STREAMS:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN seq SET DEFAULT nextval('{sequence}')")
    op.execute("DROP FUNCTION dg_next_native_seq(regclass)")
    op.execute("DROP FUNCTION dg_lock_native_publication()")
