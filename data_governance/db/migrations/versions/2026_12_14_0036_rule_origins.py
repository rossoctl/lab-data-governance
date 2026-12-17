"""Where each fired rule came from, kept with the decision (#420 review 3, 12).

The verdict service answers a request blocked when a rule written from a policy's
text fired (it asks for an outcome the gate cannot carry out, so it is refused),
and it told a written rule by its id (``org/...``, ``agent/...``). An operator's
catalogue may name a rule so, and its outcome is its own. OPA now states each fired
rule's origin (``rule_origins``: ``operator`` or ``written``, sentry's compiler), and
it is stored with the decision, as the sentences are (migration 0035):

- ``interaction_policy_decisions.rule_origins``: the decision cache's copy;
- ``interaction_risk_records.rule_origins``: the record's, which the verdict
  service reads.

Both a JSON object of rule id to origin, or NULL: a row written before this
migration has no origin recorded, and is read as the operator's. The supported
upgrade is from dg main (0033), which has no written rules, so every such row is
an operator's decision and nothing is backfilled. (A database from a PR build of
#419, #420 or #433 is not upgraded: it is reinstalled, docs/policy-text-rules.md.)
A cached decision with none is not reused (the engine asks OPA again), so a
decision made after the upgrade always states its rules' origins.

Revision ID: 0036_rule_origins
Revises: 0035_decision_sentences
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0036_rule_origins"
down_revision: Union[str, Sequence[str], None] = "0035_decision_sentences"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("interaction_policy_decisions", "interaction_risk_records"):
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN rule_origins JSONB "
            "CHECK (rule_origins IS NULL OR jsonb_typeof(rule_origins) = 'object')"
        )


def downgrade() -> None:
    for table in ("interaction_risk_records", "interaction_policy_decisions"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN rule_origins")
