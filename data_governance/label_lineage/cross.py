"""Label lineage across conversations: what a persistent entity received, and the
values it sends again (rules R1-R9).

- :class:`Holding` — one time a persistent entity received a labelled value: the
  occurrence at the leg it received, the record that held the value there, the
  interval in event time it is valid for, and how the leg knew the label.
- :class:`Memory` — the holdings of the entities one derivation reads, indexed by
  entity and value text; :meth:`Memory.found` searches one payload at its start
  boundaries, one lookup per distinct held length.
- :func:`leaving` — the match at a payload a persistent entity sends: by text,
  asserted by origin under the rule table, at most a fixed number of edges per value.
- :func:`records` — where a value's record is in a structured payload (R4).

The limits, each unset by default and each applied at the leaving leg:
holdings per entity (more occurrences valid at the payload's time than the limit: nothing
is searched), payload bytes (only the first bytes of the projected payload are searched; what
is found there is asserted, at a level the whole text could raise; with the candidates
limit also set, the candidates counted are the prefix's, so the prefix can assert what
the whole text, over that limit, would not), candidates per payload (more candidates
than the limit: nothing is asserted; a candidate is one holding found at one place of
the payload). A leg
a limit cut is marked with the limit's name (:data:`LIMITS`); a cut result is never
silently partial. No limit has a default number, because none can be reasoned to
without traffic: the producer already caps a payload (``max_payload_bytes``, 4096 by
default), the cap on edges per value bounds the edges one value draws, and how many values an entity
holds at once is its arrival rate times the retention, which nothing here knows.

The rule table: in one record of the in-leg, no anchoring identifier among the
matched values draws nothing; one anchoring identifier alone is *value-only*; an
anchoring identifier and another matched value of the same record are
*corroborated*. A value without a record (an unstructured payload, part of a longer
string) is value-only at most. Pure: the driver loads the holdings, the fold calls
this module, nothing here reads the database or the clock (:func:`configured` checks
that the retention fits the calendar from the latest time a leg can carry).
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import os
from collections import defaultdict
from collections.abc import Iterable, Mapping

from data_governance.processors.classification.config import load_entity_metadata

from .units import LegKey, Occurrence, ProjectedPayload
from .value import is_whole_value

VALUE_ONLY = "value_only"
CORROBORATED = "corroborated"
#: How surely a label at a leg is the value's: by a value-only crossing, by a corroborated
#: one, or for certain (found by the classifier, or carried inside the conversation). Along
#: one path the weakest step holds; of several paths or origins the strongest (R3).
CERTAIN = "certain"
_RANK = {VALUE_ONLY: 0, CORROBORATED: 1, CERTAIN: 2}

# The anchoring identifiers: the classifier's person identifiers (its ``personID``
# data type), less those that do not name one person by a number issued to them: a
# person's name (PN), a chosen username (UN, system accounts recur everywhere), an
# IP address (shared and reassigned) and a check number (a short sequence per
# checkbook). Each one kept is unique to its holder, so an equal value is the same
# holder's (R5); device, vehicle and wallet identifiers (IMEI, MAC, LPN, CCA) are
# kept for that reason. Operational identifiers and plain data never anchor.
DEFAULT_ANCHORS: frozenset[str] = frozenset({
    "SSN", "NID", "PPN", "DLN", "TAID", "ITIN", "PID",
    "MRN", "MED", "HICN", "HIP",
    "BAN", "IBAN", "LMAN", "PCN", "CCA",
    "IMEI", "MAC", "LPN",
})
DEFAULT_EDGES_PER_VALUE = 30                    # edges one value draws at one payload (R2)
DEFAULT_RETENTION = dt.timedelta(minutes=15)    # time-based entities (R9)

SWITCH_ENV_VAR = "LABEL_CROSS_CONVERSATION"
EDGES_PER_VALUE_ENV_VAR = "LABEL_CROSS_EDGES_PER_VALUE"
REMOVED_COMMON_LIMIT_ENV_VAR = "LABEL_CROSS_COMMON_LIMIT"   # the setting of the rule this replaced: refused, not ignored
RETENTION_ENV_VAR = "LABEL_CROSS_RETENTION_SECONDS"
ANCHORS_ENV_VAR = "LABEL_CROSS_ANCHORS"
_TAG_TABLE = "data_governance/processors/classification/_config_data/EntityTypesForTokenClassification_with_tags.csv"
HOLDINGS_LIMIT_ENV_VAR = "LABEL_CROSS_HOLDINGS_PER_ENTITY"
PAYLOAD_BYTES_ENV_VAR = "LABEL_CROSS_PAYLOAD_BYTES"
CANDIDATES_LIMIT_ENV_VAR = "LABEL_CROSS_CANDIDATES_PER_PAYLOAD"

#: The limits a leaving leg can be cut by, as its mark names them.
HOLDINGS_PER_ENTITY = "holdings_per_entity"
PAYLOAD_BYTES = "payload_bytes"
CANDIDATES_PER_PAYLOAD = "candidates_per_payload"
LIMITS = (HOLDINGS_PER_ENTITY, PAYLOAD_BYTES, CANDIDATES_PER_PAYLOAD)
#: The largest holdings limit: the load counts one past it, as a database bigint. The other limits meet
#: only Python's integers (a slice, a comparison), so they have none.
MOST_HOLDINGS = 2**63 - 2
#: The latest event time a leg can carry: a leg's time is a span's, which the wire carries as unsigned 64-bit
#: nanoseconds since 1970 and the receiver keeps to the microsecond (2554-07-21).
LATEST_LEG_TIME = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=(2**64 - 1) // 1000)


class InvalidCrossing(ValueError):
    """The cross-conversation configuration is not one the processor can run with."""


@dataclasses.dataclass(frozen=True)
class Crossing:
    """What a cross-conversation derivation runs with: the anchoring label types, the
    edges one value draws at one payload (the surest, then the newest, first; past them
    only the best edge of a place and label they leave out), the retention, and the
    limits (``None``: no limit)."""

    anchors: frozenset[str] = DEFAULT_ANCHORS
    edges_per_value: int = DEFAULT_EDGES_PER_VALUE
    retention: dt.timedelta = DEFAULT_RETENTION
    holdings_limit: int | None = None
    payload_bytes: int | None = None
    candidates_limit: int | None = None


def weakest(*levels: str) -> str:
    return min(levels, key=_RANK.__getitem__)


def strongest(levels: Iterable[str]) -> str:
    return max(levels, key=_RANK.__getitem__)


def switch_on(env: Mapping[str, str] = os.environ) -> bool:
    """Whether ``LABEL_CROSS_CONVERSATION`` says on (unset: off); anything but on/off
    raises. Label lineage and the risk engine read the switch through this one parser."""
    switch = (env.get(SWITCH_ENV_VAR) or "off").strip().lower()
    if switch not in ("on", "off"):
        raise InvalidCrossing(f"{SWITCH_ENV_VAR} must be on or off; got {env.get(SWITCH_ENV_VAR)!r}")
    return switch == "on"


def configured(env: Mapping[str, str] = os.environ) -> Crossing | None:
    """The crossing configuration from the environment, ``None`` while the switch is
    off (unset: off). Every setting is parsed whether the switch is on or off, so an
    invalid one stops the processor at startup either way: anything but on/off, a
    limit that is not a positive integer (a holdings limit past :data:`MOST_HOLDINGS`
    included), a retention the calendar cannot hold, an
    empty anchor list or an anchor that is no label type of the classifier raises;
    nothing falls back. A limit left unset is no limit."""
    on = switch_on(env)
    if (env.get(REMOVED_COMMON_LIMIT_ENV_VAR) or "").strip():
        raise InvalidCrossing(f"{REMOVED_COMMON_LIMIT_ENV_VAR} is gone: no value is dropped for being held from many "
                              f"conversations. Unset it; {EDGES_PER_VALUE_ENV_VAR} caps the edges one value draws")
    crossing = Crossing(anchors=_anchors(env),
                        edges_per_value=_positive(env, EDGES_PER_VALUE_ENV_VAR, DEFAULT_EDGES_PER_VALUE),
                        retention=_retention(env),
                        holdings_limit=_positive(env, HOLDINGS_LIMIT_ENV_VAR, None, most=MOST_HOLDINGS),
                        payload_bytes=_positive(env, PAYLOAD_BYTES_ENV_VAR, None),
                        candidates_limit=_positive(env, CANDIDATES_LIMIT_ENV_VAR, None))
    return crossing if on else None


def _anchors(env: Mapping[str, str]) -> frozenset[str]:
    """``LABEL_CROSS_ANCHORS``: a comma list of the classifier's label types (unset: the
    person identifiers). The types are the TAG column of the classifier's tag table."""
    raw = env.get(ANCHORS_ENV_VAR) or ""
    if not raw.strip():
        return DEFAULT_ANCHORS
    anchors = frozenset(a.strip().upper() for a in raw.split(",") if a.strip())
    if not anchors:
        raise InvalidCrossing(f"{ANCHORS_ENV_VAR} names no label type: {raw!r}; leave it unset for the person "
                              f"identifiers, or list types of {_TAG_TABLE}")
    unknown = sorted(anchors - set(load_entity_metadata()))
    if unknown:
        raise InvalidCrossing(f"{ANCHORS_ENV_VAR} names {', '.join(map(repr, unknown))}, which the classifier does "
                              f"not label; a label type is one of the TAG column of {_TAG_TABLE}")
    return anchors


