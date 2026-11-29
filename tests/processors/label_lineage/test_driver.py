"""``processors/label_lineage/driver``: the readiness-gated drain over a replayed lab
trace in a migrated database — gating, whole-trace re-derivation, idempotence, the
stale arm, and recompute requests written only when a summary changed."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
from collections import Counter

import psycopg
import pytest
from psycopg.types.json import Jsonb

from data_governance import db, retrieval
from data_governance.label_lineage import find, fold
from data_governance.processors import _driver
from data_governance.processors.data_lineage import memory
from data_governance.processors.data_lineage import driver as data_lineage
from data_governance.processors.label_lineage import driver
from tests.label_lineage.fixtures import egress, legs_to, trace_input
from tests.processors.label_lineage.seed import classify, seed

OFF = driver.Config(find.exact, "exact")


def _q(dsn: str, sql: str, params: tuple = ()) -> list[tuple]:
    with psycopg.connect(dsn) as conn:
        return conn.execute(sql, params).fetchall()


def _snapshot(dsn: str) -> tuple:
    return (
        _q(dsn, "SELECT edge_id, to_payload_hash, unit_value, matched_start, seq FROM payload_label_edges ORDER BY 1"),
        _q(dsn, "SELECT interaction_id, leg_type::text, payload_hash, inherited_tags_whole, edge_count "
                "FROM leg_inherited_labels ORDER BY 1, 2"),
        _q(dsn, "SELECT trace_id, status, derived_legs, edge_count FROM label_lineage_trace_status ORDER BY 1"),
    )


def _store_read(row: str):
    t = trace_input(row)
    (leg,) = [x for x in legs_to(row, t, "lab-store", "response") if t.findings[x.payload_hash]]
    return t, leg


def _max_seq(dsn: str) -> int:
    return _q(dsn, "SELECT max(seq) FROM interaction_legs")[0][0]


def _set_cursor(dsn: str, seq: int = 0) -> int:
    """Set the processor's cursor row to *seq*, as the recovery runbook resets it, and return it: a drain runs
    from the row's cursor (any other stops with LockLost)."""
    with psycopg.connect(dsn) as conn:
        conn.execute("UPDATE processor_state SET last_processed_seq = %s WHERE processor_name = %s",
                     (seq, driver.PROCESSOR_NAME))
    return seq


def test_a_full_drain_derives_every_payload_bearing_leg(configured_db: str) -> None:
    seed(configured_db, "R4")
    cursor = driver.drain(0, OFF)
    assert cursor == _max_seq(configured_db)
    t = trace_input("R4")
    with_payload = {(x.interaction_id, x.leg_type) for x in t.legs if x.payload_hash}
    rows = {(r[0], r[1]) for r in _q(configured_db, "SELECT interaction_id, leg_type::text FROM leg_inherited_labels")}
    assert rows == with_payload
    assert _q(configured_db, "SELECT status FROM label_lineage_trace_status") == [("complete",)]
    leg = egress("R4", t)
    assert ("SSN", "123-45-6789") in set(_q(
        configured_db, "SELECT entity_type, unit_value FROM payload_label_edges WHERE to_interaction_id = %s",
        (leg.interaction_id,)))
    assert _q(configured_db, "SELECT last_processed_seq FROM processor_state WHERE processor_name = 'label_lineage'") == [
        (cursor,)]


def test_an_unclassified_leg_holds_the_cursor_until_it_is_classified(configured_db: str) -> None:
    t, store_read = _store_read("R4")
    d = seed(configured_db, "R4", skip_classification=frozenset({store_read.payload_hash}))
    cursor = driver.drain(0, OFF)
    assert cursor < store_read.seq
    assert _q(configured_db, "SELECT status FROM label_lineage_trace_status") == [("partial",)]
    with psycopg.connect(configured_db) as conn:
        classify(conn, next(c for c in d["classifications"] if c["content_hash"] == store_read.payload_hash))
        conn.commit()
    assert driver.drain(cursor, OFF) == _max_seq(configured_db)
    assert _q(configured_db, "SELECT status FROM label_lineage_trace_status") == [("complete",)]


def test_a_leg_whose_interaction_is_not_visible_is_not_ready(configured_db: str) -> None:
    with psycopg.connect(configured_db) as conn:
        conn.execute("INSERT INTO interaction_legs (interaction_id, leg_type, seq, payload_hash) "
                     "VALUES ('orphan', 'request', 1, NULL)")
        conn.commit()
    assert driver.drain(0, OFF) == 0


def test_draining_twice_writes_the_same_rows(configured_db: str) -> None:
    seed(configured_db, "R2")
    driver.drain(0, OFF)
    first = _snapshot(configured_db)
    driver.drain(_set_cursor(configured_db), OFF)  # every leg delivered again, every derivation repeated
    assert _snapshot(configured_db) == first and first[0]


def test_the_stale_arm_rederives_a_leg_rewritten_under_the_cursor(configured_db: str) -> None:
    """A leg rewritten in place keeps its seq; the cursor has passed it, so only
    the stale arm sees the new payload."""
    seed(configured_db, "R4")
    cursor = driver.drain(0, OFF)
    t, store_read = _store_read("R4")
    request = next(x for x in t.legs if x.interaction_id == store_read.interaction_id and x.leg_type == "request")
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interaction_legs SET payload_hash = %s WHERE interaction_id = %s AND leg_type = 'response'",
                     (request.payload_hash, store_read.interaction_id))
        conn.commit()
    assert driver.drain(cursor, OFF) == cursor
    assert _q(configured_db, "SELECT payload_hash FROM leg_inherited_labels WHERE interaction_id = %s "
                             "AND leg_type = 'response'", (store_read.interaction_id,)) == [(request.payload_hash,)]
    leg = egress("R4", t)
    origins = {r[0] for r in _q(configured_db, "SELECT origin_payload_hash FROM payload_label_edges "
                                               "WHERE to_interaction_id = %s", (leg.interaction_id,))}
    assert store_read.payload_hash not in origins


def test_endpoint_correction_replays_labels_after_both_cursors_advanced(configured_db: str) -> None:
    seed(configured_db, "R4")
    t = trace_input("R4")
    leg = egress("R4", t)
    cursor = driver.drain(0, OFF)
    request = next(x for x in retrieval.get_leg_labels(t.trace_id, leg.interaction_id).legs
                   if x.leg_type == "request")
    assert request.carried is not None and "PII" in request.carried.regulatory_tags

    with psycopg.connect(configured_db) as conn:
        conn.execute(
            "INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq) "
            "VALUES ('other-agent', 'agent', 'agent:other', 'Other agent', 'observed', 1)"
        )
        conn.execute("UPDATE interactions SET caller_entity_id = 'other-agent' WHERE id = %s",
                     (leg.interaction_id,))

    # The data-lineage consumer has its own correction progress. Draining it
    # first must not consume label lineage's replay obligation.
    data_lineage.drain(0)
    assert driver.drain(cursor, OFF) == cursor
    corrected = next(x for x in retrieval.get_leg_labels(t.trace_id, leg.interaction_id).legs
                     if x.leg_type == "request")
    assert corrected.carried is None


def test_time_correction_replays_labels_without_changing_seq_or_payload(configured_db: str) -> None:
    seed(configured_db, "R4")
    t = trace_input("R4")
    leg = egress("R4", t)
    cursor = driver.drain(0, OFF)
    request = next(x for x in retrieval.get_leg_labels(t.trace_id, leg.interaction_id).legs
                   if x.leg_type == "request")
    assert request.carried is not None
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interaction_legs SET occurred_at = occurred_at - interval '1 hour' "
                     "WHERE interaction_id = %s AND leg_type = 'request'", (leg.interaction_id,))

    assert driver.drain(cursor, OFF) == cursor
    corrected = next(x for x in retrieval.get_leg_labels(t.trace_id, leg.interaction_id).legs
                     if x.leg_type == "request")
    assert corrected.seq == request.seq and corrected.payload_hash == request.payload_hash
    assert corrected.carried is None


def test_parent_correction_reorders_labels_after_the_cursor_advanced(configured_db: str) -> None:
    with psycopg.connect(configured_db) as conn:
        for entity_id, kind in (("u", "user"), ("a", "agent"), ("t", "tool")):
            conn.execute(
                "INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq) "
                "VALUES (%s, %s, %s, %s, 'observed', 1)",
                (entity_id, kind, f"{kind}:{entity_id}", entity_id),
            )
        for interaction_id, caller, callee, payload_hash, seq, occurred_at in (
            ("parent", "u", "a", "origin", 20, "2026-10-15T12:00:02Z"),
            ("child", "a", "t", "forwarded", 10, "2026-10-15T12:00:01Z"),
        ):
            conn.execute(
                "INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary) "
                "VALUES (%s, 'parent-correction', %s, %s, 's')", (interaction_id, caller, callee),
            )
            conn.execute(
                "INSERT INTO interaction_payloads (content_hash, content, byte_size) VALUES (%s, %s, 11)",
                (payload_hash, Jsonb("123-45-6789")),
            )
            conn.execute(
                "INSERT INTO interaction_legs (interaction_id, leg_type, seq, occurred_at, payload_hash) "
                "VALUES (%s, 'request', %s, %s, %s)", (interaction_id, seq, occurred_at, payload_hash),
            )
            classify(conn, {
                "content_hash": payload_hash, "sensitivity_level": "RESTRICTED" if seq == 20 else "PUBLIC",
                "regulatory_tags": ["PII"] if seq == 20 else [], "contains_identity_bundle": False,
                "is_personalized": False, "primary_domain": "unknown", "model_version": 1,
                "findings": [{"entity_type": "SSN", "regulatory_tags": ["PII"],
                              "sensitivity_level": "RESTRICTED", "category": "person.govID",
                              "start": 0, "end": 11, "text": "123-45-6789"}] if seq == 20 else [],
            })
    cursor = driver.drain(0, OFF)
    (before,) = retrieval.get_leg_labels("parent-correction", "child").legs
    assert before.carried is None
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET parent_interaction_id = 'parent' WHERE id = 'child'")

    assert driver.drain(cursor, OFF) == cursor == 20
    (after,) = retrieval.get_leg_labels("parent-correction", "child").legs
    assert after.seq == before.seq == 10 and after.payload_hash == before.payload_hash
    assert after.carried is not None
    assert after.carried.regulatory_tags == ["PII"]
    assert {origin.origin_interaction_id for label in after.labels for origin in label.carried_in} == {"parent"}


def test_deleting_an_origin_replays_the_retained_legs(configured_db: str) -> None:
    seed(configured_db, "R4")
    t, origin = _store_read("R4")
    leg = egress("R4", t)
    cursor = driver.drain(0, OFF)

    def origin_ids() -> set[str]:
        return {o.origin_interaction_id
                for x in retrieval.get_leg_labels(t.trace_id, leg.interaction_id).legs
                for label in x.labels for o in label.carried_in}

    assert origin.interaction_id in origin_ids()
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM interaction_legs WHERE interaction_id = %s", (origin.interaction_id,))
        conn.execute("DELETE FROM interactions WHERE id = %s", (origin.interaction_id,))

    assert driver.drain(cursor, OFF) == cursor
    assert origin.interaction_id not in origin_ids()
    assert retrieval.get_leg_labels(t.trace_id, leg.interaction_id).lineage_status == "complete"


