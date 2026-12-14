"""Synchronous OPA client for the interaction risk computation engine (issue #101).

Each policy decision evaluates an interaction's span set together. A legacy
bundle with an ambiguous classification failure ID also needs a package
evaluation to read its decision and authored rule set together.

Built on ``httpx`` (a runtime dependency as of this issue — previously
dev-only). Retries on request failure (timeout, connection error, non-2xx)
up to ``max_retries`` additional attempts, then raises a typed error so the
caller can distinguish "OPA is unreachable/erroring" (:class:`OpaRequestError`
/ :class:`OpaTimeoutError`) from "OPA answered but the payload is
unusable" (:class:`OpaResponseError`).
"""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote, urlsplit

import httpx

from data_governance.risk import config
from data_governance.risk.rules.rego import CLASSIFICATION_FAILURE_RULE_ID


class OpaError(Exception):
    """Base class for every error this client raises."""


class OpaTimeoutError(OpaError):
    """OPA did not respond within the configured timeout, even after retries."""


class OpaRequestError(OpaError):
    """The HTTP request failed (connection error or non-2xx status), even
    after retries."""


class OpaResponseError(OpaError):
    """OPA responded with a 2xx status but the body could not be parsed into
    a decision (malformed JSON, missing ``result``, missing required
    field)."""


@dataclasses.dataclass(frozen=True)
class OpaDecision:
    """One parsed OPA policy decision. Compiled bundles identify authored
    firings separately from the full list, which can include a fallback."""

    risk_level: str
    enforcement_type: str | None
    allowed_actions: list[str]
    explanation: str | None
    triggered_rules: list[str]
    confidence: float | None
    policy_version: str | None
    catalog_rule_ids: list[str] | None = None


_SHOWN = 300  # characters of a rejected answer quoted in the error (logged every wake)


