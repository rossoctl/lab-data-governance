"""The OPA client, with dg's settings as its defaults.

The client itself (:class:`OpaClient`, its decision and errors) moved to
:mod:`sentry.data_rules.opa` (s-and-p-team/sentry#13) and is re-exported here, so the
old import path keeps working; patch it on :mod:`sentry.data_rules.opa`. What stays in
dg is :func:`create_opa_client` reading its defaults from dg's ``RISK_OPA_*`` settings
(:mod:`data_governance.risk.config`) at call time.
"""

from __future__ import annotations

from sentry.data_rules import opa as _opa
from sentry.data_rules.opa import (  # noqa: F401
    DEFAULT_DECISION_PATH,
    DEFAULT_MAX_RETRIES,
    DEFAULT_POLICY_ID,
    DEFAULT_TIMEOUT_SECONDS,
    OpaClient,
    OpaDecision,
    OpaError,
    OpaRequestError,
    OpaResponseError,
    OpaTimeoutError,
)

from data_governance.risk import config

__all__ = [
    "OpaClient",
    "OpaDecision",
    "OpaError",
    "OpaRequestError",
    "OpaResponseError",
    "OpaTimeoutError",
    "create_opa_client",
]


def create_opa_client(
    *,
    base_url: str | None = None,
    decision_path: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> OpaClient:
    """sentry's :func:`~sentry.data_rules.opa.create_opa_client`, each setting not
    given read from :mod:`data_governance.risk.config` (``RISK_OPA_BASE_URL``,
    ``RISK_OPA_DECISION_PATH``, ``RISK_OPA_TIMEOUT_SECONDS``, ``RISK_OPA_MAX_RETRIES``).
    This is what dg's production callers use; tests that need control over the
    transport construct an :class:`OpaClient` directly."""
    return _opa.create_opa_client(
        base_url=base_url if base_url is not None else config.OPA_BASE_URL,
        decision_path=decision_path if decision_path is not None else config.OPA_DECISION_PATH,
        timeout_seconds=timeout_seconds if timeout_seconds is not None else config.OPA_TIMEOUT_SECONDS,
        max_retries=max_retries if max_retries is not None else config.OPA_MAX_RETRIES,
    )
