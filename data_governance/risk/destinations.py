"""The destination catalogue (issue #394, docs/policy-text-rules.md section 3).

It gives a call's destination its types, category and trust level, from the
host the call went to. It replaces the internal whitelist: the patterns of
``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` become operator entries meaning what
they meant (internal, trust level ``UNKNOWN``).

Entries come from two kinds of source:

- **the operator:** the catalogue file (``_policy_data/destinations.json``,
  or ``RISK_DESTINATIONS_SOURCE``), which ships with the common hosts, plus
  the whitelist's patterns;
- **a writer:** another system, through the API, stored in
  ``destination_entries``. A written entry is never trusted and never
  internal; a writer replaces or removes only its own entries.

Which entry decides a host: any matching operator entry wins over every
written one; among one kind, the most specific pattern; between equally
specific ones, the more cautious (untrusted before trusted, public before
external before internal), then the source by name. A host no entry names
is external and untrusted, as before; a single-label host (a cluster Service
short name) is internal with trust level ``UNKNOWN`` unless an operator entry
names it.
"""

from __future__ import annotations

import dataclasses
import fnmatch
import ipaddress
import json
import os
import re
import threading
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

__all__ = [
    "OPERATOR",
    "Entry",
    "EntryRefused",
    "Resolved",
    "Catalogue",
    "validate_entry",
    "load_operator_entries",
    "default_catalogue",
    "current",
    "written_entries",
    "replace_written",
    "remove_written",
    "trust_level_category",
    "hostname",
]

OPERATOR = "operator"

_SCHEMA_PATH = Path(__file__).parent / "rules" / "schema" / "policy.schema.json"
_PACKAGED_SOURCE = Path(__file__).parent / "rules" / "_policy_data" / "destinations.json"

_SCHEMA = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
_TYPES = frozenset(_SCHEMA["$defs"]["dataDestinationTypeValues"]["enum"])
_TRUST_LEVELS = frozenset(v for v in _SCHEMA["$defs"]["trustLevelValues"]["enum"] if v)
_CATEGORIES = ("internal", "external", "public")
_WRITTEN_CATEGORIES = ("external", "public")
_SOURCE_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,62}")

# More exposed first: the cautious answer between two equal entries.
_EXPOSURE = {"public": 0, "external": 1, "internal": 2}

# A Kubernetes Service name (an RFC 1035 label); see utils._SERVICE_NAME.
_SERVICE_NAME = re.compile(r"[a-z]([-a-z0-9]{0,61}[a-z0-9])?")

_ENTRY_FIELDS = {
    "host_pattern", "data_destination_types", "data_destination_category",
    "data_destination_trust_level",
}


class EntryRefused(ValueError):
    """An entry the catalogue does not take, with why."""


def trust_level_category(level: str) -> str:
    """``TRUSTED`` for every ``TRUSTED_*`` level, else ``UNTRUSTED`` — the
    policy's ``trust_level_category.default_mapping``."""
    return "TRUSTED" if level.startswith("TRUSTED") else "UNTRUSTED"


@dataclasses.dataclass(frozen=True)
class Entry:
    host_pattern: str
    data_destination_types: tuple[str, ...]
    data_destination_category: str
    data_destination_trust_level: str
    source: str = OPERATOR

    def as_dict(self) -> dict[str, Any]:
        return {
            "host_pattern": self.host_pattern,
            "data_destination_types": list(self.data_destination_types),
            "data_destination_category": self.data_destination_category,
            "data_destination_trust_level": self.data_destination_trust_level,
            "source": self.source,
        }


def _check_source(source: str) -> str:
    if not isinstance(source, str) or not _SOURCE_NAME.fullmatch(source):
        raise EntryRefused(f"source {source!r} is not a name of lower-case letters, digits, '.', '_' or '-'")
    return source


