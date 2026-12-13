"""Sparse policy predicates must constrain real OPA decisions, at every depth."""

from __future__ import annotations

import copy
import json

import httpx
import psycopg
import pytest

from data_governance import retrieval
from data_governance.processors.classification import driver as classification
from data_governance.processors.classification.detector import NullDetector
from data_governance.processors.classification.verdict import Verdict
from data_governance.risk.config import OPA_DECISION_PATH
from data_governance.risk.engine import utils
from data_governance.risk.engine.compute import compute_interaction_risk
from data_governance.risk.engine.opa import OpaClient
from data_governance.risk.rules import catalog
from data_governance.risk.rules.rego import FALLBACK_RULE_ID, compile_policy

pytestmark = pytest.mark.opa


def _put_rule(client, **predicates):
    policy = copy.deepcopy(catalog.load_rules_source())
    rule = policy["rules"][0]
    # Keep a schema-valid rule's metadata and decision, replacing its predicates.
    rule.pop("event_type")
    rule.pop("data_items")
    rule.pop("data_destinations")
    rule.update(predicates)
    policy["rules"] = [rule]
    response = client.put(
        "/v1/policies/data_governance",
        content=compile_policy(policy).encode(),
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 200, response.text


def _fired(client, flow):
    opa = OpaClient(http_client=client, decision_path=OPA_DECISION_PATH, max_retries=0)
    decision = opa.evaluate(interaction_id="test", opa_input={"flows": {"request": flow}})
    return decision.triggered_rules


def test_destination_name_and_url_must_match_the_same_destination(opa_client):
    wanted = {
        "data_destination_name": "api.allowed.example",
        "data_destination_url": "https://api.allowed.example/private",
    }
    _put_rule(opa_client, data_destinations=[wanted])
    assert _fired(opa_client, {"data_destinations": [{
        **wanted, "data_destination_name": "api.other.example",
    }]}) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, {"data_destinations": [{
        **wanted, "data_destination_url": "https://api.allowed.example/public",
    }]}) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, {"data_destinations": [wanted]}) == ["DG-001"]
    assert _fired(opa_client, {"data_destinations": [
        {"data_destination_name": wanted["data_destination_name"]},
        {"data_destination_url": wanted["data_destination_url"]},
    ]}) == [FALLBACK_RULE_ID]


@pytest.mark.parametrize("axis,field,wanted,other", [
    ("data_sources", "data_source_name", "records", "other-records"),
    ("data_sources", "data_source_url", "https://records/private", "https://records/public"),
    ("data_items", "list_of_domains", ["finance"], ["person"]),
    ("data_items", "identity_bundles", ["identity_bundle"], ["other_bundle"]),
    ("entities", "entity_type", "SSN", "PHONE"),
    ("entities", "start", 0, 1),
    ("entities", "end", 11, 12),
    ("entities", "text", "123-45-6789", "987-65-4321"),
    ("entities", "domain", "person", "finance"),
    ("entities", "category", "person.govID", "finance.data"),
    ("entities", "regulatory_tags", ["PII"], ["PCI"]),
    ("entities", "data_type", "PID", "OPID"),
    ("entities", "classification_level", "RESTRICTED", "PUBLIC"),
])
def test_nested_predicates_reject_mismatched_or_missing_values(
    opa_client, axis, field, wanted, other,
):
    base = {"agent_name": "agent-a"} if axis == "processing_agents" else {}

    def flow(value):
        item = {**base, **value}
        if axis == "entities":
            return {"data_items": [{"entities": [item]}]}
        return {axis: [item]}

    required = flow({field: wanted})
    _put_rule(opa_client, **required)
    assert _fired(opa_client, flow({field: other})) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, flow({})) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, required) == ["DG-001"]
    if isinstance(wanted, list):
        # List predicates require a subset, rather than exact equality.
        assert _fired(opa_client, flow({field: wanted + other})) == ["DG-001"]


