"""Tests for the interaction risk engine's orchestration/write path (issue #101).

``data_governance.risk.engine.compute`` ties the pieces together: gather
evidence -> decide whether OPA needs a fresh call (comparing the evidence
fingerprint against the interaction's latest stored policy decision) ->
aggregate -> write a new ``interaction_risk_records`` version only when the
computed record actually differs from the latest stored one (FR-DAS-014
idempotency), never mutating a prior version (FR-DAS-013/032 immutability).

Real DB via ``configured_db``. The injected OPA client is a tiny fake (not
``httpx.MockTransport`` — that seam belongs to ``opa.py``'s own tests; here
we only need to prove *how many times* and *with what* ``compute.py`` calls
whatever :class:`OpaClient`-shaped object it is given).
"""

from __future__ import annotations

import dataclasses
import json
import threading

import psycopg
import pytest

from data_governance import db
from data_governance import retrieval
from sentry.classification.verdict import Verdict
from sentry.data_rules import labels, opa_input as oi
from data_governance.risk.engine import compute
from data_governance.risk.engine.evidence import Evidence
from data_governance.risk.engine.compute import (
    compute_interaction_risk,
    prepare_interaction_risk,
)
from sentry.data_rules.opa import OpaDecision
from tests.risk.engine.interleave import read_between_write_and_commit

_TID = "trace-cx-1"
_IX_ID = "ix-cx-1"
_ENT_A = "ent-cx-a"
_ENT_B = "ent-cx-b"


class _FakeOpaClient:
    """Records every call; returns queued decisions in order (or the last
    one repeated if the queue is exhausted)."""

    def __init__(self, decisions: list[OpaDecision]):
        self._decisions = decisions
        self.calls: list[dict] = []

    def evaluate(self, **kwargs) -> OpaDecision:
        self.calls.append(kwargs)
        index = min(len(self.calls) - 1, len(self._decisions) - 1)
        return self._decisions[index]


def _decision(**overrides) -> OpaDecision:
    defaults = dict(
        risk_level="low",
        enforcement_type=None,
        allowed_actions=[],
        explanation=None,
        triggered_rules=[],
        confidence=0.5,
        policy_version="1",
    )
    defaults.update(overrides)
    return OpaDecision(**defaults)


def _insert_interaction(conn: psycopg.Connection, *, interaction_id: str = _IX_ID) -> None:
    conn.execute(
        "INSERT INTO interactions (id, trace_id, caller_entity_id, "
        "callee_entity_id, summary) "
        "VALUES (%s, %s, %s, %s, 'did a thing')",
        (interaction_id, _TID, _ENT_A, _ENT_B),
    )


def _insert_leg(
    conn: psycopg.Connection,
    *,
    interaction_id: str = _IX_ID,
    leg_type: str,
    payload_hash: str | None,
) -> None:
    conn.execute(
        "INSERT INTO interaction_legs (interaction_id, leg_type, occurred_at, "
        "payload_hash, error) VALUES (%s, %s, '2026-01-01T00:00:00Z', %s, false)",
        (interaction_id, leg_type, payload_hash),
    )


@pytest.fixture()
def seeded(configured_db: str) -> str:
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn)
        _insert_leg(conn, leg_type="request", payload_hash=None)
        conn.commit()
    return configured_db


def _latest_risk_row(dsn: str, interaction_id: str = _IX_ID) -> tuple | None:
    with psycopg.connect(dsn) as conn:
        return conn.execute(
            "SELECT version, risk_level, legs_evidenced, policy_event_count "
            "FROM interaction_risk_records WHERE interaction_id = %s "
            "ORDER BY version DESC LIMIT 1",
            (interaction_id,),
        ).fetchone()


def _all_risk_versions(dsn: str, interaction_id: str = _IX_ID) -> list[int]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT version FROM interaction_risk_records "
            "WHERE interaction_id = %s ORDER BY version",
            (interaction_id,),
        ).fetchall()
    return [r[0] for r in rows]