def _brief(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= _SHOWN else f"{text[:_SHOWN]}… ({len(text)} chars)"


def _is_text(value: Any) -> bool:
    """A string Postgres TEXT can store: no NUL, and valid UTF-8 (a lone
    surrogate is not)."""
    if not isinstance(value, str) or "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


# Identifiers (risk_level, enforcement_type, rule ids) are indexed columns of
# the risk record: a btree entry holds at most ~2.7 kB, so an over-long one
# fails the record insert after its decision is already cached, and every
# re-delivery reuses that decision. The cap keeps them far from the limit.
_MAX_IDENTIFIER = 256
_LEGACY_FAILURE_ID = re.compile(rf"{CLASSIFICATION_FAILURE_RULE_ID}(?:_[1-9][0-9]*)?")


def _is_identifier(value: Any) -> bool:
    return _is_text(value) and 0 < len(value) <= _MAX_IDENTIFIER


def _optional_str(
    result: dict[str, Any], key: str, accept: Callable[[Any], bool] = _is_text
) -> str | None:
    value = result.get(key)
    if value is not None and not accept(value):
        raise OpaResponseError(f"OPA result {key!r} must be a string: {_brief(result)}")
    return value


def _str_list(
    result: dict[str, Any], key: str, accept: Callable[[Any], bool] = _is_text
) -> list[str]:
    value = result.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(accept(v) for v in value):
        raise OpaResponseError(
            f"OPA result {key!r} must be a list of strings: {_brief(result)}"
        )
    return list(value)


def _confidence(result: dict[str, Any]) -> float | None:
    value = result.get("confidence")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        raise OpaResponseError(
            f"OPA result 'confidence' must be a number in [0, 1]: {_brief(result)}"
        )
    return float(value)


def _parse_decision(body: Any) -> OpaDecision:
    """Parse and shape-check OPA's answer. Every field is checked here, at
    the boundary, so a malformed answer surfaces as :class:`OpaResponseError`
    — which the leg-ready observer turns into a loud hold that an operator
    can fix by reloading the policy — rather than as a ``TypeError`` or
    ``ValueError`` deeper in the engine, which would crash the consumer and
    re-crash it on the same leg. A string must be one Postgres TEXT can
    store (no NUL, valid UTF-8), and an identifier — ``risk_level``,
    ``enforcement_type``, a rule id — one the record's indexes can hold
    (at most 256 characters), or the database write would fail the same
    way. Values are not checked against a vocabulary: ``risk_level`` /
    ``enforcement_type`` are open, policy-owned text (migration 0017), and
    the engine ranks an unknown value last. ``confidence`` may arrive as an
    integer: JSON has one number type."""
    result = body.get("result") if isinstance(body, dict) else None
    if not isinstance(result, dict):
        raise OpaResponseError(f"OPA response missing 'result' object: {_brief(body)}")
    risk_level = result.get("risk_level")
    if risk_level is None:
        raise OpaResponseError(f"OPA result missing required 'risk_level': {_brief(result)}")
    if not _is_identifier(risk_level):
        raise OpaResponseError(
            f"OPA result 'risk_level' must be a non-empty string of at most "
            f"{_MAX_IDENTIFIER} characters: {_brief(result)}"
        )
    return OpaDecision(
        risk_level=risk_level,
        enforcement_type=_optional_str(result, "enforcement_type", _is_identifier),
        allowed_actions=_str_list(result, "allowed_actions"),
        explanation=_optional_str(result, "explanation"),
        triggered_rules=_str_list(result, "triggered_rules", _is_identifier),
        confidence=_confidence(result),
        policy_version=_optional_str(result, "policy_version"),
        catalog_rule_ids=(
            _str_list(result, "catalog_rule_ids", _is_identifier)
            if "catalog_rule_ids" in result else None
        ),
    )


class OpaClient:
    """Thin synchronous wrapper over one ``httpx.Client`` for OPA decision
    calls.

    *http_client* is injected (rather than constructed internally from a base
    URL) so tests can supply an ``httpx.MockTransport``-backed client with no
    real network, and so the caller controls the client's lifecycle
    (connection pooling, close on shutdown).
    """

    def __init__(
        self,
        *,
        http_client: httpx.Client,
        decision_path: str,
        max_retries: int,
    ) -> None:
        self._http_client = http_client
        self._decision_path = decision_path
        self._max_retries = max_retries

    def evaluate(
        self,
        *,
        interaction_id: str,
        opa_input: dict[str, Any],
    ) -> OpaDecision:
        """Evaluate the interaction and return the parsed decision.

        *opa_input* is the schema-conformant payload built by
        :func:`data_governance.risk.engine.utils.build_opa_input` — this
        method adds only the ``interaction_id`` routing key alongside it
        (OPA needs to know which interaction it is evaluating, but that is
        not part of ``opa_input.schema.json`` itself, which describes the
        event being evaluated, not routing metadata) and never mutates the
        dict it was given.

        Retries up to ``max_retries`` additional times (so ``max_retries=2``
        means at most 3 attempts total) on a timeout, connection error, or
        non-2xx status. A response-parsing failure (malformed JSON, missing
        required field) is NOT retried — retrying an unparseable response
        from a reachable, responding OPA would not help.
        """
        payload = {
            "input": {
                "interaction_id": interaction_id,
                **opa_input,
            }
        }

        decision = _parse_decision(self._post(self._decision_path, payload))
        if (
            decision.catalog_rule_ids is None
            and self._decision_path.lstrip("/").startswith("v1/data/")
            and any(_LEGACY_FAILURE_ID.fullmatch(rule_id) for rule_id in decision.triggered_rules)
            and any(flow.get("classification_failure_reason") for flow in opa_input.get("flows", {}).values())
        ):
            # Evaluate both documents together so they share one OPA policy revision.
            endpoint = urlsplit(self._decision_path)
            package_path, decision_name = endpoint.path.rstrip("/").rsplit("/", 1)
            body = self._post(endpoint._replace(path=package_path).geturl(), payload)
            package = body.get("result") if isinstance(body, dict) else None
            if not isinstance(package, dict):
                raise OpaResponseError("OPA response missing policy package")
            decision = _parse_decision({"result": package.get(unquote(decision_name))})
            if decision.catalog_rule_ids is not None or "triggered_rules" not in package:
                return decision  # A current or custom policy may supply only its own decision.
            rule_ids = package["triggered_rules"]
            if not isinstance(rule_ids, list) or not all(_is_identifier(rule_id) for rule_id in rule_ids):
                raise OpaResponseError("OPA triggered_rules must be a list of rule IDs")
            if not set(rule_ids).issubset(decision.triggered_rules):
                raise OpaResponseError("OPA authored rules disagree with the policy decision")
            return dataclasses.replace(decision, catalog_rule_ids=sorted(rule_ids))
        return decision

    def _post(self, path: str, payload: dict[str, Any]) -> Any:
        last_timeout: httpx.TimeoutException | None = None
        last_request_error: Exception | None = None
        attempts = self._max_retries + 1
        for _ in range(attempts):
            try:
                response = self._http_client.post(path, json=payload)
            except httpx.TimeoutException as exc:
                last_timeout = exc
                continue
            except httpx.HTTPError as exc:
                last_request_error = exc
                continue

            if response.status_code // 100 != 2:
                last_request_error = OpaRequestError(
                    f"OPA returned status {response.status_code}: {_brief(response.text)}"
                )
                continue

            try:
                return response.json()
            except (json.JSONDecodeError, ValueError, RecursionError) as exc:
                raise OpaResponseError(
                    f"OPA response was not valid JSON: {exc}"
                ) from exc
        if last_timeout is not None:
            raise OpaTimeoutError(
                f"OPA did not respond after {attempts} attempt(s)"
            ) from last_timeout
        raise OpaRequestError(
            f"OPA request failed after {attempts} attempt(s)"
        ) from last_request_error


def create_opa_client(
    *,
    base_url: str | None = None,
    decision_path: str | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> OpaClient:
    """Build an :class:`OpaClient` wired to a real ``httpx.Client``, reading
    defaults from :mod:`data_governance.risk.config`. This is what
    production callers of ``compute_interaction_risk`` use; tests that need
    control over the transport construct an :class:`OpaClient` directly.
    """
    http_client = httpx.Client(
        base_url=base_url if base_url is not None else config.OPA_BASE_URL,
        timeout=(
            timeout_seconds if timeout_seconds is not None else config.OPA_TIMEOUT_SECONDS
        ),
    )
    return OpaClient(
        http_client=http_client,
        decision_path=decision_path if decision_path is not None else config.OPA_DECISION_PATH,
        max_retries=max_retries if max_retries is not None else config.OPA_MAX_RETRIES,
    )