@pytest.mark.parametrize("predicates", [
    {"event_type": "external_sharing"},
    {"requested_actions": ["send"]},
    {"data_destinations": [{
        "data_destination_name": "outside.example.test",
        "data_destination_url": "https://outside.example.test/data",
        "data_destination_categories": ["external"],
        "data_destination_trust_level": "UNTRUSTED_EXTERNAL",
    }]},
    {"data_sources": [{"data_source_name": "review-agent",
                       "data_source_categories": ["internal"]}]},
    {"processing_agents": [{"agent_name": "review-agent"}]},
    {"accessing_user": {"username": "review-user", "user_roles": []}},
    {"data_items": [{"entities": [{
        "entity_type": "SSN", "start": 0, "end": 11, "text": "123-45-6789",
        "domain": "finance", "category": "finance.data", "regulatory_tags": ["PII"],
        "data_type": "PID", "classification_level": "RESTRICTED",
    }]}]},
    {"data_items": [{"classification_level": "RESTRICTED", "primary_domain": "finance",
                     "regulatory_tags": ["PII"], "list_of_entities": ["SSN"],
                     "list_of_domains": ["finance"], "identity_bundles": ["identity_bundle"]}]},
])
def test_supported_predicates_match_actual_runtime_input(opa_client, predicates):
    _put_rule(opa_client, **predicates)
    verdict = Verdict(
        sensitivity_level="RESTRICTED", regulatory_tags=["PII"], contains_identity_bundle=True,
        is_personalized=False, primary_domain="finance", model_version=1,
        findings=[{
            "entity_type": "SSN", "start": 0, "end": 11, "text": "123-45-6789",
            "domain": "finance", "category": "finance.data", "regulatory_tags": ["PII"],
            "identifier_type": "PID", "sensitivity_level": "RESTRICTED",
        }],
    )
    payload = utils.build_opa_input(
        legs=[utils.LegEvidence("request", "synthetic-request")], span_ids=[],
        classifications={"request": verdict}, caller_entity_id="review-agent",
        callee_entity_id="outside-service", internal_patterns=[],
        anchor=utils.AnchorFacts(direction="outbound", self_id="review-agent",
                                 peer_host="outside.example.test", url_scheme="https",
                                 url_path="/data", principal_sub="review-user"),
    )
    opa = OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0)
    decision = opa.evaluate(interaction_id="runtime-test", opa_input=payload)
    assert decision.triggered_rules == ["DG-001"]
    assert decision.enforcement_type == "block"


def test_all_fields_of_one_entity_predicate_match_the_same_entity(opa_client):
    _put_rule(opa_client, data_items=[{"entities": [{
        "entity_type": "SSN", "classification_level": "RESTRICTED",
    }]}])
    assert _fired(opa_client, {"data_items": [{"entities": [
        {"entity_type": "SSN", "classification_level": "PUBLIC"},
        {"entity_type": "PHONE", "classification_level": "RESTRICTED"},
    ]}]}) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, {"data_items": [{"entities": [{
        "entity_type": "SSN", "classification_level": "RESTRICTED",
    }]}]}) == ["DG-001"]


def test_entities_in_different_item_predicates_bind_independently(opa_client):
    _put_rule(opa_client, data_items=[
        {"entities": [{"entity_type": "SSN"}]},
        {"entities": [{"entity_type": "PHONE"}]},
    ])
    assert _fired(opa_client, {"data_items": [
        {"entities": [{"entity_type": "SSN"}]},
    ]}) == [FALLBACK_RULE_ID]
    assert _fired(opa_client, {"data_items": [
        {"entities": [{"entity_type": "SSN"}]},
        {"entities": [{"entity_type": "PHONE"}]},
    ]}) == ["DG-001"]


