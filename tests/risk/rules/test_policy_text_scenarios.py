"""Every reviewed scenario's probes, through dg's write path and a real OPA (issue #394).

No LLM: each scenario's ``expected_rules`` are written as the split would write them
(for its scope, the organisation or one agent) through dg's public write endpoint
(``PUT /risk/rules/written/organisation`` or ``/agents/{namespace}/{name}``, with a
writer's token: the HTTP boundary's agent names, ``namespace/name``, and its checks,
then :func:`data_governance.risk.rules.written.write`: checked, composed with dg's
catalogue, compiled, published to OPA on dg's settings and stored in dg's Postgres,
on sentry's store, s-and-p-team/sentry#13). A scenario sentry's checker passes is so
one dg accepts (#419's re-review). Each probe's ``opa_input`` is then
decided by OPA with dg's decision path. dg's decision must be the probe's
``expected.dg`` (its outcome, and the rules that fired), and the caller's rule
applied to it, with the sentences as dg's verdict service quotes them (the ones OPA
stated when it decided, :func:`written.quoted`), its ``expected.caller``. Only the scenario's rules are
in force: no shipped catalogue rule, no other scenario's.

sentry runs the same scenarios against its own compiler and OPA
(``tests/data_rules/test_policy_text_scenarios.py``); this is the same check through
dg's pipeline, from the same fixture: the one the pinned sentry ships
(``sentry.data_rules.policy_text.load_scenarios()``, ``sentry/data/policy_text/scenarios.json``;
#433 review, 7), so the two suites can never drift (agents as dg stores them, ``team1:<agent>``;
:func:`_http_body` puts them in the HTTP form). Every scenario's expected output is a write dg's endpoint takes (each ``_put`` asserts
its 200), and one sentry's checker passes, which holds an output to the write's check first.
"""

from __future__ import annotations

import subprocess
import sys
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from sentry.data_rules import policy_text
from starlette.testclient import TestClient
from sentry.data_rules.opa import OpaClient
from sentry.data_rules.rego import FALLBACK_RULE_ID

from data_governance import db
from data_governance.api import build_app
from data_governance.risk import config
from data_governance.risk.rules import written

pytestmark = pytest.mark.opa

FIXTURE = policy_text.load_scenarios()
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
def dg(scenario_db: str, opa_client, opa_base_url: str, monkeypatch, writer_tokens) -> Iterator[TestClient]:
    """dg's pool on the scenarios' database with no rule written, dg's OPA setting on the
    test's OPA, and dg's API with written policies on, as the writer ``fixture``."""
    db.close_pool()
    db.configure(scenario_db)
    with db.transaction() as tx:
        tx.execute("DELETE FROM written_rules")
    monkeypatch.setattr(config, "OPA_BASE_URL", opa_base_url)
    monkeypatch.setattr(config, "WRITTEN_POLICIES", True)
    try:
        yield TestClient(build_app(publish_written_rules=False), headers=writer_tokens("fixture"))
    finally:
        db.close_pool()


def _put(client: TestClient, path: str, body: dict) -> None:
    response = client.put(path, json=body)
    assert response.status_code == 200, f"{path}: {response.status_code} {response.text}"


def _http_body(scenario) -> dict:
    """The scenario's expected output, unchanged, as a write to dg's endpoint (#420 review 4, 8): the fixture
    names each agent as sentry's split does and dg stores it, ``team1:<agent>``, and the endpoint takes that form
    as it is. No conversion stands between sentry's output and dg's write."""
    return {"policy": {"name": "Security policy", "version": f"scenario-{scenario['id']}"},
            "scope": scenario["scope"], "writer": "fixture", "rules": scenario["expected_rules"],
            "unclear": scenario["expected_unclear"]}


def _write(client: TestClient, scenario) -> None:
    """The scenario's expected rules as its scope's write, through dg's public write
    endpoint (sentry's output as it is, :func:`_http_body`; an agent's path names it as the
    scope does, ``team1:<agent>``); for an agent's scenario an empty organisation write first,
    so the shipped catalogue is not in force."""
    body = _http_body(scenario)
    if scenario["scope"]["kind"] == "organisation":
        _put(client, "/risk/rules/written/organisation", body)
        return
    agent = body["scope"]["processing_agents"][0]  # namespace:name, sentry's, as the endpoint takes it
    _put(client, "/risk/rules/written/organisation",
         {**body, "scope": {"kind": "organisation"}, "rules": [], "unclear": []})
    _put(client, f"/risk/rules/written/agents/{agent}", body)


def _local(rule_key: str) -> str:
    return rule_key.rsplit("/", 1)[-1]


