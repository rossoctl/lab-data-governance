"""An outbound call's validated principal is its parent inbound request's (#419's review, P1e).

The sidecar wire contract puts the validated principal (``lineage.principal.sub`` and
``.roles``) on the inbound request only. An outbound call (the agent sending a payload
to GitHub) takes the principal recorded on the inbound request it was made under: in
the same trace, by the same pod's sidecar, part of its parent interaction. A principal
the outbound span states itself is never used.

The spans here are what the sidecar emits, derived by dg's own sidecar algorithm; the
OPA test then decides scenario 38 ("Only testers may send personal data to GitHub.")
on the evidence dg gathers: a tester's outbound call to GitHub is allowed, anyone
else's is blocked.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import json

import psycopg
import pytest
from sentry.classification.verdict import Verdict
from sentry.data_rules.opa import OpaClient

from data_governance import db
from data_governance.processors.interactions.procedure import _interaction_id
from data_governance.processors.interactions.sidecar import derive_trace
from data_governance.risk import config, destinations
from data_governance.risk.engine import compute
from data_governance.risk.engine.evidence import gather_evidence
from data_governance.risk.rules import written

TRACE = "5af92f3577b34da6a3ce929d0e0e4736"
GHOST = "00f067aa0ba902b7"
IN_REQ, IN_RESP = "1111111111111111", "1111111111111112"   # tester -> qa-agent (inbound)
GH_REQ = "2222222222222221"                                 # qa-agent -> api.github.com (outbound)
A2A_REQ = "3333333333333331"                                # qa-agent -> reviewer (outbound a2a)
ECHO_REQ = "4444444444444441"                               # reviewer's own inbound (the echo)
GH2_REQ = "5555555555555551"                                # reviewer -> api.github.com (outbound)

_T0 = dt.datetime(2026, 12, 13, 12, 0, 0, tzinfo=dt.timezone.utc)
_PII = Verdict(sensitivity_level="CONFIDENTIAL", regulatory_tags=["PII"], contains_identity_bundle=False,
               is_personalized=True, primary_domain="person",
               findings=[{"entity_type": "EMAIL", "start": 0, "end": 20, "text": "jane.doe@example.com",
                          "domain": "person", "category": "person.contact", "regulatory_tags": ["PII"],
                          "data_type": "DATA", "classification_level": "CONFIDENTIAL"}],
               model_version=1)


def _pod(name: str) -> dict:
    return {"lineage.self.id": name, "lineage.self.namespace": "team1"}


def _inbound(span: str, parent: str, pod: str, *, roles=None, sub="tess") -> tuple:
    attrs = {"lineage.role": "request", "lineage.direction": "inbound", "lineage.protocol": "a2a",
             "lineage.exchange.id": span, **_pod(pod), "a2a.method": "message/send", "input.value": "file the bug"}
    if sub is not None:
        attrs["lineage.principal.sub"] = sub
    if roles is not None:
        attrs["lineage.principal.roles"] = roles
    return (span, parent, "SERVER", attrs)


def _outbound(span: str, parent: str, pod: str, host: str, protocol: str = "http", **claims) -> tuple:
    attrs = {"lineage.role": "request", "lineage.direction": "outbound", "lineage.protocol": protocol,
             "lineage.exchange.id": span, **_pod(pod), "lineage.peer.host": host,
             "url.scheme": "https", "url.path": "/", "input.value": "jane.doe@example.com"}
    attrs.update(claims)
    return (span, parent, "CLIENT", attrs)


def _response(span: str, request: str, pod: str, direction: str) -> tuple:
    return (span, request, "SERVER" if direction == "inbound" else "CLIENT",
            {"lineage.role": "response", "lineage.direction": direction, "lineage.protocol": "a2a",
             "lineage.exchange.id": request, **_pod(pod), "lineage.outcome": "ok", "output.value": "done"})


def _derive(dsn: str, spans: list[tuple]) -> None:
    with psycopg.connect(dsn) as conn:
        for n, (sid, parent, kind, attrs) in enumerate(spans, start=1):
            conn.execute(
                "INSERT INTO spans (trace_id, span_id, parent_id, kind, name, service_name, started_at, ended_at, "
                "error, attributes, seq, arrival_seq, observed_at) "
                "VALUES (%s,%s,%s,%s,%s,'authbridge',%s,%s,false,%s::jsonb,%s,%s,%s)",
                (TRACE, sid, parent, kind, attrs["lineage.self.id"], _T0, _T0, json.dumps(attrs), n, n, _T0),
            )
        conn.execute("SELECT setval('spans_seq', (SELECT max(seq) FROM spans))")
        conn.commit()
    with db.transaction() as tx:
        derive_trace(tx, TRACE)


def _principal(exchange: str) -> tuple:
    anchor = gather_evidence(_interaction_id(TRACE, exchange)).anchor
    return (anchor.principal_sub, anchor.principal_roles)


def test_an_outbound_call_takes_the_roles_its_inbound_request_carries(configured_db: str) -> None:
    """As the contract documents it: the roles are on the inbound request only."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"]),
        _response(IN_RESP, IN_REQ, "qa-agent", "inbound"),
        _outbound(GH_REQ, IN_REQ, "qa-agent", "api.github.com"),
    ])
    assert _principal(IN_REQ) == ("tess", ("tester",))
    assert _principal(GH_REQ) == ("tess", ("tester",))


