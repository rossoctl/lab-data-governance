"""Keep native stream allocations above their persisted high watermarks."""

from alembic import op


STREAMS = (
    ("entities", "entities_seq", "'entity_ready'"),
    ("interaction_payloads", "payloads_seq", "'classification'"),
    ("interaction_legs", "interaction_legs_seq", "'leg_ready', 'data_lineage', 'label_lineage'"),
)


def reseed_sequences() -> None:
    """Reseed transactionally while publication is excluded by the caller."""
    for table, sequence, consumers in STREAMS:
        # Keep previously allocated values, including sequences of deleted rows.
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
