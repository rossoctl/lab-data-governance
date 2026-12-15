"""OPA's input for one interaction, and the pure risk functions around it.

Moved to :mod:`sentry.data_rules.opa_input` (s-and-p-team/sentry#13). This module
re-exports it, so the old import path keeps working; patch the names on
:mod:`sentry.data_rules.opa_input`, not here.

:func:`build_opa_input` and :func:`fingerprint` keep the signatures they had here
(#419's re-review): sentry's require a destination catalogue, and these supply dg's
operator catalogue when none is given, its internal entries *internal_patterns*
(default ``RISK_INTERNAL_URL_WHITELIST_PATTERNS``), as before the move. So
``fingerprint([], {})`` and ``build_opa_input(..., internal_patterns=[...])`` still work.
"""

from __future__ import annotations

from typing import Any

from sentry.data_rules import opa_input as _oi
from sentry.data_rules.opa_input import (  # noqa: F401
    AnchorFacts,
    classification_summary,
    ENFORCEMENT_ORDER,
    LegEvidence,
    legs_evidenced,
    matches_internal_whitelist,
    NO_PAYLOAD,
    PENDING,
    PolicyDecision,
    quantize_confidence,
    RISK_LEVEL_ORDER,
    severity_max,
    stricter,
    strictest,
)

__all__ = [
    "AnchorFacts", "build_opa_input", "classification_summary", "ENFORCEMENT_ORDER", "fingerprint", "LegEvidence",
    "legs_evidenced", "matches_internal_whitelist", "NO_PAYLOAD", "PENDING", "PolicyDecision", "quantize_confidence",
    "RISK_LEVEL_ORDER", "severity_max", "stricter", "strictest",
]


def _catalogue(catalogue: Any, internal_patterns: list[str] | None) -> Any:
    """*catalogue*, else dg's operator catalogue with *internal_patterns* as its internal entries
    (``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` when ``None``), what the pre-move default was."""
    if catalogue is not None:
        return catalogue
    from data_governance.risk import destinations  # noqa: PLC0415 — destinations imports the db layer

    return destinations.default_catalogue(internal_patterns)


def build_opa_input(*, internal_patterns: list[str] | None = None, catalogue: Any = None, **kwargs: Any) -> dict:
    """:func:`sentry.data_rules.opa_input.build_opa_input`, *catalogue* defaulted (module docstring)."""
    return _oi.build_opa_input(catalogue=_catalogue(catalogue, internal_patterns), **kwargs)


def fingerprint(legs: list, classifications: dict, anchor: Any = None, inherited: Any = None, *,
                internal_patterns: list[str] | None = None, catalogue: Any = None, **kwargs: Any) -> str:
    """:func:`sentry.data_rules.opa_input.fingerprint`, *catalogue* defaulted (module docstring)."""
    return _oi.fingerprint(legs, classifications, anchor, inherited,
                           catalogue=_catalogue(catalogue, internal_patterns), **kwargs)
