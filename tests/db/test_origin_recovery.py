"""The databases the intermediate #433 build e53f09a may have misclassified, found and, on the operator's word,
recovered (#433 review 2, 1): its 0037 read a 0035 written rule of a namespace-qualified agent as an operator's,
and neither today's 0037 (stamped) nor 0038 changes it."""

from __future__ import annotations

import psycopg
import pytest

# e53f09a's 0037 as it ran: its format of a written id had no namespace-qualified agent spelling.
_E53F09A_WRITTEN_ID = (
    r"^(org/[A-Za-z0-9][A-Za-z0-9._-]{0,63}"
    r"|agent/[A-Za-z0-9][A-Za-z0-9._-]{0,252}/[A-Za-z0-9][A-Za-z0-9._-]{0,63})$"
)
_E53F09A_0037 = (
    "UPDATE interaction_risk_records r SET rule_origins = "
    "COALESCE((SELECT jsonb_object_agg(rule, CASE WHEN rule ~ '" + _E53F09A_WRITTEN_ID + "' "
    "THEN 'written' ELSE 'operator' END) FROM unnest(r.triggered_rule_ids) AS rule), '{}'::jsonb) "
    "WHERE r.rule_origins IS NULL"
)


def _insert_0035(dsn: str, iid: str, rules: str, sentences: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            "version, computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced, "
            "rule_sentences) VALUES (%s, 't', 'a', 'b', 1, now(), 'low', 0, %s::text[], '{request}', %s::jsonb)",
            (iid, rules, sentences))


def _origins(dsn: str) -> dict:
    with psycopg.connect(dsn) as conn:
        return dict(conn.execute("SELECT interaction_id, rule_origins FROM interaction_risk_records").fetchall())