def validate_entry(raw: Any, *, source: str) -> Entry:
    """*raw* as an :class:`Entry` of *source*, or :class:`EntryRefused`.

    A written entry (any source but the operator) may not be trusted nor
    internal: dg refuses it rather than changing it."""
    _check_source(source)
    if not isinstance(raw, dict):
        raise EntryRefused("an entry is an object")
    extra = set(raw) - _ENTRY_FIELDS - {"source"}
    if extra:
        raise EntryRefused(f"unknown field(s): {', '.join(sorted(extra))}")
    missing = _ENTRY_FIELDS - set(raw)
    if missing:
        raise EntryRefused(f"missing field(s): {', '.join(sorted(missing))}")
    if raw.get("source", source) != source:
        raise EntryRefused(f"the entry names source {raw['source']!r}, not {source!r}")
    pattern = raw["host_pattern"]
    if not isinstance(pattern, str) or not pattern.strip() or pattern != pattern.strip():
        raise EntryRefused("host_pattern is a non-empty string without surrounding spaces")
    types = raw["data_destination_types"]
    if not isinstance(types, list) or not types or not all(isinstance(t, str) for t in types):
        raise EntryRefused("data_destination_types is a non-empty list of destination types")
    unknown = [t for t in types if t not in _TYPES]
    if unknown:
        raise EntryRefused(f"unknown destination type(s): {', '.join(unknown)}")
    category = raw["data_destination_category"]
    level = raw["data_destination_trust_level"]
    if level not in _TRUST_LEVELS:
        raise EntryRefused(f"unknown trust level {level!r}")
    if source == OPERATOR:
        if category not in _CATEGORIES:
            raise EntryRefused(f"data_destination_category is one of {', '.join(_CATEGORIES)}")
    else:
        if category not in _WRITTEN_CATEGORIES:
            raise EntryRefused(
                f"a written entry's category is external or public, never {category!r}: "
                "only the operator makes a destination internal"
            )
        if trust_level_category(level) == "TRUSTED":
            raise EntryRefused(
                f"a written entry is never trusted ({level}): only the operator trusts a destination"
            )
    return Entry(pattern.lower(), tuple(dict.fromkeys(types)), category, level, source)


def hostname(host: str) -> str:
    """The lower-cased hostname of *host* (a ``host[:port]`` or a URL), as the
    risk engine reads it (``utils._hostname``)."""
    from data_governance.risk.engine import utils  # noqa: PLC0415 — utils imports this module

    return utils._hostname(host)  # noqa: SLF001


def _network(pattern: str) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(pattern, strict=False)
    except ValueError:
        return None