def _policy_decision_versions(dsn: str, interaction_id: str = _IX_ID) -> list[int]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT version FROM interaction_policy_decisions "
            "WHERE interaction_id = %s ORDER BY version",
            (interaction_id,),
        ).fetchall()
    return [r[0] for r in rows]


# --- first compute -------------------------------------------------------------


def test_first_compute_writes_version_1(seeded: str):
    opa = _FakeOpaClient([_decision(risk_level="high", triggered_rules=["DG-001"])])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    row = _latest_risk_row(seeded)
    assert row is not None
    version, risk_level, legs_evidenced, policy_event_count = row
    assert version == 1
    assert risk_level == "high"
    assert legs_evidenced == ["request"]
    assert policy_event_count == 1
    assert len(opa.calls) == 1


def test_request_only_record_has_no_response_in_legs_evidenced(seeded: str):
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    _, _, legs_evidenced, _ = _latest_risk_row(seeded)
    assert legs_evidenced == ["request"]


def test_no_is_complete_equivalent_field_is_ever_written(seeded: str):
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    with psycopg.connect(seeded) as conn:
        cols = [
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'interaction_risk_records'"
            ).fetchall()
        ]
    assert not any("complete" in c for c in cols)


# --- idempotency (FR-DAS-014) --------------------------------------------------


def test_unchanged_evidence_writes_nothing(seeded: str):
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert _all_risk_versions(seeded) == [1]

    # Recompute with no evidence change and the same OPA client (which would
    # return the same decision again if called) — must be a true no-op.
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert _all_risk_versions(seeded) == [1]


def test_unchanged_evidence_does_not_call_opa_again(seeded: str):
    """The cached policy decision (matching evidence_fingerprint) is reused —
    no second OPA call — on a recompute with no evidence change."""
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert len(opa.calls) == 1

    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert len(opa.calls) == 1
    assert _policy_decision_versions(seeded) == [1]


def test_cached_fingerprints_hide_text_and_refresh_on_detected_and_inherited_changes(seeded: str):
    detected = "REVIEW_SYNTHETIC_DETECTED_VALUE"
    inherited = "REVIEW_SYNTHETIC_INHERITED_VALUE"
    finding = {"entity_type": "SSN", "text": detected, "sensitivity_level": "RESTRICTED"}
    verdict = Verdict(sensitivity_level="RESTRICTED", regulatory_tags=["PII"],
                      contains_identity_bundle=False, is_personalized=False,
                      primary_domain=None, findings=[finding], model_version=1)
    edge = labels.InheritedEdge(trace_id=_TID, entity_type="SSN", regulatory_tags=("PII",),
                                sensitivity_level="RESTRICTED", match_kind="whole",
                                matched_text=inherited)
    evidence = Evidence(
        interaction_id=_IX_ID, trace_id=_TID, caller_entity_id=_ENT_A, callee_entity_id=_ENT_B,
        legs=[oi.LegEvidence("request", "same-payload")], span_ids=[],
        classifications={"request": verdict},
        inherited=labels.Inherited(mode="on", by_leg={"request": [edge]}),
    )
    changed_detected = dataclasses.replace(evidence, classifications={"request": dataclasses.replace(
        verdict, findings=[{**finding, "text": detected + "_CHANGED"}],
    )})
    changed_inherited = dataclasses.replace(changed_detected, inherited=labels.Inherited(
        mode="on", by_leg={"request": [dataclasses.replace(edge, matched_text=inherited + "_CHANGED")]},
    ))
    opa = _FakeOpaClient([_decision()])
    for current in (evidence, evidence, changed_detected, changed_detected,
                    changed_inherited, changed_inherited):
        compute._get_or_refresh_decision(interaction_id=_IX_ID, opa_client=opa, evidence=current)
    with psycopg.connect(seeded) as conn:
        stored = conn.execute("SELECT evidence_fingerprint FROM interaction_policy_decisions "
                              "WHERE interaction_id = %s ORDER BY version", (_IX_ID,)).fetchall()
    assert all(detected not in value and inherited not in value for (value,) in stored)
    assert all(len(value) == 64 for (value,) in stored)
    assert len(stored) == len(opa.calls) == 3
    assert _policy_decision_versions(seeded) == [1, 2, 3]
    # Hash the complete input, rather than dropping policy-relevant text.
    first_input = json.dumps(opa.calls[0]["opa_input"])
    assert detected in first_input and inherited in first_input