@pytest.mark.parametrize("mode", ["first_fires", "most_restrictive"])
def test_classification_failure_uses_explicit_rule_or_configurable_default(opa_client, mode):
    policy = copy.deepcopy(catalog.load_rules_source())
    policy["rule_combining_mode"] = mode
    rule = policy["rules"][0]
    for field in ("event_type", "data_items", "data_destinations"):
        rule.pop(field)
    rule["classification_failure_reason"] = "inference_failed"
    rule["rule_decision"]["enforcement_type"] = "allow"
    policy["rules"] = [rule]
    opa = OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0)

    def evaluate(*reasons):
        flows = {
            phase: {"classification_failure_reason": reason}
            for phase, reason in zip(("request", "response"), reasons, strict=False)
        }
        return opa.evaluate(interaction_id="test", opa_input={"flows": flows})

    for default, expected in ((None, "block"), ("warn", "warn")):
        if default:
            policy["runtime_enforcement_mode"]["classification_failure_enforcement_type"] = default
        response = opa_client.put("/v1/policies/data_governance", content=compile_policy(policy))
        assert response.status_code == 200, response.text
        assert evaluate("inference_failed").enforcement_type == "allow"
        assert evaluate("model_load_failed").enforcement_type == expected
        assert evaluate("inference_failed", "worker_lost").enforcement_type == expected


@pytest.mark.parametrize("mode", ["first_fires", "most_restrictive"])
def test_classification_failure_default_preserves_existing_catalog_rule(opa_client, mode):
    policy = copy.deepcopy(catalog.load_rules_source())
    policy["rule_combining_mode"] = mode
    rule = policy["rules"][0]
    rule.pop("data_items")
    rule.pop("data_destinations")
    rule["rule_id"] = "classification_failure_default"
    rule["rule_decision"]["enforcement_type"] = "allow"
    policy["rules"] = [rule]
    response = opa_client.put("/v1/policies/data_governance", content=compile_policy(policy))
    assert response.status_code == 200, response.text
    opa = OpaClient(http_client=opa_client, decision_path=OPA_DECISION_PATH, max_retries=0)

    def evaluate(**flow):
        return opa.evaluate(interaction_id="test", opa_input={"flows": {"request": flow}})

    allowed = evaluate(event_type=rule["event_type"])
    assert allowed.enforcement_type == "allow"
    assert allowed.triggered_rules == ["classification_failure_default"]
    denied = evaluate(event_type=rule["event_type"], classification_failure_reason="worker_lost")
    assert denied.enforcement_type == "block"
    assert "classification_failure_default" in denied.triggered_rules
    assert len(denied.triggered_rules) == 2


def _classify_risk_fixture(configured_db: str, *, classification_fails: bool) -> None:
    with psycopg.connect(configured_db) as conn:
        conn.execute("INSERT INTO interactions (id, trace_id, caller_entity_id, callee_entity_id, summary) "
                     "VALUES ('ix-1', 'trace-1', 'caller', 'callee', 'Fixture interaction')")
        conn.execute("INSERT INTO interaction_payloads (content_hash, content, byte_size) "
                     "VALUES ('test-hash', '\"Fixture payload\"', 17)")
        conn.execute("INSERT INTO interaction_legs (interaction_id, leg_type, payload_hash) "
                     "VALUES ('ix-1', 'request', 'test-hash')")

    class Detector(NullDetector):
        def detect(self, text):
            if classification_fails:
                raise RuntimeError("synthetic inference error")
            return super().detect(text)

    classification.drain(0, detector=Detector())