@pytest.fixture
def e53f09a_database(pg_dsn: str, monkeypatch) -> str:
    """A database upgraded 0035 -> 0036 -> e53f09a's 0037 (stamped) -> head."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    _insert_0035(pg_dsn, "ix-qualified", "{agent/team1:qa-bot/R1,DG-001}",
                 '{"agent/team1:qa-bot/R1": "Phone numbers must be masked."}')
    _insert_0035(pg_dsn, "ix-bare", "{agent/qa-bot/R1}", '{"agent/qa-bot/R1": "Mask phone numbers."}')
    _insert_0035(pg_dsn, "ix-unquoted", "{agent/team1:qa-bot/R2}", "{}")  # no sentence: no evidence
    command.upgrade(cfg, "0036_rule_origins")
    with psycopg.connect(pg_dsn) as conn:
        conn.execute(_E53F09A_0037)
    command.stamp(cfg, "0037_backfill_rule_origins")
    command.upgrade(cfg, "head")
    return pg_dsn


def test_a_database_that_ran_e53f09a_is_found_and_only_on_confirmation_recovered(e53f09a_database: str) -> None:
    from data_governance.risk import origin_recovery

    dsn = e53f09a_database
    assert _origins(dsn)["ix-qualified"] == {"agent/team1:qa-bot/R1": "operator", "DG-001": "operator"}
    with psycopg.connect(dsn, autocommit=True) as conn:
        assert origin_recovery.count_suspects(conn) == 1
        assert origin_recovery.reclassify(conn, size=1) == 1
        assert origin_recovery.count_suspects(conn) == 0
    got = _origins(dsn)
    assert got["ix-qualified"] == {"agent/team1:qa-bot/R1": "written", "DG-001": "operator"}
    assert got["ix-bare"] == {"agent/qa-bot/R1": "written"}
    assert got["ix-unquoted"] == {"agent/team1:qa-bot/R2": "operator"}


def test_the_possible_set_is_counted_apart_and_reclassified_only_when_asked(e53f09a_database: str) -> None:
    """#433 review 2, gap 2: a qualified written-format rule recorded as an operator's with no stored sentence is
    possible, unconfirmed: counted on its own, left by reclassify, and changed with include_possible."""
    from data_governance.risk import origin_recovery

    dsn = e53f09a_database
    with psycopg.connect(dsn, autocommit=True) as conn:
        assert origin_recovery.count_suspects(conn) == 1
        assert origin_recovery.count_possible(conn) == 1
        assert origin_recovery.reclassify(conn) == 1
        assert _origins(dsn)["ix-unquoted"] == {"agent/team1:qa-bot/R2": "operator"}
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 1)
        assert origin_recovery.reclassify(conn, size=1, include_possible=True) == 1
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 0)
    got = _origins(dsn)
    assert got["ix-unquoted"] == {"agent/team1:qa-bot/R2": "written"}
    assert got["ix-qualified"] == {"agent/team1:qa-bot/R1": "written", "DG-001": "operator"}
    assert got["ix-bare"] == {"agent/qa-bot/R1": "written"}


def test_the_command_changes_nothing_without_yes(e53f09a_database: str, monkeypatch, capsys) -> None:
    from data_governance.risk import origin_recovery

    monkeypatch.setenv("DATABASE_URL", e53f09a_database)
    assert origin_recovery.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "MISCLASSIFIED_WRITTEN_SUSPECTS=1" in out and "MISCLASSIFIED_WRITTEN_POSSIBLE=1" in out
    assert "possible, unconfirmed" in out
    assert origin_recovery.main(["reclassify"]) == 2
    assert _origins(e53f09a_database)["ix-qualified"]["agent/team1:qa-bot/R1"] == "operator"
    assert origin_recovery.main(["reclassify", "--yes"]) == 0
    assert "reclassified: 1 record(s)" in capsys.readouterr().out
    assert _origins(e53f09a_database)["ix-qualified"]["agent/team1:qa-bot/R1"] == "written"
    assert _origins(e53f09a_database)["ix-unquoted"]["agent/team1:qa-bot/R2"] == "operator"
    assert origin_recovery.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "MISCLASSIFIED_WRITTEN_SUSPECTS=0" in out and "MISCLASSIFIED_WRITTEN_POSSIBLE=1" in out
    # The possible set alone: still only with --yes, and only with --include-possible.
    assert origin_recovery.main(["reclassify", "--yes"]) == 0
    assert _origins(e53f09a_database)["ix-unquoted"]["agent/team1:qa-bot/R2"] == "operator"
    assert origin_recovery.main(["reclassify", "--include-possible"]) == 2
    assert _origins(e53f09a_database)["ix-unquoted"]["agent/team1:qa-bot/R2"] == "operator"
    assert origin_recovery.main(["reclassify", "--yes", "--include-possible"]) == 0
    assert "reclassified: 1 record(s)" in capsys.readouterr().out
    assert _origins(e53f09a_database)["ix-unquoted"]["agent/team1:qa-bot/R2"] == "written"


@pytest.mark.parametrize("route", ["from 0035", "stated by OPA"])
def test_a_supported_route_has_no_suspect(pg_dsn: str, monkeypatch, route: str) -> None:
    """An upgrade with today's 0037, and a record whose origins OPA stated, are never counted."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config
    from data_governance.risk import origin_recovery

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    _insert_0035(pg_dsn, "ix-qualified", "{agent/team1:qa-bot/R1}", '{"agent/team1:qa-bot/R1": "Mask it."}')
    command.upgrade(cfg, "head")
    if route == "stated by OPA":
        with psycopg.connect(pg_dsn) as conn:
            conn.execute("INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, "
                         "callee_entity_id, version, computed_at, risk_level, policy_event_count, triggered_rule_ids, "
                         "legs_evidenced, rule_sentences, rule_origins) VALUES ('ix-new', 't', 'a', 'b', 1, now(), "
                         "'low', 0, '{agent/team1:qa-bot/R3}', '{request}', '{\"agent/team1:qa-bot/R3\": \"x\"}', "
                         "'{\"agent/team1:qa-bot/R3\": \"written\"}')")
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        assert origin_recovery.count_suspects(conn) == 0