def test_corrected_endpoint_replaces_a_cached_decision_with_unchanged_payloads(seeded: str):
    opa = _FakeOpaClient([_decision(risk_level="low"), _decision(risk_level="high")])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert retrieval.get_interaction_risk(_IX_ID).risk_level == "low"

    with psycopg.connect(seeded) as conn:
        conn.execute("UPDATE interactions SET callee_entity_id = 'corrected-tool' WHERE id = %s", (_IX_ID,))

    compute_interaction_risk(_IX_ID, opa_client=opa)
    current = retrieval.get_interaction_risk(_IX_ID)
    assert current.risk_level == "high"
    assert current.callee_entity_id == "corrected-tool"


def test_same_decision_updates_corrected_parent_and_endpoints(seeded: str):
    opa = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    with psycopg.connect(seeded) as conn:
        _insert_interaction(conn, interaction_id="corrected-parent")
        conn.execute(
            "UPDATE interactions SET parent_interaction_id = 'corrected-parent', "
            "caller_entity_id = 'corrected-caller', callee_entity_id = 'corrected-callee' "
            "WHERE id = %s",
            (_IX_ID,),
        )

    compute_interaction_risk(_IX_ID, opa_client=opa)
    current = retrieval.get_interaction_risk(_IX_ID)
    assert current.version == 2
    assert current.risk_level == "low"
    assert current.parent_interaction_id == "corrected-parent"
    assert current.caller_entity_id == "corrected-caller"
    assert current.callee_entity_id == "corrected-callee"


# --- new evidence -> new version (AC-DAS-004 at engine level) -----------------


def test_attaching_response_leg_writes_version_2(seeded: str):
    opa = _FakeOpaClient([_decision(risk_level="low"), _decision(risk_level="high")])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert _all_risk_versions(seeded) == [1]

    with psycopg.connect(seeded) as conn:
        _insert_leg(conn, leg_type="response", payload_hash="resphash")
        conn.commit()

    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert _all_risk_versions(seeded) == [1, 2]

    row = _latest_risk_row(seeded)
    version, risk_level, legs_evidenced, _ = row
    assert version == 2
    assert risk_level == "high"
    assert legs_evidenced == ["request", "response"]
    assert len(opa.calls) == 2


def test_new_evidence_calls_opa_and_inserts_new_decision_version(seeded: str):
    opa = _FakeOpaClient([_decision(risk_level="low"), _decision(risk_level="high")])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    with psycopg.connect(seeded) as conn:
        _insert_leg(conn, leg_type="response", payload_hash="resphash")
        conn.commit()

    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert _policy_decision_versions(seeded) == [1, 2]


def test_version_monotonically_increases(seeded: str):
    """Each real evidence change (leg attached, then that leg's payload
    classified) versions forward: 1 -> 2 -> 3, never skipping or reusing a
    version number."""
    opa = _FakeOpaClient(
        [_decision(risk_level="low"), _decision(risk_level="medium"), _decision(risk_level="high")]
    )
    compute_interaction_risk(_IX_ID, opa_client=opa)

    with psycopg.connect(seeded) as conn:
        _insert_leg(conn, leg_type="response", payload_hash="resphash")
        conn.commit()
    compute_interaction_risk(_IX_ID, opa_client=opa)

    with psycopg.connect(seeded) as conn:
        conn.execute(
            "INSERT INTO payload_classifications (content_hash, "
            "sensitivity_level, model_version) VALUES ('resphash', 'RESTRICTED', 1)"
        )
        conn.commit()
    compute_interaction_risk(_IX_ID, opa_client=opa)

    assert _all_risk_versions(seeded) == [1, 2, 3]


