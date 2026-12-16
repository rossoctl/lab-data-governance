"""Migration 0036: each fired rule's origin, on the decision cache and the record (#420 review 3, 12); and 0037,
which fills the records already there by their keys' prefix (#420 review 4, 7)."""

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


def _insert_record(dsn: str, iid: str, rules: str, origins: str | None = "omit") -> None:
    columns, values, params = "", "", [iid, rules]
    if origins != "omit":
        columns, values = ", rule_origins", ", %s::jsonb"
        params.append(origins)
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            f"version, computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced{columns}) "
            f"VALUES (%s, 't', 'a', 'b', 1, now(), 'low', 0, %s::text[], '{{request}}'{values})", params)


def test_0037_fills_each_existing_record_by_its_keys_prefix(pg_dsn: str, monkeypatch) -> None:
    """A record from before 0036 (written by code that told a written rule by its prefix) gets each rule's origin
    as that code read it; a record that states its origins, and the decision cache, are left as they are."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    _insert_record(pg_dsn, "ix-written", "{org/R1,DG-001,agent/bot/R2,agent/team1:qa-bot/R1}")
    # #420 review 5, 9: ids no written rule could have had are an operator's.
    _insert_record(pg_dsn, "ix-operator", "{org/platform/retention,agent/Team1:bot/R2,agent/a/b/c,org/}")
    _insert_record(pg_dsn, "ix-none", "{}")
    command.upgrade(cfg, "0036_rule_origins")
    _insert_record(pg_dsn, "ix-stated", "{org/legacy}", '{"org/legacy": "operator"}')
    _insert_record(pg_dsn, "ix-null", "{org/R3}", None)  # an older pod's, after 0036
    command.upgrade(cfg, "head")
    with psycopg.connect(pg_dsn) as conn:
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert got == {
        "ix-written": {"org/R1": "written", "DG-001": "operator", "agent/bot/R2": "written",
                       "agent/team1:qa-bot/R1": "written"},
        "ix-operator": {"org/platform/retention": "operator", "agent/Team1:bot/R2": "operator",
                        "agent/a/b/c": "operator", "org/": "operator"},
        "ix-none": {},
        "ix-stated": {"org/legacy": "operator"},
        "ix-null": {"org/R3": "written"},
    }
    command.downgrade(cfg, "0036_rule_origins")  # leaves the filled origins
    command.upgrade(cfg, "head")


def _migration_0037():
    import importlib.util
    from pathlib import Path

    import data_governance.db.migrations as migrations

    path = Path(migrations.__file__).parent / "versions" / "2026_12_15_0037_backfill_rule_origins.py"
    spec = importlib.util.spec_from_file_location("_m0037", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0037_reads_a_written_id_by_the_readers_own_format() -> None:
    """#420 review 5, 9 and #433 review, 8: the backfill and the live reader (refusal.legacy_written_id) hold one
    format."""
    from data_governance.risk.refusal import LEGACY_WRITTEN_ID_PATTERN

    assert _migration_0037()._WRITTEN_ID == LEGACY_WRITTEN_ID_PATTERN


@pytest.mark.parametrize("rule_id, written", [
    ("org/R1", True), ("org/a.b_c-9", True), ("agent/bot/R2", True), ("agent/my-agent.v2/R_3", True),
    ("org/" + "x" * 64, True), ("org/" + "x" * 65, False),
    # #433 review, 8: the namespace-qualified agent dg stored from 8b03cf3 on (schema 0035).
    ("agent/team1:qa-bot/R1", True), ("agent/team1:qa.bot/R1", True), ("agent/a:b/R1", True),
    ("agent/" + "n" * 63 + ":bot/R1", True), ("agent/" + "n" * 64 + ":bot/R1", False),
    ("agent/Team1:bot/R2", False), ("agent/-team1:bot/R2", False), ("agent/team1-:bot/R2", False),
    ("agent/team1::bot/R2", False), ("agent/a:b:c/R2", False), ("agent/:bot/R2", False), ("agent/team1:/R2", False),
    ("org/team1:R1", False),
    # #433 review 2, 10: the bare name's bound (253, a2b00cf), and the qualified name's, 185 in all (b7fb6ab).
    ("agent/" + "b" * 253 + "/R1", True), ("agent/" + "b" * 254 + "/R1", False),
    ("agent/team1:" + "b" * 179 + "/R1", True), ("agent/team1:" + "b" * 180 + "/R1", False),
    ("agent/" + "n" * 63 + ":" + "b" * 121 + "/R1", True), ("agent/" + "n" * 63 + ":" + "b" * 122 + "/R1", False),
    ("org/platform/retention", False), ("agent/team1/bot/R2", False),
    ("org/", False), ("org/-x", False), ("agent/bot/", False), ("agent//R1", False), ("org/R1\n", False),
    ("DG-001", False), ("Org/R1", False), ("organisation/R1", False),
])
def test_the_legacy_written_id_format_in_python_and_postgres(pg_dsn: str, rule_id: str, written: bool) -> None:
    """#420 review 5, 9: the complete format of a written rule's id at a2b00cf, the same in Python (the reader) and
    in PostgreSQL (0037's backfill)."""
    from data_governance.risk.refusal import LEGACY_WRITTEN_ID_PATTERN, legacy_written_id

    assert legacy_written_id(rule_id) is written
    with psycopg.connect(pg_dsn) as conn:
        assert conn.execute("SELECT %s ~ %s", (rule_id, LEGACY_WRITTEN_ID_PATTERN)).fetchone()[0] is written


def _insert_0035_record(dsn: str, iid: str, rules: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            "version, computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced) "
            "VALUES (%s, 't', 'a', 'b', 1, now(), 'low', 0, %s::text[], '{request}')", (iid, rules))


def test_0037_fills_in_batches_each_its_own_transaction_after_0036_commits(pg_dsn: str, monkeypatch) -> None:
    """#420 review 5, 2: an upgrade from 0035 to head commits 0036's ALTER TABLE (and its ACCESS EXCLUSIVE lock)
    before 0037 fills a record, and fills them in batches, each its own transaction. While the backfill runs,
    another session reads the records within a short lock timeout and sees the column, and the migrating session
    holds no ACCESS EXCLUSIVE lock on the table."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    for n in range(5):
        _insert_0035_record(pg_dsn, f"ix-{n}", "{org/R1,DG-001}" if n % 2 else "{DG-001}")
    seen = []

    def on_batch(last_seq: int) -> None:
        with psycopg.connect(pg_dsn, autocommit=True) as other:
            other.execute("SET lock_timeout = '500ms'")
            filled = other.execute(
                "SELECT count(*) FROM interaction_risk_records WHERE rule_origins IS NOT NULL").fetchone()[0]
            exclusive = other.execute(
                "SELECT count(*) FROM pg_locks WHERE relation = 'interaction_risk_records'::regclass "
                "AND mode = 'AccessExclusiveLock' AND granted").fetchone()[0]
        seen.append((last_seq, filled, exclusive))

    cfg.attributes["rule_origins_batch_size"] = 2
    cfg.attributes["rule_origins_on_batch"] = on_batch
    command.upgrade(cfg, "head")
    # Three batches (2, 2, 1), each committed before the next: another session saw them fill.
    assert [(filled, exclusive) for _seq, filled, exclusive in seen] == [(2, 0), (4, 0), (5, 0)]
    with psycopg.connect(pg_dsn) as conn:
        rows = conn.execute("SELECT seq, xmin::text, rule_origins FROM interaction_risk_records ORDER BY seq").fetchall()
        (ddl_xmin,) = conn.execute(
            "SELECT xmin::text FROM pg_attribute WHERE attrelid = 'interaction_risk_records'::regclass "
            "AND attname = 'rule_origins'").fetchone()
    assert all(origins is not None for _seq, _xmin, origins in rows)
    assert rows[1][2] == {"org/R1": "written", "DG-001": "operator"} and rows[0][2] == {"DG-001": "operator"}
    xmins = [xmin for _seq, xmin, _origins in rows]
    assert xmins[0] == xmins[1] and xmins[2] == xmins[3] and len({xmins[0], xmins[2], xmins[4]}) == 3
    assert ddl_xmin not in xmins  # the column was added, and committed, in a transaction of its own


def test_0037_offline_sql_commits_0036_first_and_fills_in_batches(pg_dsn: str, monkeypatch, capsys) -> None:
    """#420 review 5, 2: ``alembic upgrade --sql`` from 0035 commits 0036's DDL before 0037's batched fill (a DO
    block committing after each batch), and that block fills every NULL record when run as psql runs a script."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences:head", sql=True)
    sql = capsys.readouterr().out
    alter, fill = sql.index("ADD COLUMN rule_origins"), sql.index("DO $$")
    assert "COMMIT" in sql[alter:fill] and "COMMIT;" in sql[fill:]

    command.upgrade(cfg, "head")
    for n in range(5):
        _insert_record(pg_dsn, f"ix-{n}", "{org/R1}", None)
    module = _migration_0037()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(module._OFFLINE.format(size=2, origins=module._ORIGINS))
        got = [r[0] for r in conn.execute("SELECT rule_origins FROM interaction_risk_records").fetchall()]
    assert got == [{"org/R1": "written"}] * 5


