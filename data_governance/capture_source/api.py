"""Cortex controls and Source diagnostic routes in DG's existing API."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from functools import wraps
from uuid import UUID

import psycopg
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import protocol, store
from .location import Location
from .protocol import CaptureError

_LOG = logging.getLogger(__name__)
_PRODUCER = "/api/v1/sources/cortex/instances/{instance_id}/reviews"
_SOURCE = "/api/sources/{source_id}"
_LEG = _SOURCE + "/sessions/{session_id}/threads/{thread_id}/exchanges/{exchange_id}/{phase}"


# JSON escapes can take up to six wire bytes per UTF-8 metadata byte.
_CREATE_WIRE_LIMIT = (
    protocol.base64_wire_bytes(protocol.REQUEST_BYTES) + 6 * protocol.METADATA_BYTES + 32
)
_APPEND_WIRE_LIMIT = protocol.base64_wire_bytes(protocol.RESPONSE_BYTES) + 32


class _ReadJSON(JSONResponse):
    def render(self, content) -> bytes:
        return json.dumps(content, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")


def _capture_endpoint(handler: Callable[[Request], Awaitable[Response]]) -> Callable:
    @wraps(handler)
    async def wrapped(request: Request) -> Response:
        try:
            return await handler(request)
        except CaptureError as exc:
            return JSONResponse({"error": exc.code}, status_code=exc.status)
        except psycopg.Error:
            # Database exception detail may contain application payload values.
            _LOG.warning("Cortex capture storage unavailable")
            return JSONResponse({"error": "capture_storage_unavailable"}, status_code=503)

    return wrapped


def _producer_ids(request: Request) -> tuple[str, str]:
    instance_id = request.path_params["instance_id"]
    if not protocol.IDENTIFIER.fullmatch(instance_id):
        raise CaptureError("invalid_instance_id")
    phase_id = request.path_params.get("phase_id", "")
    if phase_id and not protocol.IDENTIFIER.fullmatch(phase_id):
        raise CaptureError("capture_not_found", 404)
    return instance_id, phase_id


async def _read_envelope(request: Request, limit: int) -> dict:
    try:
        content_length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise CaptureError("invalid_envelope") from None
    if content_length > limit:
        raise CaptureError("capture_limit", 413)
    body = bytearray()
    try:
        async for chunk in request.stream():
            if len(body) + len(chunk) > limit:
                raise CaptureError("capture_limit", 413)
            body.extend(chunk)
    except ClientDisconnect:
        raise CaptureError("invalid_envelope") from None
    return await asyncio.to_thread(protocol.load_envelope, body)


@_capture_endpoint
async def _create(request: Request) -> Response:
    instance_id, _ = _producer_ids(request)
    envelope = await asyncio.to_thread(
        protocol.validate_create, await _read_envelope(request, _CREATE_WIRE_LIMIT),
    )
    created = await asyncio.to_thread(store.create, protocol.SOURCE_ID, instance_id, envelope)
    return JSONResponse({"id": envelope.metadata["id"]}, status_code=201 if created else 200)


@_capture_endpoint
async def _append(request: Request) -> Response:
    instance_id, phase_id = _producer_ids(request)
    payload = await _read_envelope(request, _APPEND_WIRE_LIMIT)
    if payload.keys() != {"chunk_base64"}:
        raise CaptureError("invalid_envelope")
    body = await asyncio.to_thread(
        protocol.decode_body, payload["chunk_base64"], protocol.RESPONSE_BYTES,
    )
    await asyncio.to_thread(store.append, protocol.SOURCE_ID, instance_id, phase_id, body)
    return JSONResponse({"id": phase_id})


@_capture_endpoint
async def _ready(request: Request) -> Response:
    instance_id, phase_id = _producer_ids(request)
    if await _read_envelope(request, 32):
        raise CaptureError("invalid_envelope")
    await asyncio.to_thread(store.ready, protocol.SOURCE_ID, instance_id, phase_id)
    return JSONResponse({"id": phase_id})


@_capture_endpoint
async def _decision(request: Request) -> Response:
    instance_id, phase_id = _producer_ids(request)
    try:
        seconds = int(request.query_params.get("wait_seconds", "0"))
    except ValueError:
        raise CaptureError("invalid_wait_seconds") from None
    if not 0 <= seconds <= 30:
        raise CaptureError("invalid_wait_seconds")
    deadline = time.monotonic() + seconds
    while True:
        permission = await asyncio.to_thread(store.decision, protocol.SOURCE_ID, instance_id, phase_id)
        if permission is not None:
            return JSONResponse(permission)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return JSONResponse({"state": "capturing"}, status_code=202)
        await asyncio.sleep(min(remaining, 0.25))


@_capture_endpoint
async def _cancel(request: Request) -> Response:
    instance_id, phase_id = _producer_ids(request)
    payload = await _read_envelope(request, protocol.CANCEL_REASON_CHARS * 6 + 32)
    fingerprint = protocol.cancel_fingerprint(payload)
    await asyncio.to_thread(store.cancel, protocol.SOURCE_ID, instance_id, phase_id, fingerprint)
    return JSONResponse({"id": phase_id})


def _read_reply(request: Request, payload: dict) -> Response:
    digest = hashlib.sha256(_ReadJSON(payload).body).hexdigest()
    etag = f'"{digest}"'
    expected = request.query_params.get("expected_change_token")
    if expected is not None and expected != digest:
        raise CaptureError("read_changed", 409)
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return _ReadJSON(payload | {"change_token": digest}, headers={"ETag": etag})


def _source_id(request: Request) -> str:
    source_id = request.path_params["source_id"]
    if source_id != protocol.SOURCE_ID:
        raise CaptureError("source_not_found", 404)
    return source_id


def _source_link(source_id: str) -> str:
    return f"/api/sources/{source_id}"


def _source_links(source_id: str) -> dict:
    url = _source_link(source_id)
    return {"self": url, "diagnostics": f"{url}/diagnostics"}


def _page(limit: int, returned: int, next_cursor: str | None = None) -> dict:
    return {
        "limit": limit, "returned": returned,
        "has_more": next_cursor is not None, "next_cursor": next_cursor,
    }


def _page_params(request: Request) -> tuple[int, UUID | None]:
    try:
        limit = int(request.query_params.get("limit", "100"))
        cursor = request.query_params.get("cursor")
        if 1 <= limit <= 500:
            return limit, UUID(cursor) if cursor is not None else None
    except ValueError:
        pass
    raise CaptureError("invalid_page")


@_capture_endpoint
async def _sources(request: Request) -> Response:
    limit, _ = _page_params(request)
    items = await asyncio.to_thread(store.source_catalogue)
    for item in items:
        item["links"] = _source_links(item["id"])
    return _read_reply(request, {
        "items": items, "page": _page(limit, len(items)), "scope": {"view": "catalogue"},
        "links": {"self": "/api/sources"},
    })


@_capture_endpoint
async def _source(request: Request) -> Response:
    source_id = _source_id(request)
    sources = await asyncio.to_thread(store.source_catalogue)
    data = next((item for item in sources if item["id"] == source_id), None)
    if data is None:
        raise CaptureError("source_not_found", 404)
    return _read_reply(request, {
        "data": data, "scope": {"source_id": source_id, "view": "catalogue"},
        "links": _source_links(source_id),
    })


def _diagnostic_entry(capture: store.CaptureInput, *, detail: bool) -> dict:
    url = f"{_source_link(capture.source_id)}/diagnostics/{capture.capture_id.hex}"
    prefix_token = f"{capture.capture_id.hex}.{capture.body_bytes}"
    if capture.location:
        state, reason = "resolved", {"code": "context_resolved", "message": "Reported Source context is available."}
    elif capture.interpretation:
        state, reason = "unresolved", {"code": "context_unavailable", "message": "Reported Source context is unavailable."}
    else:
        state, reason = "pending", {"code": "context_pending", "message": "Source context awaits processing."}
    data = {
        "id": capture.capture_id.hex,
        "source_id": capture.source_id,
        "state": state,
        "reason": reason,
        "interpretation": capture.interpretation or {"status": "pending"},
        "affected_leg": capture.phase,
        "producer_instance_id": capture.instance_id,
        "reported_exchange_id": capture.exchange_id,
        "reported_phase_id": capture.phase_id,
        "paired_capture_id": capture.paired_capture_id.hex if capture.paired_capture_id else None,
        "body_bytes": capture.body_bytes,
        "input_revision": capture.input_revision,
        "created_at": capture.created_at.isoformat(),
        "updated_at": capture.updated_at.isoformat(),
        "completed_at": capture.completed_at.isoformat() if capture.completed_at else None,
        "cancelled_at": capture.cancelled_at.isoformat() if capture.cancelled_at else None,
        "permission": capture.permission,
        "raw": {
            "availability": "retained" if capture.raw_available else "removed",
            "prefix_token": prefix_token if capture.raw_available else None,
        },
    }
    if capture.phase == "response":
        data["transport_eof_observed"] = capture.completed_at is not None
    if detail:
        data["metadata"] = capture.metadata
    links = {"self": url}
    if capture.location:
        links["content"] = capture.location.leg(capture.source_id, capture.phase) + "/content"
    if capture.raw_available:
        links["raw"] = f"{url}/raw?prefix_token={prefix_token}"
    return data | {"links": links}


@_capture_endpoint
async def _diagnostics(request: Request) -> Response:
    source_id = _source_id(request)
    limit, cursor = _page_params(request)
    captures = await asyncio.to_thread(store.list_diagnostics, source_id, cursor, limit + 1)
    if not captures and cursor is None:
        raise CaptureError("source_not_found", 404)
    more = len(captures) > limit
    items = [_diagnostic_entry(capture, detail=False) for capture in captures[:limit]]
    return _read_reply(request, {
        "items": items,
        "page": _page(limit, len(items), items[-1]["id"] if more else None),
        "scope": {"source_id": source_id, "view": "diagnostics"},
        "links": {"self": f"{_source_link(source_id)}/diagnostics"},
    })


def _diagnostic_id(request: Request) -> UUID:
    try:
        return UUID(request.path_params["diagnostic_id"])
    except ValueError:
        raise CaptureError("capture_not_found", 404) from None


@_capture_endpoint
async def _diagnostic(request: Request) -> Response:
    source_id, diagnostic_id = _source_id(request), _diagnostic_id(request)
    capture = await asyncio.to_thread(store.diagnostic, source_id, diagnostic_id)
    data = _diagnostic_entry(capture, detail=True)
    links = data.pop("links")
    return _read_reply(request, {
        "data": data,
        "scope": {"source_id": source_id, "diagnostic_id": diagnostic_id.hex, "view": "diagnostics"},
        "links": links,
    })


@_capture_endpoint
async def _raw(request: Request) -> Response:
    source_id, diagnostic_id = _source_id(request), _diagnostic_id(request)
    capture, body = await asyncio.to_thread(store.raw, source_id, diagnostic_id)
    end = capture.body_bytes
    selected = request.query_params.get("prefix_token")
    if selected is not None:
        match = re.fullmatch(rf"{diagnostic_id.hex}\.([0-9]{{1,8}})", selected)
        if match is None or int(match[1]) > end:
            raise CaptureError("read_changed", 409)
        end = int(match[1])
    prefix_token = f"{diagnostic_id.hex}.{end}"
    complete = capture.completed_at is not None
    return Response(
        body[:end], media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment",
            "X-Raw-Prefix-Token": prefix_token,
            "X-Raw-Prefix-Bytes": str(end),
            "X-Captured-Bytes": str(capture.body_bytes),
            "X-Capture-Complete": str(complete).lower(),
            "X-Raw-Prefix-Complete": str(complete and end == capture.body_bytes).lower(),
        },
    )


def _leg_location(request: Request) -> tuple[str, Location, str]:
    source_id = _source_id(request)
    phase = request.path_params["phase"]
    if phase not in {"request", "response"}:
        raise CaptureError("capture_not_found", 404)
    try:
        location = Location(*(UUID(request.path_params[key]) for key in ("session_id", "thread_id", "exchange_id")))
    except ValueError:
        raise CaptureError("capture_not_found", 404) from None
    return source_id, location, phase


@_capture_endpoint
async def _content(request: Request) -> Response:
    source_id, location, phase = _leg_location(request)
    capture_id, content = await asyncio.to_thread(store.content, source_id, location, phase)
    leg = location.leg(source_id, phase)
    diagnostic = f"{_source_link(source_id)}/diagnostics/{capture_id.hex}"
    return _read_reply(request, {
        "data": content,
        "scope": {
            "source_id": source_id, "session_id": location.session_key.hex,
            "thread_id": location.thread_key.hex, "exchange_id": location.exchange_key.hex,
            "phase": phase, "view": "content",
        },
        "links": {
            "self": f"{leg}/content", "diagnostic": diagnostic,
            "raw": f"{diagnostic}/raw?prefix_token={capture_id.hex}.{content['source']['body_bytes']}",
        },
    })


def routes() -> list[Route]:
    return [
        Route(_PRODUCER, _create, methods=["POST"]),
        Route(_PRODUCER + "/{phase_id}/capture", _append, methods=["PATCH"]),
        Route(_PRODUCER + "/{phase_id}/ready", _ready, methods=["POST"]),
        Route(_PRODUCER + "/{phase_id}/decision", _decision, methods=["GET"]),
        Route(_PRODUCER + "/{phase_id}/cancel", _cancel, methods=["POST"]),
        Route("/api/sources", _sources, methods=["GET"]),
        Route(_SOURCE, _source, methods=["GET"]),
        Route(_LEG + "/content", _content, methods=["GET"]),
        Route(_SOURCE + "/diagnostics", _diagnostics, methods=["GET"]),
        Route(_SOURCE + "/diagnostics/{diagnostic_id}", _diagnostic, methods=["GET"]),
        Route(_SOURCE + "/diagnostics/{diagnostic_id}/raw", _raw, methods=["GET"]),
    ]