# --- NOTIFY trigger -------------------------------------------------------------


def test_notify_fires_on_insert_not_on_skipped_write(seeded: str):
    with psycopg.connect(seeded, autocommit=True) as listen_conn:
        listen_conn.execute("LISTEN dg_interaction_risk_written")

        opa = _FakeOpaClient([_decision()])
        compute_interaction_risk(_IX_ID, opa_client=opa)

        notifications = list(listen_conn.notifies(timeout=2, stop_after=1))
        assert len(notifications) == 1

        # Unchanged evidence -> no write -> no notification.
        compute_interaction_risk(_IX_ID, opa_client=opa)
        notifications = list(listen_conn.notifies(timeout=0.5))
        assert notifications == []


# --- concurrent recomputes of one interaction (writers are serialized) ---------


class _RacingOpaClient(_FakeOpaClient):
    """A fake that makes every racer wait for the others inside ``evaluate``
    — i.e. after all of them missed the decision cache — so each one goes
    on to insert a decision of its own."""

    def __init__(self, decisions: list[OpaDecision], barrier: threading.Barrier):
        super().__init__(decisions)
        self._barrier = barrier

    def evaluate(self, **kwargs) -> OpaDecision:
        self._barrier.wait(timeout=20)
        return super().evaluate(**kwargs)


def _race(*targets) -> list[BaseException]:
    errors: list[BaseException] = []

    def _run(target) -> None:
        try:
            target()
        except BaseException as exc:  # noqa: BLE001 - surfaced to the caller
            errors.append(exc)

    threads = [threading.Thread(target=_run, args=(t,)) for t in targets]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    return errors


def test_racing_computes_write_one_decision_and_one_record(seeded: str):
    """Two concurrent ``compute_interaction_risk(_IX_ID, ...)`` calls both
    miss the decision cache and both call OPA (the barrier holds them there
    until both have). Serialized on the interaction lock, the second to
    insert finds the first one's decision under the same evidence
    fingerprint and reuses it, and the second record write finds an
    identical record and writes nothing. Final state: no exception, one
    decision version, one record version."""
    barrier = threading.Barrier(2)
    # One fake per thread: `_FakeOpaClient` isn't thread-safe, and both
    # racing computes produce the identical decision anyway.
    clients = [_RacingOpaClient([_decision(risk_level="high")], barrier) for _ in range(2)]

    errors = _race(
        *(lambda c=c: compute_interaction_risk(_IX_ID, opa_client=c) for c in clients)
    )

    assert errors == []
    assert [len(c.calls) for c in clients] == [1, 1], "both racers reached OPA"
    assert _policy_decision_versions(seeded) == [1]
    assert _all_risk_versions(seeded) == [1]
    row = _latest_risk_row(seeded)
    assert row is not None
    assert row[1] == "high"


def test_racing_prepares_and_writes_on_the_split_path(seeded: str):
    """The same race on the SPLIT path the leg-ready consumer runs (issue
    #158): two concurrent ``prepare_interaction_risk`` calls, then BOTH
    returned write halves run concurrently, each in its own transaction —
    as two deliveries of legs of one interaction would. Nothing escapes
    toward the observer, and each table holds exactly one version."""
    barrier = threading.Barrier(2)
    clients = [_RacingOpaClient([_decision(risk_level="high")], barrier) for _ in range(2)]
    closures: list = []

    errors = _race(
        *(
            lambda c=c: closures.append(prepare_interaction_risk(_IX_ID, opa_client=c))
            for c in clients
        )
    )
    assert errors == []
    assert len(closures) == 2
    assert _policy_decision_versions(seeded) == [1]

    write_barrier = threading.Barrier(2)

    def _deliver(write) -> None:
        write_barrier.wait(timeout=20)
        with db.transaction() as tx:
            write(tx)

    errors = _race(*(lambda w=w: _deliver(w) for w in closures))
    assert errors == []
    assert _all_risk_versions(seeded) == [1]


