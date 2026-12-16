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

import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from sentry.data_rules import catalog as _catalog
from sentry.data_rules.catalog import SORT_KEYS, CatalogUnavailable, reload  # noqa: F401
from sentry.severity import ENFORCEMENT_ORDER, RISK_LEVEL_ORDER  # noqa: F401

from data_governance.risk import config

__all__ = [
    "CatalogUnavailable",
    "log_bare_agent_names",
    "rules_source",
    "load_rules_source",
    "bundle_version",
    "effective_rules_source",
    "rules_by_id",
    "served_source",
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


#: Bare agent names logged per warning line (:func:`log_bare_agent_names`).
BARE_NAMES_PER_LINE = 20


def _shown(name: str) -> str:
    """*name* as a log line shows it: whole, escaped as JSON when it holds a character a log line
    should not (a newline, a control character), so one name never forges another line."""
    return name if name.isprintable() and ", " not in name else json.dumps(name)


def log_bare_agent_names() -> list[str]:
    """Log, once at start, every agent name of the configured operator catalogue (:func:`load_rules_source`:
    ``RISK_RULES_SOURCE``, else the shipped one) that is no workload identity (#420 review 5, 12,
    :func:`.agents.catalogue_bare_names`): they compile, but match no agent, with written policies off or on,
    until spelled ``namespace:name`` and the catalogue is recompiled and published. The whole inventory, each
    name whole, :data:`BARE_NAMES_PER_LINE` names per warning line, the first line naming the count and the
    fix (#433 review, 14). The names found."""
    from data_governance.risk.rules import agents  # noqa: PLC0415

    names = agents.catalogue_bare_names(load_rules_source())
    log = logging.getLogger(__name__)
    batches = [names[i:i + BARE_NAMES_PER_LINE] for i in range(0, len(names), BARE_NAMES_PER_LINE)]
    for n, batch in enumerate(batches):
        shown = ", ".join(_shown(name) for name in batch)
        if n == 0:
            log.warning(
                "rule catalogue (%s): %d agent name(s) in processing_agents have no namespace (%s%s) and match no "
                "agent: the engine names an agent namespace:name; spell them so in the catalogue JSON, then "
                "recompile and publish it (deploy/create-opa-configmap.sh; docs/policy-text-rules.md, Upgrading)",
                rules_source() or "the shipped catalogue", len(names), shown,
                f"; names 1 to {len(batch)}, the rest on the next {len(batches) - 1} line(s)" if len(batches) > 1
                else "")
        else:
            start = n * BARE_NAMES_PER_LINE
            log.warning("rule catalogue: agent names with no namespace, %d to %d of %d: %s",
                        start + 1, start + len(batch), len(names), shown)
    return names


def effective_rules_source(tx: Any = None) -> dict[str, Any]:
    """The rules dg enforces (module docstring): with written policies off, the catalogue
    file's envelope; with them on, the composed policy's (its ``version`` the composed
    version OPA's decisions carry). Raises what reading the store raises: never the
    shipped rules in place of written ones: a store that cannot be read is
    :class:`CatalogUnavailable` (the API's 503), as a missing catalogue file is. *tx*, a caller's
    open transaction, is the one the store is read in (:func:`written.effective_policy`)."""
    envelope = load_rules_source()  # the missing-file message names dg's setting
    if not config.WRITTEN_POLICIES:
        return envelope
    from data_governance.risk.rules import written  # noqa: PLC0415 — written imports this module

    try:
        return written.effective_policy(tx)
    except CatalogUnavailable:
        raise
    except Exception as exc:  # noqa: BLE001 — any failure to read the store fails closed
        raise CatalogUnavailable(f"the written rules could not be read ({type(exc).__name__})") from exc


def served_source(tx: Any = None) -> _catalog.Source:
    """What sentry's catalogue functions read for the rules served: the catalogue file (its
    path, or ``None`` for the shipped one) with written policies off, else the composed
    policy's envelope, in memory (sentry's ``Source`` takes either, s-and-p-team/sentry#23)."""
    if not config.WRITTEN_POLICIES:
        load_rules_source()  # the missing-file message names dg's setting
        return rules_source()
    return effective_rules_source(tx)


def bundle_version(*, source: _catalog.Source = None) -> str:
    """The ``version`` of the rules served (:func:`effective_rules_source`)."""
    return _catalog.bundle_version(source=served_source() if source is None else source)


def rules_by_id(*, source: _catalog.Source = None, tx: Any = None) -> dict[str, dict[str, Any]]:
    """Every rule served, flattened, by ``rule_id``: one read for a caller that looks
    many up (the metrics, the alerts). *tx*: a caller inside a transaction reads the store
    in it (:func:`served_source`), never on a second connection."""
    found: dict[str, dict[str, Any]] = {}
    for rule in _catalog.list_rules(source=served_source(tx) if source is None else source):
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
    source: _catalog.Source = None,
) -> list[dict[str, Any]]:
    """:func:`sentry.data_rules.catalog.list_rules` over the rules served."""
    return _catalog.list_rules(
        source=served_source() if source is None else source, risk_level=risk_level, enforcement=enforcement, category=category,
        event_type=event_type, sort_by=sort_by, descending=descending,
    )


def get_rule(rule_id: str, *, source: _catalog.Source = None) -> dict[str, Any] | None:
    """One flattened rule of the rules served, or ``None``."""
    return _catalog.get_rule(rule_id, source=served_source() if source is None else source)


def category_counts(*, source: _catalog.Source = None) -> dict[str, int]:
    """FR-DAS-061: rules per category in the rules served."""
    return _catalog.category_counts(source=served_source() if source is None else source)