def test_trace_move_excludes_old_trace_labels_while_its_cleanup_is_pending(configured_db: str, monkeypatch) -> None:
    from data_governance.risk import config
    from data_governance.risk.engine.compute import compute_interaction_risk
    from tests.risk.engine.test_compute import _FakeOpaClient, _decision

    monkeypatch.setattr(config, "inherited_labels_mode", lambda: "on")
    seed(configured_db, "R4")
    t = trace_input("R4")
    leg = egress("R4", t)
    driver.drain(0, OFF)
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(leg.interaction_id, opa_client=opa)
    assert "inherited" in retrieval.get_interaction_risk(leg.interaction_id).classification_summary["request"]

    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = 'new-trace' WHERE id = %s", (leg.interaction_id,))
    # Re-derive the destination before the old trace's independent cleanup runs.
    with db.transaction() as tx:
        driver.derive_and_persist(tx, "new-trace", OFF)
    request = next(x for x in retrieval.get_leg_labels("new-trace", leg.interaction_id).legs
                   if x.leg_type == "request")
    assert request.carried is None
    compute_interaction_risk(leg.interaction_id, opa_client=opa)
    current = retrieval.get_interaction_risk(leg.interaction_id)
    assert current.trace_id == "new-trace" and current.version == 2
    assert "inherited" not in current.classification_summary["request"]


def test_an_empty_trace_loses_its_persisted_label_coverage(configured_db: str) -> None:
    empty_version = retrieval.get_trace_version("empty-trace")
    seed(configured_db, "R4")
    trace_id = trace_input("R4").trace_id
    cursor = driver.drain(0, OFF)
    assert ";lab=complete" in retrieval.get_trace_version(trace_id)
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM interaction_legs WHERE interaction_id IN "
                     "(SELECT id FROM interactions WHERE trace_id = %s)", (trace_id,))
        conn.execute("DELETE FROM interactions WHERE trace_id = %s", (trace_id,))

    assert driver.drain(cursor, OFF) == cursor
    assert retrieval.get_trace_version(trace_id) == empty_version


def test_the_stale_arm_rederives_a_leg_with_no_row(configured_db: str) -> None:
    seed(configured_db, "R4")
    cursor = driver.drain(0, OFF)
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM leg_inherited_labels WHERE edge_count > 0 AND leg_type = 'request'")
        conn.commit()
    before = _q(configured_db, "SELECT count(*) FROM leg_inherited_labels")[0][0]
    driver.drain(cursor, OFF)
    assert _q(configured_db, "SELECT count(*) FROM leg_inherited_labels")[0][0] > before


def test_an_unchanged_trace_is_not_rederived_by_the_stale_arm(configured_db: str) -> None:
    seed(configured_db, "R4")
    cursor = driver.drain(0, OFF)
    assert driver._redrive_stale(cursor, OFF) == 0
    other = driver.Config(find.exact, "another")
    assert driver._redrive_stale(cursor, other) == 1  # a different matcher makes every row stale


def test_a_recompute_request_is_written_only_for_a_changed_summary(configured_db: str) -> None:
    """The egress leg's seq is lower than the store read's, so it is delivered,
    and may be decided, while the store read still waits for its classification.
    When the store read is classified and derived, the egress's inherited summary
    changes: that, and only that, asks for a recompute. The processor writes the
    request whatever the risk flag says; leg-ready decides what to do with it."""
    t, store_read = _store_read("R4")
    d = seed(configured_db, "R4", skip_classification=frozenset({store_read.payload_hash}))
    leg = egress("R4", t)
    cursor = driver.drain(0, OFF)
    assert leg.seq <= cursor < store_read.seq
    first = {r[0] for r in _q(configured_db,
                            "SELECT interaction_id FROM risk_recompute_requests WHERE labels_pending")}
    with_edges = {r[0] for r in _q(configured_db, "SELECT interaction_id FROM leg_inherited_labels WHERE edge_count > 0")}
    assert first == with_edges  # first rows with edges: a decision may have been made without them
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM risk_recompute_requests")
        conn.commit()
    driver.drain(_set_cursor(configured_db), OFF)  # derived again, nothing changed
    assert _q(configured_db, "SELECT count(*) FROM risk_recompute_requests") == [(0,)]
    with psycopg.connect(configured_db) as conn:
        classify(conn, next(c for c in d["classifications"] if c["content_hash"] == store_read.payload_hash))
        conn.commit()
    driver.drain(cursor, OFF)
    requested = {r[0] for r in _q(configured_db, "SELECT interaction_id FROM risk_recompute_requests")}
    assert leg.interaction_id in requested
    assert store_read.interaction_id not in requested


def test_one_run_derives_each_trace_once(configured_db: str, monkeypatch) -> None:
    seed(configured_db, "R4")
    seed(configured_db, "R8")
    calls: list[str] = []
    real = driver.derive_and_persist
    monkeypatch.setattr(driver, "derive_and_persist", lambda tx, trace_id, config, *rest: calls.append(trace_id) or real(tx, trace_id, config, *rest))
    assert driver.drain(0, OFF) == _max_seq(configured_db)
    assert sorted(calls) == sorted({trace_input("R4").trace_id, trace_input("R8").trace_id})


def test_a_derivation_wakes_leg_ready(configured_db: str) -> None:
    """With the risk flag on, the label row is what makes a leg ready: the write
    notifies leg-ready's channel instead of leaving it to the poll backstop."""
    seed(configured_db, "R4")
    with psycopg.connect(configured_db, autocommit=True) as listener:
        listener.execute(f"LISTEN {driver.NOTIFY_CHANNEL}")
        driver.drain(0, OFF)
        got = list(listener.notifies(timeout=2, stop_after=1))
    assert got and all(n.channel == driver.NOTIFY_CHANNEL for n in got)


def _edge_rows(dsn: str) -> Counter:
    return Counter(_q(dsn, "SELECT from_interaction_id, from_leg_type::text, to_interaction_id, to_leg_type::text, "
                           "entity_type, unit_value FROM payload_label_edges"))


def _edges_of(derivation) -> Counter:
    return Counter((*e.from_key, *e.to_key, e.unit.entity_type, e.unit.value.canonical) for e in derivation.edges)


def test_the_declared_scope_reaches_the_running_derivation(configured_db: str, monkeypatch) -> None:
    """R5's store declared ``conversation``: the processor, configured from its environment, pools the store's
    calls and writes the edges the fold draws under that declaration, not the ones it draws by kind."""
    store = "tool:lineage-lab/lab-store"
    t = trace_input("R5")
    declared, by_kind = (_edges_of(fold.derive(t, find.exact, {store: "conversation"})),
                         _edges_of(fold.derive(t, find.exact)))
    assert declared != by_kind                     # the declaration means something on this trace
    seed(configured_db, "R5")
    monkeypatch.setenv(memory.SCOPES_ENV_VAR, json.dumps({store: "conversation"}))
    driver.drain(0, driver.configured())
    assert _edge_rows(configured_db) == declared


# --- across conversations ------------------------------------------------------------------------------------------

def _seed_input(dsn: str, t: fold.TraceInput) -> None:
    """Write a hand-built trace (``tests.label_lineage.test_cross``) as the upstream processors would have."""
    with psycopg.connect(dsn) as conn:
        for e in t.entities.values():
            conn.execute("INSERT INTO entities (id, kind, natural_key, display_name, detected_from, original_seq) "
                         "VALUES (%s, %s, %s, %s, 'observed', 1) ON CONFLICT DO NOTHING",
                         (e.id, e.kind, e.natural_key, e.id))
        for leg in t.legs:
            conn.execute("INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary, "
                         "parent_interaction_id) VALUES (%s, %s, %s, %s, '', %s) ON CONFLICT DO NOTHING",
                         (leg.interaction_id, t.trace_id, leg.caller_entity_id, leg.callee_entity_id,
                          leg.parent_interaction_id))
            content = t.payloads[leg.payload_hash]
            conn.execute("INSERT INTO interaction_payloads (content_hash, content, byte_size) VALUES (%s, %s, %s) "
                         "ON CONFLICT DO NOTHING", (leg.payload_hash, Jsonb(content), len(json.dumps(content))))
            classify(conn, {"content_hash": leg.payload_hash, "sensitivity_level": "RESTRICTED", "regulatory_tags": [],
                            "contains_identity_bundle": False, "is_personalized": False, "primary_domain": None,
                            "findings": t.findings.get(leg.payload_hash, []), "model_version": 1})
        seq = _q(dsn, "SELECT coalesce(max(seq), 0) FROM interaction_legs")[0][0]
        for n, leg in enumerate(t.legs, start=1):
            conn.execute("INSERT INTO interaction_legs (interaction_id, leg_type, seq, occurred_at, payload_hash, error) "
                         "VALUES (%s, %s, %s, %s, %s, false)",
                         (leg.interaction_id, leg.leg_type, seq + n, leg.occurred_at, leg.payload_hash))


def _crossings(dsn: str) -> list[tuple]:
    return _q(dsn, "SELECT e.entity_type, e.from_trace_id, c.level FROM payload_label_edges e "
                   "JOIN label_crossings c ON c.edge_id = e.edge_id ORDER BY 1")


def test_the_cross_switch_reaches_the_running_derivation(configured_db: str, monkeypatch) -> None:
    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first, _second
    monkeypatch.setenv(cross.SWITCH_ENV_VAR, "on")
    monkeypatch.delenv("RISK_INHERITED_LABELS", raising=False)
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, driver.configured())
    _seed_input(configured_db, _second())
    driver.drain(cursor, driver.configured())
    assert _crossings(configured_db) == [("DOB", "T1", "corroborated"), ("SSN", "T1", "corroborated")]


def test_the_load_reads_only_the_holdings_whose_value_is_in_a_payload_the_senders_send(configured_db: str) -> None:
    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first, _second
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    _seed_input(configured_db, _first())
    driver.drain(0, config)
    _seed_input(configured_db, _second())

    def priors(content: object) -> list[str]:
        payloads = {h: (content if c and "subject" in c else c) for h, c in t.payloads.items()}
        return sorted(h.value for h in driver.load_priors(tx, "T2", list(t.legs), t.entities, payloads, config))

    with db.transaction() as tx:
        t = driver.load_trace(tx, "T2", config)
        assert sorted(h.value for h in t.priors) == ["123-45-6789", "1961-03-14"]
        assert priors({"nothing": "here"}) == []
        # the first words of both held values, neither value: nothing is loaded
        assert priors({"subject": "123-45-0000", "since": "1961-04-14"}) == []
        assert priors({"subject": "123-45-6789", "since": "1961-04-14"}) == ["123-45-6789"]


@pytest.mark.parametrize("risk", [None, "off", "on", "all", "a typo"])
@pytest.mark.parametrize("switch, on", [(None, False), ("off", False), ("on", True)])
def test_the_cross_switch_alone_governs_label_lineage(monkeypatch, switch, on, risk) -> None:
    """Label lineage reads no risk configuration: the risk flag, whatever it says (even a value leg-ready refuses),
    changes nothing here."""
    for k, v in (("LABEL_CROSS_CONVERSATION", switch), ("RISK_INHERITED_LABELS", risk)):
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    assert (driver.configured().crossing is not None) is on


def test_with_inherited_labels_off_the_cross_switch_still_registers_and_draws(configured_db: str, monkeypatch) -> None:
    from tests.label_lineage.test_cross import _first, _second
    monkeypatch.setenv("LABEL_CROSS_CONVERSATION", "on")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "off")
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, driver.configured())
    _seed_input(configured_db, _second())
    driver.drain(cursor, driver.configured())
    assert _crossings(configured_db) == [("DOB", "T1", "corroborated"), ("SSN", "T1", "corroborated")]


def test_an_invalid_cross_configuration_stops_the_processor_at_startup(monkeypatch) -> None:
    from data_governance.processors.label_lineage import __main__ as entry
    monkeypatch.setenv("DATABASE_URL", "postgres://unused")
    monkeypatch.setenv("LABEL_CROSS_CONVERSATION", "yes")
    assert entry.main() == 2
    monkeypatch.setenv("LABEL_CROSS_CONVERSATION", "on")
    monkeypatch.setenv("LABEL_CROSS_EDGES_PER_VALUE", "-1")
    assert entry.main() == 2
    monkeypatch.setenv("LABEL_CROSS_EDGES_PER_VALUE", "30")
    monkeypatch.setenv("LABEL_CROSS_HOLDINGS_PER_ENTITY", "none")
    assert entry.main() == 2


