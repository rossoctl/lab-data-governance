"""Each existing record's rule origins, as the code that wrote it read them (#420 review 4, 7).

Migration 0036 added ``rule_origins`` and left the records already there NULL. Those
records were written by code that told a written rule by its id, whose complete format
an operator's rule could not take in that code's write check (``org/<rule>`` or
``agent/<agent>/<rule>``, neither part holding a ``/``, an agent's name no ``:``: #420
review 5, 9). A 0035 record can hold a written ``mask`` and its sentence: read as an
operator's, the verdict service would let it through. This fills each NULL record the
same way: a rule whose id has that format is ``written``, any other ``operator`` (an
operator's ``org/platform/retention`` included). The format is
``data_governance.risk.refusal.LEGACY_WRITTEN_ID_PATTERN``, of which :data:`_WRITTEN_ID`
is a copy (a migration never imports the application; a test keeps the two equal). A
record whose origins are stated is left as it is.

A separate revision, not an amendment of 0036: 0036 may already have run on an
installation (it was on #420's branch), and alembic does not run a revision twice. The
fill is idempotent (NULL rows only), and the verdict service reads a NULL record the same
way (``data_governance.risk.refusal.recorded_origins``), for rows an older pod writes
during the rollout, after this ran.

The decision cache (``interaction_policy_decisions``) is not filled: a cached decision with
no origins is never reused (the engine asks OPA again), so a decision made after the upgrade
states the origins OPA gives.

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
    r"|agent/[A-Za-z0-9][A-Za-z0-9._-]{0,252}/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)


def upgrade() -> None:
    op.execute(
        "UPDATE interaction_risk_records SET rule_origins = COALESCE(("
        "  SELECT jsonb_object_agg(rule, CASE WHEN rule ~ '" + _WRITTEN_ID + "' "
        "                                     THEN 'written' ELSE 'operator' END)"
        "  FROM unnest(triggered_rule_ids) AS rule), '{}'::jsonb) "
        "WHERE rule_origins IS NULL"
    )


def downgrade() -> None:
    pass