def _opa(opa_client) -> OpaClient:
    return OpaClient(http_client=opa_client, decision_path=config.OPA_DECISION_PATH, max_retries=0)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: f"s{s['id']:02d}")
def test_every_probe_gets_its_expected_outcome(dg, opa_client, scenario):
    _write(dg, scenario)
    opa = _opa(opa_client)

    failures = []
    for n, probe in enumerate(scenario["probes"]):
        decision = opa.evaluate(interaction_id=f"s{scenario['id']}-{n}", opa_input=probe["opa_input"])
        fired = sorted(_local(k) for k in decision.triggered_rules if k != FALLBACK_RULE_ID)
        got_dg = {"enforcement_type": decision.enforcement_type, "triggered_rules": fired}
        caller = policy_text.caller_verdict(decision.enforcement_type, written.quoted(
            decision.triggered_rules, decision.rule_explanations, decision.rule_origins))
        if got_dg != probe["expected"]["dg"] or caller != probe["expected"]["caller"]:
            failures.append(f"probe {n} ({probe['says']}): dg {got_dg}, caller {caller}; expected {probe['expected']}")
    assert not failures, "\n".join(failures)


def test_there_are_46_scenarios():
    assert len(SCENARIOS) == 46


def test_every_expected_output_passes_sentry_s_checker():
    """The outputs the endpoint takes above are ones sentry's checker passes: the checker and dg's boundary agree."""
    outputs = {s["id"]: {"scope": s["scope"], "rules": s["expected_rules"], "unclear": s["expected_unclear"]}
               for s in SCENARIOS}
    failed = {sid: r.problems for sid, r in policy_text.check_all(FIXTURE, outputs).items() if not r.ok}
    assert not failed, failed


@pytest.mark.parametrize("sid, field", [(36, "rules"), (1, "unclear")])
def test_a_null_field_fails_the_checker_as_the_endpoint_refuses_it(dg, sid, field):
    """#420 review 4, 9: scenario 36 with ``rules: null`` and scenario 1 with ``unclear: null`` fail sentry's
    checker, and dg's write endpoint refuses both: the checker validates the types it received."""
    scenario = next(s for s in SCENARIOS if s["id"] == sid)
    output = {"scope": scenario["scope"], "rules": scenario["expected_rules"], "unclear": scenario["expected_unclear"]}
    assert policy_text.check_output(scenario, output).ok
    assert not policy_text.check_output(scenario, {**output, field: None}).ok
    body = {**_http_body(scenario), field: None}
    path = "/risk/rules/written/organisation" if scenario["scope"]["kind"] == "organisation" else (
        f"/risk/rules/written/agents/{scenario['scope']['processing_agents'][0]}")
    assert dg.put(path, json=body).status_code == 422


def test_every_agent_the_scenarios_name_is_a_workload_identity():
    """#419's re-review: scenarios 37, 39 and 40 named bare agents the endpoint refuses."""
    from data_governance.risk.rules import agents

    for scenario in SCENARIOS:
        body = _http_body(scenario)
        stored, errors = agents.stored_body(body)
        assert not errors, (scenario["id"], errors)
        # sentry's form is the stored form: the fixture's own names come back unchanged.
        assert stored["scope"] == scenario["scope"] and stored["rules"] == scenario["expected_rules"], scenario["id"]


def test_the_scenarios_are_the_pinned_sentrys_own():
    """#433 review, 7: dg reads the scenarios from the pinned sentry package and keeps no copy that could drift."""
    from pathlib import Path

    assert FIXTURE == policy_text.load_scenarios() and len(SCENARIOS) == 46
    assert not list(Path(__file__).parents[2].rglob("scenarios.json")), "a copy of sentry's scenarios in dg's tests"


def test_the_fixture_names_each_agent_as_dg_stores_it():
    """#420 review 3, 11: one fixture with sentry's, the one the pinned sentry ships (#433 review, 7). Every agent is
    ``team1:<agent>``, so sentry's checker and split read the names dg stores, and dg's endpoint takes them as
    they are (#420 review 4, 8)."""
    named = set(FIXTURE["environment"]["agents"])
    for scenario in SCENARIOS:
        named |= set(scenario["scope"].get("processing_agents") or [])
    assert named == {"team1:qa-signoff", "team1:issue-workbench", "team1:support-bot"}


def test_a_refusal_quotes_the_sentence_in_dgs_own_explanation(dg, opa_client):
    scenario = next(s for s in SCENARIOS if s["id"] == 11)
    _write(dg, scenario)
    decision = _opa(opa_client).evaluate(interaction_id="s11", opa_input=scenario["probes"][0]["opa_input"])
    assert decision.enforcement_type == "mask"
    assert decision.explanation == scenario["text"]
