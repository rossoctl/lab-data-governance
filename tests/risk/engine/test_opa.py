"""dg's OPA client factory: sentry's client on dg's ``RISK_OPA_*`` settings (issue #101).

The client itself (request, parsing, retries) moved to sentry with its tests
(``tests/data_rules/test_opa.py``, s-and-p-team/sentry#13). What stays in dg is
:func:`create_opa_client` reading its defaults from :mod:`data_governance.risk.config`.
Tested against ``httpx.MockTransport``: no real OPA, no network.
"""

from __future__ import annotations

import httpx
import pytest

from data_governance.risk import config as risk_config
from data_governance.risk.engine.opa import create_opa_client, deadline_seconds


def _opa_input(**overrides) -> dict:
    defaults = {
        "data_items": [],
        "requested_actions": [],
    }
    defaults.update(overrides)
    return defaults


def test_create_opa_client_uses_config_defaults(monkeypatch: pytest.MonkeyPatch):
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.path == risk_config.OPA_DECISION_PATH
        return httpx.Response(
            200,
            json={
                "result": {
                    "risk_level": "low",
                    "enforcement_type": None,
                    "allowed_actions": [],
                    "explanation": None,
                    "triggered_rules": [],
                    "confidence": None,
                    "policy_version": None,
                }
            },
        )

    real_client_cls = httpx.Client
    monkeypatch.setattr(
        "sentry.data_rules.opa.httpx.Client",
        lambda **kwargs: real_client_cls(
            base_url=kwargs["base_url"],
            timeout=kwargs["timeout"],
            transport=httpx.MockTransport(handler),
        ),
    )
    client = create_opa_client()
    decision = client.evaluate(interaction_id="ix1", opa_input=_opa_input())
    assert decision.risk_level == "low"
    assert calls["n"] == 1




def test_the_call_keeps_every_attempt_its_full_timeout():
    # sentry bounds a whole evaluate at 4 s by default (sized for DAM's gate); dg's attempt
    # alone may take RISK_OPA_TIMEOUT_SECONDS (5 s), so dg passes a deadline that fits every
    # attempt and the longest wait between them.
    client = create_opa_client(base_url="http://opa.test", timeout_seconds=5, max_retries=2)
    assert client._deadline == deadline_seconds(5, 2) == 5 * 3 + 1 * 2
    assert deadline_seconds(5, 0) == 5
    assert deadline_seconds(1, -1) == 4  # sentry's default stays the floor; a negative is no retry
