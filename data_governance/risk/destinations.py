"""dg's destination catalogue: sentry's catalogue on dg's settings and dg's Postgres.

The catalogue itself (entries, who may write what, which entry decides a host) moved to
:mod:`sentry.data_rules.destinations` (s-and-p-team/sentry#13) and is re-exported here,
so the old import path keeps working; patch it on :mod:`sentry.data_rules.destinations`.
The contract is docs/policy-text-rules.md section 3.

What stays in dg is where the entries come from:

- **the operator:** ``RISK_DESTINATIONS_SOURCE`` when set, else sentry's shipped
  ``destinations.json``, plus ``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` as internal
  entries (:func:`operator_entries`, :func:`default_catalogue`), read at each call;
- **a writer:** the ``destination_entries`` table (dg's migration 0034), through
  sentry's :class:`~sentry.store.postgres.PostgresDestinationStore` on dg's own pool
  (:func:`store`);
- :func:`current`: both, re-read at most every ``RISK_DESTINATIONS_TTL_SECONDS``
  (default 5; sentry's :class:`~sentry.store.CachedCatalogue`), so a writer's change
  reaches another process (the risk engine) within that time. A write through :func:`replace_written` or :func:`remove_written` clears
  this process's copy at once. Only with ``RISK_WRITTEN_POLICIES=on``: with it off the
  catalogue is the operator's alone, and ``destination_entries`` is never read, so
  entries written while it was on decide nothing once an operator switches it off.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from sentry.data_rules.destinations import (  # noqa: F401
    OPERATOR,
    SINGLE_LABEL_HOST,
    UNKNOWN_HOST,
    Catalogue,
    Entry,
    EntryRefused,
    Resolved,
    check_source,
    hostname,
    is_service_name,
    load_operator_entries,
    trust_level_category,
    validate_entry,
)
from sentry.store import CachedCatalogue
from sentry.store.interfaces import DestinationStore
from sentry.store.postgres import PostgresDestinationStore

from data_governance import db
from data_governance.risk import config

__all__ = [
    "OPERATOR",
    "Entry",
    "EntryRefused",
    "Resolved",
    "Catalogue",
    "validate_entry",
    "operator_entries",
    "default_catalogue",
    "store",
    "current",
    "written_entries",
    "replace_written",
    "remove_written",
    "trust_level_category",
    "hostname",
]


def source_path() -> Path | None:
    """The operator's catalogue file: ``RISK_DESTINATIONS_SOURCE``, else ``None``
    (sentry's shipped ``destinations.json``)."""
    override = os.environ.get("RISK_DESTINATIONS_SOURCE")
    return Path(override) if override else None


def operator_entries(whitelist: Sequence[str] | None = None) -> list[Entry]:
    """The operator's entries: the catalogue file's, then the whitelist's patterns
    (``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` unless *whitelist*)."""
    patterns = config.INTERNAL_URL_WHITELIST_PATTERNS if whitelist is None else whitelist
    return load_operator_entries(source_path(), internal_patterns=patterns)


def default_catalogue(whitelist: Sequence[str] | None = None) -> Catalogue:
    """The operator's entries alone."""
    return Catalogue(operator_entries(whitelist))


_STORE = PostgresDestinationStore(db.SharedPool())  # type: ignore[arg-type]


def store() -> PostgresDestinationStore:
    """The written entries' store: ``destination_entries`` on dg's pool."""
    return _STORE


def written_entries() -> list[Entry]:
    return _STORE.written_entries()


def replace_written(source: str, raw_entries: Any) -> list[Entry]:
    """Replace every entry of *source* with *raw_entries*, all or none."""
    entries = _STORE.replace_written(source, raw_entries)
    _CACHE.clear()
    return entries


def remove_written(source: str) -> int:
    removed = _STORE.remove_written(source)
    _CACHE.clear()
    return removed


_TTL = float(os.environ.get("RISK_DESTINATIONS_TTL_SECONDS", "5"))

# The live catalogue, the operator's file and patterns read from dg's settings at
# import (as the whitelist always was). The operator's file is read again at a refresh
# (every RISK_DESTINATIONS_TTL_SECONDS) when it changed, as dg's catalogue did before
# sentry held it (#420 review 5, 11), so an edit reaches /resolve and the engine within the TTL.
_CACHE = CachedCatalogue(
    _STORE,
    ttl=_TTL,
    path=source_path(),
    internal_patterns=config.INTERNAL_URL_WHITELIST_PATTERNS,
    reread_operator=True,
)


class _NoWrittenEntries(DestinationStore):
    """The store of a catalogue with written policies off: nothing is written."""

    def written_entries(self) -> list[Entry]:
        return []

    def replace_written(self, source: str, raw_entries: Any) -> list[Entry]:  # pragma: no cover
        raise EntryRefused("written policies are off (RISK_WRITTEN_POLICIES)")

    def remove_written(self, source: str) -> int:  # pragma: no cover
        raise EntryRefused("written policies are off (RISK_WRITTEN_POLICIES)")


# The operator's entries alone, for RISK_WRITTEN_POLICIES=off: refreshed on the same TTL (no
# store is read), so an edit of the operator's file reaches it too (#420 review 5, 11).
_OPERATOR_ONLY = CachedCatalogue(
    _NoWrittenEntries(),
    ttl=_TTL,
    path=source_path(),
    internal_patterns=config.INTERNAL_URL_WHITELIST_PATTERNS,
    reread_operator=True,
)


def current() -> Catalogue:
    """With written policies on (``RISK_WRITTEN_POLICIES``), the operator's entries and
    every writer's, as stored; with them off, the operator's alone, and no read of
    ``destination_entries``."""
    if config.WRITTEN_POLICIES:
        return _CACHE.get()
    return _OPERATOR_ONLY.get()
