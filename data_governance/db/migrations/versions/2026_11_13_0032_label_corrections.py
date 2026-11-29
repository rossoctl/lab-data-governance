"""Label lineage across conversations: what a correction reads, and the cut a limit
leaves.

One table beside those of 0031; on them, two columns of ``label_occurrences`` renamed,
and on ``label_crossings`` one column and one CHECK added and two NOT NULLs dropped. The
label-lineage tables of 0024 are not altered.

``label_sends`` — one row per payload-bearing leg a persistent entity sent with an
event time, written with the derivation of its conversation and replaced like the
rest. It is what a correction reads: when a derivation adds, removes or changes an
occurrence, every other conversation with a leg the entity sent inside the
occurrence's interval is queued to be derived again (index entity, time).

``label_crossings.cut`` — a row may now be a cut: ``cut`` names the limit that cut
the leg's result and nothing else is set, so ``value_hash`` and ``conversations``
are required only on a row that is not a cut (an asserted crossing or a capped
value, as in 0031).

The count of what an entity holds at a payload's time, which the holdings limit
compares, is served by 0031's ``label_occurrences_valid_idx`` (entity, valid_to,
including valid_from and interaction_id), so it needs no index of its own.

The downgrade deletes the cut rows (derived, re-derivable) before it restores the
NOT NULLs, so it leaves exactly the schema of 0031, and queues every conversation the
upgrade queues, so 0031's code derives each again under its own rules: until then a leg
a limit cut shows neither a crossing nor its cut, and a capped row reads as a common value.

``label_occurrences`` — two columns get the names the code uses: ``evidence`` becomes
``label_basis`` (how the leg knew the label: classified, inherited, crossed) and
``entity_id`` becomes ``holder_entity_id`` (the persistent entity that holds the value).
A rename only: the CHECKs and the indexes of 0031 follow their columns. Since 0032 a
``label_crossings`` row without an edge and without a cut is a *capped* value (one whose
edges were cut to the surest and then the newest), no longer a common value: the row's shape is unchanged.

The upgrade queues every conversation that has legs or that label lineage has derived
(the set 0028 queued), whatever the cross switch was, and label lineage's correction arm
derives each again. With the switch on that writes its sends, replaces the rows 0031's
rule wrote, and writes a risk recompute request for a leg whose inherited labels change;
with it off every row comes out as it was (the status row's ``derived_at`` moves) and no
request is written, so no policy call follows (1000 conversations: 11.4 s, 35,012
statements). The cost is one more derivation of every conversation (about 27 ms each on
the test fixtures). Each wake runs the cursor arm before a correction batch of up to 500
derivations, so a leg that arrives while the queue drains waits for the batch in progress
(4.0 s measured with derivations of about 10 ms); with ``RISK_INHERITED_LABELS=on`` leg-ready
waits for that leg's derivation, which can take longer than the verdict service waits
(``wait_ms``, at most 3 s). A label-lineage image from before 0032 still running drains
the queue too: with the switch off its rows are this code's, so the entries it
acknowledges itself are derived as this code would; with it on it does not know the two
new column names and fails on the first derivation that reads or writes what a persistent
entity holds, until its pod is replaced (nothing is lost: the derivation rolls back, its
entry stays queued, and the new image derives it).

Revision ID: 0032_label_corrections
Revises: 0031_label_crossings
Create Date: 2026-11-13
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0032_label_corrections"
down_revision: Union[str, Sequence[str], None] = "0031_label_crossings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Every conversation that has legs or that label lineage has derived (the set 0028 queued).
_QUEUE_EVERY_CONVERSATION = """
    SELECT dg_queue_label_trace(trace_id) FROM (
        SELECT trace_id FROM label_lineage_trace_status
        UNION
        SELECT i.trace_id FROM interactions i JOIN interaction_legs l ON l.interaction_id = i.id
    ) t ORDER BY trace_id
    """


def upgrade() -> None:
    op.execute("ALTER TABLE label_occurrences RENAME COLUMN evidence TO label_basis")
    op.execute("ALTER TABLE label_occurrences RENAME COLUMN entity_id TO holder_entity_id")
    op.execute(
        """
        ALTER TABLE label_crossings
            ALTER COLUMN value_hash DROP NOT NULL,
            ALTER COLUMN conversations DROP NOT NULL,
            ADD COLUMN cut TEXT CHECK (cut IN ('holdings_per_entity', 'payload_bytes', 'candidates_per_payload')),
            ADD CHECK (CASE WHEN cut IS NULL THEN value_hash IS NOT NULL AND conversations IS NOT NULL
                            ELSE num_nonnulls(value_hash, conversations, edge_id) = 0 END)
        """
    )
    op.execute(
        """
        CREATE TABLE label_sends (
            interaction_id TEXT NOT NULL,
            leg_type       leg_type NOT NULL,
            entity_id      TEXT NOT NULL,
            trace_id       TEXT NOT NULL,
            occurred_at    TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (interaction_id, leg_type)
        )
        """
    )
    op.execute("CREATE INDEX label_sends_entity_idx ON label_sends (entity_id, occurred_at)")
    op.execute("CREATE INDEX label_sends_trace_idx ON label_sends (trace_id)")
    op.execute(_QUEUE_EVERY_CONVERSATION)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS label_sends")
    op.execute("DELETE FROM label_crossings WHERE cut IS NOT NULL")
    # dropping the column drops both CHECKs that name it
    op.execute(
        """
        ALTER TABLE label_crossings
            DROP COLUMN cut,
            ALTER COLUMN value_hash SET NOT NULL,
            ALTER COLUMN conversations SET NOT NULL
        """
    )
    op.execute("ALTER TABLE label_occurrences RENAME COLUMN holder_entity_id TO entity_id")
    op.execute("ALTER TABLE label_occurrences RENAME COLUMN label_basis TO evidence")
    op.execute(_QUEUE_EVERY_CONVERSATION)