# --- what 9f0950f's 0038 left of a stated written origin (overnight r1, 2) ------------------------------------


def _insert_stated(dsn: str, iid: str, rule: str, origin: str, sentence: str | None, *, cached: str | None = None,
                   at: str = "now()") -> None:
    """A record OPA stated *origin* for *rule* in (after 0036), with *sentence* stored for it, and, when *cached*,
    the interaction's cached decision stating *cached* for it, evaluated just before the record."""
    sentences = "{}" if sentence is None else '{"' + rule + '": "' + sentence + '"}'
    with psycopg.connect(dsn) as conn:
        if cached is not None:
            conn.execute(
                "INSERT INTO interaction_policy_decisions (interaction_id, version, evaluated_at, risk_level, "
                "enforcement_type, triggered_rules, evidence_fingerprint, rule_sentences, rule_origins) VALUES "
                f"(%s, 1, {at} - interval '1 second', 'high', 'mask', %s::text[], 'f', %s::jsonb, %s::jsonb)",
                (iid, "{" + rule + "}", sentences, '{"' + rule + '": "' + cached + '"}'))
        conn.execute(
            "INSERT INTO interaction_risk_records (interaction_id, trace_id, caller_entity_id, callee_entity_id, "
            "version, computed_at, risk_level, policy_event_count, triggered_rule_ids, legs_evidenced, "
            f"rule_sentences, rule_origins) VALUES (%s, 't', 'a', 'b', 1, {at}, 'high', 0, %s::text[], '{{request}}', "
            "%s::jsonb, %s::jsonb)", (iid, "{" + rule + "}", sentences, '{"' + rule + '": "' + origin + '"}'))


def test_a_stated_written_origin_9f0950f_made_the_operators_is_found_and_on_confirmation_recovered(
        pg_dsn: str, monkeypatch) -> None:
    """overnight r1, 2 (round-1 repro test_r1_x1_9f0950f): 9f0950f's 0038 made X1's stated written the operator's.
    With the decision cache still stating written, it is a suspect; with a sentence stored and no cache, a possible
    one; with neither, nothing tells it from an operator's rule (the documented residual)."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config
    from data_governance.risk import origin_recovery
    from tests.db.test_rule_origins_migration import _9F0950F_0038

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0037_backfill_rule_origins")
    _insert_stated(pg_dsn, "ix-cached", "X1", "written", None, cached="written")
    _insert_stated(pg_dsn, "ix-sentence", "X2", "written", "Phone numbers must be masked.")
    _insert_stated(pg_dsn, "ix-bare", "X3", "written", None)
    with psycopg.connect(pg_dsn) as conn:
        conn.execute(_9F0950F_0038)
    command.stamp(cfg, "0038_correct_rule_origins")
    command.upgrade(cfg, "head")
    assert _origins(pg_dsn) == {"ix-cached": {"X1": "operator"}, "ix-sentence": {"X2": "operator"},
                                "ix-bare": {"X3": "operator"}}
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (1, 1)
        assert origin_recovery.reclassify(conn, size=1) == 1
        assert _origins(pg_dsn)["ix-cached"] == {"X1": "written"}
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 1)
        assert origin_recovery.reclassify(conn, size=1, include_possible=True) == 1
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 0)
    assert _origins(pg_dsn) == {"ix-cached": {"X1": "written"}, "ix-sentence": {"X2": "written"},
                                "ix-bare": {"X3": "operator"}}


def test_an_origin_opa_stated_operator_is_never_counted(pg_dsn: str, monkeypatch, capsys) -> None:
    """overnight r1, 3 (round-1 repro test_r1_possible_false_alarm): on a clean installation at head, an operator's
    rule with a qualified written-format id, its decision cached stating it operator, is neither suspect nor
    possible, with a sentence or without. One whose decision was not cached is still possible, and the warning says
    plainly that it may be an operator's rule."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config
    from data_governance.risk import origin_recovery

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    command.upgrade(_alembic_config(), "head")
    _insert_stated(pg_dsn, "ix-op", "agent/team1:bot/R1", "operator", None, cached="operator")
    _insert_stated(pg_dsn, "ix-op-said", "agent/team1:bot/R2", "operator", "Its own source_text.", cached="operator")
    _insert_stated(pg_dsn, "ix-op-outside", "DG-900", "operator", "Its own source_text.", cached="operator")
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 0)
        assert origin_recovery.reclassify(conn, include_possible=True) == 0
    # A cached decision made after the record is not the one it came from.
    _insert_stated(pg_dsn, "ix-later", "agent/team1:bot/R3", "operator", None)
    with psycopg.connect(pg_dsn) as conn:
        conn.execute("INSERT INTO interaction_policy_decisions (interaction_id, version, evaluated_at, risk_level, "
                     "triggered_rules, evidence_fingerprint, rule_origins) VALUES ('ix-later', 1, now() + interval "
                     "'1 hour', 'low', '{agent/team1:bot/R3}', 'f', '{\"agent/team1:bot/R3\": \"operator\"}')")
    _insert_stated(pg_dsn, "ix-uncached", "agent/team1:bot/R4", "operator", None)
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 2)
    assert origin_recovery.main(["check"]) == 0
    out = capsys.readouterr().out
    assert "MISCLASSIFIED_WRITTEN_POSSIBLE=2" in out
    assert "records written after the upgrade whose decision was not cached are counted too" in out
    assert "Use --include-possible only after checking that none is an operator's rule" in out


