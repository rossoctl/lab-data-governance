"""Read a Session's native interactions in parent-first observation order."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID

from data_governance import db

from . import store
from .native_identity import native_id

# Keep one row per exchange. A response whose location comes from its paired
# request is already represented by that request's row.
SESSION_EXCHANGES = f"""
    SELECT capture.source_id, capture.instance_id, capture.exchange_id, context.thread_key,
           capture.phase, interpretation.reported_context->'reported_identity' AS identity,
           LEAST(capture.created_at, paired.created_at) AS first_observed_at
    {store.CAPTURE_PAIR}
    {store.INTERPRETATION_CONTEXT}
    WHERE context.session_key = %(session)s AND context.exchange_key IS NOT NULL
      AND capture.source_id = %(source)s AND context.capture_id = interpretation.capture_id
"""

_OWNERS = f"""
    WITH exchanges AS ({SESSION_EXCHANGES}), owners AS (
        SELECT exchange.*, owner.trace_id,
               CASE WHEN NOT (owner.evidence ? 'retracted') THEN owner.interaction_id END AS interaction_id,
               CASE WHEN exchange.phase = 'request' AND NOT COALESCE(owner.evidence ? 'retracted', false)
                    THEN COALESCE(exchange.identity, owner.evidence->'reported_identity') END AS request_identity
        FROM exchanges exchange
        LEFT JOIN capture_publications owner ON (owner.source_id, owner.instance_id, owner.exchange_id) =
                                                (exchange.source_id, exchange.instance_id, exchange.exchange_id)
                                             AND owner.kind = 'llm'
    )
"""

_CONTEXTS = _OWNERS + """
    SELECT interaction_id, thread_key, request_identity->>'session_id',
           request_identity->>'thread_id', request_identity->>'agent_name',
           request_identity->>'turn_id', request_identity->>'parent_thread_id', request_identity->>'parent_turn_id'
    FROM owners
