"""UI backend REST API — thin Starlette wrapper over the retrieval library.

The surface is resource-oriented and namespaced (ADR-0017): JSON resources
under ``/api/``, the React single-page app under ``/ui/``, bare ``/`` a 302 to
``/ui/``, and ``/healthz`` un-prefixed at the root for infra probes.

The ``/ui/`` namespace serves a Vite-built React SPA baked into the image
(ADR-0019): a ``StaticFiles`` mount at ``/ui/assets`` serves Vite's
content-hashed bundles, and a catch-all ``/ui`` / ``/ui/{path:path}`` returns
the SPA ``index.html`` so React Router (``basename="/ui"``) resolves deep links
like ``/ui/traces/{tid}`` client-side. The former hand-written-shell handlers
and the ``_UI_ASSETS`` whitelist are gone — content-hashed filenames can't be
enumerated ahead of time, so the mount replaces the whitelist.

The span reads are a trace/span resource tree (ADR-0018, which retired the
former single ``GET /spans`` pass-through):

- ``GET /api/traces`` — recent-traces feed, ``{"traces": [TraceListingEntry]}``
- ``GET /api/traces/{tid}`` — one ``TraceListingEntry`` (cold-open seed)
- ``GET /api/traces/{tid}/spans`` — whole trace, flat, paginated
- ``GET /api/traces/{tid}/spans/{sid}`` — one ``Span``
- ``GET /api/traces/{tid}/spans/{sid}/children`` — direct children, keyset-paginated

The P-interactions execution-flow resources (``.../interactions``,
``.../entities``, their ``/spans`` sub-resources), the cross-trace interaction
feed ``GET /api/interactions?since_seq&limit``, the three **Data lineage** reads
and ``GET /api/payloads/{hash}`` live under the same ``/api/`` namespace.
The lineage reads are one per grain (ADR-0028 D14):

- ``GET /api/traces/{tid}/data-lineage`` — per-**Interaction leg** metadata
- ``GET /api/traces/{tid}/data-lineage-summary`` — the trace's sources/destinations
- ``GET /api/traces/{tid}/entities/{eid}/data-lineage-graph?direction=fanin|fanout``
  ``&source=<natural-key>`` — one data source's reachability from an entity, upstream
  or downstream. Both query parameters are required (ADR-0028 D15).

One stream beside the reads (ADR-0034): ``GET /api/traces/{tid}/events`` is a
Server-Sent Events stream of ``change`` events carrying the trace's version
token, so an open trace page re-reads only when the derived picture changed.
See :mod:`data_governance.api.live`.

Every handler is a thin adapter over the retrieval library: the span reads call
``get_spans``; the flow reads call **Interaction retrieval** (``get_interactions``
/ ``get_interactions_feed`` / ``get_entities`` / ``get_interaction_spans`` /
``get_entity_spans``), and the governance reads call ``get_payload`` /
``get_data_lineage`` / ``get_lineage_graph`` / ``get_lineage_summary``. All the
read logic — nested legs, computed duration, error roll-up, chronological
ordering, the lineage walk's edge rule and tri-state, the
nullable-classification / nullable-lineage and not-yet-migrated shapes — lives
behind those seams; the handler only parses ids and the ``direction`` /
``source`` parameters, dispatches to a worker thread, and
encodes the returned dataclasses to the wire (ADR-0005).
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import datetime as dt
import json
import logging
import threading
from collections.abc import AsyncIterator
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    Response,
)
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from data_governance import db, retrieval
from data_governance.risk.api import http as risk_http
from data_governance.risk.api import (
    alert_routes,
    metrics_routes,
    risk_routes,
    rules_routes,
    written_routes,
)
from data_governance.risk import config as risk_config
from data_governance.risk.rules import catalog
from data_governance.api.live import ChangeHub, trace_events_handler

__all__ = ["SpansApiServer", "build_app"]

_UI_DIR = Path(__file__).parent / "ui"

DEFAULT_PORT = 8080
DEFAULT_HIDE_CONNECT_ONLY_TRACES = True


# ---------------------------------------------------------------------------
# JSON serialisation helpers
# ---------------------------------------------------------------------------


def _json_default(obj: object) -> object:
    if isinstance(obj, dt.datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _counts_to_jsonable(
    counts: dict[str, retrieval.TraceCounts] | None,
) -> dict[str, dict[str, int]] | None:
    if counts is None:
        return None
    return {tid: dataclasses.asdict(c) for tid, c in counts.items()}


def _result_to_dict(result: retrieval.GetSpansResult) -> dict:
    return {
        "spans": [dataclasses.asdict(s) for s in result.spans],
        "counts": _counts_to_jsonable(result.counts),
    }


def _json_ok(payload: object) -> Response:
    """Encode ``payload`` as a 200 ``application/json`` response.

    The one place the span-read handlers' success encoding lives — they emit
    dataclass-bearing payloads that need ``_json_default`` for datetimes, so a
    plain ``JSONResponse`` won't do.
    """
    body = json.dumps(payload, default=_json_default)
    return Response(content=body, media_type="application/json", status_code=200)


def _trace_listing_entry(
    span: retrieval.Span, counts: retrieval.TraceCounts | None
) -> dict:
    """Map a listing-root ``Span`` + its ``TraceCounts`` to a TraceListingEntry.

    CONTEXT.md **TraceListingEntry**: trace-shaped (identity ``trace_id``) with
    the anchor **Listing root** nested and the per-trace **Trace counts**
    inline — not a bare span with a sidecar counts map. This is the element of
    the ``GET /api/traces`` collection and the body of ``GET /api/traces/{tid}``
    (ADR-0018); the two shapes are identical.
    """
    return {
        "trace_id": span.trace_id,
        "listing_root": dataclasses.asdict(span),
        "counts": dataclasses.asdict(counts) if counts is not None else None,
        "in_time_window": span.in_time_window,
    }


# ---------------------------------------------------------------------------
# Query-parameter parsing
# ---------------------------------------------------------------------------


def _parse_int(value: str | None, name: str) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        raise ValueError(f"'{name}' must be an integer, got {value!r}")


def _pagination_kwargs(params) -> tuple[int | None, dict]:
    """Parse the shared ``cursor`` / ``limit`` query params.

    Returns ``(cursor, kwargs)`` where ``kwargs`` carries ``limit`` only when
    the caller supplied it — omitting it lets ``get_spans`` apply its own
    default rather than being handed ``None``. Raises ``ValueError`` on a
    non-integer value (handlers turn that into a 400).
    """
    cursor = _parse_int(params.get("cursor"), "cursor")
    limit_raw = _parse_int(params.get("limit"), "limit")
    kwargs: dict = {}
    if limit_raw is not None:
        kwargs["limit"] = limit_raw
    return cursor, kwargs


def _parse_iso_datetime(value: str | None, name: str) -> dt.datetime | None:
    """Parse an ISO-8601 datetime; reject naive (no Z, no explicit offset).

    ``datetime.fromisoformat`` in Python 3.11+ accepts ``Z`` as a synonym
    for ``+00:00``, so this is the same parser the rest of the stdlib
    uses. The naive-datetime rejection is enforced after parsing rather
    than via a regex so we preserve all the format variants
    ``fromisoformat`` already accepts (microseconds, fractional seconds,
    space separator, etc.).
    """
    if value is None or value == "":
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            f"'{name}' must be ISO-8601 with Z or explicit offset, got {value!r}"
        ) from exc
    if parsed.tzinfo is None or parsed.tzinfo.utcoffset(parsed) is None:
        raise ValueError(
            f"'{name}' must be ISO-8601 with Z or explicit offset; "
            f"naive datetimes are rejected"
        )
    return parsed


# ---------------------------------------------------------------------------
# Request handlers
# ---------------------------------------------------------------------------


async def _traces_handler(request: Request) -> Response:
    """``GET /api/traces`` — the recent-traces feed (ADR-0018).

    Was ``GET /spans?root_only=true&time_from&time_to``. Returns
    ``{"traces": [TraceListingEntry]}`` — the trace-shaped feed the
    recent-traces view reads. ``time_from`` / ``time_to`` still window the
    listing-root selection. The process-wide feature flag controls whether
    standalone CONNECT traces participate in this collection.
    """
    params = request.query_params
    try:
        cursor, kwargs = _pagination_kwargs(params)
        time_from = _parse_iso_datetime(params.get("time_from"), "time_from")
        time_to = _parse_iso_datetime(params.get("time_to"), "time_to")
        result = retrieval.get_spans(
            cursor=cursor,
            time_from=time_from,
            time_to=time_to,
            root_only=True,
            hide_connect_only_traces=request.app.state.hide_connect_only_traces,
            **kwargs,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    counts = result.counts or {}
    traces = [
        _trace_listing_entry(span, counts.get(span.trace_id))
        for span in result.spans
    ]
    return _json_ok({"traces": traces})


async def _trace_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}`` — one **TraceListingEntry** (cold-open seed).

    Was ``GET /spans?root_only=true&trace_id``. Returns the identical
    TraceListingEntry shape as one element of ``GET /api/traces`` (ADR-0018:
    collection and singular are symmetric), not wrapped in ``{"traces": ...}``.
    404 when the trace has no spans.
    """
    tid = request.path_params.get("tid")
    try:
        result = retrieval.get_spans(root_only=True, trace_id=tid)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    if not result.spans:
        return JSONResponse({"error": "not found"}, status_code=404)

    counts = result.counts or {}
    span = result.spans[0]
    return _json_ok(_trace_listing_entry(span, counts.get(span.trace_id)))


