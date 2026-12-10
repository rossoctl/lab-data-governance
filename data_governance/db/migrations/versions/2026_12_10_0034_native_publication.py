"""Order native stream allocation through publication commit.

Revision ID: 0034_native_publication
Revises: 0033_interaction_risk_tiers
Create Date: 2026-12-10
"""

from alembic import op

revision = "0034_native_publication"
down_revision = "0033_interaction_risk_tiers"
branch_labels = None
depends_on = None

_STREAMS = (
    ("entities", "entities_seq", "'entity_ready'"),
    ("interaction_payloads", "payloads_seq", "'classification'"),
    ("interaction_legs", "interaction_legs_seq", "'leg_ready', 'data_lineage', 'label_lineage'"),
)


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
    for table, sequence, consumers in _STREAMS:
        # Preserve any previous allocation, including one whose row was deleted.
        # ALTER SEQUENCE RESTART takes effect transactionally with the defaults.
        op.execute(
            f"""
            DO $$
            DECLARE
                next_seq bigint;
            BEGIN
                SELECT GREATEST(
                    (SELECT last_value + is_called::integer FROM {sequence}),
                    (SELECT max(seq) + 1 FROM {table}),
                    (SELECT max(last_processed_seq) + 1 FROM processor_state
                     WHERE processor_name IN ({consumers}))
                ) INTO next_seq;
                EXECUTE format('ALTER SEQUENCE {sequence} RESTART WITH %s', next_seq);
            END
            $$
            """
        )
        op.execute(
            f"ALTER TABLE {table} ALTER COLUMN seq SET DEFAULT dg_next_native_seq('{sequence}')"
        )


def downgrade() -> None:
    for table, sequence, _ in _STREAMS:
        op.execute(f"ALTER TABLE {table} ALTER COLUMN seq SET DEFAULT nextval('{sequence}')")
    op.execute("DROP FUNCTION dg_next_native_seq(regclass)")
    op.execute("DROP FUNCTION dg_lock_native_publication()")
