"""Run one case through the real system and read the rows back.

receiver (OTLP gRPC) -> interactions drain -> data-lineage drain -> classification
drain (replayed model output through the production seam) -> label-lineage drain
-> leg-ready drain with the risk observer against a real OPA -> rows.

A case runs its steps (by default: send every leg, then drain): ``send`` puts legs on
the wire, ``drain`` runs every drain from where it stopped, ``derive`` queues a
conversation for derivation again through the production correction queue, ``reclassify`` classifies every
payload again by ADR-0024's runbook with the stated findings taken away (:func:`reclassify`), ``cross`` turns the
cross-conversation switch on or off for the drains after it (label lineage and leg-ready, as a
restart would), in the off and cross runs; the conv run keeps it off. A run is in one of three modes, set through the production switches (:func:`switches`). A case's
``scopes:`` reach label lineage as the production declaration (:func:`declaration`), its ``config:`` as the
production limits (:data:`LIMIT_ENV`).

A drain may stop early by design (leg-ready holds its cursor while OPA is down) and
returns where it stopped: a run where a drain stopped short of its stream's end or
left work in its queue is red (:func:`unfinished`), whatever the rows say.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import time
from collections import Counter, defaultdict
from collections.abc import Mapping
from typing import Any

import psycopg

from data_governance import db, retrieval
from data_governance.label_lineage import cross
from data_governance.processors.classification import driver as classification
from data_governance.processors.data_lineage import driver as data_lineage
from data_governance.processors.data_lineage import memory
from data_governance.processors.interactions import sidecar_driver as interactions
from data_governance.processors.label_lineage import driver as label_lineage
from data_governance.processors.leg_ready import driver as leg_ready
from data_governance.processors.leg_ready import priority_decision
from data_governance.retrieval.labels import GetLegLabelsResult
from data_governance.risk import config as risk_config
from data_governance.risk.engine.observer import make_early_block_observer, make_risk_observer
from tools.load_trace import rows_to_request

from . import classify
from .cases import Case, Edge, fmt_edges
from .render import Renderer, Rendered, render

# The production paths a case can need that this branch does not have yet: a case that uses one is held, not run
# (``Case.uses``; its ``expect.pending.held`` names them). The change that builds a path removes its row here and
# applies it in :func:`run_case`, where the comment of each row says. Every path is on this branch now.
NOT_ON_BRANCH: dict[str, str] = {}

# A case's ``config:`` key -> the environment variable the label-lineage processor reads it from.
LIMIT_ENV = {cross.HOLDINGS_PER_ENTITY: cross.HOLDINGS_LIMIT_ENV_VAR, cross.PAYLOAD_BYTES: cross.PAYLOAD_BYTES_ENV_VAR,
             cross.CANDIDATES_PER_PAYLOAD: cross.CANDIDATES_LIMIT_ENV_VAR,
             "edges_per_value": cross.EDGES_PER_VALUE_ENV_VAR}

_KEEP = {"alembic_version"}

# A crossing's level as the rows write it, in the notation of the cases.
_LEVELS = {cross.VALUE_ONLY: "vo", cross.CORROBORATED: "co"}


def reset(dsn: str) -> None:
    """Empty every table of the migrated schema (not the schema itself)."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        names = [r[0] for r in conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()]
        tables = ", ".join(f'"{n}"' for n in names if n not in _KEEP)
        conn.execute(f"TRUNCATE TABLE {tables} RESTART IDENTITY CASCADE")


@dataclasses.dataclass
class LegRows:
    leg_index: int
    interaction_id: str | None
    leg_type: str
    payload_hash: str | None
    classification: dict[str, Any] | None      # sensitivity, tags, findings [(tag, text)]
    inherited: list[dict[str, Any]]            # edges INTO this leg: unit, value, from_leg, level, known
    risk: dict[str, Any] | None                # the risk record that evidences this leg (sink only)


