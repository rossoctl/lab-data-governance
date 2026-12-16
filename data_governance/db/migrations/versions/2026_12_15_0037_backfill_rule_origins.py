"""Each existing record's rule origins, as the code that wrote it read them (#420 review 4, 7).

Migration 0036 added ``rule_origins`` and left the records already there NULL. Those
records were written by code that told a written rule by its id, whose complete format
an operator's rule could not take in that code's write check (``org/<rule>`` or
``agent/<agent>/<rule>``, neither part holding a ``/``, the agent bare or
``<namespace>:<name>``: #420 review 5, 9 and #433 review, 8). A 0035 record can hold a
written ``mask`` and its sentence: read as an operator's, the verdict service would let it
through. This fills each NULL record the
same way: a rule whose id has that format is ``written``, any other ``operator`` (an
operator's ``org/platform/retention`` included). The format is
``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN``, of which :data:`_WRITTEN_ID`
is a copy (a migration never imports the application; a test keeps the two equal). A
record whose origins are stated is left as it is.

**Batches, after the column is committed** (#420 review 5, 2). 0036's ``ALTER TABLE``
holds an ``ACCESS EXCLUSIVE`` lock until its transaction commits; a backfill in that
transaction would hold it, and block every read of the records, for the whole rewrite.
``env.py`` runs each migration in its own transaction (``transaction_per_migration``), so
0036 commits before this runs, and this fills the records in an autocommit block, one
batch of :data:`BATCH_SIZE` records (in ``seq`` order) per statement, each statement its
own short transaction holding only its rows' locks. It fills the records up to the highest
``seq`` there when it starts (#433 review, 3): each batch would otherwise scan the records
written since, origins stated or not, and sustained ingestion could keep it, and the
receiver's migration init container, from finishing. A backfill cut short (a pod killed,
a failed batch) is safe: the verdict service reads a record with NULL origins the same way
(``data_governance.risk.refusal.recorded_origins``), and a rerun fills what is left (NULL
rows only). The reader reads the same way the rows an older pod writes during the rollout,
behind the batch the loop is at or after the bound.

The decision cache (``interaction_policy_decisions``) is not filled: a cached decision with
no origins is never reused (the engine asks OPA again), so a decision made after the upgrade
states the origins OPA gives.

A separate revision, not an amendment of 0036: 0036 may already have run on an
installation (it was on #420's branch), and alembic does not run a revision twice.

Downgrade leaves the filled origins (they are what the records meant); downgrading 0036
drops the column.

Revision ID: 0037_backfill_rule_origins
Revises: 0036_rule_origins
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0037_backfill_rule_origins"
down_revision: Union[str, Sequence[str], None] = "0036_rule_origins"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


#: A copy of ``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN`` (module docstring).
_WRITTEN_ID = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/([A-Za-z0-9][A-Za-z0-9._-]{0,252}"
    r"|(?=[^/]{1,185}/)[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?:[A-Za-z0-9][A-Za-z0-9._-]*)"
    r"/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)

#: Records filled per statement (per transaction). The alembic config's
#: ``attributes["rule_origins_batch_size"]`` overrides it (a test's).
BATCH_SIZE = 1000

_ORIGINS = (
    "COALESCE((SELECT jsonb_object_agg(rule, CASE WHEN rule ~ '" + _WRITTEN_ID + "' "
    "THEN 'written' ELSE 'operator' END) FROM unnest(r.triggered_rule_ids) AS rule), '{}'::jsonb)"
)

# The highest seq when the backfill starts: it fills records up to it only (#433 review, 3).
_UPTO = "SELECT max(seq) FROM interaction_risk_records"

# One batch: the next records by seq after the last one seen and up to the bound, those with NULL
# origins filled. Answers the batch's last seq and its size (rows seen, filled or not).
_BATCH = (
    "WITH batch AS ("
    "  SELECT seq FROM interaction_risk_records WHERE seq > :after AND seq <= :upto ORDER BY seq LIMIT :size"
    "), filled AS ("
    "  UPDATE interaction_risk_records r SET rule_origins = " + _ORIGINS + " "
    "  FROM batch WHERE r.seq = batch.seq AND r.rule_origins IS NULL"
    ") SELECT max(seq), count(*) FROM batch"
)

# The same loop for ``alembic upgrade --sql``, which cannot read a batch's answer: a DO block
# committing after each batch (PostgreSQL 11+, run outside a transaction block, as psql runs
# a script in autocommit).
_OFFLINE = """DO $$
DECLARE
    after bigint := -1;
    upto bigint;
    last bigint;
    seen integer;
BEGIN
    SELECT max(seq) INTO upto FROM interaction_risk_records;
    LOOP
        WITH batch AS (
            SELECT seq FROM interaction_risk_records WHERE seq > after AND seq <= upto ORDER BY seq LIMIT {size}
        ), filled AS (
            UPDATE interaction_risk_records r SET rule_origins = {origins}
            FROM batch WHERE r.seq = batch.seq AND r.rule_origins IS NULL
        ) SELECT max(seq), count(*) INTO last, seen FROM batch;
        EXIT WHEN seen = 0;
        after := last;
        COMMIT;
    END LOOP;
END $$"""


def upgrade() -> None:
    import sqlalchemy as sa
    from alembic import context

    attributes = context.config.attributes
    size = int(attributes.get("rule_origins_batch_size", BATCH_SIZE))
    on_batch = attributes.get("rule_origins_on_batch")  # a test's: called after each batch commits
    with op.get_context().autocommit_block():
        if context.is_offline_mode():
            op.execute(_OFFLINE.format(size=size, origins=_ORIGINS))
            return
        bind = op.get_bind()
        upto = bind.execute(sa.text(_UPTO)).scalar()
        if upto is None:  # no records
            return
        after = -1
        while True:
            last, seen = bind.execute(sa.text(_BATCH), {"after": after, "upto": upto, "size": size}).one()
            if not seen:
                break
            after = last
            if on_batch is not None:
                on_batch(after)


def downgrade() -> None:
    pass