def test_on_the_420_route_0039_keeps_a_cached_written_and_status_reports_what_it_can(pg_dsn: str,
                                                                                       monkeypatch) -> None:
    """overnight r2, 1 (round-2 repro test_r2_420_route_recovery): on the #420 route, a written origin OPA stated on
    an overlong qualified id (a #420 build compiled an operator's catalogue stating rule_origin) survives 0039 when
    the cached decision states it written. 0039 still makes the operator's one with no cached decision: with a
    sentence stored, origin_recovery counts it possible and restores it on --include-possible; with neither, nothing
    tells it from an operator's rule (the documented residual)."""
    from alembic import command

    from data_governance.db.migrate import _alembic_config
    from data_governance.risk import origin_recovery
    from tests.db.test_rule_origins_migration import _qualified, upgrade_through_420s_0037

    monkeypatch.setenv("DATABASE_URL", pg_dsn)
    cfg = _alembic_config()
    command.upgrade(cfg, "0035_decision_sentences")
    upgrade_through_420s_0037(cfg, pg_dsn)
    long_id = _qualified(186)
    _insert_stated(pg_dsn, "ix-cached", long_id, "written", None, cached="written")
    _insert_stated(pg_dsn, "ix-sentence", long_id, "written", "Phone numbers must be masked.")
    _insert_stated(pg_dsn, "ix-bare", long_id, "written", None)
    command.upgrade(cfg, "head")
    assert _origins(pg_dsn) == {"ix-cached": {long_id: "written"}, "ix-sentence": {long_id: "operator"},
                                "ix-bare": {long_id: "operator"}}
    with psycopg.connect(pg_dsn, autocommit=True) as conn:
        assert (origin_recovery.count_suspects(conn), origin_recovery.count_possible(conn)) == (0, 1)
        assert origin_recovery.reclassify(conn) == 0
        assert origin_recovery.reclassify(conn, include_possible=True) == 1
    assert _origins(pg_dsn) == {"ix-cached": {long_id: "written"}, "ix-sentence": {long_id: "written"},
                                "ix-bare": {long_id: "operator"}}