# --- the correction ---------------------------------------------------------------------------------

def _crossed() -> driver.Config:
    from data_governance.label_lineage import cross
    return driver.Config(find.exact, "exact", crossing=cross.Crossing())


def _spy(monkeypatch) -> Counter:
    """How many times each trace is derived."""
    calls: Counter = Counter()
    real = driver.derive_and_persist
    monkeypatch.setattr(driver, "derive_and_persist",
                        lambda tx, trace_id, config, *rest: calls.update([trace_id]) or real(tx, trace_id, config, *rest))
    return calls


def _reclassify(dsn: str, t: fold.TraceInput, leg: int, *marks: tuple[str, str]) -> None:
    """Replace the classification of *t*'s leg *leg* by one with *marks* only, and queue *t* (ADR-0024's runbook
    re-derives nothing by itself: an operator queues the trace)."""
    from data_governance.processors.classification.projection import project
    from tests.label_lineage.test_cross import _findings
    h = t.legs[leg].payload_hash
    with psycopg.connect(dsn) as conn:
        conn.execute("DELETE FROM payload_classifications WHERE content_hash = %s", (h,))
        classify(conn, {"content_hash": h, "sensitivity_level": "RESTRICTED", "regulatory_tags": [],
                        "contains_identity_bundle": False, "is_personalized": False, "primary_domain": None,
                        "findings": _findings(project(t.payloads[h]), *marks), "model_version": 1})
        conn.execute("SELECT dg_queue_label_trace(%s)", (t.trace_id,))


def test_one_run_s_conversations_cross_whatever_order_they_are_derived_in(configured_db: str) -> None:
    """Both conversations in one delivered run, the earlier one with the id that sorts last: it is derived second,
    and its derivation queues the later one, which is derived again with what it registered."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1"))
    _seed_input(configured_db, _second())
    driver.drain(0, _crossed())
    assert _crossings(configured_db) == [("DOB", "Z1", "corroborated"), ("SSN", "Z1", "corroborated")]
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]


def test_a_late_conversation_corrects_the_one_derived_before_it_once(configured_db: str, monkeypatch) -> None:
    """K24's mechanism: conversation 2 is derived alone and matches nothing; conversation 1 arrives and registers
    what the partner received, which queues conversation 2: derived exactly once more, then nothing is left."""
    from tests.label_lineage.test_cross import _first, _second
    calls = _spy(monkeypatch)
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, _crossed())
    assert _crossings(configured_db) == [] and calls == {"T2": 1}
    _seed_input(configured_db, _first())
    driver.drain(cursor, _crossed())
    assert _crossings(configured_db) == [("DOB", "T1", "corroborated"), ("SSN", "T1", "corroborated")]
    assert calls == {"T1": 1, "T2": 2}
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert {r[0] for r in _q(configured_db, "SELECT interaction_id FROM risk_recompute_requests")} >= {"2", "3"}


def _interleaved():
    """A starts first (t0) and asks the partner at t0; B starts at t1 and sends the partner the record at t2; the
    partner answers A at t3 with B's values."""
    from tests.label_lineage.test_cross import DOB, RECORD, SSN, T0, _trace
    s = dt.timedelta(seconds=1)
    a = _trace("A", [("a1", "request", "a", "v", {"q": "lookup"}, []),
                     ("a1", "response", "a", "v", {"subject": SSN, "since": DOB}, [])], T0)
    b = _trace("B", [("b0", "request", "a", "t", {"q": "start"}, []),
                     ("b1", "request", "a", "v", RECORD, [("SSN", SSN), ("DOB", DOB)]),
                     ("b1", "response", "a", "v", {"ok": True}, [])], T0)
    at = {("a1", "request"): T0, ("a1", "response"): T0 + 3 * s,
          ("b0", "request"): T0 + s, ("b1", "request"): T0 + 2 * s, ("b1", "response"): T0 + 2.5 * s}
    return [dataclasses.replace(t, legs=[dataclasses.replace(x, occurred_at=at[(x.interaction_id, x.leg_type)])
                                         for x in t.legs]) for t in (a, b)]


def test_two_interleaved_conversations_in_one_drain_cross(configured_db: str, monkeypatch) -> None:
    """A starts first, B sends the partner a value at t=2, the partner returns it in A at t=3, all in one drain:
    whichever is derived first, A ends with B's crossing."""
    calls = _spy(monkeypatch)
    for t in _interleaved():
        _seed_input(configured_db, t)
    driver.drain(0, _crossed())
    assert _crossings(configured_db) == [("DOB", "B", "corroborated"), ("SSN", "B", "corroborated")]
    assert calls == {"A": 2, "B": 1}


def test_a_label_removed_takes_the_crossing_with_it_and_deriving_again_changes_nothing(
        configured_db: str, monkeypatch) -> None:
    """K25's mechanism: conversation 1 is classified again without the SSN and derived again; conversation 2 loses
    every crossing (the birthdate alone anchors nothing) in one more derivation, and a third derivation of
    conversation 1 changes no row and queues nothing."""
    from tests.label_lineage.test_cross import DOB, _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, _crossed())
    calls = _spy(monkeypatch)
    _reclassify(configured_db, _first(), 0, ("DOB", DOB))
    driver.drain(cursor, _crossed())
    assert _crossings(configured_db) == [] and calls == {"T1": 1, "T2": 1}
    before = _snapshot(configured_db)
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
    driver.drain(cursor, _crossed())
    assert calls == {"T1": 2, "T2": 1} and _snapshot(configured_db) == before


def test_a_record_member_removed_lowers_the_crossing_to_value_only(configured_db: str) -> None:
    """The SSN's crossing rests on the SSN's occurrence; removing the birthdate changes its level all the same."""
    from tests.label_lineage.test_cross import SSN, _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, _crossed())
    _reclassify(configured_db, _first(), 0, ("SSN", SSN))
    driver.drain(cursor, _crossed())
    assert _crossings(configured_db) == [("SSN", "T1", "value_only")]


def test_a_value_held_from_four_conversations_crosses_from_each_and_follows_a_correction(configured_db: str) -> None:
    """Four earlier conversations hold the SSN: four edges, nothing dropped; one of them loses its label: three."""
    from tests.label_lineage.test_cross import SSN, _second, _trace
    earlier = [_trace(f"P{i}", [(f"p{i}", "request", "a", "v", {"ssn": SSN}, [("SSN", SSN)])],
                      _second().legs[0].occurred_at - dt.timedelta(minutes=4 - i)) for i in range(4)]
    for t in [*earlier, _second()]:
        _seed_input(configured_db, t)
    cursor = driver.drain(0, _crossed())
    assert sorted(_crossings(configured_db)) == [("SSN", f"P{i}", "value_only") for i in range(4)]
    assert _q(configured_db, "SELECT DISTINCT conversations FROM label_crossings") == [(4,)]
    assert _q(configured_db, "SELECT count(*) FROM label_crossings WHERE edge_id IS NULL") == [(0,)]
    _reclassify(configured_db, earlier[0], 0)
    driver.drain(cursor, _crossed())
    assert sorted(_crossings(configured_db)) == [("SSN", "P1", "value_only"), ("SSN", "P2", "value_only"),
                                                 ("SSN", "P3", "value_only")]


def test_a_conversation_that_loses_every_leg_queues_what_rested_on_it(configured_db: str) -> None:
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, _crossed())
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM interactions WHERE trace_id = 'T1'")
    driver.drain(cursor, _crossed())
    assert _crossings(configured_db) == []
    assert _q(configured_db, "SELECT count(*) FROM label_occurrences") == [(0,)]


def test_with_the_switch_off_nothing_is_corrected(configured_db: str) -> None:
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, OFF)
    _seed_input(configured_db, _first())
    driver.drain(cursor, OFF)
    assert _q(configured_db, "SELECT (SELECT count(*) FROM label_sends), (SELECT count(*) FROM label_occurrences), "
                             "(SELECT count(*) FROM label_lineage_dirty_traces)") == [(0, 0, 0)]


def test_the_holdings_limit_reaches_the_running_derivation(configured_db: str, monkeypatch) -> None:
    """The partner holds two values from conversation 1; with a limit of one, conversation 2's answer is not
    searched: no crossing, the leg marked."""
    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first, _second
    monkeypatch.setenv(cross.SWITCH_ENV_VAR, "on")
    monkeypatch.setenv(cross.HOLDINGS_LIMIT_ENV_VAR, "1")
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    driver.drain(0, driver.configured())
    assert _crossings(configured_db) == []
    assert _q(configured_db, "SELECT trace_id, interaction_id, leg_type::text, cut FROM label_crossings "
                             "ORDER BY 1") == [("T1", "1", "response", "holdings_per_entity"),
                                               ("T2", "2", "response", "holdings_per_entity")]


def test_a_label_removed_while_the_switch_is_off_still_takes_the_crossing_with_it(configured_db: str) -> None:
    """On: conversation 2 crosses from conversation 1. Off: conversation 1 is derived again without its SSN (and,
    the switch being off, without any occurrence). On again: conversation 2 holds no crossing that rests on
    nothing — the removal queued it while the switch was off."""
    from tests.label_lineage.test_cross import DOB, _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    cursor = driver.drain(0, _crossed())
    _reclassify(configured_db, _first(), 0, ("DOB", DOB))
    driver.drain(cursor, OFF)
    driver.drain(cursor, _crossed())
    assert _crossings(configured_db) == []
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]


def test_over_the_holdings_limit_no_prior_is_loaded_for_the_leg(configured_db: str) -> None:
    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    driver.drain(0, _crossed())
    _seed_input(configured_db, _second())
    limited = driver.Config(find.exact, "exact", crossing=cross.Crossing(holdings_limit=1))
    with db.transaction() as tx:
        t = driver.load_trace(tx, "T2", limited)
        assert driver.load_trace(tx, "T2", _crossed()).priors != ()
    assert t.priors == () and t.held_elsewhere == {("2", "response"): 2}


def test_a_value_received_in_two_records_is_stored_at_each_place(configured_db: str) -> None:
    """One SSN in two records of the payload v receives, alone in the first: a row per place (the place is in the
    row's id), and the later conversation crosses through the record that also holds the date."""
    import dataclasses

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import DOB, SSN, _second, _twice
    _seed_input(configured_db, dataclasses.replace(_twice([{"ssn": SSN}, {"ssn": SSN, "dob": DOB}]), trace_id="Z1"))
    _seed_input(configured_db, _second())
    driver.drain(0, driver.Config(find.exact, "exact", crossing=cross.Crossing()))
    rows = _q(configured_db, "SELECT value_text, span_start, record_start FROM label_occurrences "
                             "WHERE trace_id = 'Z1' ORDER BY span_start")
    assert [r[0] for r in rows] == [SSN, DOB, SSN]
    assert rows[0][2] != rows[1][2] == rows[2][2]
    assert _crossings(configured_db) == [("DOB", "Z1", "corroborated"), ("SSN", "Z1", "corroborated")]