def test_a_nested_outbound_call_takes_its_own_pod_s_inbound_request(configured_db: str) -> None:
    """qa-agent calls reviewer, which sends to GitHub: reviewer's call acts for the principal reviewer's own
    inbound (the echo of qa-agent's call) validated, not qa-agent's."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["developer"], sub="dev"),
        _outbound(A2A_REQ, IN_REQ, "qa-agent", "reviewer.team1.svc:8080", protocol="a2a"),
        _inbound(ECHO_REQ, A2A_REQ, "reviewer", roles=["tester"]),
        _outbound(GH2_REQ, ECHO_REQ, "reviewer", "api.github.com"),
    ])
    assert _principal(A2A_REQ) == ("dev", ("developer",))
    assert _principal(GH2_REQ) == ("tess", ("tester",))


def test_a_principal_the_outbound_call_states_itself_is_never_used(configured_db: str) -> None:
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=None),
        _outbound(GH_REQ, IN_REQ, "qa-agent", "api.github.com",
                  **{"lineage.principal.sub": "mallory", "lineage.principal.roles": ["tester"]}),
    ])
    assert _principal(GH_REQ) == ("tess", None)


def test_another_pod_s_inbound_request_lends_no_principal(configured_db: str) -> None:
    """An outbound span whose nearest inbound ancestor is another pod's (a malformed or foreign parent) acts for
    nobody: the principal is only ever the one this pod's sidecar validated."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"]),
        _outbound(GH_REQ, IN_REQ, "other-agent", "api.github.com"),
    ])
    assert _principal(GH_REQ) == (None, None)


# --- scenario 38 through OPA ------------------------------------------------------------------------


@pytest.fixture()
def scenario_38(configured_db: str, opa_base_url: str, monkeypatch) -> None:
    monkeypatch.setattr(config, "OPA_BASE_URL", opa_base_url)
    fixture = json.loads((__import__("pathlib").Path(__file__).parent / "fixtures" / "policy_text"
                          / "scenarios.json").read_text())
    scenario = next(s for s in fixture["scenarios"] if s["id"] == 38)
    written.write({"policy": {"name": "Security policy", "version": "scenario-38"}, "scope": scenario["scope"],
                   "writer": "fixture", "rules": scenario["expected_rules"], "unclear": []},
                  scope_kind="organisation")


def _decide(opa_client, exchange: str):
    evidence = gather_evidence(_interaction_id(TRACE, exchange))
    evidence = dataclasses.replace(evidence, classifications={"request": _PII})
    opa_input = compute._opa_input(evidence, None, destinations.default_catalogue())
    client = OpaClient(http_client=opa_client, decision_path=config.OPA_DECISION_PATH, max_retries=0)
    return client.evaluate(interaction_id="s38", opa_input=opa_input)


@pytest.mark.opa
@pytest.mark.parametrize("roles, outcome", [(["tester"], "allow"), (["developer"], "block"), (None, "block")])
def test_scenario_38_a_tester_may_send_personal_data_to_github(configured_db, scenario_38, opa_client,
                                                                roles, outcome) -> None:
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=roles),
        _outbound(GH_REQ, IN_REQ, "qa-agent", "api.github.com"),
    ])
    decision = _decide(opa_client, GH_REQ)
    assert decision.enforcement_type == outcome
    assert ("org/R1" in decision.triggered_rules) == (outcome == "block")


@pytest.mark.opa
@pytest.mark.parametrize("sub", ["tess", None])
def test_with_no_roles_on_the_inbound_span_no_principal_exemption_is_granted(configured_db, scenario_38, opa_client,
                                                                             sub) -> None:
    """#420's re-review (dg#423): the shipped producer emits no lineage.principal.roles. With none on the inbound
    request (a validated subject or none at all), the outbound call's flow names a person holding no role, or
    nobody, and scenario 38's tester exemption is never met: the call to GitHub is blocked."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=None, sub=sub),
        _outbound(GH_REQ, IN_REQ, "qa-agent", "api.github.com"),
    ])
    evidence = gather_evidence(_interaction_id(TRACE, GH_REQ))
    assert not (evidence.anchor and evidence.anchor.principal_roles)
    decision = _decide(opa_client, GH_REQ)
    assert decision.enforcement_type == "block" and "org/R1" in decision.triggered_rules
