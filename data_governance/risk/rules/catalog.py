"""The rule catalogue dg serves: sentry's catalogue reader on dg's ``RISK_RULES_SOURCE``.

The reader (the memoized loader, the §6.5 flattened views, filtering, sorting, category
counts) moved to :mod:`sentry.data_rules.catalog` (s-and-p-team/sentry#13). sentry
takes the file as a parameter; what stays in dg is which file: ``RISK_RULES_SOURCE``
(``config.RULES_SOURCE``) when set (on the cluster, the ``rules_source.json`` key of the
``opa-policy`` ConfigMap mounted into the API pod, so the served catalogue is the one
OPA's policy was composed from), else sentry's shipped catalogue. Every function here
is sentry's with that file as its ``source``.

:data:`_RULES_SOURCE` is read at each call, so a test points the catalogue at a fixture
with ``monkeypatch.setattr(catalog, "_RULES_SOURCE", path)``. A missing file raises
:class:`CatalogUnavailable`, never a fallback to the shipped copy.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sentry.data_rules import catalog as _catalog
from sentry.data_rules.catalog import SORT_KEYS, CatalogUnavailable, reload  # noqa: F401
from sentry.severity import ENFORCEMENT_ORDER, RISK_LEVEL_ORDER  # noqa: F401

from data_governance.risk import config

__all__ = [
    "CatalogUnavailable",
    "rules_source",
    "load_rules_source",
    "bundle_version",
    "list_rules",
    "get_rule",
    "category_counts",
    "reload",
    "RISK_LEVEL_ORDER",
    "ENFORCEMENT_ORDER",
    "SORT_KEYS",
]

# The file served: ``RISK_RULES_SOURCE`` when set, else ``None``, sentry's shipped
# catalogue. Tests swap this attribute to point at fixtures.
_RULES_SOURCE: Path | None = Path(config.RULES_SOURCE) if config.RULES_SOURCE else None


def rules_source() -> Path | None:
    """The catalogue file dg serves and composes written policies with (``None``: the
    shipped one), as sentry's ``source`` parameter."""
    return _RULES_SOURCE


def load_rules_source() -> dict[str, Any]:
    """The raw catalogue envelope (``policy_id``, ``version``, ``rules``, ...)."""
    source = rules_source()
    try:
        return _catalog.load_rules_source(source)
    except CatalogUnavailable:
        if config.RULES_SOURCE:
            hint = (
                "RISK_RULES_SOURCE points there; on a cluster the file is the "
                "opa-policy ConfigMap, created by deploy/create-opa-configmap.sh"
            )
        else:
            hint = "the test points the catalogue at a file that is not there"
        raise CatalogUnavailable(f"rule catalog not found at {source}: {hint}") from None


def bundle_version() -> str:
    """The served catalogue's ``version`` field."""
    return load_rules_source().get("version", "")


def list_rules(
    *,
    risk_level: str | Iterable[str] | None = None,
    enforcement: str | Iterable[str] | None = None,
    category: str | Iterable[str] | None = None,
    event_type: str | Iterable[str] | None = None,
    sort_by: str | None = None,
    descending: bool = False,
) -> list[dict[str, Any]]:
    """:func:`sentry.data_rules.catalog.list_rules` over the served catalogue."""
    load_rules_source()  # the missing-file message names dg's setting
    return _catalog.list_rules(
        source=rules_source(),
        risk_level=risk_level,
        enforcement=enforcement,
        category=category,
        event_type=event_type,
        sort_by=sort_by,
        descending=descending,
    )


def get_rule(rule_id: str) -> dict[str, Any] | None:
    """One flattened rule of the served catalogue, or ``None``."""
    load_rules_source()
    return _catalog.get_rule(rule_id, source=rules_source())


def category_counts() -> dict[str, int]:
    """FR-DAS-061: rules per category in the served catalogue."""
    load_rules_source()
    return _catalog.category_counts(source=rules_source())