# ("Z2", "A2"): the destination sorts first, so the trigger queues it first and the replay derives it first.
@pytest.mark.parametrize("old, new", [("Z2", "A2"), ("A2", "Z2")], ids=["destination-first", "source-first"])
def test_holdings_follow_their_receiving_interactions_to_a_new_trace(configured_db: str, old: str, new: str) -> None:
    """The membership correction queues both traces; in either order the holdings end under the trace that now
    owns the receiving leg, and a later conversation still crosses with them."""
    import dataclasses
    import datetime as dt

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _first, _second, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1"))
    cursor = driver.drain(0, config)
    _seed_input(configured_db, dataclasses.replace(_second(), trace_id=old))   # v returns SSN and DOB to a
    cursor = driver.drain(cursor, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = %s WHERE trace_id = %s", (new, old))
    assert [r[0] for r in _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces "
                                            "ORDER BY generation")] == sorted([old, new])
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT trace_id, value_text, label_basis FROM label_occurrences "
                             "WHERE holder_entity_id = 'a' ORDER BY value_text") == [(new, SSN, "crossed"),
                                                                             (new, DOB, "crossed")]
    assert _q(configured_db, "SELECT to_interaction_id, from_trace_id, count(*) FROM payload_label_edges "
                             "WHERE trace_id = %s GROUP BY 1, 2 ORDER BY 1", (new,)) == [("2", "Z1", 2), ("3", None, 2)]
    _seed_input(configured_db, _trace("X3", [("4", "request", "u", "a", {"q": "again"}, []),
                                             ("5", "request", "a", "t", {"subject": SSN, "since": DOB}, [])],
                                      T0 + dt.timedelta(minutes=8),
                                      {**ENTITIES, "u": Entity("u", "user:alice", "user")}))
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT e.entity_type, e.from_trace_id, c.level FROM payload_label_edges e JOIN "
                             "label_crossings c ON c.edge_id = e.edge_id WHERE e.trace_id = 'X3' ORDER BY 1") == [
        ("DOB", new, "corroborated"), ("SSN", new, "corroborated")]


@pytest.mark.parametrize("old, new", [("Z2", "A2"), ("A2", "Z2")], ids=["destination-first", "source-first"])
def test_a_crossing_follows_its_holding_to_a_new_trace(configured_db: str, old: str, new: str) -> None:
    """A conversation crossed with holdings whose interactions then move to another trace. The move queues its own
    two traces; their derivations change the holdings and so queue the conversation that crossed with them. Its
    crossing edges then name the trace that owns the holdings now (the edge's id does not change, so the upsert
    has to carry it), and the read reaches the origin through that trace."""
    import dataclasses
    import datetime as dt

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _first, _second, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1"))
    cursor = driver.drain(0, config)
    _seed_input(configured_db, dataclasses.replace(_second(), trace_id=old))   # v returns SSN and DOB to a
    cursor = driver.drain(cursor, config)
    _seed_input(configured_db, _trace("X3", [("4", "request", "u", "a", {"q": "again"}, []),
                                             ("5", "request", "a", "t", {"subject": SSN, "since": DOB}, [])],
                                      T0 + dt.timedelta(minutes=8),
                                      {**ENTITIES, "u": Entity("u", "user:alice", "user")}))
    cursor = driver.drain(cursor, config)                                       # X3 crosses before the move
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = %s WHERE trace_id = %s", (new, old))
    driver.drain(cursor, config)                                                # nothing queues X3 but the correction
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _q(configured_db, "SELECT e.entity_type, e.from_trace_id FROM payload_label_edges e JOIN label_crossings c "
                             "ON c.edge_id = e.edge_id WHERE e.trace_id = 'X3' ORDER BY 1") == [("DOB", new), ("SSN", new)]
    (leg,) = retrieval.labels.get_leg_labels("X3", "5").legs
    assert [[(h.trace_id, h.role) for h in chain] for label in leg.labels for o in label.carried_in
            for chain in o.chains] == [[("Z1", "origin"), (new, "hop"), ("X3", "here")]] * 2


@pytest.mark.parametrize("old, new", [("Z5", "A5"), ("A5", "Z5")], ids=["destination-first", "source-first"])
def test_a_moved_conversation_does_not_cross_with_itself(configured_db: str, old: str, new: str) -> None:
    """One conversation in which nothing crosses: u gives a an SSN and a sends it to t. Its interactions move to
    another trace, and it is derived there while its holdings still name the old one. They are its own, not another
    conversation's: it draws the one edge it drew before, and no crossing."""
    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    _seed_input(configured_db, _trace(old, [("0", "request", "u", "a", {"ssn": SSN}, [("SSN", SSN)]),
                                            ("1", "request", "a", "t", {"subject": SSN}, [])], T0,
                                      {**ENTITIES, "u": Entity("u", "user:alice", "user")}))
    cursor = driver.drain(0, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = %s WHERE trace_id = %s", (new, old))
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT trace_id, from_trace_id, origin_trace_id FROM payload_label_edges") == [
        (new, None, None)]
    assert _q(configured_db, "SELECT (SELECT count(*) FROM label_crossings), "
                             "(SELECT count(*) FROM label_crossed_edges)") == [(0, 0)]
    assert _q(configured_db, "SELECT interaction_id, trace_id FROM label_sends") == [("1", new)]


@pytest.mark.parametrize("old, new", [("Z6", "A6"), ("A6", "Z6")], ids=["destination-first", "source-first"])
def test_a_conversation_crosses_with_a_holding_that_moved_out_of_it(configured_db: str, old: str, new: str) -> None:
    """One conversation: u gives a an SSN and its date of birth in one record, and a sends both to t. The receiving
    interaction then moves to another trace. What a received there is another conversation's now, so the send
    crosses with it, whichever of the two traces is derived first: the holding's row still names the old trace
    when the old trace is derived first."""
    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    _seed_input(configured_db, _trace(old, [("0", "request", "u", "a", {"ssn": SSN, "dob": DOB},
                                             [("SSN", SSN), ("DOB", DOB)]),
                                            ("1", "request", "a", "t", {"subject": SSN, "since": DOB}, [])], T0,
                                      {**ENTITIES, "u": Entity("u", "user:alice", "user")}))
    cursor = driver.drain(0, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = %s WHERE id = '0'", (new,))
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT e.trace_id, e.entity_type, e.from_trace_id, c.level FROM payload_label_edges e "
                             "JOIN label_crossings c ON c.edge_id = e.edge_id ORDER BY 2") == [
        (old, "DOB", new, "corroborated"), (old, "SSN", new, "corroborated")]


@pytest.mark.parametrize("moved, sender_in, held", [("trace_id = 'Z7'", "A7", 0), ("id = '0'", "Z7", 2)],
                         ids=["the-whole-conversation", "the-receiving-interaction"])
