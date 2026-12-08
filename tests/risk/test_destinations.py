"""The destination catalogue (issue #394, docs/policy-text-rules.md section 3).

Pure: entries in, a destination out. The API that writes entries is tested in
``tests/risk/api/test_destination_routes.py``.
"""

from __future__ import annotations

import pytest

from data_governance.processors.classification.verdict import Verdict
from data_governance.risk import destinations
from data_governance.risk.destinations import OPERATOR, Catalogue, Entry, EntryRefused, validate_entry
from data_governance.risk.engine import utils


def _entry(pattern, types=("external_api",), category="external", trust="UNTRUSTED_EXTERNAL", source=OPERATOR):
    return Entry(pattern, tuple(types), category, trust, source)


# --- the shipped catalogue ------------------------------------------------------


@pytest.mark.parametrize("host,types", [
    ("api.github.com", ["github"]),
    ("github.com:443", ["github"]),
    ("gitlab.com", ["gitlab"]),
    ("hooks.slack.com", ["slack"]),
    ("teams.microsoft.com", ["teams"]),
    ("api.openai.com", ["openai_api", "external_llm"]),
    ("api.anthropic.com", ["anthropic_api", "external_llm"]),
    ("generativelanguage.googleapis.com", ["google_ai_api", "external_llm"]),
    ("myco.openai.azure.com", ["azure_openai", "external_llm"]),
    ("bedrock-runtime.us-east-1.amazonaws.com", ["bedrock_api", "external_llm"]),
])
def test_the_common_hosts_ship_external_and_untrusted(host, types):
    resolved = destinations.default_catalogue(whitelist=[]).resolve(host)
    assert resolved.destination_fields() == {
        "data_destination_types": types,
        "data_destination_categories": ["external"],
        "data_destination_trust_level": "UNTRUSTED_EXTERNAL",
        "data_destination_trust_level_category": "UNTRUSTED",
    }


def test_github_is_external_never_the_policy_mappings_internal():
    """The shipped policy's default_mapping puts github under internal; the
    catalogue never derives a category from a type."""
    assert destinations.default_catalogue(whitelist=[]).resolve("api.github.com").category == "external"


def test_an_unknown_host_is_external_and_untrusted():
    resolved = destinations.default_catalogue(whitelist=[]).resolve("evil.example.com")
    assert resolved == destinations.UNKNOWN_HOST
    assert resolved.destination_fields()["data_destination_trust_level"] == "UNTRUSTED_EXTERNAL"


def test_a_single_label_host_is_internal_unless_an_operator_entry_names_it():
    assert Catalogue([]).resolve("records-tool") == destinations.SINGLE_LABEL_HOST
    named = Catalogue([_entry("records-tool", ("internal_database",), "internal", "TRUSTED_INTERNAL")])
    assert named.resolve("records-tool").trust_level == "TRUSTED_INTERNAL"
    written = Catalogue([_entry("records-tool", source="writer-a")])
    assert written.resolve("records-tool") == destinations.SINGLE_LABEL_HOST


def test_whitelist_patterns_become_internal_operator_entries():
    catalogue = destinations.default_catalogue(whitelist=["*.corp.internal", "10.96.0.0/16"])
    assert catalogue.resolve("svc.corp.internal").destination_fields() == {
        "data_destination_types": ["unknown"],
        "data_destination_categories": ["internal"],
        "data_destination_trust_level": "UNKNOWN",
        "data_destination_trust_level_category": "UNTRUSTED",
    }
    assert catalogue.resolve("10.96.3.4").category == "internal"
    assert catalogue.resolve("10.97.3.4").category == "external"


# --- which entry decides --------------------------------------------------------


def test_an_operator_entry_wins_over_a_written_one_however_specific():
    catalogue = Catalogue([
        _entry("*.partner.example", ("partner_system",), "external", "TRUSTED_PARTNER"),
        _entry("api.partner.example", ("public_endpoint",), "public", "UNTRUSTED_PUBLIC", "writer-a"),
    ])
    assert catalogue.resolve("api.partner.example").trust_level == "TRUSTED_PARTNER"


def test_a_written_entry_decides_a_host_no_operator_entry_names():
    catalogue = Catalogue([_entry("tool.example", ("external_api",), source="writer-a")])
    resolved = catalogue.resolve("tool.example")
    assert resolved.types == ("external_api",) and resolved.entry.source == "writer-a"


def test_the_most_specific_pattern_wins():
    catalogue = Catalogue([
        _entry("*.example.com", ("external_api",)),
        _entry("*.api.example.com", ("webhook",)),
        _entry("v1.api.example.com", ("email",)),
    ])
    assert catalogue.resolve("v1.api.example.com").types == ("email",)
    assert catalogue.resolve("v2.api.example.com").types == ("webhook",)
    assert catalogue.resolve("www.example.com").types == ("external_api",)


def test_a_longer_prefix_wins_for_an_address():
    catalogue = Catalogue([
        _entry("10.0.0.0/8", ("internal_api",), "internal", "TRUSTED_INTERNAL"),
        _entry("10.1.0.0/16", ("partner_system",), "external", "TRUSTED_PARTNER"),
    ])
    assert catalogue.resolve("10.1.2.3").types == ("partner_system",)
    assert catalogue.resolve("10.2.2.3").types == ("internal_api",)


