"""Rules written from a policy's text, and the destinations other systems write (#394).

Two tables, read and written by the API (docs/policy-text-rules.md); no
derivation touches them.

``written_rules`` — the rules of one policy version per scope: the
organisation's (``scope_kind`` ``organisation``, ``agent_name`` ``''``) and
each agent's (``agent``, its name). A write replaces its scope's row. The
rules are kept as written, the unclear sentences beside them; dg compiles
the whole set (with the shipped catalogue while no organisation row exists)
and publishes it to OPA on each write and at start.

``destination_entries`` — the destination catalogue's written entries, one
per (source, host pattern). The operator's entries are its file, not rows.
A row is never trusted nor internal (the checks below hold that even
against a write that skips the API).

Revision ID: 0034_policy_text_rules
Revises: 0033_interaction_risk_tiers
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0034_policy_text_rules"
down_revision: Union[str, Sequence[str], None] = "0033_interaction_risk_tiers"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE written_rules (
            scope_kind     TEXT        NOT NULL CHECK (scope_kind IN ('organisation', 'agent')),
            agent_name     TEXT        NOT NULL,
            policy_name    TEXT        NOT NULL,
            policy_version TEXT        NOT NULL,
            writer         TEXT        NOT NULL,
            rules          JSONB       NOT NULL,
            unclear        JSONB       NOT NULL,
            written_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (scope_kind, agent_name),
            CHECK ((scope_kind = 'organisation') = (agent_name = ''))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE destination_entries (
            source                       TEXT   NOT NULL CHECK (source <> 'operator'),
            host_pattern                 TEXT   NOT NULL,
            data_destination_types       TEXT[] NOT NULL,
            data_destination_category    TEXT   NOT NULL CHECK (data_destination_category IN ('external', 'public')),
            data_destination_trust_level TEXT   NOT NULL CHECK (data_destination_trust_level NOT LIKE 'TRUSTED%'),
            written_at                   TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (source, host_pattern)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE destination_entries")
    op.execute("DROP TABLE written_rules")