def test_the_holdings_count_reads_a_holding_s_conversation_from_its_interaction(configured_db: str, moved: str,
                                                                               sender_in: str, held: int) -> None:
    """The holdings limit counts what other conversations hold with the sender. u gives a an SSN and a date of
    birth, and a sends both to t; then interactions move to another trace, and the holdings' rows name the old
    one until the new one is derived. Moved whole, the conversation's holdings are its own and none is another's;
    when only the receiving interaction moved, both are another conversation's. The same holds once both traces
    are derived and the rows name the new one."""
    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"},
                           crossing=cross.Crossing(holdings_limit=2))
    _seed_input(configured_db, _trace("Z7", [("0", "request", "u", "a", {"ssn": SSN, "dob": DOB},
                                              [("SSN", SSN), ("DOB", DOB)]),
                                             ("1", "request", "a", "t", {"subject": SSN, "since": DOB}, [])], T0,
                                      {**ENTITIES, "u": Entity("u", "user:alice", "user")}))
    cursor = driver.drain(0, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute(f"UPDATE interactions SET trace_id = 'A7' WHERE {moved}")
    for stored_under in ("Z7", "A7"):
        assert _q(configured_db, "SELECT DISTINCT trace_id FROM label_occurrences") == [(stored_under,)]
        with db.transaction() as tx:
            assert driver.load_trace(tx, sender_in, config).held_elsewhere == {("1", "request"): held}
        driver.drain(cursor, config)
    assert _q(configured_db, "SELECT count(*) FROM label_crossings WHERE cut IS NOT NULL") == [(0,)]


@pytest.mark.parametrize("old, new", [("Z8", "A8"), ("A8", "Z8")], ids=["destination-first", "source-first"])
def test_a_conversation_derived_between_the_two_traces_of_a_move_is_derived_again(configured_db: str, old: str,
                                                                                  new: str) -> None:
    """u gives a an SSN and its date of birth; the conversation moves to another trace, and a later one, in which a
    sends both on, is derived between the two traces of the move. After the old trace alone nothing is held; after
    the new one alone the holdings are there under both. Each derivation of the move changes what a holds and
    queues the later conversation, which ends as a derivation after the move leaves it."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    users = {**ENTITIES, "u": Entity("u", "user:alice", "user")}
    _seed_input(configured_db, _trace(old, [("0", "request", "u", "a", {"ssn": SSN, "dob": DOB},
                                             [("SSN", SSN), ("DOB", DOB)])], T0, users))
    driver.drain(0, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET trace_id = %s WHERE trace_id = %s", (new, old))
        queue = [r[0] for r in conn.execute("SELECT trace_id FROM label_lineage_dirty_traces ORDER BY generation")]
        conn.execute("DELETE FROM label_lineage_dirty_traces")                  # derived by hand, in this order:
    _seed_input(configured_db, _trace("X8", [("4", "request", "u", "a", {"q": "again"}, []),
                                             ("5", "request", "a", "t", {"subject": SSN, "since": DOB}, [])],
                                      T0 + dt.timedelta(minutes=5), users))
    for trace_id in (queue[0], "X8", queue[1]):
        with db.transaction() as tx:
            driver.derive_and_persist(tx, trace_id, config)
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("X8",)]
    driver.drain(_set_cursor(configured_db, _max_seq(configured_db)), config)
    assert _crossings(configured_db) == [("DOB", new, "corroborated"), ("SSN", new, "corroborated")]
    assert _q(configured_db, "SELECT trace_id, count(*) FROM label_occurrences GROUP BY 1") == [(new, 2)]


@pytest.mark.parametrize("old, new, retimed_first", [("Z1", "A1", True), ("Z1", "A1", False),
                                                     ("A1", "Z1", True), ("A1", "Z1", False)],
                         ids=["new-first/retimed-then-moved", "new-first/moved-then-retimed",
                              "old-first/retimed-then-moved", "old-first/moved-then-retimed"])
def test_a_holding_retimed_and_moved_in_one_wake_frees_the_sends_of_its_old_interval(
        configured_db: str, old: str, new: str, retimed_first: bool) -> None:
    """v holds an SSN and its date of birth and sends both to a: a crossing, and a holds them. Their origin is in
    another conversation, so their rows keep their ids when a's receiving interaction moves to another trace. A
    later conversation in which a sends both crosses with them. Then, before the next wake, the receiving leg gets
    a time after that send and its interaction moves. Derived first, the new trace takes the rows over with their
    new interval. What they were before belongs to the comparison: the later conversation sent inside the old
    interval only, and without it nothing queued it and it kept its crossing."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    users, both = {**ENTITIES, "u": Entity("u", "user:alice", "user")}, {"subject": SSN, "since": DOB}
    minute = dt.timedelta(minutes=1)
    _seed_input(configured_db, _trace("T9", [("o", "request", "u", "v", {"ssn": SSN, "dob": DOB},
                                             [("SSN", SSN), ("DOB", DOB)])], T0, users))
    cursor = driver.drain(0, config)
    _seed_input(configured_db, _trace(old, [("x", "request", "v", "a", both, [])], T0 + minute, users))
    cursor = driver.drain(cursor, config)
    _seed_input(configured_db, _trace("M5", [("s", "request", "a", "t", both, [])], T0 + 3 * minute, users))
    cursor = driver.drain(cursor, config)
    crossed = ("SELECT e.trace_id, e.entity_type, e.from_trace_id FROM payload_label_edges e "
               "JOIN label_crossings c ON c.edge_id = e.edge_id ORDER BY 1, 2")
    assert _q(configured_db, crossed) == sorted([(old, "DOB", "T9"), (old, "SSN", "T9"),
                                                 ("M5", "DOB", old), ("M5", "SSN", old)])
    retime = ("UPDATE interaction_legs SET occurred_at = %s WHERE interaction_id = 'x'", (T0 + 5 * minute,))
    move = ("UPDATE interactions SET trace_id = %s WHERE id = 'x'", (new,))
    with psycopg.connect(configured_db) as conn:
        for correction in (retime, move) if retimed_first else (move, retime):
            conn.execute(*correction)
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _q(configured_db, crossed) == [(new, "DOB", "T9"), (new, "SSN", "T9")]


@pytest.mark.parametrize("correction, crossing_left", [
    ("UPDATE interaction_legs SET occurred_at = occurred_at + interval '4 minutes' WHERE interaction_id = 'x'", True),
    ("DELETE FROM interaction_legs WHERE interaction_id = 'x'", False)], ids=["retimed", "deleted"])
@pytest.mark.parametrize("move_first", [False, True], ids=["corrected-then-moved", "moved-then-corrected"])
@pytest.mark.parametrize("old, new", [("Z1", "A1"), ("A1", "Z1")], ids=["new-first", "old-first"])
@pytest.mark.parametrize("new_legs", [False, True], ids=["correction-arm", "cursor-arm"])
def test_a_conversation_does_not_cross_with_a_row_it_wrote_and_is_about_to_delete(
        configured_db: str, correction: str, crossing_left: bool, move_first: bool, old: str, new: str,
        new_legs: bool) -> None:
    """v sends a an SSN and its date of birth (a crossing; a holds them), and later in the same conversation a
    sends both on: its own holdings, no crossing. Then the receiving interaction moves to another trace, and its
    leg gets a time after that send or is deleted. In the old trace's derivation the holdings are rows it wrote
    itself and deletes: left in place for the load they are another conversation's (their interaction is elsewhere
    now) and drew a crossing at the send, and nothing derived the old trace again, since a derivation never
    queues its own sends. With new
    legs for both traces the cursor arm derives the two in one transaction. a also holds an unrelated value from
    another conversation, so the load for its sends has a longest value and asks for its priors."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import DOB, ENTITIES, SSN, T0, _trace
    config = driver.Config(find.exact, "exact", {"agent:lab/a": "persistent"}, crossing=cross.Crossing())
    users, both = {**ENTITIES, "u": Entity("u", "user:alice", "user")}, {"subject": SSN, "since": DOB}
    minute = dt.timedelta(minutes=1)
    _seed_input(configured_db, _trace("T9", [("o", "request", "u", "v", {"ssn": SSN, "dob": DOB},
                                             [("SSN", SSN), ("DOB", DOB)])], T0, users))
    _seed_input(configured_db, _trace("T8", [("p", "request", "u", "a", {"ssn": "987-65-4321"},
                                             [("SSN", "987-65-4321")])], T0 + dt.timedelta(seconds=30), users))
    cursor = driver.drain(0, config)
    _seed_input(configured_db, _trace(old, [("x", "request", "v", "a", both, []),
                                            ("s", "request", "a", "t", both, [])], T0 + minute, users))
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interaction_legs SET occurred_at = %s WHERE interaction_id = 's'", (T0 + 3 * minute,))
    cursor = driver.drain(cursor, config)
    crossed = ("SELECT e.trace_id, e.to_interaction_id, e.entity_type, e.from_trace_id FROM payload_label_edges e "
               "JOIN label_crossings c ON c.edge_id = e.edge_id ORDER BY 1, 2, 3")
    assert _q(configured_db, crossed) == [(old, "x", "DOB", "T9"), (old, "x", "SSN", "T9")]
    move = "UPDATE interactions SET trace_id = '%s' WHERE id = 'x'" % new
    with psycopg.connect(configured_db) as conn:
        for sql in (move, correction) if move_first else (correction, move):
            conn.execute(sql)
    if new_legs:
        for trace_id, interaction in ((new, "y"), (old, "z")):
            _seed_input(configured_db, _trace(trace_id, [(interaction, "request", "u", "t", {"q": "more"}, [])],
                                              T0 + 6 * minute, users))
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _q(configured_db, crossed) == ([(new, "x", "DOB", "T9"), (new, "x", "SSN", "T9")] if crossing_left else [])
    assert _q(configured_db, "SELECT count(*) FROM label_crossings c WHERE c.occurrence_id IS NOT NULL AND NOT EXISTS "
                             "(SELECT 1 FROM label_occurrences o WHERE o.occurrence_id = c.occurrence_id)") == [(0,)]


@pytest.mark.parametrize("correction", [
    "UPDATE interactions SET callee_entity_id = 'w' WHERE id = '1'",
    "UPDATE interaction_legs SET occurred_at = occurred_at - interval '1 hour' WHERE interaction_id = '1'",
    "DELETE FROM interaction_legs WHERE interaction_id = '1' AND leg_type = 'request'",
], ids=["another-callee", "an-hour-earlier", "the-leg-deleted"])
def test_a_fresh_conversation_derived_before_a_correction_is_replayed_is_derived_again(configured_db: str,
                                                                                       correction: str) -> None:
    """a sends v an SSN and its date of birth. A correction then takes that receipt from v: another callee, a time
    so much earlier that the retention is over, or the leg deleted. A fresh conversation in which v returns both
    arrives before the correction is replayed, and the processor derives the legs that are ready first: it crosses
    with what v held. The replay changes v's holdings and queues it, in the same wake, and nothing crosses."""
    import dataclasses

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import ENTITIES, _first, _second
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    entities = {**ENTITIES, "w": Entity("w", "service:other", "service")}
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1", entities=entities))
    cursor = driver.drain(0, config)
    with psycopg.connect(configured_db) as conn:
        conn.execute(correction)
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("Z1",)]
    _seed_input(configured_db, _second())
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _crossings(configured_db) == []


def test_a_fresh_conversation_derived_before_a_correction_that_adds_a_holding_is_derived_again(
        configured_db: str) -> None:
    """The other way: a sent the SSN and its date of birth to w, and a correction makes v the callee. A fresh
    conversation in which v returns both is derived before the replay and crosses with nothing; the replay
    registers what v holds and queues it, and both values cross."""
    import dataclasses

    from data_governance.label_lineage import cross
    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import ENTITIES, _first, _second
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    entities = {**ENTITIES, "w": Entity("w", "service:other", "service")}
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1", entities=entities))
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET callee_entity_id = 'w' WHERE id = '1'")
    cursor = driver.drain(0, config)
    assert _q(configured_db, "SELECT DISTINCT holder_entity_id FROM label_occurrences") == [("w",)]
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET callee_entity_id = 'v' WHERE id = '1'")
    _seed_input(configured_db, _second())
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _crossings(configured_db) == [("DOB", "Z1", "corroborated"), ("SSN", "Z1", "corroborated")]


CROSS_TABLES = ("label_occurrences", "label_crossings", "label_crossed_edges")


def test_a_trace_that_loses_every_leg_loses_its_cross_conversation_rows(configured_db: str) -> None:
    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first, _second
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, config)
    _seed_input(configured_db, _second())
    cursor = driver.drain(cursor, config)
    assert all(_q(configured_db, f"SELECT count(*) FROM {t} WHERE trace_id IN ('T1', 'T2')")[0][0]
               for t in CROSS_TABLES)
    with psycopg.connect(configured_db) as conn:
        for trace_id in ("T1", "T2"):
            conn.execute("DELETE FROM interaction_legs WHERE interaction_id IN "
                         "(SELECT id FROM interactions WHERE trace_id = %s)", (trace_id,))
            conn.execute("DELETE FROM interactions WHERE trace_id = %s", (trace_id,))
            conn.execute("SELECT dg_queue_label_trace(%s)", (trace_id,))
    driver.drain(cursor, config)
    assert {t: _q(configured_db, f"SELECT count(*) FROM {t}")[0][0] for t in CROSS_TABLES} == dict.fromkeys(
        CROSS_TABLES, 0)


def test_a_long_value_held_only_in_this_conversation_does_not_raise_the_cost(configured_db: str,
                                                                             monkeypatch) -> None:
    """K comes from other conversations only: derived again, a conversation whose partner received a 30-word value
    in it still hashes runs as long as what another conversation gave the partner (one SSN, three words)."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import SSN, T0, _trace
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    other = "987-65-4321"
    long_value = " ".join(f"street{i}" for i in range(30))
    _seed_input(configured_db, _trace("T9", [("9", "request", "t", "v", {"ssn": other}, [("SSN", other)])],
                                      T0 - dt.timedelta(minutes=1)))
    _seed_input(configured_db, _trace("T1", [("1", "request", "t", "v", {"addr": long_value, "ssn": SSN},
                                              [("ADDRESS", long_value), ("SSN", SSN)]),
                                             ("1", "response", "t", "v", {"subject": other}, [])], T0))
    cursor = driver.drain(0, config)
    assert _q(configured_db, "SELECT max(word_count) FROM label_occurrences WHERE trace_id = 'T1'")[0][0] == 30
    seen = []
    real = cross.window_hashes
    monkeypatch.setattr(cross, "window_hashes", lambda text, longest: seen.append(longest) or real(text, longest))
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
    driver.drain(cursor, config)
    assert seen and set(seen) == {3}                                   # T9's SSN, not T1's own address
    assert [c[:2] for c in _crossings(configured_db)] == [("SSN", "T9")]


def test_a_conversation_derived_again_never_loads_its_own_earlier_holdings(configured_db: str) -> None:
    """A crossing inside one conversation, then the receiving leg rewritten without the value and derived again
    by the stale arm: what the conversation itself registered before is not a prior, so the crossing goes. Another
    conversation gave the partner a value of the same shape, so the load does run for the partner's sends."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import SSN, T0, _trace
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    _seed_input(configured_db, _trace("T9", [("9", "request", "t", "v", {"ssn": "987-65-4321"},
                                              [("SSN", "987-65-4321")])], T0 - dt.timedelta(minutes=1)))
    _seed_input(configured_db, _trace("T1", [("1", "request", "t", "v", {"ssn": SSN}, [("SSN", SSN)]),
                                             ("1", "response", "t", "v", {"subject": SSN}, []),
                                             ("2", "request", "t", "v", {"q": "again"}, []),
                                             ("2", "response", "t", "v", {"subject": SSN}, [])], T0))
    cursor = driver.drain(0, config)
    assert [c[0] for c in _crossings(configured_db)] == ["SSN"]
    other = "000-00-0000"
    with psycopg.connect(configured_db) as conn:
        conn.execute("INSERT INTO interaction_payloads (content_hash, content, byte_size) VALUES ('h-new', %s, 20)",
                     (Jsonb({"ssn": other}),))
        classify(conn, {"content_hash": "h-new", "sensitivity_level": "RESTRICTED", "regulatory_tags": [],
                        "contains_identity_bundle": False, "is_personalized": False, "primary_domain": None,
                        "findings": [{"entity_type": "SSN", "text": other, "start": 9, "end": 20,
                                      "regulatory_tags": ["PII"], "sensitivity_level": "RESTRICTED"}],
                        "model_version": 1})
        conn.execute("UPDATE interaction_legs SET payload_hash = 'h-new' "
                     "WHERE interaction_id = '1' AND leg_type = 'request'")
    driver.drain(cursor, config)
    assert _q(configured_db, "SELECT value_text FROM label_occurrences WHERE trace_id = 'T1'") == [(other,)]
    assert _crossings(configured_db) == []