def _retention(env: Mapping[str, str]) -> dt.timedelta:
    """``LABEL_CROSS_RETENTION_SECONDS``, checked by building the interval the fold does
    (``received + retention``) from the latest time a leg can carry
    (:data:`LATEST_LEG_TIME`), and one day further, so that its end is also a date in a
    session of any time zone: a retention that passes never overflows at a leg, and one
    the calendar cannot hold stops the processor here, not at a derivation."""
    seconds = _positive(env, RETENTION_ENV_VAR, int(DEFAULT_RETENTION.total_seconds()))
    try:
        retention = dt.timedelta(seconds=seconds)
        LATEST_LEG_TIME + retention + dt.timedelta(days=1)
    except OverflowError:
        raise InvalidCrossing(f"{RETENTION_ENV_VAR}={seconds} is longer than a date can reach from the latest "
                              f"time a leg can carry ({LATEST_LEG_TIME:%Y-%m-%d})") from None
    return retention


def _positive(env: Mapping[str, str], name: str, default: int | None, most: int | None = None) -> int | None:
    raw = env.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError:
        value = 0
    if value < 1 or (most is not None and value > most):
        raise InvalidCrossing(f"{name} must be a positive integer{'' if most is None else f' of at most {most}'}; "
                              f"got {raw!r}")
    return value


