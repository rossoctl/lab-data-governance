"""The old import path keeps its signatures (#419's re-review): data_governance.risk.engine.utils supplies
dg's operator catalogue where sentry's functions require one."""

from __future__ import annotations

from sentry.data_rules import destinations as sentry_destinations
from sentry.data_rules import opa_input as oi

from data_governance.risk.engine import utils


def _call_kwargs(**over):
    anchor = oi.AnchorFacts(direction="outbound", peer_host="api.example.com", url_scheme="https", url_path="/")
    return {"legs": [oi.LegEvidence(leg_type="request", payload_hash="h")], "span_ids": [], "classifications": {},
            "caller_entity_id": "a", "callee_entity_id": "b", "anchor": anchor, **over}


def test_fingerprint_with_no_catalogue_works_as_before() -> None:
    assert len(utils.fingerprint([], {})) == 64
    assert utils.fingerprint([], {}) == oi.fingerprint([], {}, catalogue=utils._catalogue(None, None))


def test_build_opa_input_takes_internal_patterns() -> None:
    internal = utils.build_opa_input(**_call_kwargs(), internal_patterns=["api.example.com"])
    external = utils.build_opa_input(**_call_kwargs(), internal_patterns=[])
    category = lambda payload: payload["flows"]["request"]["data_destinations"][0]["data_destination_categories"]  # noqa: E731
    assert category(internal) == ["internal"] and category(external) == ["external"]


def test_a_catalogue_given_is_used() -> None:
    catalogue = sentry_destinations.default_catalogue(internal_patterns=["api.example.com"])
    assert utils.build_opa_input(**_call_kwargs(), catalogue=catalogue) == oi.build_opa_input(
        **_call_kwargs(), catalogue=catalogue)