def test_the_longest_held_value_counts_only_while_it_can_still_be_sent(configured_db: str, monkeypatch) -> None:
    """K, the most words the load hashes runs of, comes from the occurrences valid for the sends: a long value
    the sender held a month ago does not raise the cost of what it sends now."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import SSN, T0, _first, _second, _trace
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    long_value = " ".join(f"street{i}" for i in range(30))
    _seed_input(configured_db, _trace("T0", [("0", "request", "a", "v", {"addr": long_value, "ssn": SSN},
                                              [("ADDRESS", long_value), ("SSN", SSN)]),
                                             ("0", "response", "a", "v", {"ok": True}, [])],
                                      T0 - dt.timedelta(days=30)))
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, config)
    assert _q(configured_db, "SELECT max(word_count) FROM label_occurrences")[0][0] == 30
    seen = []
    real = cross.window_hashes
    monkeypatch.setattr(cross, "window_hashes", lambda text, longest: seen.append(longest) or real(text, longest))
    _seed_input(configured_db, _second())
    driver.drain(cursor, config)
    (t1_longest,) = _q(configured_db, "SELECT max(word_count) FROM label_occurrences WHERE trace_id = 'T1'")[0]
    assert seen and set(seen) == {t1_longest} and t1_longest < 30     # T1's SSN and DOB, not T0's address
    assert [c[:2] for c in _crossings(configured_db)] == [("DOB", "T1"), ("SSN", "T1")]


def _started_earlier_sends_later():
    """T2 began a minute before T1, and sends at T0+5 min the values T1 gave V at T0."""
    import dataclasses
    import datetime as dt

    from tests.label_lineage.test_cross import DOB, SSN, T0, _trace
    t = _trace("T2", [("2", "request", "a", "v", {"q": "lookup"}, []),
                      ("2", "response", "a", "v", {"subject": SSN, "since": DOB}, [])],
               T0 - dt.timedelta(seconds=60))
    return dataclasses.replace(t, legs=[t.legs[0], dataclasses.replace(t.legs[1],
                                                                       occurred_at=T0 + dt.timedelta(minutes=5))])


@pytest.mark.parametrize("runs", [1, 2])
def test_a_conversation_that_began_earlier_crosses_a_value_that_arrived_later(configured_db: str, runs) -> None:
    """The conversations overlap in time: the sender began first and is derived first in the run (its id sorts
    first too), when nothing is held yet. The receiver's derivation queues it again, so one run gives what two
    runs give."""
    import dataclasses

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import _first
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    _seed_input(configured_db, dataclasses.replace(_first(), trace_id="Z1"))
    cursor = driver.drain(0, config) if runs == 2 else 0      # two runs: the receiver is derived on its own first
    _seed_input(configured_db, _started_earlier_sends_later())
    driver.drain(cursor, config)
    assert _crossings(configured_db) == [("DOB", "Z1", "corroborated"), ("SSN", "Z1", "corroborated")]
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces")[0][0] == 0


def _skewed(a2_at: int):
    """Three conversations through one persistent partner V: C gives it an SSN; B gets it back (b1) and sends it
    on (b2); A gets it back (a1, at 20 s) and sends it on (a2, at *a2_at* s), a2 being a1's child. Clocked before 20 s,
    V receives in A before the crossing that fed A happened."""
    import dataclasses
    import datetime as dt

    from tests.label_lineage.test_cross import SSN, T0, _trace
    s = lambda n: T0 + dt.timedelta(seconds=n)
    c = _trace("C", [("c1", "request", "a", "v", {"ssn": SSN}, [("SSN", SSN)])], T0)
    b = _trace("B", [("b1", "request", "v", "a", {"subject": SSN}, []),
                     ("b2", "request", "a", "v", {"subject": SSN}, [])], T0)
    a = _trace("A", [("a1", "request", "v", "a", {"subject": SSN}, []),
                     ("a2", "request", "a", "v", {"subject": SSN}, [])], T0)
    at = {"c1": s(0), "b1": s(12), "b2": s(13), "a1": s(20), "a2": s(a2_at)}
    parent = {"b2": "b1", "a2": "a1"}
    return [dataclasses.replace(t, legs=[dataclasses.replace(x, occurred_at=at[x.interaction_id],
                                                             parent_interaction_id=parent.get(x.interaction_id))
                                         for x in t.legs]) for t in (c, b, a)]


@pytest.mark.parametrize("skewed", [True, False])
def test_a_received_leg_clocked_before_its_crossing_does_not_keep_the_correction_going(configured_db: str,
                                                                                      skewed: bool) -> None:
    """A holding never begins before the crossing it rests on, so the correction settles under clock skew as it
    does without it: the queue empties within a few derivations."""
    import datetime as dt

    from data_governance.label_lineage import cross
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing(retention=dt.timedelta(seconds=15),
                                                                         candidates_limit=1))
    for t in _skewed(10 if skewed else 21):
        _seed_input(configured_db, t)
    cursor = driver._drain_ready(driver._spec(), 0, config)
    assert driver._redrive_dirty(cursor, config, limit=50) < 10
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces")[0][0] == 0
    from tests.label_lineage.test_cross import T0
    # what V received at a2 rests on the crossing at a1 (20 s): it begins there, not at a2's own clock (10 s)
    assert _q(configured_db, "SELECT valid_from FROM label_occurrences WHERE interaction_id = 'a2'") == [
        (T0 + dt.timedelta(seconds=20 if skewed else 21),)]


def test_a_received_leg_clocked_before_its_crossing_by_more_than_the_retention_holds_nothing(
        configured_db: str) -> None:
    """a2 clocked 15 s before the crossing at a1 that fed it, the retention 15 s: the holding would begin at the
    crossing (20 s) and end at a2 + 15 s (20 s), an empty interval, so V holds nothing from a2 and the derivation
    writes the rest (a row would break ``valid_from < valid_to``)."""
    import datetime as dt

    from data_governance.label_lineage import cross
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing(retention=dt.timedelta(seconds=15)))
    for t in _skewed(5):
        _seed_input(configured_db, t)
    cursor = driver._drain_ready(driver._spec(), 0, config)
    assert driver._redrive_dirty(cursor, config, limit=50) < 10
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces")[0][0] == 0
    assert _q(configured_db, "SELECT interaction_id FROM label_occurrences ORDER BY 1") == [("b2",), ("c1",)]
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_trace_status ORDER BY 1") == [("A",), ("B",), ("C",)]


def test_the_corrections_of_one_transaction_are_queued_once_at_its_end_in_sorted_order(configured_db: str,
                                                                                         monkeypatch) -> None:
    """One cursor run derives C (it gives V an SSN) and D: what C's new holding bears on, X1 to X6 (V sent in
    each inside its interval), is queued in one call after both derivations, sorted, so every queue writer takes
    the queue rows in one order."""
    import datetime as dt

    from data_governance.label_lineage import cross
    from tests.label_lineage.test_cross import SSN, T0, _trace
    config = driver.Config(find.exact, "exact", crossing=cross.Crossing())
    for n, x in enumerate(["X6", "X3", "X1", "X5", "X2", "X4"]):
        _seed_input(configured_db, _trace(x, [(x, "request", "a", "v", {"q": "lookup"}, []),
                                              (x, "response", "a", "v", {"subject": SSN}, [])],
                                          T0 + dt.timedelta(seconds=30 + 10 * n)))
    cursor = driver.drain(0, config)
    events: list[tuple] = []
    real_derive, real_many = driver.derive_and_persist, db.Transaction.execute_many

    def derive(tx, trace_id, *args):
        events.append(("derive", trace_id))
        return real_derive(tx, trace_id, *args)

    def execute_many(self, sql, params_seq):
        params = list(params_seq)
        if "dg_queue_label_trace" in sql:
            events.append(("queue", [p[0] for p in params]))
        return real_many(self, sql, params)

    monkeypatch.setattr(driver, "derive_and_persist", derive)
    monkeypatch.setattr(db.Transaction, "execute_many", execute_many)
    _seed_input(configured_db, _trace("C", [("c1", "request", "a", "v", {"ssn": SSN}, [("SSN", SSN)])], T0))
    _seed_input(configured_db, _trace("D", [("d1", "request", "a", "t", {"q": "other"}, [])], T0))
    driver._drain_ready(driver._spec(), cursor, config)
    assert events == [("derive", "C"), ("derive", "D"), ("queue", ["X1", "X2", "X3", "X4", "X5", "X6"])]


def test_a_worker_whose_lock_session_dies_stops_at_its_next_drain(migrated_dsn: str) -> None:
    """The entry point checks its sole-consumer lock before every drain: when the lock's backend is terminated,
    the process notices at its next wake (the poll backstop at the latest) and exits 5, naming LockLost."""
    import os
    import subprocess
    import sys

    from tests.processors.leg_ready.test_entrypoint import _advisory_lock_states, _lock_holder_pid, _wait_for
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LOG_LEVEL": "INFO", "DATABASE_URL": migrated_dsn,
           "DB_POOL_MIN_SIZE": "1", "DB_POOL_MAX_SIZE": "2", "DB_POOL_TIMEOUT": "5"}
    proc = subprocess.Popen([sys.executable, "-m", "data_governance.processors.label_lineage"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert _wait_for(lambda: _advisory_lock_states(migrated_dsn) == [True])
        with psycopg.connect(migrated_dsn, autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (_lock_holder_pid(migrated_dsn),))
        assert proc.wait(timeout=20) == 5
        err = proc.stderr.read()
        assert "sole-consumer lock lost (LockLost: session lock connection lost" in err
        assert "written by another worker" not in err
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)


def test_a_second_worker_waits_for_the_first(configured_db: str, monkeypatch) -> None:
    """The entry point drains only while it holds the sole-consumer lock: one started beside a holder waits."""
    import threading

    from data_governance.processors.label_lineage import __main__ as entry
    monkeypatch.setenv("DATABASE_URL", configured_db)
    monkeypatch.setattr(entry.signal, "signal", lambda *_: None)
    monkeypatch.setattr(entry.db, "configure", lambda _dsn: None)       # the fixture's pool serves it
    monkeypatch.setattr(entry.db, "close_pool", lambda: None)
    ran = threading.Event()
    monkeypatch.setattr(entry.driver, "run", lambda stop, dsn, config, guard=None: (guard(), ran.set()))
    exit_code: list[int] = []
    with db.session_lock(f"consumer:{driver.PROCESSOR_NAME}", configured_db):
        second = threading.Thread(target=lambda: exit_code.append(entry.main()))
        second.start()
        assert not ran.wait(2.5)                  # waits while the first holds the lock
    assert ran.wait(10)
    second.join(10)
    assert exit_code == [0]


# --- the sole-consumer lock: checked before every derivation, every derivation fenced -------------------------------

def _cursor_row(dsn: str) -> int:
    return _q(dsn, "SELECT last_processed_seq FROM processor_state WHERE processor_name = %s",
              (driver.PROCESSOR_NAME,))[0][0]


def _run_losing_the_lock(dsn: str, monkeypatch, config: driver.Config) -> Counter:
    """Run the processor under its real sole-consumer lock and terminate the lock's backend during the first
    derivation (a Postgres restart or an idle-session kill does the same). Returns how many times each trace was
    derived before ``run`` stopped with LockLost."""
    import threading
    import time

    from tests.processors.leg_ready.test_entrypoint import _lock_holder_pid
    calls: Counter = Counter()
    real = driver.derive_and_persist
    stop = threading.Event()
    with db.session_lock(f"consumer:{driver.PROCESSOR_NAME}", dsn) as lock:
        pid = _lock_holder_pid(dsn)

        def derive(tx, trace_id, *args):
            if not calls:
                with psycopg.connect(dsn, autocommit=True) as admin:
                    admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
                    while admin.execute("SELECT 1 FROM pg_stat_activity WHERE pid = %s", (pid,)).fetchone():
                        time.sleep(0.05)
            calls.update([trace_id])
            return real(tx, trace_id, *args)

        monkeypatch.setattr(driver, "derive_and_persist", derive)
        monkeypatch.setattr(driver, "POLL_SECONDS", 0.1)
        timer = threading.Timer(30, stop.set)
        timer.start()
        try:
            with pytest.raises(db.LockLost):
                driver.run(stop, dsn, config, guard=lock.check)
        finally:
            timer.cancel()
    return calls


def test_a_lock_lost_during_a_cursor_batch_commits_no_further_batch(configured_db: str, monkeypatch) -> None:
    """A backlog of three cursor batches; the lock's backend dies during the first. That batch passed its check and
    commits; the next batch is not derived and the cursor stays at the first batch's end."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())                  # seqs 1-2
    _seed_input(configured_db, _second())                 # seqs 3-5
    monkeypatch.setattr(driver, "_DRAIN_BATCH", 2)
    assert _run_losing_the_lock(configured_db, monkeypatch, OFF) == {"T1": 1}
    assert _cursor_row(configured_db) == 2