@dataclasses.dataclass(frozen=True, slots=True)
class Holding:
    """One labelled value a persistent entity received. ``occurrence`` is the value at
    the received leg (its unit is the origin); ``record`` the extent of the object that
    held it there, ``None`` when it had none; valid strictly inside
    ``(valid_from, valid_to)`` (R1). ``label_basis`` is how the leg knew the label:
    ``classified``, ``inherited`` or ``crossed`` (with ``level``)."""

    holder_entity_id: str
    occurrence: Occurrence
    record: tuple[int, int] | None
    valid_from: dt.datetime
    valid_to: dt.datetime
    label_basis: str
    level: str | None = None

    @property
    def value(self) -> str:
        return self.occurrence.held

    @property
    def trace_id(self) -> str:
        return self.occurrence.at.trace_id

    def valid_at(self, t: dt.datetime) -> bool:
        return self.valid_from < t < self.valid_to


@dataclasses.dataclass(frozen=True, slots=True)
class Crossed:
    """A crossing asserted at a leaving leg: its level, the holding it rests on, how
    many other conversations held the value at the payload's time (R2), and whether its
    place and label were found from more than one origin unit, drawn or not (R3)."""

    level: str
    holding: Holding
    conversations: int
    several: bool = False


def step(level: str, h: Holding) -> str:
    """The level a crossing carries: the weakest of its rule *level* and the level its
    holding was registered with (a holding that was itself crossed)."""
    return weakest(level, h.level if h.label_basis == "crossed" else CERTAIN)


