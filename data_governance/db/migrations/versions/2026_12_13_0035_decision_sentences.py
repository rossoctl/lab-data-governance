"""The sentences that decided each request, kept with the decision (#419's review, P2b).

OPA answers each fired rule written from a policy's text with its sentence
(``rule_explanations``, rule id to sentence). Until now dg dropped it, and the
verdict service quoted the sentences of the recorded rule ids as the policy
stored *now* states them: a later version reusing ``org/R1`` changed what an
earlier refusal quoted, and deleting the rule removed the quotation. The
sentences are now stored with the decision, as OPA gave them when it decided:

- ``interaction_policy_decisions.rule_sentences``: the decision cache's copy,
  so a cached decision reused for unchanged evidence keeps its own sentences;
- ``interaction_risk_records.rule_sentences``: the record's, which is what the
  verdict service quotes (the record may keep a lower tier's decision, which
  is never cached).

Both a JSON object of rule id to sentence, ``{}`` when no written rule fired.
A row written before this migration has ``{}``: its verdict is answered as
before, without sentences (never with the latest policy's).

Revision ID: 0035_decision_sentences
Revises: 0034_policy_text_rules
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0035_decision_sentences"
down_revision: Union[str, Sequence[str], None] = "0034_policy_text_rules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for table in ("interaction_policy_decisions", "interaction_risk_records"):
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN rule_sentences JSONB NOT NULL DEFAULT '{{}}'::jsonb "
            "CHECK (jsonb_typeof(rule_sentences) = 'object')"
        )


def downgrade() -> None:
    for table in ("interaction_risk_records", "interaction_policy_decisions"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN rule_sentences")
