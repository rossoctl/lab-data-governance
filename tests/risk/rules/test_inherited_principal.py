"""An outbound call's validated principal (#419's review, P1e; dg#423).

From a producer before wire contract v1.9.0 the validated principal (``lineage.principal.sub``
and ``.roles``) is on the inbound request only. An outbound call (the agent sending a payload
to GitHub) takes the principal recorded on the inbound request it was made under: in the
same trace, by the same pod's sidecar, part of its parent interaction. A principal the
outbound span states itself is never used. From a v1.9.0 producer (``lineage.contract.version``)
the outbound span carries the principal the sidecar tied it to, and only that is read.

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


def _inbound(span: str, parent: str, pod: str, *, roles=None, sub="tess", version=None) -> tuple:
    attrs = {"lineage.role": "request", "lineage.direction": "inbound", "lineage.protocol": "a2a",
             "lineage.exchange.id": span, **_pod(pod), "a2a.method": "message/send", "input.value": "file the bug"}
    if sub is not None:
        attrs["lineage.principal.sub"] = sub
    if roles is not None:
        attrs["lineage.principal.roles"] = roles
    if version is not None:
        attrs["lineage.contract.version"] = version
    return (span, parent, "SERVER", attrs)


def _outbound(span: str, parent: str, pod: str, host: str, protocol: str = "http", **claims) -> tuple:
    attrs = {"lineage.role": "request", "lineage.direction": "outbound", "lineage.protocol": protocol,
             "lineage.exchange.id": span, **_pod(pod), "lineage.peer.host": host,
             "url.scheme": "https", "url.path": "/", "input.value": "jane.doe@example.com"}
    attrs.update(claims)
    return (span, parent, "CLIENT", {k: v for k, v in attrs.items() if v is not None})


def _v19(span: str, parent: str, pod: str, host: str, *, roles=None, sub=None, version="1.9.0") -> tuple:
    """An outbound request span as a v1.9.0 producer emits it: the principal the sidecar validated on the
    inbound request this call belongs to on the span itself, absent when it could tie the call to none."""
    return _outbound(span, parent, pod, host, **{"lineage.contract.version": version,
                                                 "lineage.principal.sub": sub, "lineage.principal.roles": roles})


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


# --- a v1.9.0 producer: the outbound span states its own principal (dg#423) ---------------------


def test_a_v1_9_outbound_call_reads_the_principal_on_its_own_span(configured_db: str) -> None:
    """The inbound span above it names someone else (a developer): only the outbound span's own principal
    counts."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["developer"], sub="dev", version="1.9.0"),
        _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com", sub="tess", roles=["tester"]),
    ])
    assert _principal(IN_REQ) == ("dev", ("developer",))
    assert _principal(GH_REQ) == ("tess", ("tester",))


@pytest.mark.parametrize("version", ["1.9.0", "1.10.0", "2.0.0"])
def test_a_v1_9_outbound_call_with_no_principal_inherits_none_from_its_parent(configured_db: str,
                                                                              version: str) -> None:
    """(a) The sidecar tied the call to no validated inbound request: the parent chain lends nothing, even
    though the inbound request above it carries a tester's roles."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"], version=version),
        _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com", version=version),
    ])
    assert _principal(GH_REQ) == (None, None)


def test_a_reparented_v1_9_outbound_call_gains_nothing(configured_db: str) -> None:
    """(b) An app parents its outbound call (via its own traceparent) under an earlier inbound request of its
    pod that carried a tester's token; the sidecar tied this call to a developer's request. At 1.9.0 dg reads
    the call's own span, never the parent chain, so the reparenting borrows nothing."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"], version="1.9.0"),
        _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com", sub="dev", roles=["developer"]),
    ])
    assert _principal(GH_REQ) == ("dev", ("developer",))


@pytest.mark.parametrize("version", ["1.8.1", "1.8.0", "0.9.9"])
def test_an_older_producer_keeps_the_parent_chain_inheritance(configured_db: str, version: str) -> None:
    """(c) Before 1.9.0 an outbound span states no principal dg may trust: it still takes its inbound
    request's (the residual risk docs/policy-text-rules.md records), and a principal it states is ignored.
    1.10.0 > 1.9.0 > 1.8.1: compared numerically, not as text."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"]),
        _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com", sub="mallory", roles=["admin"], version=version),
    ])
    assert _principal(GH_REQ) == ("tess", ("tester",))


@pytest.mark.parametrize("version", ["", "1.9", "v1.9.0", "1.9.0-rc1", "one.nine.zero", 190, ["1.9.0"]])
def test_a_malformed_contract_version_grants_no_principal(configured_db: str, version) -> None:
    """A version the producer states but dg cannot read is a contract violation: neither the span's own
    principal nor its parent chain is trusted, and the call acts for nobody (fail closed)."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"]),
        _outbound(GH_REQ, IN_REQ, "qa-agent", "api.github.com",
                  **{"lineage.contract.version": version, "lineage.principal.sub": "tess",
                     "lineage.principal.roles": ["tester"]}),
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


@pytest.mark.opa
@pytest.mark.parametrize("roles, outcome", [(["tester"], "allow"), (["developer"], "block"), (None, "block")])
def test_scenario_38_end_to_end_with_a_v1_9_sidecar(configured_db, scenario_38, opa_client, roles, outcome) -> None:
    """(d) Scenario 38 with spans as a v1.9.0 producer emits them: the roles on the outbound span itself. The
    inbound request above it holds the opposite (a developer above a tester's call, a tester above anyone
    else's), so only the outbound span can decide."""
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["developer"] if roles == ["tester"] else ["tester"],
                 version="1.9.0"),
        _response(IN_RESP, IN_REQ, "qa-agent", "inbound"),
        _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com", sub="tess" if roles else None, roles=roles),
    ])
    decision = _decide(opa_client, GH_REQ)
    assert decision.enforcement_type == outcome
    assert ("org/R1" in decision.triggered_rules) == (outcome == "block")


@pytest.mark.opa
def test_a_tunnelled_https_call_gets_no_role_exemption(configured_db, scenario_38, opa_client) -> None:
    """An HTTPS call through the forward proxy with its TLS bridge off is a CONNECT tunnel: its v1.9.0 outbound
    span states no principal (wire contract §5, Limits), so the tester above it lends nothing and scenario 38's
    exemption is never met: the call is blocked (fail closed). With the bridge on the call is an ordinary
    outbound exchange carrying its principal (test_scenario_38_end_to_end_with_a_v1_9_sidecar)."""
    tunnel = _v19(GH_REQ, IN_REQ, "qa-agent", "api.github.com")
    tunnel[3].update({"http.method": "CONNECT", "url.scheme": "tcp"})
    tunnel[3].pop("url.path", None)
    _derive(configured_db, [
        _inbound(IN_REQ, GHOST, "qa-agent", roles=["tester"], version="1.9.0"),
        _response(IN_RESP, IN_REQ, "qa-agent", "inbound"),
        tunnel,
    ])
    assert _principal(GH_REQ) == (None, None)
    decision = _decide(opa_client, GH_REQ)
    assert decision.enforcement_type == "block" and "org/R1" in decision.triggered_rules