@dataclasses.dataclass(frozen=True, slots=True)
class Carried:
    """How a value is known at a leg it reached by a crossing, here or on its way: the
    strongest level of its crossed origins on that span, and whether there are several
    (``ambiguous``, R3)."""

    level: str
    ambiguous: bool


@dataclasses.dataclass(frozen=True, slots=True)
class Capped:
    """A value at a leaving leg the cap dropped an edge of: the surest and then the
    newest are drawn, with the best of each place and label they leave out, and this
    says so, with how many other conversations the value was held from (R2)."""

    leg: LegKey
    value: str
    conversations: int


def core(text: str) -> tuple[str, int] | None:
    """*text* from its first letter or digit to its last, and how many words (maximal
    runs of letters and digits) it holds; ``None`` when it holds none. A value found
    bounded in a payload (the exact finder's rule) begins and ends at word boundaries
    there, so its core is a run of that many consecutive words of the payload with the
    text between them: the driver loads a holding by the hash of its core."""
    spans = _word_spans(text)
    return (text[spans[0][0]:spans[-1][1]], len(spans)) if spans else None


def core_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def window_hashes(text: str, longest: int) -> set[str]:
    """The :func:`core_hash` of every run of 1..*longest* consecutive words of *text*
    (from the first word's start to the last word's end): among them is the core of
    every value of at most *longest* words that can be found in *text*. Words of the
    text times *longest* hashes."""
    spans = _word_spans(text)
    return {core_hash(text[start:spans[last][1]])
            for i, (start, _) in enumerate(spans) for last in range(i, min(i + longest, len(spans)))}


def _word_spans(text: str) -> list[tuple[int, int]]:
    out, i, n = [], 0, len(text)
    while i < n:
        if not text[i].isalnum():
            i += 1
            continue
        j = i
        while j < n and text[j].isalnum():
            j += 1
        out.append((i, j))
        i = j
    return out


class Memory:
    """Holdings by entity and value text, with the lengths of the values each entity
    holds: a search tries each length at each start boundary of the payload, so it costs
    (start boundaries × distinct held lengths) dictionary lookups, not one per holding."""

    def __init__(self, holdings: Iterable[Holding] = ()) -> None:
        self._values: dict[str, dict[str, list[Holding]]] = defaultdict(lambda: defaultdict(list))
        self._lengths: dict[str, set[int]] = defaultdict(set)
        for h in holdings:
            self.add(h)

    def add(self, holding: Holding) -> None:
        self._values[holding.holder_entity_id][holding.value].append(holding)
        self._lengths[holding.holder_entity_id].add(len(holding.value))

    def found(self, entity_id: str, text: str, within: int | None = None) -> list[tuple[tuple[int, int], Holding]]:
        """Every holding of *entity_id* whose value is in *text* bounded and whole, by
        the exact finder's rules, with the span it is found at; with *within*, only a
        value that ends inside the first *within* characters (the boundaries are still
        read from the whole text). Whether a value is whole is read once per type and
        place, not per holding."""
        values = self._values.get(entity_id)
        if not values:
            return []
        lengths = sorted(self._lengths[entity_id])
        end = len(text) if within is None else min(within, len(text))
        hits = []
        for i in range(end):
            if i and text[i - 1].isalnum():
                continue
            for n in lengths:
                j = i + n
                if j > end:
                    break
                if j < len(text) and text[j].isalnum():
                    continue
                whole: dict[str, bool] = {}     # by entity type: whether text[i:j] is a whole value there
                for h in values.get(text[i:j], ()):
                    kind = h.occurrence.unit.entity_type
                    if kind not in whole:
                        whole[kind] = is_whole_value(kind, text, i, j)
                    if whole[kind]:
                        hits.append(((i, j), h))
        return hits