def _address(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _specificity(entry: Entry, host: str) -> tuple[int, int] | None:
    """How specifically *entry* names *host*, or ``None`` when it does not:
    an exact name over a glob, more literal characters over fewer, a longer
    prefix over a shorter. An address pattern matches only an IP literal and
    a glob only a DNS name (as the whitelist did)."""
    if not host:
        return None
    network = _network(entry.host_pattern)
    address = _address(host)
    if network is not None:
        if address is not None and address in network:
            return (1, network.prefixlen)
        return None
    if address is not None or not fnmatch.fnmatch(host, entry.host_pattern):
        return None
    if not any(c in entry.host_pattern for c in "*?["):
        return (2, len(entry.host_pattern))
    return (1, sum(1 for c in entry.host_pattern if c not in "*?[]"))


@dataclasses.dataclass(frozen=True)
class Resolved:
    """What dg knows of a destination host."""

    types: tuple[str, ...]
    category: str
    trust_level: str
    entry: Entry | None = None

    def destination_fields(self) -> dict[str, Any]:
        return {
            "data_destination_types": list(self.types),
            "data_destination_categories": [self.category],
            "data_destination_trust_level": self.trust_level,
            "data_destination_trust_level_category": trust_level_category(self.trust_level),
        }


UNKNOWN_HOST = Resolved(("unknown",), "external", "UNTRUSTED_EXTERNAL")
SINGLE_LABEL_HOST = Resolved(("unknown",), "internal", "UNKNOWN")


class Catalogue:
    """Operator and written entries, and the rule that picks one for a host."""

    def __init__(self, entries: Iterable[Entry]) -> None:
        self.entries: tuple[Entry, ...] = tuple(entries)

    def _best(self, host: str, entries: Iterable[Entry]) -> Entry | None:
        ranked = []
        for entry in entries:
            spec = _specificity(entry, host)
            if spec is not None:
                cautious = (
                    trust_level_category(entry.data_destination_trust_level) == "TRUSTED",
                    _EXPOSURE[entry.data_destination_category],
                    entry.source,
                    entry.host_pattern,
                )
                ranked.append(((-spec[0], -spec[1], *cautious), entry))
        return min(ranked, key=lambda pair: pair[0])[1] if ranked else None

    def resolve(self, host: str) -> Resolved:
        """The destination *host* (``host[:port]`` or a URL) is, by the
        rule in the module docstring."""
        name = hostname(host)
        entry = self._best(name, (e for e in self.entries if e.source == OPERATOR))
        if entry is None and name and _SERVICE_NAME.fullmatch(name):
            return SINGLE_LABEL_HOST
        if entry is None:
            entry = self._best(name, (e for e in self.entries if e.source != OPERATOR))
        if entry is None:
            return UNKNOWN_HOST
        return Resolved(entry.data_destination_types, entry.data_destination_category,
                        entry.data_destination_trust_level, entry)


def _whitelist_entries(patterns: Sequence[str]) -> list[Entry]:
    """Today's whitelist patterns as operator entries with their old meaning."""
    return [Entry(p.lower(), ("unknown",), "internal", "UNKNOWN", OPERATOR) for p in patterns if p]


def _source_path() -> Path:
    override = os.environ.get("RISK_DESTINATIONS_SOURCE")
    return Path(override) if override else _PACKAGED_SOURCE


def load_operator_entries(
    path: str | os.PathLike[str] | None = None,
    whitelist: Sequence[str] | None = None,
) -> list[Entry]:
    """The operator's entries: the catalogue file's, then the whitelist's
    patterns (``RISK_INTERNAL_URL_WHITELIST_PATTERNS`` unless *whitelist*)."""
    from data_governance.risk import config  # noqa: PLC0415

    document = json.loads(Path(path or _source_path()).read_text(encoding="utf-8"))
    entries = [validate_entry(raw, source=OPERATOR) for raw in document["entries"]]
    patterns = config.INTERNAL_URL_WHITELIST_PATTERNS if whitelist is None else whitelist
    return entries + _whitelist_entries(patterns)


def default_catalogue(whitelist: Sequence[str] | None = None) -> Catalogue:
    """The operator's entries alone."""
    return Catalogue(load_operator_entries(whitelist=whitelist))


# --- written entries (Postgres, destination_entries) --------------------------

_SELECT_SQL = (
    "SELECT host_pattern, data_destination_types, data_destination_category, "
    "data_destination_trust_level, source FROM destination_entries ORDER BY source, host_pattern"
)


def written_entries(tx) -> list[Entry]:
    return [Entry(r[0], tuple(r[1]), r[2], r[3], r[4]) for r in tx.fetch_all(_SELECT_SQL)]


def replace_written(tx, source: str, raw_entries: Any) -> list[Entry]:
    """Replace every entry of *source* with *raw_entries*, all or none."""
    if source == OPERATOR:
        raise EntryRefused("the operator's entries are the catalogue file, not written through the API")
    if not isinstance(raw_entries, list):
        raise EntryRefused("entries is a list")
    entries, errors = [], []
    for i, raw in enumerate(raw_entries):
        try:
            entries.append(validate_entry(raw, source=source))
        except EntryRefused as exc:
            errors.append(f"entries[{i}]: {exc}")
    patterns = [e.host_pattern for e in entries]
    dupes = sorted({p for p in patterns if patterns.count(p) > 1})
    if dupes:
        errors.append(f"host_pattern(s) given twice: {', '.join(dupes)}")
    if errors:
        raise EntryRefused("; ".join(errors))
    tx.execute("DELETE FROM destination_entries WHERE source = %s", (source,))
    tx.execute_many(
        "INSERT INTO destination_entries (source, host_pattern, data_destination_types, "
        "data_destination_category, data_destination_trust_level) VALUES (%s, %s, %s, %s, %s)",
        [(e.source, e.host_pattern, list(e.data_destination_types), e.data_destination_category,
          e.data_destination_trust_level) for e in entries],
    )
    _CACHE.clear()
    return entries


def remove_written(tx, source: str) -> int:
    _check_source(source)
    if source == OPERATOR:
        raise EntryRefused("the operator's entries are the catalogue file, not written through the API")
    row = tx.fetch_one(
        "WITH gone AS (DELETE FROM destination_entries WHERE source = %s RETURNING 1) "
        "SELECT count(*) FROM gone", (source,),
    )
    _CACHE.clear()
    return int(row[0]) if row else 0


class _Cache:
    """The whole catalogue, re-read at most every *ttl* seconds: a writer's
    change reaches another process (the risk engine) within that time."""

    def __init__(self, ttl: float) -> None:
        self.ttl = ttl
        self._lock = threading.Lock()
        self._value: tuple[float, Catalogue] | None = None

    def clear(self) -> None:
        with self._lock:
            self._value = None

    def get(self) -> Catalogue:
        from data_governance import db  # noqa: PLC0415

        with self._lock:
            if self._value is not None and time.monotonic() - self._value[0] < self.ttl:
                return self._value[1]
        with db.transaction() as tx:
            written = written_entries(tx)
        catalogue = Catalogue([*load_operator_entries(), *written])
        with self._lock:
            self._value = (time.monotonic(), catalogue)
        return catalogue


_CACHE = _Cache(float(os.environ.get("RISK_DESTINATIONS_TTL_SECONDS", "5")))


def current() -> Catalogue:
    """The operator's entries and every writer's, as stored."""
    return _CACHE.get()