def test_a_lock_lost_during_a_correction_commits_no_further_correction(configured_db: str, monkeypatch) -> None:
    """Two queued traces; the lock's backend dies while the first is derived again. The second is neither derived
    nor acknowledged: it stays queued for the worker that holds the lock."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    driver.drain(0, OFF)
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
        conn.execute("SELECT dg_queue_label_trace('T2')")
    assert _run_losing_the_lock(configured_db, monkeypatch, OFF) == {"T1": 1}
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("T2",)]


def test_a_lock_lost_during_a_stale_derivation_commits_no_further_one(configured_db: str, monkeypatch) -> None:
    """Another matcher makes both traces stale; the lock's backend dies while the first is derived again. The
    second keeps the rows of the old matcher."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    driver.drain(0, OFF)
    assert _run_losing_the_lock(configured_db, monkeypatch, driver.Config(find.exact, "another")) == {"T1": 1}
    assert _q(configured_db, "SELECT DISTINCT trace_id, matcher FROM leg_inherited_labels ORDER BY 1") == [
        ("T1", "another"), ("T2", "exact")]


def _checked(monkeypatch, guard=None) -> tuple[list[str], object]:
    """The order of lock checks and derivations, and a guard that records itself (then runs *guard*)."""
    events: list[str] = []
    real = driver.derive_and_persist
    monkeypatch.setattr(driver, "derive_and_persist",
                        lambda tx, *args: events.append("derive") or real(tx, *args))

    def check() -> None:
        events.append("guard")
        if guard is not None:
            guard()
    return events, check


@pytest.mark.parametrize("arm", ["cursor", "correction", "stale"])
def test_the_lock_is_checked_before_every_derivation(configured_db: str, monkeypatch, arm: str) -> None:
    """Two conversations derived by each arm, the cursor arm's in one run: a check right before each."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    cursor, config = 0, OFF
    if arm != "cursor":
        cursor = driver.drain(0, OFF)
    if arm == "correction":
        with psycopg.connect(configured_db) as conn:
            conn.execute("SELECT dg_queue_label_trace('T1')")
            conn.execute("SELECT dg_queue_label_trace('T2')")
    if arm == "stale":
        config = driver.Config(find.exact, "another")
    events, check = _checked(monkeypatch)
    driver.drain(cursor, config, guard=check)
    assert events.count("derive") == 2
    assert [i for i, e in enumerate(events) if e == "derive" and events[i - 1] != "guard"] == []


def test_a_check_that_fails_inside_a_cursor_run_rolls_the_run_back_whole(configured_db: str, monkeypatch) -> None:
    """The lock is found lost before the run's second derivation: the first one's rows, the cursor's move and the
    queue's acknowledgement go with the transaction."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")

    def lost() -> None:
        if events.count("derive") == 1:
            raise db.LockLost("session lock connection lost")

    events, check = _checked(monkeypatch, lost)
    with pytest.raises(db.LockLost):
        driver.drain(0, OFF, guard=check)
    assert events == ["guard", "guard", "derive", "guard"]
    assert _cursor_row(configured_db) == 0
    assert _q(configured_db, "SELECT count(*) FROM leg_inherited_labels") == [(0,)]
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("T1",)]


def test_a_worker_that_lost_the_lock_cannot_commit_a_derivation_beside_its_replacement(
        configured_db: str, monkeypatch) -> None:
    """A correction makes v the callee in T2 and queues it. The old worker derives T2 again and reads no priors (T1
    is not there yet), then stalls; it has lost its lock. T1 arrives and the replacement derives it: v holds the SSN
    and the birthdate. Unfenced, the replacement's correction looks for v's sends before the old worker's T2 has
    any, so it queues nothing; the old worker then commits T2 without the crossings and acknowledges its queue
    entry, and the next wake finds nothing to do. Fenced, the old worker's transaction holds the cursor row from
    before it reads anything, so the replacement's stamp read waits for its commit: nothing rolls back, the
    replacement derives T1 after T2's sends are committed and its correction queues T2 again, and the next wake
    ends with both crossings and an empty queue. (A unit that finds the row written rolls back: the tests below.)"""
    import threading

    from data_governance.processors.data_lineage.traversal import Entity
    from tests.label_lineage.test_cross import ENTITIES, _first, _second
    from tests.processors.leg_ready.test_entrypoint import _wait_for
    config = _crossed()
    _seed_input(configured_db, dataclasses.replace(
        _second(), entities={**ENTITIES, "w": Entity("w", "service:other", "service")}))
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET callee_entity_id = 'w' WHERE id = '2'")
    cursor = driver.drain(0, config)                      # T2 asked w: w's send is registered, not v's
    with psycopg.connect(configured_db) as conn:
        conn.execute("UPDATE interactions SET callee_entity_id = 'v' WHERE id = '2'")
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("T2",)]

    loaded, release, priors = threading.Event(), threading.Event(), []
    real = driver.load_trace

    def load(tx, trace_id, *args):
        t = real(tx, trace_id, *args)
        if threading.current_thread().name == "old" and trace_id == "T2" and not loaded.is_set():
            priors.append(t.priors)
            loaded.set()
            release.wait(30)                              # the old worker stalls inside its derivation
        return t

    monkeypatch.setattr(driver, "load_trace", load)
    errors: dict[str, Exception] = {}

    def work(name: str, fn) -> threading.Thread:
        def target() -> None:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 — collected and checked below
                errors[name] = exc
        thread = threading.Thread(target=target, name=name)
        thread.start()
        return thread

    old = work("old", lambda: driver.drain(cursor, config))
    assert loaded.wait(30) and priors == [()]
    _seed_input(configured_db, _first())
    new = work("new", lambda: driver._drain_ready(driver._spec(), cursor, config))
    waiting = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    assert _wait_for(lambda: not new.is_alive() or _q(configured_db, waiting)[0][0] > 0)
    assert new.is_alive()                                 # the replacement waits for the old worker's commit
    release.set()
    old.join(30)
    new.join(30)
    assert not old.is_alive() and not new.is_alive()
    assert errors == {}
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("T2",)]
    driver.drain(_cursor_row(configured_db), config)      # the next wake of the worker that holds the lock
    assert _q(configured_db, "SELECT count(*) FROM label_lineage_dirty_traces") == [(0,)]
    assert _crossings(configured_db) == [("DOB", "T1", "corroborated"), ("SSN", "T1", "corroborated")]


def _stamp(dsn: str):
    return _q(dsn, "SELECT updated_at FROM processor_state WHERE processor_name = %s", (driver.PROCESSOR_NAME,))[0][0]


def test_a_cursor_run_from_a_cursor_behind_the_row_stops_and_leaves_the_row(configured_db: str) -> None:
    """A worker whose cursor is behind the row (a replacement moved the row on) derives nothing and does not move
    the row back."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())                  # seqs 1-2
    _seed_input(configured_db, _second())                 # seqs 3-5
    end = driver.drain(0, OFF)
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM leg_inherited_labels WHERE trace_id = 'T2'")
    with pytest.raises(db.LockLost):
        driver._drain_ready(driver._spec(), 2, OFF)
    assert _cursor_row(configured_db) == end
    assert _q(configured_db, "SELECT count(*) FROM leg_inherited_labels WHERE trace_id = 'T2'") == [(0,)]


def test_a_cursor_run_whose_row_is_restamped_after_it_read_the_stamp_rolls_back(configured_db: str,
                                                                                 monkeypatch) -> None:
    """Another writer restamps the row, leaving its seq, between the run's stamp read and its write: the run rolls
    back and the row keeps that writer's stamp."""
    from tests.label_lineage.test_cross import _first
    _seed_input(configured_db, _first())
    with db.transaction() as tx:
        _driver.read_stamp(tx, driver.PROCESSOR_NAME)    # the row at 0, as after a first start
    real = driver._fetch_batch

    def fetch(tx, cursor, limit):
        with psycopg.connect(configured_db, autocommit=True) as other:
            other.execute("UPDATE processor_state SET updated_at = clock_timestamp() WHERE processor_name = %s",
                          (driver.PROCESSOR_NAME,))
        return real(tx, cursor, limit)

    monkeypatch.setattr(driver, "_fetch_batch", fetch)
    with pytest.raises(db.LockLost):
        driver._drain_ready(driver._spec(), 0, OFF)
    assert _cursor_row(configured_db) == 0
    assert _q(configured_db, "SELECT count(*) FROM leg_inherited_labels") == [(0,)]


def test_a_correction_after_the_row_was_reset_by_hand_rolls_back_and_stays_queued(configured_db: str) -> None:
    """The row reset to 0 as the recovery runbook does (its stamp untouched): an idle wake does not see it, the next
    derivation does, rolls back, and leaves its queue entry."""
    from tests.label_lineage.test_cross import _first
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, OFF)
    _set_cursor(configured_db, 0)
    assert driver.drain(cursor, OFF) == cursor
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
    with pytest.raises(db.LockLost):
        driver.drain(cursor, OFF)
    assert _cursor_row(configured_db) == 0
    assert _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces") == [("T1",)]


def test_a_derivation_that_leaves_the_cursor_restamps_the_row(configured_db: str) -> None:
    """A correction leaves the seq and writes a new stamp, so a unit holding the stamp read before it fails."""
    from tests.label_lineage.test_cross import _first
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, OFF)
    before = _stamp(configured_db)
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
    driver.drain(cursor, OFF)
    assert _cursor_row(configured_db) == cursor and _stamp(configured_db) > before
    with pytest.raises(db.LockLost):
        with db.transaction() as tx:
            _driver.advance_from(tx, driver.PROCESSOR_NAME, cursor, cursor, before)


def _queue_again_during(monkeypatch, dsn: str, trace: str) -> None:
    """Queue *trace* again from another connection while its derivation runs (a correction arriving meanwhile)."""
    real = driver.derive_and_persist

    def derive(tx, trace_id, *args):
        out = real(tx, trace_id, *args)
        if trace_id == trace:
            with psycopg.connect(dsn, autocommit=True) as other:
                other.execute("SELECT dg_queue_label_trace(%s)", (trace,))
        return out

    monkeypatch.setattr(driver, "derive_and_persist", derive)


def _generations(dsn: str) -> list[tuple]:
    return _q(dsn, "SELECT trace_id, generation FROM label_lineage_dirty_traces ORDER BY 1")