@dataclasses.dataclass
class Observation:
    mode: str                                  # "off" | "conv" | "cross"
    legs: dict[int, LegRows]
    edges: set[Edge]                           # (unit, from_leg, to_leg, level) resolved to line legs
    raw_edges: list[dict[str, Any]]
    verdict: str | tuple[str, ...] | None      # at the sink: enforcement_type as the records write it (verdict_at)
    timings: dict[str, float]
    observer_calls: int                        # risk-observer invocations (one per evidence state)
    problems: list[str] = dataclasses.field(default_factory=list)   # rows the judge cannot read: always red
    evidence: dict[int, dict[str, frozenset[str]]] = dataclasses.field(default_factory=dict)  # leg -> unit -> kinds
    marks: dict[int, frozenset[str]] = dataclasses.field(default_factory=dict)              # leg -> marks
    read: dict[int, dict[str, frozenset[str]]] = dataclasses.field(default_factory=dict)  # leg -> unit -> chains


def _send(rows: list[dict[str, Any]], grpc_endpoint: str) -> None:
    import grpc
    from opentelemetry.proto.collector.trace.v1 import trace_service_pb2_grpc

    request = rows_to_request(rows)
    with grpc.insecure_channel(grpc_endpoint) as channel:
        trace_service_pb2_grpc.TraceServiceStub(channel).Export(request)