def leaving(memory: Memory, crossing: Crossing, entity_id: str, output: ProjectedPayload, t: dt.datetime,
            routed: Iterable[LegKey], held: int = 0
            ) -> tuple[list[tuple[Occurrence, Crossed]], list[Capped], list[str]]:
    """The crossings at *output*, a payload *entity_id* sends at *t*, the capped values,
    and the limits that cut the result (:data:`LIMITS`).

    0. The limits: when the entity holds more than its limit (*held*: its occurrences
       valid at *t*, other conversations' and this one's so far), nothing is searched;
       only the payload's first bytes are searched when it is longer than its limit.
    1. Match by text: the holdings found in the payload and valid at *t*. One of this
       conversation's own holdings whose leg the fold already routes here (*routed*)
       is that edge already, never drawn again (R7).
    2. Assert by origin: the holdings found, grouped by the leg and record they were
       received in, under the rule table, unless they are more than the candidates
       limit (each holding counts once per place it is found at here): then nothing is
       asserted. One occurrence per edge, remembering its
       holding's occurrence as its source: an origin held at several places of one
       received leg reaches a span here by one edge, the strongest of its crossings
       (R3), and of equal ones the holding first by its occurrence.
    3. Cap: no value is dropped for being held from many conversations; one value
       draws ``edges_per_value`` edges here: the surest first, by the level the edge
       carries (corroborated before value-only, so the cap does not lower the level the
       value crosses at), then those of the newest holdings; and, in the same order, the
       best edge of every (place here, label) pair those leave without one, so no label
       (type, level, tags) and no place loses its last edge: at most ``edges_per_value``
       plus places x labels. A value the cap dropped an edge of
       is returned with the count of other conversations it was held from (R2; this
       conversation's own holdings never count, so the count can be 0: one holding
       found many times in a payload is capped too). The rule table reads every
       holding found; the cap comes after it.
    """
    if crossing.holdings_limit is not None and held > crossing.holdings_limit:
        return [], [], [HOLDINGS_PER_ENTITY]
    cuts, within = [], None
    if crossing.payload_bytes is not None and len(output.text.encode()) > crossing.payload_bytes:
        within = len(output.text.encode()[:crossing.payload_bytes].decode(errors="ignore"))
        cuts.append(PAYLOAD_BYTES)
    trace_id = output.site.trace_id
    skip = set(routed)
    hits = [(span, h) for span, h in memory.found(entity_id, output.text, within) if h.valid_at(t)
            and not (h.trace_id == trace_id and h.occurrence.at.leg in skip)]
    held_from: dict[str, set[str]] = defaultdict(set)
    for _, h in hits:
        if h.trace_id != trace_id:
            held_from[h.value].add(h.trace_id)
    count = {v: len(traces) for v, traces in held_from.items()}
    candidates = hits
    if crossing.candidates_limit is not None and len(candidates) > crossing.candidates_limit:
        return [], [], cuts + [CANDIDATES_PER_PAYLOAD]

    def anchors(h: Holding) -> bool:
        return h.occurrence.unit.entity_type in crossing.anchors

    in_record: dict[tuple, list[tuple[tuple[int, int], Holding]]] = defaultdict(list)
    asserted = []
    for span, h in candidates:
        if h.record is not None:
            in_record[(h.trace_id, h.occurrence.at.leg, h.record)].append((span, h))
        elif anchors(h):
            asserted.append((span, h, VALUE_ONLY))
    for members in in_record.values():
        if not any(anchors(h) for _, h in members):
            continue
        if len({h.value for _, h in members}) > 1:
            asserted += [(span, h, CORROBORATED) for span, h in members]
        else:
            asserted += [(span, h, VALUE_ONLY) for span, h in members if anchors(h)]
    # One edge per span here, origin and received leg (the key of the edge the fold draws), so neither the choice
    # nor the cap below follows how many places of that leg held the value, or the order the priors came in.
    edges: dict[tuple, tuple] = {}
    for a in sorted(asserted, key=lambda a: (-_RANK[step(a[2], a[1])], a[1].occurrence.key)):
        o = a[1].occurrence
        edges.setdefault((a[0], o.unit.key, o.at.leg, o.held_from, o.held_to), a)
    by_value: dict[str, list] = defaultdict(list)
    origins: dict[tuple, set] = defaultdict(set)
    for a in edges.values():
        by_value[a[1].value].append(a)
        origins[(a[0], _label(a[1]))].add(a[1].occurrence.unit.key)
    asserted, capped = [], []
    for value in sorted(by_value):
        # the surest level the edge carries first, then the newest holdings; the rest of the key, down to the
        # holding's origin, only makes the choice the same on every derivation
        newest = sorted(by_value[value], key=lambda a: (-_RANK[step(a[2], a[1])], -a[1].valid_from.timestamp(),
                                                        a[1].trace_id, a[1].occurrence.at.leg, a[0],
                                                        a[1].occurrence.key))
        kept = newest[:crossing.edges_per_value]
        drawn = {(a[0], _label(a[1])) for a in kept}
        for a in newest[crossing.edges_per_value:]:
            if (a[0], _label(a[1])) not in drawn:
                drawn.add((a[0], _label(a[1])))
                kept.append(a)
        asserted += kept
        if len(kept) < len(newest):
            capped.append(Capped(output.site.leg, value, count.get(value, 0)))
    out = []
    for span, h, level in asserted:
        o = h.occurrence
        occ = Occurrence(unit=o.unit, at=output.site, span=span, held_from=o.held_from, held_to=o.held_to,
                         matched_text=output.text[span[0]:span[1]], source=o)
        out.append((occ, Crossed(level, h, count.get(h.value, 0), len(origins[(span, _label(h))]) > 1)))
    return out, capped, cuts


