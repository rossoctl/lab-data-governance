"""Every reviewed scenario's probes, through dg's write path and a real OPA (issue #394).

No LLM: each scenario's ``expected_rules`` are written as the split would write them
(for its scope, the organisation or one agent) through dg's own write path
(:func:`data_governance.risk.rules.written.write`: checked, composed with dg's
catalogue, compiled, published to OPA on dg's settings and stored in dg's Postgres,
on sentry's store, s-and-p-team/sentry#13). Each probe's ``opa_input`` is then
decided by OPA with dg's decision path. dg's decision must be the probe's
``expected.dg`` (its outcome, and the rules that fired), and the caller's rule
applied to it, with the sentences as dg's verdict service quotes them (the ones OPA
stated when it decided, :func:`written.quoted`), its ``expected.caller``. Only the scenario's rules are
in force: no shipped catalogue rule, no other scenario's.

sentry runs the same scenarios against its own compiler and OPA
(``tests/data_rules/test_policy_text_scenarios.py``); this is the same check through
dg's pipeline.
"""

from __future__ import annotations

import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from sentry.data_rules import policy_text
from sentry.data_rules.opa import OpaClient
from sentry.data_rules.rego import FALLBACK_RULE_ID

from data_governance import db
from data_governance.risk import config
from data_governance.risk.rules import written

pytestmark = pytest.mark.opa

FIXTURE = policy_text.load_fixture(Path(__file__).parent / "fixtures" / "policy_text" / "scenarios.json")
SCENARIOS = FIXTURE["scenarios"]


@pytest.fixture(scope="module")
def scenario_db(_admin_dsn: str) -> Iterator[str]:
    """One migrated database for every scenario (each clears the written rules)."""
    name = f"t_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(_admin_dsn, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    dsn = f"{_admin_dsn.rpartition('/')[0]}/{name}"
    result = subprocess.run([sys.executable, "-m", "data_governance.db.migrate"],
                            env={"DATABASE_URL": dsn, "PATH": "/usr/bin:/bin"},
                            check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    try:
        yield dsn
    finally:
        db.close_pool()
        with psycopg.connect(_admin_dsn, autocommit=True) as conn:
            conn.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                         "WHERE datname = %s AND pid <> pg_backend_pid()", (name,))
            conn.execute(f'DROP DATABASE IF EXISTS "{name}"')


@pytest.fixture()
def dg(scenario_db: str, opa_client, opa_base_url: str, monkeypatch) -> Iterator[None]:
    """dg's pool on the scenarios' database with no rule written, and dg's OPA
    setting on the test's OPA."""
    db.close_pool()
    db.configure(scenario_db)
    with db.transaction() as tx:
        tx.execute("DELETE FROM written_rules")
    monkeypatch.setattr(config, "OPA_BASE_URL", opa_base_url)
    try:
        yield
    finally:
        db.close_pool()


def _write(scenario) -> None:
    """The scenario's expected rules as its scope's write, through dg's write path;
    for an agent's scenario an empty organisation write first, so the shipped
    catalogue is not in force."""
    body = {"policy": {"name": "Security policy", "version": f"scenario-{scenario['id']}"},
            "scope": scenario["scope"], "writer": "fixture", "rules": scenario["expected_rules"],
            "unclear": scenario["expected_unclear"]}
    if scenario["scope"]["kind"] == "organisation":
        written.write(body, scope_kind="organisation")
        return
    agent = scenario["scope"]["processing_agents"][0]
    written.write({**body, "scope": {"kind": "organisation"}, "rules": [], "unclear": []},
                  scope_kind="organisation")
    written.write(body, scope_kind="agent", agent_name=agent)


def _local(rule_key: str) -> str:
    return rule_key.rsplit("/", 1)[-1]


def _opa(opa_client) -> OpaClient:
    return OpaClient(http_client=opa_client, decision_path=config.OPA_DECISION_PATH, max_retries=0)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: f"s{s['id']:02d}")
def test_every_probe_gets_its_expected_outcome(dg, opa_client, scenario):
    _write(scenario)
    opa = _opa(opa_client)

    failures = []
    for n, probe in enumerate(scenario["probes"]):
        decision = opa.evaluate(interaction_id=f"s{scenario['id']}-{n}", opa_input=probe["opa_input"])
        fired = sorted(_local(k) for k in decision.triggered_rules if k != FALLBACK_RULE_ID)
        got_dg = {"enforcement_type": decision.enforcement_type, "triggered_rules": fired}
        caller = policy_text.caller_verdict(decision.enforcement_type, written.quoted(decision.triggered_rules,
                                                                                    decision.rule_explanations))
        if got_dg != probe["expected"]["dg"] or caller != probe["expected"]["caller"]:
            failures.append(f"probe {n} ({probe['says']}): dg {got_dg}, caller {caller}; expected {probe['expected']}")
    assert not failures, "\n".join(failures)


def test_there_are_46_scenarios():
    assert len(SCENARIOS) == 46


def test_a_refusal_quotes_the_sentence_in_dgs_own_explanation(dg, opa_client):
    scenario = next(s for s in SCENARIOS if s["id"] == 11)
    _write(scenario)
    decision = _opa(opa_client).evaluate(interaction_id="s11", opa_input=scenario["probes"][0]["opa_input"])
    assert decision.enforcement_type == "mask"
    assert decision.explanation == scenario["text"]