def _wait_rows(dsn: str, n: int, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    with psycopg.connect(dsn) as conn:
        while time.monotonic() < deadline:
            (c,) = conn.execute("SELECT count(*) FROM spans").fetchone()
            if c >= n:
                return
            time.sleep(0.02)
    raise TimeoutError(f"receiver stored fewer than {n} spans")


def verdict_at(records: list[dict[str, Any]], role: str, *, listed: bool = False, tiers: bool = False
               ) -> tuple[dict[str, Any] | None, str | tuple[str, ...] | None, str | None]:
    """The latest risk record of the flagged exchange that evidences the flagged leg (*role* in its ``legs``), the
    decision, and a problem when there is none. The decision is the records' ``enforcement_type`` as written: a
    string when every version agrees (a single stated verdict needs that), else every version in order, repeats
    included, which a stated history must equal exactly. When the case states a history (*listed*) it is always the
    tuple, and every version that is a late finding says ``late`` (a single verdict cannot hide one: a late version
    differs from the one before it); with *tiers* too (the case names a tier anywhere) every version says the tier
    that decided it, so a plain verdict compares the decision only. The harness sends every span before the
    processors run, so the record evidences the exchange's response too; the renderer refuses a flagged exchange
    whose response carries a unit, and the judge one whose response the model labelled."""
    mine = [r for r in records if role in r["legs"]]
    if not mine:
        return None, None, f"no risk record evidences the flagged {role} leg"
    history = tuple(r["enforcement_type"] + (f" tier {r['tier']}" if tiers and listed else "")
                    + (" late" if listed and r["late"] else "") for r in mine)
    return mine[-1], history[0] if len(set(history)) == 1 and not listed else history, None


def flagged_response_problems(rendered: list[Rendered], legs: dict[int, "LegRows"], sink: int) -> list[str]:
    """The flagged exchange's response must reach the verdict with nothing labelled in it."""
    req = next(r.request_span_id for r in rendered if r.leg.index == sink)
    resp = next(r.leg.index for r in rendered if r.request_span_id == req and r.role == "response")
    c = legs[resp].classification if resp in legs else None
    if c is None:
        return [f"the flagged exchange's response (leg {resp}) has no classification row"]
    if c["findings"]:
        return [f"the flagged exchange's response (leg {resp}) was labelled {sorted(c['findings'])}; "
                f"the exchange's verdict would rest on it"]
    return []


def map_legs(rendered: list[Rendered], ix_of: dict[str, str], hash_of: dict[tuple[str, str], str],
             payloads: set[str]):
    """line leg -> (interaction, leg_type) and back, one to one. Every leg the line put on the wire must have been
    derived (its interaction, its leg row and its stored payload), every derived leg row must sit on one line leg,
    and no two line legs may land on one row; anything else is a problem."""
    key_of_leg: dict[int, tuple[str, str]] = {}
    leg_of_key: dict[tuple[str, str], int] = {}
    problems: list[str] = []
    claimed = {(ix_of[r.request_span_id], r.role) for r in rendered if r.request_span_id in ix_of}
    for r in rendered:
        iid = ix_of.get(r.request_span_id)
        missing = ("interaction" if iid is None else "leg row" if (iid, r.role) not in hash_of
                   else "payload" if hash_of[(iid, r.role)] not in payloads else None)
        if missing:
            problems.append(f"leg {r.leg.index} ({r.leg.label()}) was not derived: no {missing}")
            continue
        if (iid, r.role) in leg_of_key:
            problems.append(f"legs {leg_of_key[(iid, r.role)]} and {r.leg.index} land on one derived {r.role} row")
            continue
        key_of_leg[r.leg.index] = (iid, r.role)
        leg_of_key[(iid, r.role)] = r.leg.index
    problems += [f"a derived {role} row of interaction {iid} sits on no line leg"
                 for iid, role in sorted(set(hash_of) - claimed)]
    return key_of_leg, leg_of_key, problems


def resolve_edges(case: Case, rows, leg_of_key: dict[tuple[str, str], int]):
    """Edges as (unit, from_leg, to_leg). A unit is found by its bytes (``assign_values`` refuses twins); an
    edge whose value is no unit's is kept as ``?value`` (an extra, so red). An edge with an end on no line leg,
    carrying a label that is not one of its unit's types, or whose evidence is not a whole match of the value's
    own bytes (the suite runs the exact finder), is a problem; so is an edge drawn by more than one row of one label
    type, origin and place in the receiving payload, which the edge set would hide (two origins of one value, or two
    copies of it in one payload, are two rows by right). A row's level is a crossing's (``None`` for an edge inside
    one conversation), read from its crossing row; how the value is known at the to leg (``known``) is
    ``inherited``, or ``crossed L [ambiguous]`` read from the edge's carried row when it rests on a crossing."""
    value_unit = {v: u for u, v in case.values.items()}
    rows_of: Counter[tuple[Edge, str, str]] = Counter()
    raw: list[dict[str, Any]] = []
    inherited: dict[int, list[dict[str, Any]]] = defaultdict(list)
    problems: list[str] = []
    for fi, flt, ti, tlt, etype, value, matched, kind, level, occurrence, known in rows:
        f = leg_of_key.get((fi, flt))
        to = leg_of_key.get((ti, tlt))
        unit = value_unit.get(value, f"?{value}")
        raw.append({"from": f, "to": to, "unit": unit, "label": etype, "value": value, "kind": kind, "level": level})
        if f is None or to is None:
            problems.append(f"edge {unit} {f}>{to} ({etype}) has an end on no line leg")
            continue
        if unit in case.accepts and etype not in case.accepts[unit]:
            problems.append(f"edge {unit} {f}>{to} carries {etype}, not one of {sorted(case.accepts[unit])}")
        if kind != "whole" or matched != value:
            problems.append(f"edge {unit} {f}>{to} matched {matched!r} as {kind!r}, not the whole value")
        rows_of[((unit, f, to, level), etype, occurrence)] += 1
        inherited[to].append({"unit": unit, "label": etype, "value": value, "from": f, "level": level,
                              "known": known or "inherited"})
    problems += [f"edge {fmt_edges([e])} ({etype}) drawn by {n} rows"
                 for (e, etype, _), n in sorted(rows_of.items(), key=str) if n > 1]
    return {e for e, _, _ in rows_of}, raw, inherited, problems


def evidence_at(case: Case, legs: dict[int, "LegRows"]) -> dict[int, dict[str, frozenset[str]]]:
    """leg -> unit -> how the unit is known there, read from the rows: ``classified TYPE`` for every type the model
    gave the unit's own bytes at the leg, and one kind per edge row into it: ``inherited`` for an edge known inside
    the conversation, ``crossed L [ambiguous]`` for one whose value rests on a crossing there (its carried row: the
    crossing edge itself and every edge that carries the label on)."""
    out: dict[int, dict[str, frozenset[str]]] = {}
    for i, r in legs.items():
        cells: dict[str, set[str]] = defaultdict(set)
        findings = (r.classification or {}).get("findings") or []
        for unit, value in case.values.items():
            cells[unit] |= {f"classified {t}" for t, text in findings if text == value}
        for e in r.inherited:
            cells[e["unit"]].add(e["known"])
        out[i] = {u: frozenset(k) for u, k in cells.items() if k}
    return out


def read_at(case: Case, result: GetLegLabelsResult, leg_type: str,
            leg_of_key: dict[tuple[str, str], int]) -> dict[str, frozenset[str]]:
    """unit -> what the production labels read shows of it at one leg, one line per chain: ``from`` its first hop's
    line leg (``?`` before it when the chain ends short of the origin), each hop whose incoming edge is a crossing as
    ``A>B LEVEL`` (the crossing's rule level), and how the value is known at the leg read (``crossed L [ambiguous]``
    or ``inherited``). A unit is found by its bytes, as for the edges."""
    value_unit = {v: u for u, v in case.values.items()}

    def at(hop) -> str:
        return str(leg_of_key.get((hop.interaction_id, hop.leg_type), "?"))

    out: dict[str, set[str]] = defaultdict(set)
    for leg in result.legs:
        for label in leg.labels if leg.leg_type == leg_type else ():
            for chain in (c for o in label.carried_in for c in o.chains):
                first, here = chain[0], chain[-1]
                parts = [f"from {'' if first.role == 'origin' else '?'}{at(first)}"]
                parts += [f"{at(a)}>{at(b)} {_LEVELS[b.crossing]}" for a, b in zip(chain, chain[1:]) if b.crossing]
                parts.append("inherited" if here.crossed is None else f"crossed {_LEVELS[here.crossed.level]}"
                             + (" ambiguous" if here.crossed.ambiguous else ""))
                if label.text in value_unit:
                    out[value_unit[label.text]].add(" · ".join(parts))
    return {u: frozenset(c) for u, c in out.items()}


# Each drain the run calls and the table whose ``seq`` its cursor walks; the work queues the drains own. With
# inherited labels off, leg-ready keeps a label-only recompute request for a later `on` run: not work left undone.
STREAMS = {"interactions": "spans", "data_lineage": "interaction_legs", "classification": "interaction_payloads",
           "label_lineage": "interaction_legs", "leg_ready": "interaction_legs"}
QUEUES = {"data_lineage": "data_lineage_dirty_traces", "label_lineage": "label_lineage_dirty_traces",
          "leg_ready": "risk_recompute_requests"}
_RECOMPUTE_WORK = {"off": "base_recompute", "conv": "base_recompute OR labels_pending",
                   "cross": "base_recompute OR labels_pending"}


def unfinished(cursors: dict[str, int], heads: dict[str, int], queued: dict[str, int]) -> list[str]:
    """What a run left undone: a drain whose returned cursor is not its stream's last seq, a queue with work in it."""
    return ([f"incomplete run: {s} stopped at cursor {cursors[s]} of {heads[s]}" for s in STREAMS
             if cursors[s] != heads[s]]
            + [f"incomplete run: {s} left {queued[s]} row(s) in {QUEUES[s]}" for s in QUEUES if queued[s]])


def backlog(dsn: str, mode: str) -> tuple[dict[str, int], dict[str, int]]:
    """Each stream's last seq and each queue's work, read after the last drain."""
    where = {"leg_ready": _RECOMPUTE_WORK[mode]}
    with psycopg.connect(dsn) as conn:
        heads = {s: conn.execute(f"SELECT coalesce(max(seq), 0) FROM {t}").fetchone()[0] for s, t in STREAMS.items()}
        queued = {s: conn.execute(f"SELECT count(*) FROM {t} WHERE {where.get(s, 'true')}").fetchone()[0]
                  for s, t in QUEUES.items()}
    return heads, queued


@contextlib.contextmanager
def environment(values: dict[str, str]):
    """Set *values* in the environment the processors read, and restore it after."""
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k)
            else:
                os.environ[k] = v