def test_a_record_read_before_the_other_writer_commits_writes_nothing(
    seeded: str, monkeypatch
):
    """The schedule no retry can repair, because nothing fails: the second
    writer reads the latest record while the first has inserted but not
    committed (it sees nothing), then inserts after the commit — and its
    in-statement ``MAX(version) + 1`` lands a silent, identical version 2.
    The interaction lock makes that schedule impossible: the second writer
    cannot read until the first commits, then finds the identical record."""
    opa = _FakeOpaClient([_decision(risk_level="high", triggered_rules=["DG-001"])])
    first = prepare_interaction_risk(_IX_ID, opa_client=opa)
    second = prepare_interaction_risk(_IX_ID, opa_client=opa)
    assert len(opa.calls) == 1, "the second prepare reuses the cached decision"

    errors = read_between_write_and_commit(
        first,
        second,
        read_marker="FROM interaction_risk_records WHERE interaction_id = %s",
        monkeypatch=monkeypatch,
    )

    assert errors == []
    assert _all_risk_versions(seeded) == [1]


# --- corner cases ---------------------------------------------------------------


def test_zero_legs_still_computes_a_record(configured_db: str):
    with psycopg.connect(configured_db) as conn:
        _insert_interaction(conn)
        conn.commit()

    opa = _FakeOpaClient([_decision(risk_level="none")])
    compute_interaction_risk(_IX_ID, opa_client=opa)

    row = _latest_risk_row(configured_db)
    version, risk_level, legs_evidenced, _ = row
    assert version == 1
    assert risk_level == "none"
    assert legs_evidenced == []


# --- the compiled bundle's fallback rule (#173/#176) ---------------------------
#
# When no catalog rule fires, the compiled Rego's default decision reports
# triggered_rules == ["0000"] (rego.FALLBACK_RULE_ID). That sentinel means
# "nothing fired" and must not be stored as a fired rule on the risk record —
# metrics unnest triggered_rule_ids to count rules fired, and alerts name
# rules from it. The decision cache keeps OPA's answer verbatim.


def _rule_columns(dsn: str, interaction_id: str = _IX_ID) -> tuple[list[str], list[str]]:
    with psycopg.connect(dsn) as conn:
        (record_rules,) = conn.execute(
            "SELECT triggered_rule_ids FROM interaction_risk_records "
            "WHERE interaction_id = %s ORDER BY version DESC LIMIT 1",
            (interaction_id,),
        ).fetchone()
        (cached_rules,) = conn.execute(
            "SELECT triggered_rules FROM interaction_policy_decisions "
            "WHERE interaction_id = %s ORDER BY version DESC LIMIT 1",
            (interaction_id,),
        ).fetchone()
    return list(record_rules), list(cached_rules)


def test_fallback_rule_id_is_not_stored_as_a_fired_rule(seeded: str):
    from sentry.data_rules.rego import FALLBACK_RULE_ID

    opa = _FakeOpaClient(
        [_decision(risk_level="none", enforcement_type="allow",
                   triggered_rules=[FALLBACK_RULE_ID])]
    )
    compute_interaction_risk(_IX_ID, opa_client=opa)

    record_rules, cached_rules = _rule_columns(seeded)
    assert record_rules == [], "the fallback sentinel is not a catalog rule"
    assert cached_rules == [FALLBACK_RULE_ID], "the decision cache keeps OPA's raw answer"
    *_, policy_event_count = _latest_risk_row(seeded)
    assert policy_event_count == 0, "a fallback-only decision is not a policy event"


def test_real_rule_ids_are_stored_verbatim(seeded: str):
    opa = _FakeOpaClient(
        [_decision(risk_level="critical", triggered_rules=["DG-002", "DG-001"])]
    )
    compute_interaction_risk(_IX_ID, opa_client=opa)

    record_rules, _cached = _rule_columns(seeded)
    assert sorted(record_rules) == ["DG-001", "DG-002"]
    *_, policy_event_count = _latest_risk_row(seeded)
    assert policy_event_count == 1, "one evaluation, not one per fired rule"