@pytest.mark.parametrize("bundle", ["merge-base", "capture", "capture-fallback-only", "current", "custom"])
@pytest.mark.parametrize("classification_fails", [False, True], ids=["success", "failure"])
def test_risk_records_keep_authored_ids_when_the_fallback_name_collides(
    opa_client: httpx.Client, configured_db: str, classification_fails: bool, bundle: str,
) -> None:
    authored = ["classification_failure_default", "classification_failure_default_1", "custom-ordinary"]
    policy = copy.deepcopy(catalog.load_rules_source())
    rule = policy["rules"][0]
    rule.pop("event_type")
    rule.pop("data_items")
    rule.pop("data_destinations")
    rule["rule_decision"].update(risk_level="low", enforcement_type="allow")
    if bundle == "capture-fallback-only":
        rule["requested_actions"] = ["redact"]
    policy["rules"] = [dict(rule, rule_id=rule_id) for rule_id in authored]
    rego = compile_policy(policy)
    if bundle != "current":
        # The old decision contracts returned only the combined IDs. Both
        # exposed the authored findings through the sibling Rego set.
        rego = rego.replace(', "catalog_rule_ids": []', "").replace(
            '        "catalog_rule_ids": sort(triggered_rules),\n', "",
        )
    if bundle == "merge-base":
        # Before capture, the decision used only the authored rule set.
        rego = rego.replace("_firing_rule_ids := triggered_rules | _failure_rule_ids",
                            "_firing_rule_ids := triggered_rules")
    if bundle == "custom":
        # A custom decision can expose only its own output, with no sibling set.
        decision = {"risk_level": "low", "enforcement_type": "allow", "triggered_rules": authored}
        rego = f"package data_governance\npolicy_decision := {json.dumps(decision)}\n"
    response = opa_client.put("/v1/policies/data_governance", content=rego)
    assert response.status_code == 200, response.text

    _classify_risk_fixture(configured_db, classification_fails=classification_fails)
    requests: list[httpx.Request] = []
    with httpx.Client(base_url=opa_client.base_url, event_hooks={"request": [requests.append]}) as client:
        opa = OpaClient(http_client=client, decision_path=OPA_DECISION_PATH, max_retries=0)
        compute_interaction_risk("ix-1", opa_client=opa)

        record = retrieval.get_interaction_risk("ix-1")
        assert record is not None
        fails_closed = classification_fails and bundle in {"capture", "capture-fallback-only", "current"}
        assert record.enforcement_type == ("block" if fails_closed else "allow")
        expected_rules = [] if bundle == "capture-fallback-only" else authored
        assert record.triggered_rule_ids == expected_rules
        assert record.policy_event_count == int(bool(expected_rules))
        expected_requests = 2 if classification_fails and bundle != "current" else 1
        assert len(requests) == expected_requests

        compute_interaction_risk("ix-1", opa_client=opa)
        assert retrieval.get_interaction_risk("ix-1") == record
        assert len(requests) == expected_requests


@pytest.mark.parametrize("replacement_rules", [[], ["replacement"]], ids=["remove", "replace"])
def test_legacy_risk_uses_one_policy_revision_when_opa_reloads(
    opa_client: httpx.Client, configured_db: str, replacement_rules: list[str],
) -> None:
    _classify_risk_fixture(configured_db, classification_fails=True)

    def load_policy(*, authored: list[str], risk: str, enforcement: str, version: str) -> None:
        decision = {
            "risk_level": risk,
            "enforcement_type": enforcement,
            "triggered_rules": [*authored, "classification_failure_default"],
            "policy_version": version,
        }
        rego = (
            "package data_governance\n"
            f"triggered_rules := {json.dumps(authored)}\n"
            f"policy_decision := {json.dumps(decision)}\n"
        )
        response = opa_client.put("/v1/policies/data_governance", content=rego)
        assert response.status_code == 200, response.text

    load_policy(authored=["ordinary"], risk="high", enforcement="block", version="1")
    responses: list[httpx.Response] = []

    def reload_after_first_response(response: httpx.Response) -> None:
        responses.append(response)
        if len(responses) == 1:
            load_policy(authored=replacement_rules, risk="low", enforcement="allow", version="2")

    with httpx.Client(base_url=opa_client.base_url, event_hooks={"response": [reload_after_first_response]}) as client:
        opa = OpaClient(http_client=client, decision_path=OPA_DECISION_PATH, max_retries=0)
        compute_interaction_risk("ix-1", opa_client=opa)

        record = retrieval.get_interaction_risk("ix-1")
        assert record is not None
        assert record.risk_level == "low"
        assert record.enforcement_type == "allow"
        assert record.triggered_rule_ids == replacement_rules
        assert record.policy_event_count == int(bool(replacement_rules))
        assert record.opa_policy_versions_used == ["2"]

        compute_interaction_risk("ix-1", opa_client=opa)
        assert retrieval.get_interaction_risk("ix-1") == record
        assert len(responses) == 2
