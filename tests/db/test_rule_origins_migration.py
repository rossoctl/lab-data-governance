"""Migration 0036: each fired rule's origin, on the decision cache and the record (#420 review 3, 12). A row
from before it (dg main, 0033, has no written rules) keeps NULL, which every reader takes as the operator's."""

from __future__ import annotations

import psycopg
import pytest

_TABLES = ("interaction_policy_decisions", "interaction_risk_records")


def _column(dsn: str, table: str):
    with psycopg.connect(dsn) as conn:
        return conn.execute(
            "SELECT data_type, is_nullable, column_default FROM information_schema.columns "
            "WHERE table_name = %s AND column_name = 'rule_origins'", (table,)).fetchone()


@pytest.mark.parametrize("table", _TABLES)
def test_both_tables_keep_an_object_or_none_for_a_row_before_the_upgrade(migrated_dsn: str, table: str) -> None:
    assert _column(migrated_dsn, table) == ("jsonb", "YES", None)


def test_the_origins_are_an_object(migrated_dsn: str) -> None:
    with psycopg.connect(migrated_dsn) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            "version, computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced, "
            "rule_origins) VALUES ('ix', 't', 'a', 'b', 1, now(), 'low', 0, '{}', '{request}', '[]'::jsonb)")


def test_downgrade_drops_the_columns_and_upgrade_restores_them(pg_dsn: str, monkeypatch) -> None:
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0035_decision_sentences")
    assert all(_column(pg_dsn, t) is None for t in _TABLES)
    command.upgrade(cfg, "head")
    assert all(_column(pg_dsn, t) is not None for t in _TABLES)