async def _trace_spans_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/spans`` — the whole trace, flat, paginated.

    Was ``GET /spans?trace_id``. The root of the span resource tree. Ships
    without a current UI caller (the tree UI seeds from the listing root and
    expands children-by-parent), included per ADR-0018 as the obvious
    collection root and a future export target. Returns the raw ``get_spans``
    shape ``{"spans": [...], "counts": null}``.
    """
    params = request.query_params
    tid = request.path_params.get("tid")
    try:
        cursor, kwargs = _pagination_kwargs(params)
        order = params.get("order") or None
        result = retrieval.get_spans(
            cursor=cursor, trace_id=tid, order=order, **kwargs
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    return _json_ok(_result_to_dict(result))


async def _span_children_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/spans/{sid}/children`` — direct children.

    Was ``GET /spans?trace_id&parent_id&cursor&limit``. Keyset-paginated by
    ``seq`` (ADR-0001) — the tree UI's lazy-expansion source. Returns the raw
    ``get_spans`` shape ``{"spans": [...], "counts": null}``.
    """
    params = request.query_params
    tid = request.path_params.get("tid")
    sid = request.path_params.get("sid")
    try:
        cursor, kwargs = _pagination_kwargs(params)
        result = retrieval.get_spans(
            cursor=cursor, trace_id=tid, parent_id=sid, **kwargs
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    return _json_ok(_result_to_dict(result))


async def _single_span_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/spans/{sid}`` — one **Span** (ADR-0018).

    Was ``GET /spans?trace_id&span_id``. Returns the full-row ``Span`` object
    (ADR-0006 "one shape, one contract" — identical to a collection element),
    not wrapped in ``{"spans": ...}``. 404 when the span is absent.
    """
    tid = request.path_params.get("tid")
    sid = request.path_params.get("sid")
    try:
        result = retrieval.get_spans(trace_id=tid, span_id=sid)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    if not result.spans:
        return JSONResponse({"error": "not found"}, status_code=404)

    return _json_ok(dataclasses.asdict(result.spans[0]))


def _probe_postgres() -> None:
    """Blocking ``SELECT 1`` against Postgres for :func:`_healthz_handler`.

    Pulled out so the handler can dispatch it via :func:`asyncio.to_thread`
    — ``db.transaction`` does synchronous libpq round-trips. Mirrors the
    receiver's ``server._probe_postgres`` for symmetry; the UI backend's job
    is to serve the ``/api/`` resource tree, which fans out to Postgres, so
    "Postgres reachable" is the right liveness signal.
    """
    with db.transaction() as tx:
        tx.execute("SELECT 1")


async def _healthz_handler(_request: Request) -> Response:
    """Liveness/readiness endpoint for the k8s manifests in ``deploy/k8s/``.

    Returns 200 when Postgres is reachable, 503 otherwise. The probe path
    is on the §3.1 ingest blocklist (issue #9), so probe-shaped spans
    never reach ``spans``.
    """
    try:
        await asyncio.to_thread(_probe_postgres)
    except Exception:  # noqa: BLE001 — broad on purpose
        return Response("not ready", status_code=503, media_type="text/plain")
    return Response("ok", status_code=200, media_type="text/plain")


async def _root_redirect_handler(_request: Request) -> Response:
    """``GET /`` → 302 to ``/ui/`` (ADR-0017).

    Bare ``/`` is not a resource; the UI namespace is ``/ui/``. ``/healthz``
    stays un-prefixed at the root for infra probes.
    """
    return RedirectResponse(url="/ui/", status_code=302)


async def _spa_index(_request: Request) -> Response:
    """Serve the React SPA shell ``index.html`` for any ``/ui/*`` path (ADR-0019).

    Backs both ``/ui`` (the shell) and the catch-all ``/ui/{path:path}``. Every
    client-side route (``/ui/traces/{tid}`` and deeper) returns the same built
    ``index.html``; React Router (``basename="/ui"``) resolves the path in the
    browser. Content-hashed bundles are served separately by the ``/ui/assets``
    StaticFiles mount, so this handler never sees an asset request.

    Read on every request intentionally — cheap, and lets a rebuilt ``dist/``
    be picked up without a process restart during development.

    Returns 503 with a plain-text hint when the SPA build is absent (a
    build-less checkout / image), symmetrical with the ``check_dir=False`` on
    the ``/ui/assets`` mount — a missing build is a deploy problem to surface
    cleanly, not an opaque 500 from an unhandled ``FileNotFoundError``.
    """
    index = _UI_DIR / "index.html"
    try:
        return HTMLResponse(content=index.read_text())
    except FileNotFoundError:
        return Response(
            "UI build not found — run the Vite build (see ADR-0019)",
            status_code=503,
            media_type="text/plain",
        )


async def _interactions_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/interactions`` — derived interactions.

    Thin adapter over :func:`retrieval.get_interactions`: the derived
    interactions the processor materialised for a trace (parent identity row +
    nested request/response legs, computed ``duration_seconds`` / ``any_error``,
    span/anchor counts — ADR-0025), ordered by request-leg causal position.
    ``leg_order`` gives the trace-wide request/response order (ADR-0035).
    All that logic lives behind the **Interaction retrieval** seam; the handler
    only parses the id and encodes the result.
    """
    trace_id = request.path_params.get("tid")
    if not trace_id:
        return JSONResponse({"error": "trace_id required"}, status_code=400)
    try:
        result = await asyncio.to_thread(retrieval.get_interactions, trace_id)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "interactions": [dataclasses.asdict(ix) for ix in result.interactions],
            "leg_order": [dataclasses.asdict(key) for key in result.leg_order],
        }
    )


async def _interactions_feed_handler(request: Request) -> Response:
    """``GET /api/interactions?since_seq=<int>&limit=<int>`` — the cross-trace
    interaction feed.

    Thin adapter over :func:`retrieval.get_interactions_feed`: the same
    interaction shape the per-trace resource serves, cursored on the
    ``interaction_legs`` seq stream (ADR-0007) so a downstream governance
    service can consume interactions without knowing trace ids. Returns
    ``{"interactions": [...], "next_seq": <int>}``; the caller passes
    ``next_seq`` back as ``since_seq``. Bad cursor/limit is a 400.
    """
    params = request.query_params
    try:
        since_seq = _parse_int(params.get("since_seq"), "since_seq") or 0
        limit = _parse_int(params.get("limit"), "limit")
        # Omitted limit means "the library's default", not None.
        kwargs = {} if limit is None else {"limit": limit}
        result = await asyncio.to_thread(
            retrieval.get_interactions_feed, since_seq, **kwargs
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "interactions": [dataclasses.asdict(ix) for ix in result.interactions],
            "next_seq": result.next_seq,
        }
    )


async def _entities_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/entities`` — derived entities.

    Thin adapter over :func:`retrieval.get_entities` (entities scoped to the
    trace via ``entity_spans``, ADR-0013).
    """
    trace_id = request.path_params.get("tid")
    if not trace_id:
        return JSONResponse({"error": "trace_id required"}, status_code=400)
    try:
        result = await asyncio.to_thread(retrieval.get_entities, trace_id)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {"entities": [dataclasses.asdict(e) for e in result.entities]}
    )


async def _interaction_spans_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/interactions/{iid}/spans``.

    Thin adapter over :func:`retrieval.get_interaction_spans` — the span
    evidence for one interaction, each row carrying the leg it evidences
    (ADR-0025). Empty for an unknown id or before the migration.
    """
    trace_id = request.path_params.get("tid")
    interaction_id = request.path_params.get("iid")
    if not trace_id or not interaction_id:
        return JSONResponse(
            {"error": "trace_id and interaction_id required"}, status_code=400
        )
    try:
        result = await asyncio.to_thread(
            retrieval.get_interaction_spans, trace_id, interaction_id
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok({"spans": [dataclasses.asdict(s) for s in result.spans]})


async def _interaction_labels_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/interactions/{iid}/labels``.

    Thin adapter over :func:`retrieval.get_leg_labels` — per payload-bearing leg,
    the labels the classifier found on the payload beside those label lineage
    carried into it, with each carried label's origin and, on the origin, the
    ``chains`` the value travelled from there to this leg (one shortest route per
    edge into the leg, hops in seq order, each hop with its trace id) and the
    ``route_count`` of all routes, at most 2**53 - 1 (see the retrieval module);
    a hop adds ``crossed`` when the edge into it rests on a crossing and
    ``crossing`` when that edge is the crossing itself, each left out otherwise
    (``retrieval.labels.wire_dict``). Same
    empty-on-unknown convention as :func:`_interaction_spans_handler`;
    ``lineage_status`` is ``null`` when the trace's label lineage is not derived
    (never defaulted).
    """
    trace_id = request.path_params.get("tid")
    interaction_id = request.path_params.get("iid")
    if not trace_id or not interaction_id:
        return JSONResponse(
            {"error": "trace_id and interaction_id required"}, status_code=400
        )
    try:
        result = await asyncio.to_thread(
            retrieval.get_leg_labels, trace_id, interaction_id
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "legs": [dataclasses.asdict(leg, dict_factory=retrieval.labels.wire_dict) for leg in result.legs],
            "lineage_status": result.lineage_status,
        }
    )


async def _entity_spans_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/entities/{eid}/spans``.

    Thin adapter over :func:`retrieval.get_entity_spans`. Same shape and
    empty-on-unknown convention as :func:`_interaction_spans_handler`;
    ``leg_type`` is ``None`` for entity evidence.
    """
    trace_id = request.path_params.get("tid")
    entity_id = request.path_params.get("eid")
    if not trace_id or not entity_id:
        return JSONResponse(
            {"error": "trace_id and entity_id required"}, status_code=400
        )
    try:
        result = await asyncio.to_thread(
            retrieval.get_entity_spans, trace_id, entity_id
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok({"spans": [dataclasses.asdict(s) for s in result.spans]})


async def _data_lineage_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/data-lineage`` — persisted per-leg data lineage.

    Thin adapter over :func:`retrieval.get_data_lineage`: the **Data lineage
    metadata** triple for every **Interaction leg** of the trace, keyed per leg
    (ADR-0028 D5) with a nullable ``lineage`` for the eventual-consistency
    window. A pure lookup (ADR-0028 D7) — no matcher runs on this path. The
    empty-shape conventions (unknown trace, not-yet-migrated DB) live behind the
    seam; the handler only parses the id and encodes the result.

    A lineage object's ``entities`` is a JSON **array only because JSON has no set
    type** — it is *unordered* and clients must not read flow order from element
    position (the spec defers ordering to a future trace-derived API). It arrives
    sorted so a re-derivation is byte-identical; that is a serialization property,
    not a sequence.

    ``status`` / ``stopped_at_seq`` are the trace's lineage **coverage** (ADR-0028
    D6, issue #120), served on the envelope beside ``legs`` because coverage is a
    whole-trace fact — and because a truncated leg has no lineage object left to
    carry it. ``"partial"`` truncates the *lineage*, not ``legs``: every leg is
    still listed, with ``lineage: null`` at the cutoff leg identified by
    ``stopped_at_seq`` and after it in causal order. ``null``
    status is **unknown** and is encoded as ``null`` rather than defaulted to
    ``"complete"`` (ADR-0028 D6 "Reading the status").
    """
    trace_id = request.path_params.get("tid")
    if not trace_id:
        return JSONResponse({"error": "trace_id required"}, status_code=400)
    try:
        result = await asyncio.to_thread(retrieval.get_data_lineage, trace_id)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "legs": [dataclasses.asdict(leg) for leg in result.legs],
            "status": result.status,
            "stopped_at_seq": result.stopped_at_seq,
        }
    )


async def _lineage_graph_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/entities/{eid}/data-lineage-graph?direction=…&source=…``.

    Thin adapter over :func:`retrieval.get_lineage_graph` — the entity-grain lineage
    traversal (ADR-0028 D14/D15): which entities **one data source's** content reached
    from the seed (``fanout``) or came from (``fanin``), over this trace only.

    ``direction`` (``fanin``/``fanout``) and ``source`` (a data source natural key) are
    both **required** query parameters, and a missing or unrecognized value of either
    is a 400 rather than a default:

    - ``direction`` — the two answers are not interchangeable, so guessing which way a
      provenance question points would answer a question the caller did not ask.
    - ``source`` — it is the other half of the question. An entity handles content from
      several sources at once and each has its own fanout, so there is no sensible
      default; and the only candidate default, the union over all sources, is the
      *multi-source* read ``data_lineage_alg.md`` explicitly defers ("Do we expect the
      exact set of sources? Any of them?"). Serving it silently would ship a guess at an
      open design question.

    Unlike ``data-lineage`` this read *derives*: a hop is a leg the trace has whose
    stored ``data_sources`` **contains this source** and whose causal position is on the correct
    side of the arrival, so the walk ends where this source's provenance ends. It still
    runs no matcher (D7) — the source test is a set-membership check against the
    persisted array, never a re-derivation — and never leaves the trace (D14).

    **Read ``state`` before ``entities``.** An empty list means several different things
    — ``"no-adjacent"`` (nothing eligible to follow, including "derived but this source
    is not on any of the seed's legs"), ``"pending"`` (adjacency exists but is not
    derived yet) or a seed outside the trace — and only the first is a complete answer.
    ``pending_frontier`` names the entities the walk could not continue through *yet*,
    so the eventual-consistency window is visible rather than looking like a dead end;
    a leg that is derived but lacks the source is deliberately **not** on it, being a
    settled answer rather than a pending one. ``truncated`` says a walk bound was hit.

    An unknown trace, entity **or source** is ``200`` with an empty result, not a 404 —
    the collection-read convention shared with the other trace sub-resources. For
    ``source`` specifically: 404-ing an unrecognized key would mean deciding "unknown to
    this trace" from the *absence* of derived rows, which a mid-derivation trace cannot
    distinguish from "not there yet" — the exact collapse the three-valued ``state`` and
    D6's ``status`` exist to prevent. See :func:`retrieval.get_lineage_graph` for the
    full argument.
    """
    trace_id = request.path_params.get("tid")
    entity_id = request.path_params.get("eid")
    if not trace_id or not entity_id:
        return JSONResponse(
            {"error": "trace_id and entity_id required"}, status_code=400
        )
    direction = request.query_params.get("direction") or ""
    source = request.query_params.get("source") or ""
    try:
        result = await asyncio.to_thread(
            retrieval.get_lineage_graph, trace_id, entity_id, direction, source
        )
    except (retrieval.UnknownDirection, retrieval.MissingSource) as exc:
        # Caller errors, not missing-data cases — so 400, and the message names what
        # IS accepted rather than only rejecting what was sent. Both arms share the
        # response shape because they are the same class of failure: a malformed
        # question, as against an answerable one with an empty answer.
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "direction": result.direction,
            "seed_entity_id": result.seed_entity_id,
            # Echoed back: the answer is unattributable without it, since the same
            # seed has a different fanout per source.
            "source": result.source,
            "entities": [dataclasses.asdict(e) for e in result.entities],
            "legs": [dataclasses.asdict(leg) for leg in result.legs],
            "state": result.state,
            "pending_frontier": result.pending_frontier,
            "truncated": result.truncated,
            "status": result.status,
            "stopped_at_seq": result.stopped_at_seq,
        }
    )


async def _lineage_summary_handler(request: Request) -> Response:
    """``GET /api/traces/{tid}/data-lineage-summary`` — a trace's sources/destinations.

    Thin adapter over :func:`retrieval.get_lineage_summary` — the trace-grain pair of
    ADR-0028 D14's read surface: ``list sources`` (the union of the trace's derived
    ``data_sources``, i.e. a read of the metadata triple) and ``list destinations``
    (the trace's entities whose kind is a declared taxonomy target).

    The two lists are at **different grains** and are not two views of one thing:
    ``sources`` are **Entity** natural keys the derivation attributed content to,
    ``destinations`` are entity rows. They also overlap in v1 for unrelated reasons,
    since the source and target kind defaults both resolve to ``tool`` — early
    agreement between them is an artifact of the defaults, not corroboration (D14).

    ``status`` / ``stopped_at_seq`` ride along because a ``"partial"`` trace's source
    union is a union over a *prefix* (ADR-0028 D6); ``null`` status is *unknown*,
    never ``complete``.
    """
    trace_id = request.path_params.get("tid")
    if not trace_id:
        return JSONResponse({"error": "trace_id required"}, status_code=400)
    try:
        result = await asyncio.to_thread(retrieval.get_lineage_summary, trace_id)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return _json_ok(
        {
            "sources": result.sources,
            "destinations": [dataclasses.asdict(d) for d in result.destinations],
            "status": result.status,
            "stopped_at_seq": result.stopped_at_seq,
        }
    )


async def _payload_handler(request: Request) -> Response:
    """``GET /api/payloads/{hash}`` — a payload by content hash.

    Thin adapter over :func:`retrieval.get_payload`. Backs the flow view's
    Req/Resp cells; carries the P-classification **Classification** verdict
    inline as a nullable ``classification`` field (ADR-0024). A missing payload
    is a 404.
    """
    h = request.path_params.get("hash")
    if not h:
        return JSONResponse({"error": "content_hash required"}, status_code=400)
    try:
        view = await asyncio.to_thread(retrieval.get_payload, h)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    if view is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return _json_ok(dataclasses.asdict(view))


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------


@contextlib.asynccontextmanager
async def _lifespan(app: Starlette) -> AsyncIterator[None]:
    """Run the change hub for the server's lifetime (ADR-0034)."""
    hub: ChangeHub = app.state.change_hub
    hub.start(asyncio.get_running_loop())
    stop_watch = threading.Event()
    watch = None
    if app.state.publish_written_rules:
        try:
            # With written policies off or on: an operator catalogue's bare agent names match nothing.
            catalog.log_bare_agent_names()
        except Exception as exc:  # noqa: BLE001 — a log line only
            logging.getLogger(__name__).warning("rule catalogue: could not look for bare agent names (%s)",
                                                type(exc).__name__)
    if risk_config.WRITTEN_POLICIES and app.state.publish_written_rules:
        from data_governance.risk.rules import written  # noqa: PLC0415

        written.publish_stored_in_background()
        # OPA keeps a REST-pushed policy in memory only: publish again after OPA restarts (#421).
        watch = written.watch_published_policy(stop_watch)
    try:
        yield
    finally:
        stop_watch.set()
        if watch is not None:
            await asyncio.to_thread(watch.join, 5)
        hub.stop()


def build_app(
    *,
    hide_connect_only_traces: bool = DEFAULT_HIDE_CONNECT_ONLY_TRACES,
    listen_dsn: str | None = None,
    publish_written_rules: bool = True,
) -> Starlette:
    """Build the Starlette application with process-wide listing policy.

    *listen_dsn* is the libpq URL the change hub's ``LISTEN`` session uses
    (ADR-0015: a dedicated session connection, not the pool). ``None`` builds
    an app whose change streams run on their poll backstop alone.
    """
    routes: list = [
        Route("/healthz", endpoint=_healthz_handler, methods=["GET"]),
        Route("/api/traces", endpoint=_traces_handler, methods=["GET"]),
        Route("/api/traces/{tid:str}", endpoint=_trace_handler, methods=["GET"]),
        Route(
            "/api/traces/{tid:str}/spans",
            endpoint=_trace_spans_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/spans/{sid:str}/children",
            endpoint=_span_children_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/spans/{sid:str}",
            endpoint=_single_span_handler,
            methods=["GET"],
        ),
        # React SPA under /ui/ (ADR-0019). Order matters: the /ui/assets mount
        # is listed BEFORE the catch-all so Vite's content-hashed bundles are
        # served by StaticFiles (a genuine 404 for a missing asset), and only
        # non-asset paths fall through to the catch-all that returns index.html
        # for React Router to resolve client-side. check_dir=False so a fresh
        # checkout without a Vite build still imports; a real request for a
        # missing dir just 404s.
        Mount(
            "/ui/assets",
            app=StaticFiles(directory=_UI_DIR / "assets", check_dir=False),
            name="ui-assets",
        ),
        Route("/ui", endpoint=_spa_index, methods=["GET"]),
        Route("/ui/{path:path}", endpoint=_spa_index, methods=["GET"]),
        # P-interactions execution-flow endpoints. Lists are lean; span
        # provenance is a per-id sub-resource, fetched lazily on drill-in.
        Route(
            "/api/traces/{tid:str}/interactions",
            endpoint=_interactions_handler,
            methods=["GET"],
        ),
        # Cross-trace interaction feed — the stream shape of the same resource,
        # for consumers that cursor rather than browse a trace.
        Route(
            "/api/interactions",
            endpoint=_interactions_feed_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/entities",
            endpoint=_entities_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/interactions/{iid:str}/spans",
            endpoint=_interaction_spans_handler,
            methods=["GET"],
        ),
        # Found-here vs carried-in labels for one interaction's legs (label
        # lineage, migration 0024). Per interaction, not per leg: both leg tabs
        # read one response.
        Route(
            "/api/traces/{tid:str}/interactions/{iid:str}/labels",
            endpoint=_interaction_labels_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/entities/{eid:str}/spans",
            endpoint=_entity_spans_handler,
            methods=["GET"],
        ),
        # Persisted data lineage for a trace (issue #118, ADR-0028). A sibling
        # trace-scoped resource rather than a field on /interactions: it is keyed
        # per LEG (D5), it is a separately-derived stream with its own
        # eventual-consistency window, and the trace-level complete/partial status
        # (D6) landed in this envelope beside `legs` with #120.
        Route(
            "/api/traces/{tid:str}/data-lineage",
            endpoint=_data_lineage_handler,
            methods=["GET"],
        ),
        # The other two grains of ADR-0028 D14's read surface. Separate resources
        # rather than fields on /data-lineage because they answer different
        # questions at different grains — entity reachability and a trace-level
        # roll-up — and because unlike /data-lineage these DERIVE (a hop is a leg
        # whose lineage was actually derived) rather than being a pure lookup.
        # `data-lineage-summary` is listed before the entity route only for
        # readability; the two cannot collide, since {tid:str} never matches a "/".
        Route(
            "/api/traces/{tid:str}/data-lineage-summary",
            endpoint=_lineage_summary_handler,
            methods=["GET"],
        ),
        Route(
            "/api/traces/{tid:str}/entities/{eid:str}/data-lineage-graph",
            endpoint=_lineage_graph_handler,
            methods=["GET"],
        ),
        Route(
            "/api/payloads/{hash:str}",
            endpoint=_payload_handler,
            methods=["GET"],
        ),
        # The trace's change stream (ADR-0034). A sub-resource of the trace, like
        # its reads, because that is its scope: one stream answers "did THIS
        # trace change", and nothing cross-trace.
        Route(
            "/api/traces/{tid:str}/events",
            endpoint=trace_events_handler,
            methods=["GET"],
        ),
        Route("/", endpoint=_root_redirect_handler, methods=["GET"]),
        # DAS rule catalog (issue #113). rules_routes.routes() already orders
        # /risk/rules/categories before the /risk/rules/{rule_id} catch-all,
        # mirroring the /ui/assets-before-catch-all convention above.
        *rules_routes.routes(),
        # DAS interaction/trace risk reads (issue #109). risk_routes.routes()
        # orders each pair's /history route before its {id} route.
        *risk_routes.routes(),
        # DAS alert reads (issue #110). alert_routes.routes() lists the by-*
        # wrappers before /risk/alerts/{alert_id}.
        *alert_routes.routes(),
        # DAS dashboard metrics (issue #111). All six paths are literal (no
        # {param}), so there is no route order to keep here.
        *metrics_routes.routes(),
    ]
    # Rules written from a policy's text and written destinations (#394):
    # mounted only when this API is OPA's policy source.
    if risk_config.WRITTEN_POLICIES:
        routes[:0] = written_routes.routes()
    # The rule catalog is read from the opa-policy ConfigMap on a cluster
    # (deploy/k8s/40-ui.yaml); until deploy/create-opa-configmap.sh has
    # created it, every route that consults the catalog (/risk/rules*, the
    # metrics leaderboards) answers 503 with the FR-DAS-081 triple rather
    # than a bare 500 — or the packaged catalog, which OPA would not enforce.
    app = Starlette(
        routes=routes,
        lifespan=_lifespan,
        exception_handlers={catalog.CatalogUnavailable: _catalog_unavailable_handler},
    )
    app.state.hide_connect_only_traces = hide_connect_only_traces
    app.state.publish_written_rules = publish_written_rules
    app.state.change_hub = ChangeHub(listen_dsn)
    return app


async def _catalog_unavailable_handler(
    _request: Request, exc: Exception
) -> Response:
    return risk_http.error_response(
        risk_http.ApiError("catalog unavailable", str(exc), status_code=503)
    )


# ---------------------------------------------------------------------------
# Server lifecycle wrapper
# ---------------------------------------------------------------------------


class SpansApiServer:
    """Lifecycle wrapper around the Spans API HTTP server.

    Runs uvicorn in a background thread so callers can start and stop it
    without blocking. Mirrors the pattern used by ``HttpOtlpServer``.
    """

    def __init__(
        self,
        *,
        host: str = "0.0.0.0",
        port: int = DEFAULT_PORT,
        hide_connect_only_traces: bool = DEFAULT_HIDE_CONNECT_ONLY_TRACES,
        listen_dsn: str | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.hide_connect_only_traces = hide_connect_only_traces
        self.listen_dsn = listen_dsn
        self.app: Starlette | None = None
        self._server: object | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.app = build_app(
            hide_connect_only_traces=self.hide_connect_only_traces,
            listen_dsn=self.listen_dsn,
        )
        config = uvicorn.Config(
            app=self.app,
            host=self.host,
            port=self.port,
            log_level="warning",
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        self._server = server
        self._thread = thread

    def stop(self, *, grace: float = 1.0) -> None:
        if self._server is not None:
            self._server.should_exit = True  # type: ignore[attr-defined]
        if self._thread is not None:
            self._thread.join(timeout=grace)
            self._thread = None
        self._server = None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