# --- the sentences that decided (#419's review, P2b) ----------------------------


def _sentences(dsn: str, table: str, interaction_id: str = _IX_ID) -> list[dict]:
    with psycopg.connect(dsn) as conn:
        return [r[0] for r in conn.execute(
            f"SELECT rule_sentences FROM {table} WHERE interaction_id = %s ORDER BY version", (interaction_id,)
        ).fetchall()]


def test_the_sentences_opa_stated_are_stored_with_the_decision_and_the_record(seeded: str):
    """OPA's rule_explanations for the fired rules are kept with the decision and the record; a cached decision
    reused for unchanged evidence keeps its own, so a verdict quotes the words that decided."""
    said = {"org/R1": "Email addresses must never be posted to GitHub.", "org/R9": "a rule that did not fire"}
    opa = _FakeOpaClient([_decision(risk_level="high", enforcement_type="block",
                                    triggered_rules=["org/R1", "DG-001"], rule_explanations=said)])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    kept = {"org/R1": said["org/R1"]}
    assert _sentences(seeded, "interaction_policy_decisions") == [kept]
    assert _sentences(seeded, "interaction_risk_records") == [kept]

    write = prepare_interaction_risk(_IX_ID, opa_client=_FakeOpaClient([_decision()]))  # the cache answers
    with db.transaction() as tx:
        write(tx)
    assert _sentences(seeded, "interaction_risk_records") == [kept]
    (view,) = retrieval.get_request_risk([_IX_ID]).values()
    assert view.rule_sentences == kept


# --- each fired rule's origin (#420 review 3, 12) -----------------------------------


def _origins(dsn: str, table: str, interaction_id: str = _IX_ID) -> list:
    with psycopg.connect(dsn) as conn:
        return [r[0] for r in conn.execute(
            f"SELECT rule_origins FROM {table} WHERE interaction_id = %s ORDER BY version", (interaction_id,)
        ).fetchall()]


def test_the_origins_opa_stated_are_stored_with_the_decision_and_the_record(seeded: str):
    origins = {"org/legacy": "operator", "R1": "written", "org/R9": "written"}
    opa = _FakeOpaClient([_decision(risk_level="high", enforcement_type="mask",
                                    triggered_rules=["org/legacy", "R1"], rule_origins=origins)])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    kept = {"org/legacy": "operator", "R1": "written"}
    assert _origins(seeded, "interaction_policy_decisions") == [kept]
    assert _origins(seeded, "interaction_risk_records") == [kept]
    (view,) = retrieval.get_request_risk([_IX_ID]).values()
    assert view.rule_origins == kept


def test_a_decision_cached_before_the_origins_were_recorded_is_asked_again(seeded: str):
    """A cached decision from before migration 0036 (rule_origins NULL) would count a written rule's mask as an
    operator's: it is not reused, OPA is asked again once, and the new decision records the origins."""
    compute_interaction_risk(_IX_ID, opa_client=_FakeOpaClient([_decision(enforcement_type="mask",
                                                                          triggered_rules=["org/R1"])]))
    with psycopg.connect(seeded) as conn:
        conn.execute("UPDATE interaction_policy_decisions SET rule_origins = NULL WHERE interaction_id = %s",
                     (_IX_ID,))
        conn.commit()
    opa = _FakeOpaClient([_decision(enforcement_type="mask", triggered_rules=["org/R1"],
                                    rule_origins={"org/R1": "written"})])
    compute_interaction_risk(_IX_ID, opa_client=opa)
    assert len(opa.calls) == 1
    assert _origins(seeded, "interaction_policy_decisions")[-1] == {"org/R1": "written"}
    again = _FakeOpaClient([_decision()])
    compute_interaction_risk(_IX_ID, opa_client=again)
    assert again.calls == []  # a decision with its origins recorded is reused