def declaration(case: Case, renderer: Renderer) -> str:
    """The case's ``scopes:`` as ``LABEL_MEMORY_SCOPES``, a JSON object: each party by the natural key the
    derivation gives it (``{}`` for a case without scopes)."""
    return json.dumps({renderer.natural_key(party): scope for party, scope in sorted(case.scopes.items())})


def derived_keys(dsn: str) -> set[str]:
    """The natural key of every entity the run derived."""
    with psycopg.connect(dsn) as conn:
        return {r[0] for r in conn.execute("SELECT natural_key FROM entities").fetchall()}


def undeclared(declared: Mapping[str, str], derived: set[str]) -> list[str]:
    """A key the processor was configured with (*declared*, as it parsed it) that no derived entity has: the
    declaration reached nothing."""
    return [f"scopes declares {key} as {declared[key]}, which is no derived entity"
            for key in sorted(declared) if key not in derived]


def reclassify(dsn: str, detector: classify.ReplayDetector, case: Case, renderer: Renderer,
               cells: tuple[tuple[int, tuple[str, ...]], ...]) -> classify.ReplayDetector:
    """ADR-0024's runbook, the model now reading the stated legs without the stated units: every classification
    deleted (the classification cursor is reset by the caller), to be written again by the next drain. Returns
    the detector that drain classifies with: the case's own, its findings on those values at those legs' texts
    taken away."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("TRUNCATE payload_classifications")
    return classify.without(detector, renderer, {leg: [renderer.values[u] for u in units] for leg, units in cells})


@contextlib.contextmanager
def switches(mode: str):
    """The production switches of *mode*, through the environment the processors read: inherited labels off in
    ``off``, on in ``conv`` and ``cross``; the cross-conversation switch on in ``off`` and ``cross`` (label lineage
    draws the crossings in both; with inherited labels off none may reach a verdict), off in ``conv``."""
    with environment({"RISK_INHERITED_LABELS": "off" if mode == "off" else "on",
                      cross.SWITCH_ENV_VAR: "off" if mode == "conv" else "on"}):
        restarted()
        try:
            yield
        finally:
            restarted()


def restarted() -> None:
    """What a restart of leg-ready does to its configuration: both switches are read again."""
    risk_config.inherited_labels_mode.cache_clear()
    risk_config.cross_conversation.cache_clear()


def run_case(case: Case, *, dsn: str, grpc_endpoint: str, opa_client, mode: str) -> Observation:
    held = case.uses & set(NOT_ON_BRANCH)
    if held:
        raise ValueError(f"{case.id} needs what this branch lacks: {sorted(held)}; it is held, not run")
    timings: dict[str, float] = defaultdict(float)
    t = time.perf_counter()

    def lap(name: str) -> None:
        nonlocal t
        now = time.perf_counter()
        timings[name] = round(timings[name] + now - t, 4)
        t = now

    reset(dsn)
    db.close_pool()
    db.configure(dsn)
    lap("reset")

    renderer = render(case.id, case.units, case.line)
    detector = classify.load(case.dir)
    classify.check_authored(case, renderer, detector.authored)
    saved_hold = list(leg_ready._label_hold)
    leg_ready._label_hold[:] = [None, 0.0]
    calls = {"n": 0}

    def counting(observe):
        def observer(*a, **k):
            calls["n"] += 1
            return observe(*a, **k)
        return observer

    cursors = {s: 0 for s in STREAMS}
    sent = 0

    def drain_to_classification() -> None:
        """The drains every later stage reads from: interactions, data lineage, classification."""
        cursors["interactions"] = interactions.drain(cursors["interactions"])
        lap("interactions")
        cursors["data_lineage"] = data_lineage.drain(cursors["data_lineage"])
        lap("data_lineage")
        cursors["classification"] = classification.drain(
            cursors["classification"], detector=detector, model_version=detector.model_version)
        lap("classification")

    early: list[str] = []          # problems found before the last step (read at a reclassify step)
    # the suite runs the exact finder; the case's scopes, or none, through the processor's own configuration
    limits = {env: str(case.config.get(key, "")) for key, env in LIMIT_ENV.items()}    # "": no limit
    with switches(mode), environment({"LABEL_MATCHER": "exact", memory.SCOPES_ENV_VAR: declaration(case, renderer),
                                      **limits}):
        config = label_lineage.configured()
        try:
            for n, step in enumerate(case.steps):
                if step[0] == "send":
                    rows = renderer.rows_of(step[1])
                    _send(rows, grpc_endpoint)
                    sent += len(rows)
                    _wait_rows(dsn, sent)
                    lap("receiver")
                elif step[0] == "derive":
                    with psycopg.connect(dsn, autocommit=True) as conn:
                        conn.execute("SELECT dg_queue_label_trace(%s)", (renderer.trace_of(step[1]),))
                elif step[0] == "reclassify":
                    # the premise must hold on the production rows before findings are taken away
                    from .report import premise
                    early += [f"before step {n + 1} (reclassify): {p}" for p in premise(
                        case, _read(case, renderer.rendered, dsn, mode), case.premise_before(n))]
                    detector = reclassify(dsn, detector, case, renderer, step[1])
                    cursors["classification"] = 0
                elif step[0] == "cross":
                    if mode != "conv":       # the conv run is the cross switch off, whatever a step says
                        os.environ[cross.SWITCH_ENV_VAR] = step[1]     # restored by switches()
                        config = label_lineage.configured()
                        restarted()
                elif step[0] == "ask":
                    # A gate asks for the flagged exchange while label lineage is held back: everything up to
                    # the classification runs, then leg-ready's priority decision arm serves that one
                    # interaction, with the early question, as the verdict service's notify would make it.
                    drain_to_classification()
                    span = next(r.request_span_id for r in renderer.rendered if r.leg.index == case.line.sink.index)
                    with psycopg.connect(dsn) as conn:
                        row = conn.execute("SELECT interaction_id FROM interaction_spans WHERE role = 'anchor' "
                                           "AND span_id = %s", (span,)).fetchone()
                    if row is None:
                        early.append(f"at step {n + 1} (ask): the flagged exchange has no interaction yet")
                    else:
                        arm = priority_decision.PriorityDecisionArm(
                            counting(make_risk_observer(opa_client)),
                            early=counting(make_early_block_observer(opa_client)))
                        arm.want(row[0])
                        arm.serve()
                    lap("ask")
                elif step[0] == "drain":
                    drain_to_classification()
                    cursors["label_lineage"] = label_lineage.drain(cursors["label_lineage"], config)
                    lap("label_lineage")
                    # made at each drain, once the legs it judges are in (the outage test reads the last leg then)
                    cursors["leg_ready"] = leg_ready.drain(cursors["leg_ready"],
                                                           observer=counting(make_risk_observer(opa_client)))
                    lap("leg_ready+risk")
                else:
                    raise ValueError(f"{case.id}: no {step[0]} step on this branch")   # held above
        finally:
            leg_ready._label_hold[:] = saved_hold

    obs = _read(case, renderer.rendered, dsn, mode)
    obs.problems[:0] = early + unfinished(cursors, *backlog(dsn, mode)) + undeclared(config.scopes, derived_keys(dsn))
    obs.observer_calls = calls["n"]
    lap("read")
    obs.timings = {**timings, "total": round(sum(timings.values()), 4)}
    return obs


def _read(case: Case, rendered: list[Rendered], dsn: str, mode: str) -> Observation:
    with psycopg.connect(dsn) as conn:
        # request span id -> interaction id
        ix_of = dict(conn.execute(
            "SELECT span_id, interaction_id FROM interaction_spans WHERE role = 'anchor'").fetchall())
        legs_sql = conn.execute(
            "SELECT interaction_id, leg_type::text, payload_hash FROM interaction_legs").fetchall()
        hash_of = {(i, lt): h for i, lt, h in legs_sql}
        cls = {r[0]: {"sensitivity": r[1], "tags": list(r[2] or []), "bundle": r[3], "findings": r[4]}
               for r in conn.execute(
                   "SELECT content_hash, sensitivity_level, regulatory_tags, contains_identity_bundle, findings "
                   "FROM payload_classifications").fetchall()}
        payload_text = {}
        for h, content in conn.execute("SELECT content_hash, content FROM interaction_payloads").fetchall():
            from data_governance.processors.classification import projection
            payload_text[h] = projection.project(content)
        edges = conn.execute(
            "SELECT e.from_interaction_id, e.from_leg_type::text, e.to_interaction_id, e.to_leg_type::text, "
            "e.entity_type, e.unit_value, e.matched_text, e.match_kind, c.level, "
            "concat_ws('/', coalesce(e.origin_trace_id, e.trace_id), e.origin_interaction_id, e.origin_leg_type, "
            "          e.unit_start, e.unit_end, coalesce(e.matched_start::text, '-'), "
            "          coalesce(e.matched_end::text, '-')), x.level, x.ambiguous "
            "FROM payload_label_edges e LEFT JOIN label_crossings c ON c.edge_id = e.edge_id "
            "LEFT JOIN label_crossed_edges x ON x.edge_id = e.edge_id "
            "ORDER BY e.matched_start, e.entity_type, e.from_interaction_id, e.from_leg_type, e.edge_id").fetchall()
        edges = [(*r[:8], _LEVELS[r[8]] if r[8] else None, r[9],
                  f"crossed {_LEVELS[r[10]]}{' ambiguous' if r[11] else ''}" if r[10] else None) for r in edges]
        capped = conn.execute("SELECT interaction_id, leg_type::text, conversations FROM label_crossings "
                               "WHERE edge_id IS NULL AND cut IS NULL").fetchall()
        cuts = conn.execute("SELECT interaction_id, leg_type::text, cut FROM label_crossings "
                            "WHERE cut IS NOT NULL").fetchall()
        doubled = conn.execute(
            "SELECT holder_entity_id, interaction_id, leg_type::text, entity_type, value_text, count(*) "
            "FROM label_occurrences GROUP BY holder_entity_id, interaction_id, leg_type, origin_trace_id, "
            "origin_interaction_id, origin_leg_type, unit_start, unit_end, entity_type, value_text, "
            "span_start, span_end, held_from, held_to HAVING count(*) > 1").fetchall()
        trace_of = dict(conn.execute("SELECT id, trace_id FROM interactions").fetchall())
        risk_rows = conn.execute(
            "SELECT r.interaction_id, r.version, r.risk_level, r.enforcement_type, r.triggered_rule_ids, "
            "r.legs_evidenced, r.classification_summary, t.tier, t.late FROM interaction_risk_records r "
            "LEFT JOIN interaction_risk_tiers t USING (interaction_id, version) "
            "ORDER BY r.interaction_id, r.version").fetchall()

    records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    untiered: list[str] = []
    for iid, version, level, enf, rules, legs_ev, summary, tier, late in risk_rows:
        records[iid].append({"version": version, "risk_level": level, "enforcement_type": enf,
                             "rules": list(rules or []), "legs": list(legs_ev or []), "tier": tier, "late": late,
                             "summary": summary if isinstance(summary, dict) else json.loads(summary or "{}")})
        if tier is None:
            untiered.append(f"risk record {iid} v{version} has no tier row")

    key_of_leg, leg_of_key, problems = map_legs(rendered, ix_of, hash_of, set(payload_text))
    problems += untiered      # every version is written with its tier row, in every mode
    resolved, raw, inherited, edge_problems = resolve_edges(case, edges, leg_of_key)
    problems += edge_problems
    sink = case.line.sink
    sink_record, verdict = None, None
    if sink:
        key = key_of_leg.get(sink.index)
        if key is not None:
            sink_record, verdict, problem = verdict_at(records.get(key[0], []), key[1],
                                                       listed=isinstance(case.verdict.get(mode), tuple),
                                                       tiers="tiers" in case.uses)
            if problem:
                problems.append(problem)

    legs: dict[int, LegRows] = {}
    for r in rendered:
        key = key_of_leg.get(r.leg.index)
        h = hash_of.get(key) if key else None
        c = cls.get(h) if h else None
        if c is not None:
            text = payload_text[h]
            c = {**c, "findings": [(f["entity_type"], text[f["start"]:f["end"]]) for f in c["findings"]]}
        legs[r.leg.index] = LegRows(
            leg_index=r.leg.index, interaction_id=key[0] if key else None, leg_type=r.role, payload_hash=h,
            classification=c, inherited=inherited.get(r.leg.index, []),
            risk=sink_record if sink and r.leg.index == sink.index else None,
        )

    if sink:
        problems += flagged_response_problems(rendered, legs, sink.index)
    # marks: a capped value's count of conversations and the limit that cut a leg, read from their crossing rows
    marks: dict[int, set[str]] = defaultdict(set)
    for iid, lt, mark in [(i, lt, f"capped {n}") for i, lt, n in capped] + [
            (i, lt, f"incomplete {c}") for i, lt, c in cuts]:
        if (iid, lt) in leg_of_key:
            marks[leg_of_key[(iid, lt)]].add(mark)
        else:
            problems.append(f"a mark ({mark}) sits on no line leg ({iid} {lt})")
    # an occurrence is registered once per derivation of its conversation, never doubled (K21, K27)
    value_unit = {v: u for u, v in case.values.items()}
    problems += [f"occurrence of {value_unit.get(value, '?' + value)} ({etype}) at leg "
                 f"{leg_of_key.get((iid, lt))} registered by {n} rows" for _, iid, lt, etype, value, n in doubled]
    # the read the UI gets, through the production retrieval function, at each leg the case states one
    read = {i: read_at(case, retrieval.get_leg_labels(trace_of[key[0]], key[0]), key[1], leg_of_key)
            for i in case.read if (key := key_of_leg.get(i))}
    return Observation(mode=mode, legs=legs, edges=resolved, raw_edges=raw, verdict=verdict, timings={},
                       observer_calls=0, problems=problems, evidence=evidence_at(case, legs),
                       marks={leg: frozenset(m) for leg, m in marks.items()}, read=read)