def test_0037_fills_up_to_the_highest_seq_when_it_starts(pg_dsn: str, monkeypatch) -> None:
    """#433 review, 3: records written while the backfill runs (with stated origins, or NULL from an older pod) are
    past the bound taken at its start: the batch count stays that of the records there at the start, and the new
    records are left as they were written."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    for n in range(3):
        _insert_0035_record(pg_dsn, f"ix-{n}", "{org/R1}")
    batches = []

    def on_batch(last_seq: int) -> None:
        batches.append(last_seq)
        n = len(batches)
        assert n <= 10, "the backfill keeps going while records are written"
        _insert_record(pg_dsn, f"ix-new-null-{n}", "{org/R1}", None)
        _insert_record(pg_dsn, f"ix-new-stated-{n}", "{DG-001}", '{"DG-001": "operator"}')

    cfg.attributes["rule_origins_batch_size"] = 1
    cfg.attributes["rule_origins_on_batch"] = on_batch
    command.upgrade(cfg, "0037_backfill_rule_origins")
    assert len(batches) == 3
    with psycopg.connect(pg_dsn) as conn:
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert {k: v for k, v in got.items() if not k.startswith("ix-new")} == {
        f"ix-{n}": {"org/R1": "written"} for n in range(3)}
    assert all(got[f"ix-new-null-{n}"] is None for n in (1, 2, 3))
    assert all(got[f"ix-new-stated-{n}"] == {"DG-001": "operator"} for n in (1, 2, 3))


_GROWING = """
CREATE FUNCTION _grow() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
    INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, version,
        computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced)
    VALUES ('ix-new-' || NEW.seq, 't', 'a', 'b', 1, now(), 'low', 0, '{org/R1}', '{request}');
    RETURN NULL;