def test_between_equal_writers_the_more_exposed_wins_then_the_source_name():
    catalogue = Catalogue([
        _entry("x.example", ("external_api",), "external", source="writer-a"),
        _entry("x.example", ("public_endpoint",), "public", "UNTRUSTED_PUBLIC", "writer-b"),
    ])
    assert catalogue.resolve("x.example").category == "public"
    tie = Catalogue([_entry("y.example", ("email",), source="writer-b"),
                     _entry("y.example", ("webhook",), source="writer-a")])
    assert tie.resolve("y.example").entry.source == "writer-a"


# --- who may write what ----------------------------------------------------------


_WRITTEN = {"host_pattern": "tool.example", "data_destination_types": ["external_api"],
            "data_destination_category": "external", "data_destination_trust_level": "UNTRUSTED_EXTERNAL"}


@pytest.mark.parametrize("level", ["TRUSTED_INTERNAL", "TRUSTED_INTERNAL_RESTRICTED", "TRUSTED_PARTNER", "TRUSTED_VENDOR"])
def test_a_written_entry_is_never_trusted(level):
    with pytest.raises(EntryRefused, match="never trusted"):
        validate_entry({**_WRITTEN, "data_destination_trust_level": level}, source="writer-a")


@pytest.mark.parametrize("category", ["internal", "local", "unknown"])
def test_a_written_entry_is_never_internal(category):
    with pytest.raises(EntryRefused, match="external or public"):
        validate_entry({**_WRITTEN, "data_destination_category": category}, source="writer-a")


def test_the_operator_may_trust_and_make_internal():
    entry = validate_entry({**_WRITTEN, "data_destination_category": "internal",
                            "data_destination_trust_level": "TRUSTED_INTERNAL"}, source=OPERATOR)
    assert entry.data_destination_trust_level == "TRUSTED_INTERNAL"


@pytest.mark.parametrize("change,match", [
    ({"data_destination_types": ["competitor"]}, "unknown destination type"),
    ({"data_destination_types": []}, "non-empty list"),
    ({"data_destination_trust_level": "SOMEWHAT"}, "unknown trust level"),
    ({"host_pattern": " "}, "host_pattern"),
    ({"colour": "red"}, "unknown field"),
    ({"source": "writer-b"}, "names source"),
])
def test_a_malformed_entry_is_refused(change, match):
    with pytest.raises(EntryRefused, match=match):
        validate_entry({**_WRITTEN, **change}, source="writer-a")


def test_a_source_is_a_plain_name():
    with pytest.raises(EntryRefused, match="source"):
        validate_entry(_WRITTEN, source="Writer A")


# --- the engine fills a call's destination from it ---------------------------------


def _outbound(peer_host: str, catalogue=None, **anchor):
    verdict = Verdict("PUBLIC", [], False, False, None, [], 1)
    payload = utils.build_opa_input(
        legs=[utils.LegEvidence("request", "h")], span_ids=[], classifications={"request": verdict},
        caller_entity_id="agent-a", callee_entity_id=None,
        anchor=utils.AnchorFacts(direction="outbound", peer_host=peer_host, self_id="agent-a", **anchor),
        internal_patterns=[], catalogue=catalogue,
    )
    return payload["flows"]["request"]


def test_the_flow_carries_the_destinations_type_and_trust():
    (dest,) = _outbound("api.github.com")["data_destinations"]
    assert dest["data_destination_types"] == ["github"]
    assert dest["data_destination_trust_level_category"] == "UNTRUSTED"


def test_a_public_destination_is_external_sharing():
    catalogue = Catalogue([_entry("www.site.example", ("public_endpoint",), "public", "UNTRUSTED_PUBLIC")])
    flow = _outbound("www.site.example", catalogue)
    assert flow["data_destinations"][0]["data_destination_categories"] == ["public"]
    assert flow["event_type"] == "external_sharing"


def test_a_trusted_partner_is_trusted():
    catalogue = Catalogue([_entry("api.partner.example", ("partner_system",), "external", "TRUSTED_PARTNER")])
    dest = _outbound("api.partner.example", catalogue)["data_destinations"][0]
    assert dest["data_destination_trust_level_category"] == "TRUSTED"


def test_the_accessing_users_roles_come_from_the_span():
    flow = _outbound("api.github.com", principal_sub="bob", principal_roles=("tester",))
    assert flow["accessing_user"] == {"username": "bob", "user_roles": ["tester"]}
    assert _outbound("api.github.com", principal_sub="bob")["accessing_user"]["user_roles"] == []


@pytest.mark.parametrize("attribute,roles", [
    (["tester", "developer", "tester", " "], ("developer", "tester")),
    ("tester, developer", ("developer", "tester")),
    ("", None), ([], None), (None, None), (7, None),
])
def test_the_roles_attribute_reads_as_a_sorted_set(attribute, roles):
    from data_governance.risk.engine.evidence import _roles_or_none

    assert _roles_or_none(attribute) == roles