@pytest.mark.parametrize("arm", ["correction", "cursor"])
def test_a_trace_queued_again_while_it_is_derived_stays_queued(configured_db: str, monkeypatch, arm: str) -> None:
    """The acknowledgement deletes the generation the arm read: a newer one, queued during the derivation, stays."""
    from tests.label_lineage.test_cross import _first
    _seed_input(configured_db, _first())
    cursor = driver.drain(0, OFF) if arm == "correction" else 0
    with psycopg.connect(configured_db) as conn:
        conn.execute("SELECT dg_queue_label_trace('T1')")
    ((_, read),) = _generations(configured_db)
    _queue_again_during(monkeypatch, configured_db, "T1")
    if arm == "correction":
        driver._redrive_dirty(cursor, OFF, limit=1)
    else:
        driver._drain_ready(driver._spec(), cursor, OFF)
    ((trace_id, newer),) = _generations(configured_db)
    assert trace_id == "T1" and newer > read


def test_a_derivation_outside_a_cursor_run_queues_every_conversation_it_bears_on(configured_db: str) -> None:
    """A correction of C gives V an SSN; V sent in X1 to X3 inside its interval: each of the three is queued, in the
    derivation's transaction."""
    from tests.label_lineage.test_cross import SSN, T0, _trace
    config = _crossed()
    for n, x in enumerate(["X3", "X1", "X2"]):
        _seed_input(configured_db, _trace(x, [(x, "request", "a", "v", {"q": "lookup"}, []),
                                              (x, "response", "a", "v", {"subject": SSN}, [])],
                                          T0 + dt.timedelta(seconds=30 + 10 * n)))
    cursor = driver.drain(0, config)
    _seed_input(configured_db, _trace("C", [("c1", "request", "a", "v", {"ssn": SSN}, [("SSN", SSN)])], T0))
    with psycopg.connect(configured_db) as conn:
        conn.execute("DELETE FROM label_lineage_dirty_traces")
    driver._derive_fenced(cursor, "C", config, None)
    assert [r[0] for r in _generations(configured_db)] == ["X1", "X2", "X3"]


def test_a_cursor_row_written_while_the_lock_is_held_exits_5_naming_the_row(configured_db: str, monkeypatch,
                                                                            capsys) -> None:
    """The entry point holds its lock and the row is reset by hand between a run's stamp read and its write: the
    process exits 5 and says the row was written, not that the lock was lost."""
    from data_governance.processors.label_lineage import __main__ as entry
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    driver.drain(0, OFF)
    _seed_input(configured_db, _second())
    real = driver._fetch_batch

    def fetch(tx, cursor, limit):
        _set_cursor(configured_db, 0)
        return real(tx, cursor, limit)

    monkeypatch.setattr(driver, "_fetch_batch", fetch)
    monkeypatch.setenv("DATABASE_URL", configured_db)
    monkeypatch.setattr(entry.signal, "signal", lambda *_: None)
    monkeypatch.setattr(entry.db, "configure", lambda _dsn: None)       # the fixture's pool serves it
    monkeypatch.setattr(entry.db, "close_pool", lambda: None)
    assert entry.main() == 5
    err = capsys.readouterr().err
    assert "cursor row in processor_state was written by another worker or by hand" in err
    assert "lock lost" not in err


def _statements(monkeypatch) -> list[str]:
    """What a transaction sends to ``label_occurrences`` and ``label_sends``, by kind (an upsert with its rows)."""
    seen: list[str] = []
    kinds = (("o USING interactions", "delete departed"), ("WHERE occurrence_id = ANY", "read taken over"),
             ("SELECT holder_entity_id", "read"), ("INSERT INTO", "upsert"), ("DELETE", "delete"),
             ("SELECT DISTINCT s.trace_id", "read affected"))
    for name in ("execute", "execute_many", "fetch_one", "fetch_all"):
        real = getattr(db.Transaction, name)

        def spy(self, sql, params=None, _real=real, _name=name):
            table = next((t for t in ("label_occurrences", "label_sends") if t in sql), None)
            if table is not None:
                kind = next((k for marker, k in kinds if marker in sql), "load")
                if _name == "execute_many":
                    params = list(params)
                    kind += f" {len(params)}"
                seen.append(f"{table}: {kind}")
            return _real(self, sql, params)
        monkeypatch.setattr(db.Transaction, name, spy)
    return seen


@pytest.mark.parametrize("held", ["never", "before", "now"])
def test_what_a_derivation_sends_to_the_occurrences_and_the_sends(configured_db: str, monkeypatch, held: str) -> None:
    """T1 derived again with the switch off, never on (nothing held, before or now): one read of the trace's
    occurrences and the two deletes the correction adds. With rows from an earlier switch-on, and with the switch
    on, the read of rows taken over and the read again after the write as well."""
    from tests.label_lineage.test_cross import _first, _second
    _seed_input(configured_db, _first())
    _seed_input(configured_db, _second())
    driver.drain(0, OFF if held == "never" else _crossed())
    config = _crossed() if held == "now" else OFF
    seen = _statements(monkeypatch)
    with db.transaction() as tx:
        driver.derive_and_persist(tx, "T1", config)
    loads = ["label_occurrences: load"] * (held == "now")
    upserts = 2 if held == "now" else 0
    assert seen == ["label_occurrences: read", "label_occurrences: delete departed", *loads,
                    *(["label_occurrences: read taken over"] if held != "never" else []),
                    f"label_occurrences: upsert {upserts}", "label_occurrences: delete",
                    f"label_sends: upsert {1 if held == 'now' else 0}", "label_sends: delete",
                    *(["label_occurrences: read"] if held != "never" else []),
                    *(["label_sends: read affected"] if held == "before" else [])]
    assert _q(configured_db, "SELECT count(*) FROM label_occurrences") == [(upserts,)]
    queued = [r[0] for r in _q(configured_db, "SELECT trace_id FROM label_lineage_dirty_traces")]
    assert queued == (["T2"] if held == "before" else [])


# --- the order a cursor run takes queue rows and recompute-request rows in -------------------------------------------

def _reset(dsn: str) -> None:
    tables = [r[0] for r in _q(dsn, "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                                    "AND tablename <> 'alembic_version'")]
    with psycopg.connect(dsn) as conn:
        conn.execute("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY CASCADE")


def _derived(dsn: str) -> tuple:
    return (*_snapshot(dsn), _crossings(dsn),
            _q(dsn, "SELECT occurrence_id, trace_id, valid_from, valid_to, level FROM label_occurrences ORDER BY 1"),
            _q(dsn, "SELECT interaction_id, leg_type::text, trace_id FROM label_sends ORDER BY 1, 2"),
            _q(dsn, "SELECT trace_id FROM label_lineage_dirty_traces ORDER BY 1"),
            _q(dsn, "SELECT interaction_id, reason, base_recompute, labels_pending FROM risk_recompute_requests "
                    "ORDER BY 1"))


def _settle(dsn: str, config: driver.Config) -> tuple:
    for _ in range(8):
        driver.drain(_cursor_row(dsn), config)
        if not _q(dsn, "SELECT 1 FROM label_lineage_dirty_traces"):
            return _derived(dsn)
    raise AssertionError("the queue did not empty")


def _three_conversations(dsn: str) -> int:
    """T2 derived; T1 (its derivation bears on T2) and T5 past the cursor, one ready run."""
    from tests.label_lineage.test_cross import SSN, T0, _first, _second, _trace
    _seed_input(dsn, _second())
    cursor = driver.drain(0, _crossed())
    _seed_input(dsn, _first())
    _seed_input(dsn, _trace("T5", [("51", "request", "a", "t", {"ssn": SSN}, [("SSN", SSN)]),
                                   ("51", "response", "a", "t", {"echo": SSN}, [])], T0))
    return cursor


def _correct_by_hand(dsn: str, between=None) -> None:
    """What an interactions writer without the trace lock does in one transaction: correct interaction 2's parent
    (the trigger takes T2's queue row, then 2's request row), then the time of leg 51 (51's request row)."""
    with psycopg.connect(dsn) as conn:
        conn.execute("SET lock_timeout = '20s'")
        conn.execute("UPDATE interactions SET parent_interaction_id = '3' WHERE id = '2'")
        if between is not None:
            between()
        conn.execute("UPDATE interaction_legs SET occurred_at = occurred_at + interval '1 ms' "
                     "WHERE interaction_id = '51' AND leg_type = 'request'")


@pytest.mark.parametrize("run", range(10))
def test_a_cursor_run_and_a_writer_without_the_trace_lock_both_commit(configured_db: str, monkeypatch,
                                                                       run: int) -> None:
    """The run (T1, T5) has derived T5, whose request row 51 changed; the writer takes T2's queue row and waits until
    the run waits for it, then takes 51's request row. The run writes its request rows after its queue rows, as the
    triggers take them, so the writer commits and then the run does; once settled the rows are those of the writer's
    transaction committed first."""
    import threading

    from tests.processors.leg_ready.test_entrypoint import _wait_for
    config = _crossed()
    cursor = _three_conversations(configured_db)
    derived, go = threading.Event(), threading.Event()
    real = driver.derive_and_persist

    def derive(tx, trace_id, *rest):
        out = real(tx, trace_id, *rest)
        if trace_id == "T5":
            assert "51" in out
            derived.set()
            assert go.wait(30)
        return out

    monkeypatch.setattr(driver, "derive_and_persist", derive)
    errors: dict[str, Exception] = {}

    def work(name: str, fn) -> threading.Thread:
        def target() -> None:
            try:
                fn()
            except Exception as exc:  # noqa: BLE001 — collected and checked below
                errors[name] = exc
        thread = threading.Thread(target=target, name=name)
        thread.start()
        return thread

    waiting = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND wait_event_type = 'Lock'"
    run_ = work("run", lambda: driver._drain_ready(driver._spec(), cursor, config))
    assert derived.wait(30)
    writer = work("writer", lambda: _correct_by_hand(
        configured_db, lambda: (go.set(), _wait_for(lambda: _q(configured_db, waiting)[0][0] > 0))))
    writer.join(40)
    run_.join(40)
    assert not run_.is_alive() and not writer.is_alive()
    assert errors == {}
    monkeypatch.setattr(driver, "derive_and_persist", real)
    together = _settle(configured_db, config)
    _reset(configured_db)
    _three_conversations(configured_db)
    _correct_by_hand(configured_db)
    assert together == _settle(configured_db, config)


def test_a_cursor_run_writes_the_request_rows_one_derivation_at_a_time_writes_after_its_queue_rows(
        configured_db: str, monkeypatch) -> None:
    """One run derives T1, T2 and T5: it writes, once and sorted, the recompute requests that the three derived one
    transaction each write, after its corrections are queued (here none: T2 is derived after T1)."""
    from tests.label_lineage.test_cross import SSN, T0, _first, _second, _trace

    def seed() -> None:
        for t in (_second(), _first(), _trace("T5", [("51", "request", "a", "t", {"ssn": SSN}, [("SSN", SSN)]),
                                                     ("51", "response", "a", "t", {"echo": SSN}, [])], T0)):
            _seed_input(configured_db, t)

    def requests() -> list[tuple]:
        return _q(configured_db, "SELECT interaction_id, reason, labels_pending FROM risk_recompute_requests "
                                 "ORDER BY 1")

    config = _crossed()
    seed()
    calls: list[tuple] = []
    real_many = db.Transaction.execute_many

    def execute_many(self, sql, params_seq):
        params = list(params_seq)
        for marker in ("dg_queue_label_trace", "risk_recompute_requests"):
            if marker in sql:
                calls.append((marker, [p[0] for p in params]))
        return real_many(self, sql, params)

    with monkeypatch.context() as m:
        m.setattr(db.Transaction, "execute_many", execute_many)
        driver._drain_ready(driver._spec(), 0, config)
    in_one_run = requests()
    assert calls == [("dg_queue_label_trace", []), ("risk_recompute_requests", ["2", "3", "51"])]
    _reset(configured_db)
    seed()
    for trace_id in ("T1", "T2", "T5"):
        driver._derive_fenced(0, trace_id, config, None)
    assert requests() == in_one_run