END $f$;
CREATE TRIGGER _grow AFTER UPDATE OF rule_origins ON interaction_risk_records FOR EACH ROW
    WHEN (OLD.rule_origins IS NULL) EXECUTE FUNCTION _grow();
"""


def test_0037_offline_sql_fills_up_to_the_highest_seq_when_it_starts(pg_dsn: str, monkeypatch) -> None:
    """#433 review, 3: the generated-SQL backfill takes the same bound. Each record it fills writes a new NULL record
    (a trigger standing in for sustained ingestion): unbounded, the loop would never finish."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    command.upgrade(_alembic_config(), "head")
    for n in range(3):
        _insert_record(pg_dsn, f"ix-{n}", "{org/R1}", None)
    module = _migration_0037()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(_GROWING)
        conn.execute("SET statement_timeout = '20s'")
        try:
            conn.execute(module._OFFLINE.format(size=1, origins=module._ORIGINS))
        finally:
            conn.execute("DROP TRIGGER _grow ON interaction_risk_records; DROP FUNCTION _grow()")
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert {k: got[k] for k in ("ix-0", "ix-1", "ix-2")} == {f"ix-{n}": {"org/R1": "written"} for n in range(3)}
    new = {k: v for k, v in got.items() if k.startswith("ix-new-")}
    assert len(new) == 3 and all(v is None for v in new.values())


