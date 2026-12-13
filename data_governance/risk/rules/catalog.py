"""The rule catalogue dg serves: sentry's catalogue reader on dg's ``RISK_RULES_SOURCE``.

The reader (the memoized loader, the §6.5 flattened views, filtering, sorting, category
counts) moved to :mod:`sentry.data_rules.catalog` (s-and-p-team/sentry#13). sentry
takes the file as a parameter; what stays in dg is which file: ``RISK_RULES_SOURCE``
(``config.RULES_SOURCE``) when set (on the cluster, the ``rules_source.json`` key of the
``opa-policy`` ConfigMap mounted into the API pod, so the served catalogue is the one
OPA's policy was composed from), else sentry's shipped catalogue. Every function here
is sentry's with that file as its ``source``.

**The rules served are the ones enforced** (#419's review, S6). With written policies
on (``RISK_WRITTEN_POLICIES``), OPA decides with the composed policy: the organisation's
written rules in place of the catalogue's once one is written, and every agent's
(``org/<id>``, ``agent/<agent>/<id>``). :func:`effective_rules_source` is that policy, read
from the store at each call, and every function below (``GET /risk/rules*``, the risk
metrics, the alerts) reads it; with the switch off it is the catalogue file, as before.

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
    "effective_rules_source",
    "rules_by_id",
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


def effective_rules_source() -> dict[str, Any]:
    """The rules dg enforces (module docstring): with written policies off, the catalogue
    file's envelope; with them on, the composed policy's (its ``version`` the composed
    version OPA's decisions carry). Raises what reading the store raises: never the
    shipped rules in place of written ones."""
    envelope = load_rules_source()  # the missing-file message names dg's setting
    if not config.WRITTEN_POLICIES:
        return envelope
    from data_governance.risk.rules import written  # noqa: PLC0415 — written imports this module

    return written.effective_policy()


def _flattened(envelope: dict[str, Any]) -> list[dict[str, Any]]:
    return [_catalog._flatten_rule(rule) for rule in envelope.get("rules") or []]


def bundle_version() -> str:
    """The ``version`` of the rules served (:func:`effective_rules_source`)."""
    return effective_rules_source().get("version", "")


def rules_by_id() -> dict[str, dict[str, Any]]:
    """Every rule served, flattened, by ``rule_id``: one read for a caller that looks
    many up (the metrics, the alerts)."""
    found: dict[str, dict[str, Any]] = {}
    for rule in _flattened(effective_rules_source()):
        found.setdefault(rule["rule_id"], rule)  # the first of an id, as sentry's get_rule
    return found


def list_rules(
    *,
    risk_level: str | Iterable[str] | None = None,
    enforcement: str | Iterable[str] | None = None,
    category: str | Iterable[str] | None = None,
    event_type: str | Iterable[str] | None = None,
    sort_by: str | None = None,
    descending: bool = False,
) -> list[dict[str, Any]]:
    """:func:`sentry.data_rules.catalog.list_rules` over the rules served
    (:func:`effective_rules_source`): the same flattening, filters and order."""
    envelope = effective_rules_source()
    if not config.WRITTEN_POLICIES:
        return _catalog.list_rules(
            source=rules_source(), risk_level=risk_level, enforcement=enforcement, category=category,
            event_type=event_type, sort_by=sort_by, descending=descending,
        )
    if sort_by is not None and sort_by not in SORT_KEYS:
        raise ValueError(f"sort_by must be one of {sorted(SORT_KEYS)}, got {sort_by!r}")
    risk_level, enforcement = _catalog._criterion(risk_level), _catalog._criterion(enforcement)
    category, event_type = _catalog._criterion(category), _catalog._criterion(event_type)
    rules = [
        rule
        for rule in _flattened(envelope)
        if _catalog._accepts(rule["risk_level"], risk_level)
        and _catalog._accepts(rule["enforcement"], enforcement)
        and _catalog._accepts(rule["event_type"], event_type)
        and (category is None or any(_catalog._accepts(c, category) for c in rule["categories"]))
    ]
    if sort_by is not None:
        key = _catalog._sort_key(sort_by)
        present = sorted((rule for rule in rules if key(rule) is not None), key=key, reverse=descending)
        rules = present + [rule for rule in rules if key(rule) is None]
    return rules


def get_rule(rule_id: str) -> dict[str, Any] | None:
    """One flattened rule of the rules served, or ``None``."""
    return rules_by_id().get(rule_id)


def category_counts() -> dict[str, int]:
    """FR-DAS-061: rules per category in the rules served."""
    counts: dict[str, int] = {}
    for rule in list_rules():
        for name in {c for c in rule["categories"] if _catalog._hashable(c)}:
            counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items()))