def _label(h: Holding) -> tuple:
    """What a reader of an edge takes from its unit: the type, the sensitivity level and the tags."""
    u = h.occurrence.unit
    return u.entity_type, u.sensitivity_level, tuple(sorted(u.regulatory_tags))


def records(text: str) -> dict[tuple[int, int], tuple[int, int]]:
    """In the serialised JSON *text* of a structured payload, each scalar member of
    an object (a string's characters between its quotes, or a number) mapped to the
    extent of that object: a value has a record only when it is the whole of such a
    member (R4). A key, an array element, part of a longer string — prose, or JSON
    carried inside a string — has none: nothing is read inside a string."""
    out: dict[tuple[int, int], tuple[int, int]] = {}
    stack: list[tuple[str, int, list[tuple[int, int]]]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            k = j + 1
            while k < n and text[k].isspace():
                k += 1
            if stack and stack[-1][0] == "{" and not (k < n and text[k] == ":"):
                stack[-1][2].append((i + 1, j))
            i = j + 1
        elif c in "{[":
            stack.append((c, i, []))
            i += 1
        elif c in "}]":
            if stack:
                kind, start, members = stack.pop()
                if kind == "{":
                    out.update((m, (start, i + 1)) for m in members)
            i += 1
        elif c == "-" or c.isdigit():
            j = i + 1
            while j < n and text[j] not in ",}] \n\t":
                j += 1
            if stack and stack[-1][0] == "{":
                stack[-1][2].append((i, j))
            i = j
        else:
            i += 1
    return out