# #420's 0037 (70566c0), as it ran on an installation: every rule with an org/ or agent/ prefix written.
_420_S_0037 = (
    "UPDATE interaction_risk_records SET rule_origins = COALESCE(("
    "  SELECT jsonb_object_agg(rule, CASE WHEN rule LIKE 'org/%' OR rule LIKE 'agent/%' "
    "                                     THEN 'written' ELSE 'operator' END)"
    "  FROM unnest(triggered_rule_ids) AS rule), '{}'::jsonb) "
    "WHERE rule_origins IS NULL"
)


def upgrade_through_420s_0037(cfg, dsn: str) -> None:
    """From 0035 (or later, before 0037) to 0037 as #420's branch ran it: 0036, #420's 0037 (stamped, so alembic
    never runs today's)."""
    from alembic import command

    command.upgrade(cfg, "0036_rule_origins")
    with psycopg.connect(dsn) as conn:
        conn.execute(_420_S_0037)
    command.stamp(cfg, "0037_backfill_rule_origins")


def _migration_0038():
    import importlib.util
    from pathlib import Path

    import data_governance.db.migrations as migrations

    path = Path(migrations.__file__).parent / "versions" / "2026_12_16_0038_correct_rule_origins.py"
    spec = importlib.util.spec_from_file_location("_m0038", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0038_reads_a_written_id_by_the_readers_own_format() -> None:
    from data_governance.risk.refusal import LEGACY_WRITTEN_ID_PATTERN

    assert _migration_0038()._WRITTEN_ID == LEGACY_WRITTEN_ID_PATTERN


_0035_RULES = {
    "ix-retention": "{org/platform/retention,DG-001}",
    "ix-written": "{org/R1,agent/bot/R2,agent/team1:qa-bot/R1,org/legacy}",
    "ix-deep": "{agent/a/b/c}",
}
_EXPECTED = {
    "ix-retention": {"org/platform/retention": "operator", "DG-001": "operator"},
    "ix-written": {"org/R1": "written", "agent/bot/R2": "written", "agent/team1:qa-bot/R1": "written",
                   "org/legacy": "written"},
    "ix-deep": {"agent/a/b/c": "operator"},
    "ix-stated": {"org/legacy": "operator", "agent/team1:qa-bot/R3": "written"},
    # #433 review 2, 2: an origin OPA stated for an id #420's 0037 never labelled (no org/ or agent/ prefix) is kept,
    # whatever its id: sentry's compiler states origins independently of the id.
    "ix-explicit": {"X1": "written", "DG-001": "operator"},
}


@pytest.mark.parametrize("route", ["through #420's 0037", "from 0035"])
def test_both_upgrade_routes_end_with_the_same_origins(pg_dsn: str, monkeypatch, route: str) -> None:
    """#433 review, 2: an installation that ran #420's 0037 (prefix: org/platform/retention written) and one
    upgraded from 0035 with today's 0037 end with the same origins at head: 0038 makes an id no written rule could
    have had the operator's, and keeps written every id one could have had, and the origins OPA stated."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    for iid, rules in _0035_RULES.items():
        _insert_0035_record(pg_dsn, iid, rules)
    if route == "through #420's 0037":
        upgrade_through_420s_0037(cfg, pg_dsn)
        with psycopg.connect(pg_dsn) as conn:
            (misread,) = conn.execute("SELECT rule_origins FROM interaction_risk_records "
                                      "WHERE interaction_id = 'ix-retention'").fetchone()
        assert misread["org/platform/retention"] == "written"  # what #420's 0037 left
    else:
        command.upgrade(cfg, "0037_backfill_rule_origins")
    _insert_record(pg_dsn, "ix-stated", "{org/legacy,agent/team1:qa-bot/R3}",
                   '{"org/legacy": "operator", "agent/team1:qa-bot/R3": "written"}')
    _insert_record(pg_dsn, "ix-explicit", "{X1,DG-001}", '{"X1": "written", "DG-001": "operator"}')
    command.upgrade(cfg, "head")
    with psycopg.connect(pg_dsn) as conn:
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert got == _EXPECTED


def test_0038_corrects_up_to_the_highest_seq_when_it_starts(pg_dsn: str, monkeypatch) -> None:
    """#433 review, 3, in 0038: records written while it runs are past its bound and left as written; the batch
    count is that of the records there at its start."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    for n in range(3):
        _insert_0035_record(pg_dsn, f"ix-{n}", "{org/platform/retention}")
    upgrade_through_420s_0037(cfg, pg_dsn)
    batches = []

    def on_batch(last_seq: int) -> None:
        batches.append(last_seq)
        assert len(batches) <= 10, "the correction keeps going while records are written"
        _insert_record(pg_dsn, f"ix-new-{len(batches)}", "{org/platform/retention}",
                       '{"org/platform/retention": "written"}')

    cfg.attributes["rule_origins_batch_size"] = 1
    cfg.attributes["rule_origins_correct_on_batch"] = on_batch
    command.upgrade(cfg, "head")
    assert len(batches) == 3
    with psycopg.connect(pg_dsn) as conn:
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert all(got[f"ix-{n}"] == {"org/platform/retention": "operator"} for n in range(3))
    assert all(got[f"ix-new-{n}"] == {"org/platform/retention": "written"} for n in (1, 2, 3))


def test_0038_offline_sql_corrects_in_batches(pg_dsn: str, monkeypatch, capsys) -> None:
    """``alembic upgrade --sql`` emits 0038 as a DO block that commits after each batch, and that block corrects the
    records as the online path does."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0037_backfill_rule_origins:head", sql=True)
    assert "DO $$" in capsys.readouterr().out
    command.upgrade(cfg, "head")
    for n in range(3):
        _insert_record(pg_dsn, f"ix-{n}", "{org/platform/retention,org/R1}",
                       '{"org/platform/retention": "written", "org/R1": "written"}')
    module = _migration_0038()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(module._OFFLINE.format(size=2, corrected=module._CORRECTED, misread=module._MISREAD))
        got = [r[0] for r in conn.execute("SELECT rule_origins FROM interaction_risk_records").fetchall()]
    assert got == [{"org/platform/retention": "operator", "org/R1": "written"}] * 3


def test_0038_corrects_only_what_420s_0037_could_have_labelled(pg_dsn: str, monkeypatch) -> None:
    """#433 review 2, 2: 0038 selects and changes only a written origin #420's 0037 could have set: a fired rule's
    (one of the record's triggered_rule_ids) whose id begins org/ or agent/. A written origin for any other id
    (X1, one not among the record's fired rules) is kept, online and in the generated SQL."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0037_backfill_rule_origins")
    origins = '{"X1": "written", "org/platform/retention": "written", "org/x/y": "written"}'
    _insert_record(pg_dsn, "ix-online", "{X1,org/platform/retention}", origins)
    command.upgrade(cfg, "head")
    _insert_record(pg_dsn, "ix-offline", "{X1,org/platform/retention}", origins)
    module = _migration_0038()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(module._OFFLINE.format(size=2, corrected=module._CORRECTED, misread=module._MISREAD))
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    expected = {"X1": "written", "org/platform/retention": "operator", "org/x/y": "written"}
    assert got == {"ix-online": expected, "ix-offline": expected}


# #433's 9f0950f build's 0037 and 0038, as they ran: their qualified agent spelling allowed up to 253 characters
# after the namespace, so they read written a qualified id whose ns:name is 186 to 253 characters, longer than any
# sentry's writer produced (185, b7fb6ab's MAX_AGENT_NAME).
_9F0950F_WRITTEN_ID = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/([a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?:)?[A-Za-z0-9][A-Za-z0-9._-]{0,252}"
    r"/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)
_9F0950F_0037 = (
    "UPDATE interaction_risk_records r SET rule_origins = "
    "COALESCE((SELECT jsonb_object_agg(rule, CASE WHEN rule ~ '" + _9F0950F_WRITTEN_ID + "' "
    "THEN 'written' ELSE 'operator' END) FROM unnest(r.triggered_rule_ids) AS rule), '{}'::jsonb) "
    "WHERE r.rule_origins IS NULL"
)
_9F0950F_0038 = (
    "UPDATE interaction_risk_records r SET rule_origins = (SELECT jsonb_object_agg(o.rule, CASE WHEN "
    "o.origin = '\"written\"'::jsonb AND o.rule !~ '" + _9F0950F_WRITTEN_ID + "' THEN '\"operator\"'::jsonb "
    "ELSE o.origin END) FROM jsonb_each(r.rule_origins) AS o(rule, origin)) "
    "WHERE r.rule_origins IS NOT NULL AND EXISTS (SELECT 1 FROM jsonb_each_text(r.rule_origins) AS o(rule, origin) "
    "WHERE o.origin = 'written' AND o.rule !~ '" + _9F0950F_WRITTEN_ID + "')"
)


def _migration_0039():
    import importlib.util
    from pathlib import Path

    import data_governance.db.migrations as migrations

    path = Path(migrations.__file__).parent / "versions" / "2026_12_16_0039_correct_qualified_origins.py"
    spec = importlib.util.spec_from_file_location("_m0039", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_0039_reads_9f0950fs_format_as_it_ran() -> None:
    assert _migration_0039()._9F0950F_WRITTEN_ID == _9F0950F_WRITTEN_ID


def _qualified(length: int) -> str:
    """``agent/<ns>:<name>/R1`` whose ``ns:name`` is *length* characters."""
    return "agent/team1:" + "q" * (length - len("team1:")) + "/R1"


_LONG, _BOUND, _BARE = _qualified(186), _qualified(185), "agent/" + "b" * 253 + "/R1"


@pytest.mark.parametrize("stamped", ["0037_backfill_rule_origins", "0038_correct_rule_origins"])
def test_a_database_that_ran_9f0950f_ends_with_the_qualified_bound(pg_dsn: str, monkeypatch, stamped: str) -> None:
    """#433 review 2, gap 3: a database that ran 9f0950f's 0037 (and its 0038, stamped there) holds written for a
    qualified id whose ns:name is 186 characters, which no written rule had; at head it is the operator's, in
    batches, and the 185-character one, a bare 253-character one and an origin OPA stated stay written."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    _insert_0035_record(pg_dsn, "ix-long", "{" + _LONG + ",DG-001}")
    _insert_0035_record(pg_dsn, "ix-bound", "{" + _BOUND + "}")
    _insert_0035_record(pg_dsn, "ix-bare", "{" + _BARE + "}")
    command.upgrade(cfg, "0036_rule_origins")
    with psycopg.connect(pg_dsn) as conn:
        conn.execute(_9F0950F_0037)
        if stamped == "0038_correct_rule_origins":
            conn.execute(_9F0950F_0038)
        (left,) = conn.execute("SELECT rule_origins FROM interaction_risk_records "
                               "WHERE interaction_id = 'ix-long'").fetchone()
    assert left[_LONG] == "written"  # what 9f0950f left
    command.stamp(cfg, stamped)
    _insert_record(pg_dsn, "ix-stated", "{agent/team1:qa-bot/R3}", '{"agent/team1:qa-bot/R3": "written"}')
    cfg.attributes["rule_origins_batch_size"] = 1
    batches = []
    cfg.attributes["rule_origins_correct_qualified_on_batch"] = batches.append
    command.upgrade(cfg, "head")
    assert len(batches) == 4
    with psycopg.connect(pg_dsn) as conn:
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    assert got == {"ix-long": {_LONG: "operator", "DG-001": "operator"}, "ix-bound": {_BOUND: "written"},
                   "ix-bare": {_BARE: "written"}, "ix-stated": {"agent/team1:qa-bot/R3": "written"}}


def test_0039_changes_only_an_overlong_qualified_written_origin(pg_dsn: str, monkeypatch) -> None:
    """0039 alone (0038 already run), online and in the generated SQL: a written origin on a fired agent/ id with a
    ':' in its agent part and ns:name over 185 becomes the operator's; the rest are kept: a 185 one, one not fired,
    an org/ id, and an overlong one outside the agent/ prefix."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0038_correct_rule_origins")
    origins = ('{"' + _LONG + '": "written", "' + _BOUND + '": "written", "' + _qualified(187) + '": "written", '
               '"org/R1": "written"}')
    _insert_record(pg_dsn, "ix-online", "{" + _LONG + "," + _BOUND + ",org/R1}", origins)
    command.upgrade(cfg, "head")
    _insert_record(pg_dsn, "ix-offline", "{" + _LONG + "," + _BOUND + ",org/R1}", origins)
    module = _migration_0039()
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        conn.execute(module._OFFLINE.format(size=1, corrected=module._CORRECTED, misread=module._MISREAD))
        got = dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())
    expected = {_LONG: "operator", _BOUND: "written", _qualified(187): "written", "org/R1": "written"}
    assert got == {"ix-online": expected, "ix-offline": expected}


def test_0038_and_0039_keep_a_frozen_copy_of_origin_recoverys_stated_origin() -> None:
    """overnight r2, 1: 0038's and 0039's cached-decision test is origin_recovery's, frozen in each."""
    from data_governance.risk.origin_recovery import _STATED

    assert _migration_0038()._STATED == _STATED
    assert _migration_0039()._STATED == _STATED


def _cache_later(dsn: str, iid: str, rule: str, origin: str) -> None:
    """A cached decision for *iid* stating *origin* for *rule*, made after its record (not the one it came from)."""
    with psycopg.connect(dsn) as conn:
        conn.execute("INSERT INTO interaction_policy_decisions (interaction_id, version, evaluated_at, risk_level, "
                     "triggered_rules, evidence_fingerprint, rule_origins) VALUES (%s, 2, now() + interval '1 hour', "
                     "'high', %s::text[], 'f', %s::jsonb)",
                     (iid, "{" + rule + "}", '{"' + rule + '": "' + origin + '"}'))


@pytest.mark.parametrize("mode", ["online", "--sql"])
def test_the_420_route_keeps_a_written_origin_the_cached_decision_states(pg_dsn: str, monkeypatch, capsys,
                                                                         mode: str) -> None:
    """overnight r2, 1 (round-2 repro test_r2_420_route_cached_flip): on the #420 route, a written origin OPA stated
    (a #420 build compiled an operator's catalogue stating rule_origin) for an X1-style org/ id (0038's) or an
    overlong qualified id (0039's), whose interaction's latest cached decision at or before the record states it
    written, stays written, online and in the generated SQL; the gate blocks its mask. The same origin with no cached
    decision, or with one only made after the record, or one stating operator, is still corrected (the residual)."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config
    from data_governance.risk.refusal import gate_verdict
    from tests.db.test_origin_recovery import _insert_stated

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    upgrade_through_420s_0037(cfg, pg_dsn)
    rules = {"0038": "org/platform/retention", "0039": _LONG}
    for n, rule in rules.items():
        _insert_stated(pg_dsn, f"ix-{n}-cached", rule, "written", None, cached="written")
        _insert_stated(pg_dsn, f"ix-{n}-uncached", rule, "written", None)
        _insert_stated(pg_dsn, f"ix-{n}-later", rule, "written", None)
        _cache_later(pg_dsn, f"ix-{n}-later", rule, "written")
        _insert_stated(pg_dsn, f"ix-{n}-operator", rule, "written", None, cached="operator")
    if mode == "online":
        command.upgrade(cfg, "head")
    else:
        command.upgrade(cfg, "0037_backfill_rule_origins:head", sql=True)
        out = capsys.readouterr().out
        for module in (_migration_0038(), _migration_0039()):
            block = module._OFFLINE.format(size=module.BATCH_SIZE, corrected=module._CORRECTED,
                                           misread=module._MISREAD)
            assert module._STATED in block and block in out
            with psycopg.connect(pg_dsn, autocommit=True) as conn:
                conn.execute(module._OFFLINE.format(size=1, corrected=module._CORRECTED, misread=module._MISREAD))
    with psycopg.connect(pg_dsn) as conn:
        got = {iid: (origins, rules[iid.split("-")[1]]) for iid, origins in
               conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall()}
    origin = {iid: origins[rule] for iid, (origins, rule) in got.items()}
    assert origin == {f"ix-{n}-{case}": ("written" if case == "cached" else "operator")
                      for n in rules for case in ("cached", "uncached", "later", "operator")}
    for n, rule in rules.items():
        assert gate_verdict("mask", [rule], got[f"ix-{n}-cached"][0]) == "block"