"""

_INTERACTIONS = _OWNERS + """
    , publications AS (
        SELECT owner.first_observed_at, owner.interaction_id
        FROM owners owner
        UNION ALL
        SELECT owner.first_observed_at, member.interaction_id
        FROM owners owner
        JOIN capture_publications member ON member.owner_interaction_id = owner.interaction_id
                                        AND member.source_id = owner.source_id
                                        AND member.trace_id = owner.trace_id
                                        AND member.instance_id = owner.instance_id
                                        AND member.exchange_id = owner.exchange_id
    )
    SELECT i.id, i.summary,
           COALESCE((p.evidence->>'first_observed_at')::timestamptz,
                    (p.evidence #>> '{proposal,timing,observation,observed_at}')::timestamptz,
                    scope.first_observed_at) AS observed,
           caller.id, COALESCE(c.evidence #>> '{identity,agent_name}', caller.display_name),
           callee.id, COALESCE(t.evidence #>> '{identity,agent_name}', callee.display_name),
           i.parent_interaction_id,
           CASE WHEN p.kind = 'tool' AND p.evidence->>'provenance' = 'proposed'
                     AND t.evidence->>'namespace' = 'collaboration' AND t.evidence->>'name' = 'spawn_agent'
                THEN p.owner_interaction_id END AS spawn_owner
    FROM publications scope
    JOIN capture_publications p ON p.interaction_id = scope.interaction_id
    JOIN interactions i ON i.id = p.interaction_id
    JOIN entities caller ON caller.id = i.caller_entity_id
    JOIN entities callee ON callee.id = i.callee_entity_id
    LEFT JOIN capture_entity_contributions c ON c.interaction_id = i.id AND c.role = 'caller'
    LEFT JOIN capture_entity_contributions t ON t.interaction_id = i.id AND t.role = 'target'
    WHERE NOT (p.evidence ? 'withdrawn')
    ORDER BY observed ASC NULLS LAST, i.id
"""

# Only current, positively associated return reports contribute. The retained
# normalized value is small for a spawn result and independent of Raw.
_SPAWN_RETURNS = """
    SELECT report.interaction_id, report.owner_interaction_id, capture.created_at,
           report.evidence #>> '{reporter,evidence,identity,thread_id}',
           report.evidence #>> '{reporter,evidence,identity,turn_id}',
           CASE WHEN report.evidence->>'value_availability' = 'supplied'
                     AND NOT (report.evidence ? 'error_source')
                     AND octet_length(report.content) <= 4096 THEN report.content END
    FROM capture_tool_reports report
    JOIN capture_inputs capture ON capture.capture_id = (report.evidence #>> '{source,capture_id}')::uuid
                               AND capture.source_id = %(source)s
    JOIN capture_publications reference ON reference.interaction_id = report.reference_id
                                       AND reference.source_id = %(source)s
                                       AND reference.evidence #>> '{resolution,status}' = 'resolved'
                                       AND reference.evidence #>> '{resolution,canonical_interaction_id}' =
                                           report.interaction_id
    JOIN interactions spawn ON spawn.id = report.interaction_id
                           AND spawn.caller_entity_id = report.evidence #>> '{reporter,id}'
    WHERE report.interaction_id = ANY(%(spawns)s) AND report.owner_interaction_id = ANY(%(owners)s)
      AND report.active AND report.evidence->>'native_leg' = 'response'
"""


@dataclass(frozen=True)
class _Context:
    owner_id: str | None
    thread_key: UUID
    session_id: str | None
    thread_id: str | None
    agent_name: str | None
    turn_id: str | None
    parent_thread_id: str | None
    parent_turn_id: str | None


@dataclass(frozen=True)
class _Native:
    id: str
    summary: str
    first_observed_at: datetime | None
    caller_id: str
    caller_name: str
    callee_id: str
    callee_name: str
    native_parent: str | None
    spawn_owner: str | None


_Relationship = Literal["spawned_thread", "native_parent"]


@dataclass(frozen=True)
class Interaction:
    id: str
    summary: str
    first_observed_at: datetime | None
    caller_id: str
    caller_name: str
    callee_id: str
    callee_name: str
    depth: int
    display_parent_id: str | None
    relationship: _Relationship | None
    spawned_agent_name: str | None


def _unique_fields(pairs: list[tuple[str, object]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Repeated result field")
    return value


def _returned_task(content: bytes | None, parent_name: str | None) -> str | None:
    if content is None:
        return None
    try:
        literal = json.loads(content)["output"]
        if not isinstance(literal, str):
            return None
        result = json.loads(literal, object_pairs_hook=_unique_fields)
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if not isinstance(result, dict) or result.keys() != {"task_name"}:
        return None
    task = result["task_name"]
    if not isinstance(task, str) or len(task) > 512 or not task.startswith("/"):
        return None
    parent, _, name = task.rpartition("/")
    if not parent or not name or (parent_name and parent_name != parent):
        return None
    if any(part in {"", ".", ".."} for part in task[1:].split("/")):
        return None
    return task


def _spawn_results(
    tx: db.Transaction, source_id: str, candidates: dict[str, _Native], contexts: dict[str, _Context],
) -> dict[str, set[str | None]]:
    results: dict[str, set[str | None]] = defaultdict(set)
    if candidates:
        rows = tx.fetch_all(
            _SPAWN_RETURNS, {"source": source_id, "spawns": list(candidates), "owners": list(contexts)},
        )
        for spawn, owner, observed, thread, turn, content in rows:
            candidate = candidates[spawn]
            reporter, origin = contexts[owner], contexts[candidate.spawn_owner]
            # A preexisting history item with a reused call ID may have an ordinary
            # native association. It is insufficient to establish this spawn.
            if (
                candidate.first_observed_at is not None and observed >= candidate.first_observed_at
                and (reporter.thread_key, reporter.turn_id) == (origin.thread_key, origin.turn_id)
                and (thread, turn) == (origin.thread_id, origin.turn_id)
            ):
                results[spawn].add(_returned_task(content, origin.agent_name))
    return results


def _thread_anchors(
    contexts: list[_Context], origins: dict[str, _Context], results: dict[str, set[str | None]],
) -> tuple[dict[UUID, str], dict[str, str]]:
    threads_by_name: dict[str, set[UUID]] = defaultdict(set)
    names_by_thread: dict[UUID, set[str]] = defaultdict(set)
    parents_for_turn: dict[tuple[UUID, str], set[str]] = defaultdict(set)
    claims: dict[tuple[str, str, str], set[UUID]] = defaultdict(set)
    for ctx in contexts:
        if not ctx.session_id or not ctx.thread_id:
            continue
        if ctx.agent_name:
            threads_by_name[ctx.agent_name].add(ctx.thread_key)
            names_by_thread[ctx.thread_key].add(ctx.agent_name)
        if ctx.parent_thread_id and ctx.parent_turn_id:
            parents_for_turn[ctx.thread_key, ctx.parent_turn_id].add(ctx.parent_thread_id)
            if ctx.agent_name:
                claims[ctx.agent_name, ctx.parent_thread_id, ctx.parent_turn_id].add(ctx.thread_key)

    spawns_by_name: dict[str, set[str]] = defaultdict(set)
    for spawn, paths in results.items():
        for name in paths:
            if name is not None:
                spawns_by_name[name].add(spawn)
    anchors: dict[UUID, str] = {}
    names: dict[str, str] = {}
    for name, spawns in spawns_by_name.items():
        if len(spawns) != 1 or len(threads_by_name[name]) != 1:
            continue
        spawn, = spawns
        origin = origins[spawn]
        if results[spawn] != {name} or not origin.thread_id or not origin.turn_id:
            continue
        thread, = threads_by_name[name]
        if (
            claims[name, origin.thread_id, origin.turn_id] == {thread}
            and names_by_thread[thread] == {name}
            and parents_for_turn[thread, origin.turn_id] == {origin.thread_id}
            and thread != origin.thread_key
        ):
            anchors[thread] = spawn
            names[spawn] = name

    return anchors, names


def _cycle_members(parents: dict[str, str]) -> set[str]:
    done, cycles = set(), set()
    for start in parents:
        path: dict[str, int] = {}
        node = start
        while node in parents and node not in done and node not in path:
            path[node] = len(path)
            node = parents[node]
        if node in path:
            cycles.update(member for member, index in path.items() if index >= path[node])
        done.update(path)
    return cycles


def _parent_links(
    rows: list[_Native], anchors: dict[str, str], names: dict[str, str],
) -> tuple[dict[str, str], dict[str, str]]:
    ids = {row.id for row in rows}
    native = {row.id: row.native_parent for row in rows if row.native_parent and row.native_parent in ids}
    # Break malformed native cycles before applying the presentation-only edges.
    for member in _cycle_members(native):
        native.pop(member)
    spawned = {row.id: anchors[row.caller_id] for row in rows if row.caller_id in anchors and row.id not in native}
    for member in _cycle_members(native | spawned):
        if parent := spawned.get(member):
            # A contradictory chain makes the corresponding whole-thread anchor ambiguous.
            names.pop(parent, None)
    return native, {child: parent for child, parent in spawned.items() if parent in names}


def _ordered(
    rows: list[_Native], native: dict[str, str], spawned: dict[str, str], names: dict[str, str],
) -> list[Interaction]:
    parents = native | spawned
    children: dict[str | None, list[_Native]] = defaultdict(list)
    for row in rows:
        children[parents.get(row.id)].append(row)
    pending = [(row, 0) for row in reversed(children[None])]
    ordered = []
    while pending:
        row, depth = pending.pop()
        relationship = "native_parent" if row.id in native else "spawned_thread" if row.id in spawned else None
        ordered.append(Interaction(
            row.id, row.summary, row.first_observed_at, row.caller_id, row.caller_name, row.callee_id, row.callee_name,
            depth, parents.get(row.id), relationship, names.get(row.id),
        ))
        pending.extend((descendant, depth + 1) for descendant in reversed(children[row.id]))
    return ordered


def read(source_id: str, session_id: UUID) -> list[Interaction] | None:
    with store.read_snapshot() as tx:
        snapshot = _read_relationships(tx, source_id, session_id)
        if snapshot is None:
            return None
        return _ordered(snapshot.rows, snapshot.native, snapshot.spawned, snapshot.names)


@dataclass(frozen=True)
class _Relationships:
    contexts: list[_Context]
    rows: list[_Native]
    native: dict[str, str]
    spawned: dict[str, str]
    names: dict[str, str]


def _read_relationships(tx: db.Transaction, source_id: str, session_id: UUID) -> _Relationships | None:
    params = {"source": source_id, "session": session_id}
    contexts = [_Context(*row) for row in tx.fetch_all(_CONTEXTS, params)]
    if not contexts:
        return None
    rows = [_Native(*row) for row in tx.fetch_all(_INTERACTIONS, params)]
    owners = {ctx.owner_id: ctx for ctx in contexts if ctx.owner_id}
    candidates = {
        row.id: row for row in rows
        if row.spawn_owner and row.spawn_owner in owners and owners[row.spawn_owner].turn_id
    }
    results = _spawn_results(tx, source_id, candidates, owners)
    origins = {spawn: owners[candidates[spawn].spawn_owner] for spawn in results}
    thread_anchors, names = _thread_anchors(contexts, origins, results)
    # An envelope may report activity by a different agent. Match the native
    # caller to a current scoped identity, and keep native nested legs with it.
    identities = {
        ctx.thread_key: (ctx.session_id, ctx.thread_id) for ctx in contexts if ctx.session_id and ctx.thread_id
    }
    caller_anchors = {
        native_id("agent", source_id, *identities[thread]): anchor for thread, anchor in thread_anchors.items()
    }
    native, spawned = _parent_links(rows, caller_anchors, names)
    return _Relationships(contexts, rows, native, spawned, names)


def request_predecessors(
    tx: db.Transaction, source_id: str, session_id: UUID, requests: dict[str, str | None],
) -> dict[str, str] | None:
    snapshot = _read_relationships(tx, source_id, session_id)
    if snapshot is None:
        return None
    native = {child: parent for child, parent in requests.items() if parent in requests and parent != child}
    spawns = {
        child: parent for child, parent in snapshot.spawned.items()
        if child in requests and parent in requests and child not in native
    }

    requests_by_turn: dict[tuple[str, str], set[str]] = defaultdict(set)
    claims_by_turn: dict[tuple[UUID, str | None], set[tuple[str, str]]] = defaultdict(set)
    for ctx in snapshot.contexts:
        if ctx.owner_id in requests and ctx.thread_id and ctx.turn_id:
            requests_by_turn[ctx.thread_id, ctx.turn_id].add(ctx.owner_id)
        if ctx.parent_thread_id and ctx.parent_turn_id:
            claims_by_turn[ctx.thread_key, ctx.turn_id].add((ctx.parent_thread_id, ctx.parent_turn_id))

    # Native parent and spawn-return evidence take precedence. A reported
    # parent turn supplies ordering only when it identifies one observed request.
    reported = {}
    for ctx in snapshot.contexts:
        child = ctx.owner_id
        if child not in requests or child in native or child in spawns:
            continue
        if not ctx.parent_thread_id or not ctx.parent_turn_id or ctx.parent_thread_id == ctx.thread_id:
            continue
        if len(claims_by_turn[ctx.thread_key, ctx.turn_id]) != 1:
            continue
        candidates = requests_by_turn[ctx.parent_thread_id, ctx.parent_turn_id]
        if len(candidates) == 1:
            reported[child], = candidates
    cycles = _cycle_members(native | spawns | reported)
    return spawns | {child: parent for child, parent in reported.items() if child not in cycles}


def change_state(interactions: list[Interaction]) -> str:
    """Hash the compact, ordered records consumed by the reading view."""
    digest = sha256()
    for record in interactions:
        digest.update(json.dumps(asdict(record), default=datetime.isoformat, separators=(",", ":")).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()
