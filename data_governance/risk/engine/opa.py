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
    DEFAULT_DEADLINE_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_MAX_WAIT_SECONDS,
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
    "deadline_seconds",
]


def deadline_seconds(timeout_seconds: float, max_retries: int) -> float:
    """The whole call's deadline that keeps dg's bound: every attempt its full
    *timeout_seconds* (``RISK_OPA_TIMEOUT_SECONDS``), and the waits between them at their
    longest (sentry's ``DEFAULT_MAX_WAIT_SECONDS`` each). sentry's own default, 4 s, is
    sized for DAM's gate and would cut dg's first 5 s attempt short; it stays the floor."""
    retries = max(int(max_retries), 0)
    bound = float(timeout_seconds) * (retries + 1) + DEFAULT_MAX_WAIT_SECONDS * retries
    return max(bound, DEFAULT_DEADLINE_SECONDS)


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
    transport construct an :class:`OpaClient` directly.

    The call's deadline is :func:`deadline_seconds` of those settings (17 s for dg's
    defaults, 5 s and 2 retries), not sentry's 4 s: each attempt keeps its full timeout,
    as before sentry bounded the call. sentry now waits between retries (0.1 s, doubled,
    at most 1 s, or OPA's ``Retry-After``) and retries only a transient failure."""
    timeout = timeout_seconds if timeout_seconds is not None else config.OPA_TIMEOUT_SECONDS
    retries = max_retries if max_retries is not None else config.OPA_MAX_RETRIES
    return _opa.create_opa_client(
        base_url=base_url if base_url is not None else config.OPA_BASE_URL,
        decision_path=decision_path if decision_path is not None else config.OPA_DECISION_PATH,
        timeout_seconds=timeout,
        max_retries=retries,
        deadline_seconds=deadline_seconds(timeout, retries),
    )
