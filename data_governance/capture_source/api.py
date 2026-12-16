"""Cortex controls and Source diagnostic routes in DG's existing API."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import partial, wraps
from urllib.parse import urlencode
from uuid import UUID

import psycopg
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from data_governance import json_numbers

from data_governance.processors.classification import attempts

from . import (
    content_view, live, native_analysis, native_detail, navigation, observations, protocol, session_interactions, store,
)
from .config import CORTEX_SOURCE_TYPE, DEFAULT_SOURCE_ID, DEFAULT_SOURCE_NAME, valid_source_id
from .location import Location
from .native_identity import ExchangeIdentity
from .protocol import CaptureError

_LOG = logging.getLogger(__name__)
_PRODUCER = "/api/v1/sources/{source_id}/instances/{instance_id}"
_REVIEWS = _PRODUCER + "/reviews"
_SOURCE = "/api/sources/{source_id}"
_SESSIONS = _SOURCE + "/sessions"
_SESSION = _SESSIONS + "/{session_id}"
_THREADS = _SESSION + "/threads"
_THREAD = _THREADS + "/{thread_id}"
_EXCHANGE = _THREAD + "/exchanges/{exchange_id}"
_LEG = _EXCHANGE + "/{phase}"
_CAPTURES = _SOURCE + "/captures"
_SOURCE_CAPTURE = _CAPTURES + "/{capture_key}"
_SOURCE_CAPTURE_LEG = _SOURCE_CAPTURE + "/{phase}"
_METADATA_REPLY_LIMIT = 4 << 20


# JSON escapes can take up to six wire bytes per UTF-8 metadata byte.
_CREATE_WIRE_LIMIT = (
    protocol.base64_wire_bytes(protocol.REQUEST_BYTES) + 6 * protocol.METADATA_BYTES + 32
)
_APPEND_WIRE_LIMIT = protocol.base64_wire_bytes(protocol.RESPONSE_BYTES) + 32
# An escaped supplementary Unicode code point takes two six-byte escapes.
_REGISTRATION_WIRE_LIMIT = 12 * protocol.SOURCE_DISPLAY_NAME_CHARS + 32


class _ReadJSON(JSONResponse):
    def render(self, content) -> bytes:
        return json_numbers.dumps(content).encode("ascii")


def _capture_endpoint(handler: Callable[[Request], Awaitable[Response]], *, read_view: str | None = None) -> Callable:
    @wraps(handler)
    async def wrapped(request: Request) -> Response:
        try:
            return await handler(request)
        except CaptureError as exc:
            code, status = exc.code, exc.status
        except psycopg.Error:
            # Database exception detail may contain application payload values.
            _LOG.warning("Cortex capture storage unavailable")
            code, status = "capture_storage_unavailable", 503
        if read_view is None:
            return JSONResponse({"error": code}, status_code=status)
        if code in {"capture_not_found", "source_not_found"}:
            code = "not_found"
        scope = dict(request.path_params) | {"view": read_view}
        links = {"self": request.url.path, "sources": "/api/sources"}
        if source := scope.get("source_id"):
            links["source"] = _source_link(source)
        return _metadata_error(scope, links, code, status)

    return wrapped


def _source_read(view: str):
    return partial(_capture_endpoint, read_view=view)


def _producer_ids(request: Request) -> tuple[str, str, str]:
    source = _source_id(request)
    instance_id = request.path_params["instance_id"]
    if not protocol.IDENTIFIER.fullmatch(instance_id):
        raise CaptureError("invalid_instance_id")
    phase_id = request.path_params.get("phase_id", "")
    if phase_id and not protocol.IDENTIFIER.fullmatch(phase_id):
        raise CaptureError("capture_not_found", 404)
    return source, instance_id, phase_id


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
async def _register(request: Request) -> Response:
    source, instance_id, _ = _producer_ids(request)
    envelope = await _read_envelope(request, _REGISTRATION_WIRE_LIMIT)
    display_name = protocol.registration_display_name(envelope)
    created = await asyncio.to_thread(store.register_instance, source, instance_id, display_name)
    return JSONResponse(
        {"source_id": source, "instance_id": instance_id},
        status_code=201 if created else 200,
    )


@_capture_endpoint
async def _create(request: Request) -> Response:
    source, instance_id, _ = _producer_ids(request)
    envelope = await asyncio.to_thread(
        protocol.validate_create, await _read_envelope(request, _CREATE_WIRE_LIMIT),
    )
    created = await asyncio.to_thread(
        store.create, source, instance_id, envelope,
        allow_new_exchange=_configured_source(request, source),
    )
    return JSONResponse({"id": envelope.metadata["id"]}, status_code=201 if created else 200)


@_capture_endpoint
async def _append(request: Request) -> Response:
    source, instance_id, phase_id = _producer_ids(request)
    payload = await _read_envelope(request, _APPEND_WIRE_LIMIT)
    if payload.keys() != {"chunk_base64"}:
        raise CaptureError("invalid_envelope")
    body = await asyncio.to_thread(
        protocol.decode_body, payload["chunk_base64"], protocol.RESPONSE_BYTES,
    )
    await asyncio.to_thread(store.append, source, instance_id, phase_id, body)
    return JSONResponse({"id": phase_id})


@_capture_endpoint
async def _ready(request: Request) -> Response:
    source, instance_id, phase_id = _producer_ids(request)
    if await _read_envelope(request, 32):
        raise CaptureError("invalid_envelope")
    await asyncio.to_thread(store.ready, source, instance_id, phase_id)
    return JSONResponse({"id": phase_id})


@_capture_endpoint
async def _decision(request: Request) -> Response:
    source, instance_id, phase_id = _producer_ids(request)
    try:
        seconds = int(request.query_params.get("wait_seconds", "0"))
    except ValueError:
        raise CaptureError("invalid_wait_seconds") from None
    if not 0 <= seconds <= protocol.MAX_DECISION_WAIT_SECONDS:
        raise CaptureError("invalid_wait_seconds")
    deadline = time.monotonic() + seconds
    while True:
        permission = await asyncio.to_thread(store.decision, source, instance_id, phase_id)
        if permission is not None:
            return JSONResponse(permission)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return JSONResponse({"state": "capturing"}, status_code=202)
        await asyncio.sleep(min(remaining, 0.25))


@_capture_endpoint
async def _cancel(request: Request) -> Response:
    source, instance_id, phase_id = _producer_ids(request)
    payload = await _read_envelope(request, protocol.CANCEL_REASON_CHARS * 6 + 32)
    fingerprint = protocol.cancel_fingerprint(payload)
    await asyncio.to_thread(store.cancel, source, instance_id, phase_id, fingerprint)
    return JSONResponse({"id": phase_id})


def _read_token(payload: dict) -> str:
    return hashlib.sha256(_ReadJSON(payload).body).hexdigest()


def _source_id(request: Request) -> str:
    source_id = request.path_params["source_id"]
    if not valid_source_id(source_id):
        raise CaptureError("source_not_found", 404)
    return source_id


def _source_link(source_id: str) -> str:
    return f"/api/sources/{source_id}"


def _source_links(source_id: str) -> dict:
    url = _source_link(source_id)
    return {
        "self": url, "sessions": f"{url}/sessions", "diagnostics": f"{url}/diagnostics",
        "interactions": f"{url}/interactions", "entities": f"{url}/entities", "captures": f"{url}/captures",
    }


def _configured_source(request: Request, source: str) -> bool:
    return source == DEFAULT_SOURCE_ID or source in request.app.state.cortex_source_names


def _source_fields(request: Request, item: dict) -> dict:
    source = item["id"]
    registered_name = item.pop("registered_name")
    default_name = DEFAULT_SOURCE_NAME if source == DEFAULT_SOURCE_ID else source
    return {
        "display_name": request.app.state.cortex_source_names.get(source, registered_name or default_name),
        "source_type": CORTEX_SOURCE_TYPE,
        "capture_mode": "capture_only",
    }


def _source_names_state(request: Request, source: str | None):
    names = request.app.state.cortex_source_names
    return names.get(source) if source else sorted(names.items())


async def _available_source_id(request: Request) -> str:
    source = _source_id(request)
    if not _configured_source(request, source) and not await asyncio.to_thread(store.source_exists, source):
        raise CaptureError("source_not_found", 404)
    return source


def _source_collection_token(scope_key: str, state: tuple[int, int], registered: bool) -> str:
    if not state[0] and registered:
        return _token(scope_key, state, registered)
    return _token(scope_key, state)


def _page(limit: int, returned: int, next_cursor: str | None = None) -> dict:
    return {
        "limit": limit, "returned": returned,
        "has_more": next_cursor is not None, "next_cursor": next_cursor,
    }


def _metadata_error(scope: dict, links: dict, code: str, status: int, *, token=None) -> Response:
    messages = {
        "capture_storage_unavailable": "Capture storage is unavailable.",
        "not_found": "The requested resource is unavailable in this scope.",
        "response_not_observed": "A response has not been observed for this exchange.",
        "request_not_observed": "A request has not been observed for this exchange.",
        "context_changed": "The exchange has a different current context.",
        "read_changed": "The scoped read has changed.",
        "invalid_page": "The requested page parameters are invalid.",
        "view_too_large": "The view exceeds the reply limit.",
        "range_not_satisfiable": "The byte range is outside the selected Raw prefix.",
        "content_removed": "The selected capture content was removed.",
        "invalid_analysis_scope": "The requested analysis scope is invalid.",
    }
    return _ReadJSON({
        "error": {"code": code, "message": messages[code]},
        "scope": scope, "links": links, "change_token": token,
    }, status_code=status)


def _metadata_reply(request: Request, payload: dict, token: str) -> Response:
    scope, links = payload["scope"], payload["links"]
    expected = request.query_params.get("expected_change_token")
    if expected is not None and expected != token:
        return _metadata_error(scope, links, "read_changed", 409, token=token)
    return _json_reply(request, payload | {"change_token": token}, limit=_METADATA_REPLY_LIMIT)


def _json_reply(request: Request, payload: dict, *, limit: int | None) -> Response:
    response = _ReadJSON(payload)
    if limit is not None and len(response.body) > limit:
        return _metadata_error(payload["scope"], payload["links"], "view_too_large", 422,
                               token=payload["change_token"])
    etag = f'"{hashlib.sha256(response.body).hexdigest()}"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    response.headers["ETag"] = etag
    return response


def _token(*parts) -> str:
    return hashlib.sha256(_ReadJSON(parts).body).hexdigest()


def _cursor(scope_key: str, token: str, offset: int) -> str:
    return base64.urlsafe_b64encode(_ReadJSON([scope_key, token, offset]).body).decode().rstrip("=")


def _page_request(
    request: Request, scope_key: str, *, parameter: str = "", default: int = 100, maximum: int = 500,
) -> tuple[int, int, str | None]:
    try:
        limit = int(request.query_params.get(f"{parameter}limit", str(default)))
        cursor = request.query_params.get(f"{parameter}cursor")
        if not 1 <= limit <= maximum:
            raise ValueError
        if cursor is None:
            return limit, 0, None
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", cursor):
            raise ValueError
        parent, state, offset = json.loads(base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_"))
        if parent != scope_key or type(offset) is not int or not 1 <= offset < 2**31:
            raise ValueError
    except (ValueError, TypeError, binascii.Error, UnicodeError):
        raise CaptureError("invalid_page", 400) from None
    return limit, offset, state


def _paging(
    request: Request, scope_key: str, token: str, *, parameter: str = "", default: int = 100, maximum: int = 500,
) -> tuple[int, int]:
    limit, offset, state = _page_request(request, scope_key, parameter=parameter, default=default, maximum=maximum)
    if offset and state != token:
        raise CaptureError("read_changed", 409)
    return limit, offset


def _history_reply(
    request: Request, scope: dict, links: dict, data: dict, history: list[dict],
) -> Response:
    history = navigation.latest_history(history)
    token = _token(scope, data, links, history)
    try:
        limit, offset = _paging(request, _token(scope, request.url.path), token, parameter="history_")
    except CaptureError as exc:
        return _metadata_error(scope, links, exc.code, exc.status, token=token)
    page = history[offset:offset + limit]
    cursor = None
    if offset + limit < len(history):
        cursor = _cursor(_token(scope, request.url.path), token, offset + limit)
        links = links | {"history_next": request.url.path + "?" + urlencode({
            "history_limit": limit, "history_cursor": cursor,
        })}
    data = data | {"history": {"items": page, "count": len(history), "page": _page(limit, len(page), cursor)}}
    return _metadata_reply(request, {"data": data, "scope": scope, "links": links}, token)


def _session_links(source: str, session: str) -> dict:
    parent = _source_link(source)
    url = f"{parent}/sessions/{session}"
    return {
        "self": url, "source": parent, "threads": f"{url}/threads", "exchanges": f"{url}/exchanges",
        "interactions": f"{url}/interactions", "entities": f"{url}/entities", "flow": f"{url}/flow",
    }


def _session_interactions_read(request: Request) -> Response:
    source = _source_id(request)
    path = request.url.path
    scope = dict(request.path_params) | {"view": "session_interactions"}
    links = {"self": path, "current": path, "source": _source_link(source)}
    try:
        session = UUID(scope["session_id"])
    except ValueError:
        return _metadata_error(scope, links, "not_found", 404)
    links["session"] = _session_links(source, session.hex)["self"]

    scope_key = _token(scope, path, "observation")
    token = None
    try:
        limit, offset, previous = _page_request(request, scope_key, default=50, maximum=200)
        records = session_interactions.read(source, session)
        if records is None:
            return _metadata_error(scope, links, "not_found", 404)
        token = _token(scope_key, session_interactions.change_state(records))
        if offset and previous != token:
            return _metadata_error(scope, links, "read_changed", 409, token=token)
    except CaptureError as exc:
        return _metadata_error(scope, links, exc.code, exc.status, token=token)

    if request.query_params.get("expected_change_token", token) != token:
        return _metadata_error(scope, links, "read_changed", 409, token=token)
    items = []
    for row in records[offset:offset + limit]:
        item = {
            "id": row.id, "summary": row.summary,
            "first_observed_at": row.first_observed_at.isoformat() if row.first_observed_at else None,
            "caller": {"id": row.caller_id, "display_name": row.caller_name},
            "callee": {"id": row.callee_id, "display_name": row.callee_name},
            "depth": row.depth, "display_parent_id": row.display_parent_id, "relationship": row.relationship,
            "links": {"detail": native_detail.interaction_link(source, row.id, session)},
        }
        if row.spawned_agent_name is not None:
            item["spawned_agent_name"] = row.spawned_agent_name
        items.append(item)
    continuation = None
    if offset + limit < len(records):
        continuation = _cursor(scope_key, token, offset + limit)
        links["next"] = path + "?" + urlencode({"limit": limit, "cursor": continuation})
    return _metadata_reply(request, {
        "items": items, "page": _page(limit, len(items), continuation), "scope": scope, "links": links,
    }, token)


@_source_read("session_interactions")
async def _session_interactions(request: Request) -> Response:
    return await asyncio.to_thread(_session_interactions_read, request)


def _session_flow_read(request: Request) -> Response:
    scope, links, session = _native_scope(request)
    scope["view"] = "session_flow"
    with native_detail.read_native(scope["source_id"], session) as browse:
        data = browse.session_flow()
    if data is None:
        return _metadata_error(scope, links, "not_found", 404)
    return _metadata_reply(request, {"data": data, "scope": scope, "links": links}, _token(scope, data))


@_source_read("session_flow")
async def _session_flow(request: Request) -> Response:
    return await asyncio.to_thread(_session_flow_read, request)


def _thread_links(source: str, session: str, thread: str) -> dict:
    parent = _session_links(source, session)["self"]
    url = f"{parent}/threads/{thread}"
    return {"self": url, "source": _source_link(source), "session": parent, "exchanges": f"{url}/exchanges"}


def _exchange_links(source: str, session: str, thread: str, exchange: str) -> dict:
    links = _thread_links(source, session, thread)
    parent = links["self"]
    url = f"{parent}/exchanges/{exchange}"
    return {
        "self": url, "thread": parent, "session": links["session"], "source": links["source"],
        "request": f"{url}/request", "response": f"{url}/response",
    }


def _catalogue(request: Request, kind: str, *, detail=False) -> Response:
    scope = dict(request.path_params) | {"view": "catalogue" if kind == "sources" else kind}
    source = _source_id(request) if "source_id" in scope else None
    links = {"self": request.url.path}
    scope_key = _token(scope, request.url.path)
    try:
        session = UUID(scope["session_id"]) if "session_id" in scope else None
        thread = UUID(scope["thread_id"]) if "thread_id" in scope else None
    except ValueError:
        return _metadata_error(scope, links, "not_found", 404)
    token = None
    cursor_token = None
    total = None
    try:
        with navigation.read_catalogue(source, session, thread) as browse:
            state = browse.state()
            registration = (
                browse.registration_state()
                if kind == "sources" or (source and session is None and not state[0]) else (0, 0)
            )
            token = (
                _token(scope_key, state, registration, _source_names_state(request, source))
                if kind == "sources" else _source_collection_token(scope_key, state, bool(registration[0]))
            )
            if source and not (state[0] or registration[0]):
                return _metadata_error(scope, links, "not_found", 404, token=token)
            if detail:
                item, = browse.groups(kind, 1, 0)
                if kind == "sources":
                    limit, offset = _paging(request, scope_key, token, parameter="harness_")
                    count, identities, claims = browse.harness(limit, offset)
                    next_cursor = _cursor(scope_key, token, offset + limit) if offset + limit < count else None
                    item["harness"] = {
                        "state": ("unknown", "single", "multiple")[len(identities)],
                        "name": identities[0][0] if len(identities) == 1 else None,
                        "version": identities[0][1] if len(identities) == 1 else None,
                        "claims": {"items": claims, "count": count, "page": _page(limit, len(claims), next_cursor)},
                    }
                    item["counts"] |= browse.native_counts()
                    item |= _source_fields(request, item)
                    links |= _source_links(source)
                    if next_cursor:
                        links["harness_next"] = links["self"] + "?" + urlencode(
                            {"harness_limit": limit, "harness_cursor": next_cursor},
                        )
                elif kind == "sessions":
                    links |= _session_links(source, session.hex)
                else:
                    links |= _thread_links(source, session.hex, thread.hex)
                return _metadata_reply(request, {"data": item, "scope": scope, "links": links}, token)
            cursor_token = _token(scope_key, browse.captures_page_state()) if kind == "captures" else token
            limit, offset, previous = _page_request(request, scope_key)
            restoring = request.query_params.get("restore")
            if restoring is not None and kind in ("sources", "sessions", "threads"):
                if kind == "sources" and valid_source_id(restoring):
                    selected = restoring
                elif kind != "sources" and re.fullmatch(r"[a-f0-9]{32}", restoring):
                    selected = UUID(restoring)
                else:
                    raise CaptureError("invalid_page", 400)
                offset = browse.restore_group_offset(kind, selected, offset, limit)
                params = {"limit": limit}
                if offset:
                    params["cursor"] = _cursor(scope_key, cursor_token, offset)
                links["current"] = links["self"] + "?" + urlencode(params)
            elif offset and previous != cursor_token:
                raise CaptureError("read_changed", 409)
            if kind == "captures":
                items, total = browse.captures(limit + 1, offset)
            elif kind == "exchanges":
                items = browse.exchanges(limit + 1, offset)
            else:
                items = browse.groups(kind, limit + 1, offset)
    except CaptureError as exc:
        return _metadata_error(scope, links, exc.code, exc.status, token=token)
    for item in items:
        if kind == "sources":
            item |= _source_fields(request, item)
            item["links"] = _source_links(item["id"])
        elif kind == "sessions":
            item["links"] = _session_links(source, item["id"])
        elif kind == "threads":
            item["links"] = _thread_links(source, session.hex, item["id"])
        elif kind == "captures":
            identity = ExchangeIdentity(source, item["producer_instance_id"], item["reported_id"])
            item["id"] = _capture_key(identity)
            item["links"] = {"self": _source_capture_link(identity)}
        else:
            item["links"] = _exchange_links(source, item["session_id"], item["thread_id"], item["id"])
            if interaction_id := item.pop("native_interaction_id"):
                item["links"]["interaction"] = native_detail.interaction_link(source, interaction_id)
    shown = min(limit, len(items))
    while True:
        continuation = _cursor(scope_key, cursor_token, offset + shown) if shown < len(items) else None
        page_links = links
        if continuation:
            page_links = links | {"next": links["self"] + "?" + urlencode({"limit": limit, "cursor": continuation})}
        page = _page(limit, shown, continuation)
        if total is not None:
            page["total"] = total
        response = _metadata_reply(request, {
            "items": items[:shown], "page": page,
            "scope": scope, "links": page_links,
        }, token)
        if response.status_code != 422 or shown <= 1:
            return response
        shown //= 2


def _catalogue_endpoint(kind: str, *, detail=False):
    @_source_read("catalogue" if kind == "sources" else kind)
    async def endpoint(request: Request) -> Response:
        return await asyncio.to_thread(_catalogue, request, kind, detail=detail)
    return endpoint


def _capture_key(identity: ExchangeIdentity) -> str:
    # Reported exchange IDs may contain Unicode and path delimiters.
    exchange = base64.urlsafe_b64encode(identity.exchange_id.encode()).decode().rstrip("=")
    return f"{identity.instance_id}:{exchange}"


def _capture_identity(request: Request) -> ExchangeIdentity:
    source = _source_id(request)
    key = request.path_params["capture_key"]
    instance, _, encoded = key.partition(":")
    if not protocol.IDENTIFIER.fullmatch(instance) or not re.fullmatch(r"[A-Za-z0-9_-]{1,683}", encoded):
        raise CaptureError("capture_not_found", 404)
    try:
        exchange = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_").decode()
    except (UnicodeError, binascii.Error):
        raise CaptureError("capture_not_found", 404) from None
    identity = ExchangeIdentity(source, instance, exchange)
    if not 1 <= len(exchange) <= 128 or "\x00" in exchange or _capture_key(identity) != key:
        raise CaptureError("capture_not_found", 404)
    return identity


def _source_capture_link(identity: ExchangeIdentity) -> str:
    return f"{_source_link(identity.source_id)}/captures/{_capture_key(identity)}"


def _source_capture_metadata(request: Request) -> Response:
    identity = _capture_identity(request)
    phase = request.path_params.get("phase")
    if phase not in {None, "request", "response"}:
        raise CaptureError("capture_not_found", 404)
    source = identity.source_id
    exchange_url = _source_capture_link(identity)
    scope = dict(request.path_params) | {"view": "captures"}
    links = {
        "self": exchange_url, "source": _source_link(source), "captures": f"{_source_link(source)}/captures",
        "request": f"{exchange_url}/request", "response": f"{exchange_url}/response",
    }
    with store.read_source_capture(identity) as read:
        captures = read.captures
        if not captures:
            return _metadata_error(scope, links, "not_found", 404)
        by_phase = {capture.phase: capture for capture in captures}
        observed_at = read.observed_at()
        if phase is not None:
            links |= {"self": links[phase], "exchange": exchange_url}
            capture = by_phase.get(phase)
            if capture is None:
                return _metadata_error(scope, links, f"{phase}_not_observed", 404)
            data = _diagnostic_entry(capture, observed_at, detail=True, reported=read.reported_context(capture))
            diagnostic_links = data.pop("links")
            links["diagnostic"] = diagnostic_links["self"]
            if "raw" in diagnostic_links:
                links |= {"raw": diagnostic_links["raw"], "content": f"{links['self']}/content"}
            if "interaction" in diagnostic_links:
                links["interaction"] = diagnostic_links["interaction"]
            if "phase" in diagnostic_links:
                links["context_phase"] = diagnostic_links["phase"]
            data |= {"saved": True, "capture_mode": "capture_only"}
            history = navigation.capture_history(capture, observed_at)
        else:
            response = by_phase.get("response")
            observed_response = response or by_phase["request"]
            data = {
                "id": request.path_params["capture_key"], "producer_instance_id": identity.instance_id,
                "reported_id": identity.exchange_id,
                "phases": {name: {"saved": name in by_phase, "native_leg": name in by_phase and by_phase[name].native_leg}
                           for name in ("request", "response")},
                "response_state": navigation.response_state(observed_response, observed_at),
                "first_observed_at": min(capture.created_at for capture in captures).isoformat(),
                "last_observed_at": max(capture.updated_at for capture in captures).isoformat(),
            }
            if response is None:
                data["response_due_at"] = observations.missing_deadline(observed_response.created_at).isoformat()
            location = next((capture.location for capture in captures if capture.location), None)
            if location:
                context_links = _exchange_links(source, location.session_key.hex, location.thread_key.hex,
                                                location.exchange_key.hex)
                links |= {"context_exchange": context_links["self"], "session": context_links["session"],
                          "thread": context_links["thread"]}
            interaction = next((capture.native_interaction_id for capture in captures if capture.native_interaction_id), None)
            if interaction:
                links["interaction"] = native_detail.interaction_link(source, interaction)
            history = [item for capture in captures for item in navigation.capture_history(capture, observed_at)]
    return _history_reply(request, scope, links, data, history)


@_source_read("captures")
async def _source_capture(request: Request) -> Response:
    return await asyncio.to_thread(_source_capture_metadata, request)


def _diagnostic_entry(
    capture: store.CaptureInput, observed_at: datetime, *, detail: bool, reported: dict | None = None,
) -> dict:
    source_url = _source_link(capture.source_id)
    url = f"{source_url}/diagnostics/{capture.capture_id.hex}"
    prefix_token = f"{capture.capture_id.hex}.{capture.body_bytes}"
    if capture.location:
        state, reason = "resolved", {"code": "context_resolved", "message": "Reported Source context is available."}
    elif reported and reported["reported_identity_state"]["state"] == "ambiguous":
        state, reason = "unresolved", {"code": "context_ambiguous", "message": "Reported Source identity is ambiguous."}
    elif capture.interpretation and capture.interpretation["status"] == "failed":
        state, reason = "failed", {"code": "context_failed", "message": "Source context processing failed."}
    elif capture.interpretation:
        state, reason = "unresolved", {"code": "context_unavailable", "message": "Reported Source context is unavailable."}
    else:
        state, reason = "pending", {"code": "context_pending", "message": "Source context awaits processing."}
    data = {
        "id": capture.capture_id.hex,
        "source_id": capture.source_id,
        "state": state,
        "reason": reason,
        "interpretation": capture.interpretation or {
            "status": "pending" if capture.raw_available else "unavailable",
        },
        "processing": capture.processing,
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
        data["activity"] = navigation.response_state(capture, observed_at)
        data["parsing_eligible"] = bool(capture.completed_at or capture.cancelled_at)
    if detail:
        data["metadata"] = capture.metadata
        data |= reported or {}
    links = {"self": url, "source": source_url}
    if capture.location:
        links["exchange"] = capture.location.exchange(capture.source_id)
        links["phase"] = capture.location.leg(capture.source_id, capture.phase)
        if capture.interpretation:
            links["content"] = links["phase"] + "/content"
    if capture.raw_available:
        links["raw"] = f"{url}/raw?prefix_token={prefix_token}"
    if capture.processing["state"] == "failed":
        links["reprocess"] = f"{url}/reprocess"
    if capture.native_interaction_id:
        links["interaction"] = native_detail.interaction_link(capture.source_id, capture.native_interaction_id)
    data["native_leg"] = capture.native_leg
    return data | {"links": links}


def _diagnostic_catalogue(request: Request) -> Response:
    source_id = _source_id(request)
    scope = {"source_id": source_id, "view": "diagnostics"}
    links = {"self": request.url.path, "source": _source_link(source_id)}
    scope_key = _token(scope, request.url.path)
    with navigation.read_catalogue(source_id) as browse:
        state = browse.state()
        registered = not state[0] and bool(browse.registration_state()[0])
        token = _source_collection_token(scope_key, state, registered)
        if not (state[0] or registered):
            return _metadata_error(scope, links, "not_found", 404, token=token)
        try:
            limit, offset = _paging(request, scope_key, token)
        except CaptureError as exc:
            return _metadata_error(scope, links, exc.code, exc.status, token=token)
        captures = browse.diagnostics(limit + 1, offset)
    items = [_diagnostic_entry(capture, browse.observed_at, detail=False) for capture in captures[:limit]]
    cursor = _cursor(scope_key, token, offset + limit) if len(captures) > limit else None
    if cursor:
        links["next"] = links["self"] + "?" + urlencode({"limit": limit, "cursor": cursor})
    return _metadata_reply(request, {"items": items, "page": _page(limit, len(items), cursor),
                                     "scope": scope, "links": links}, token)


@_source_read("diagnostics")
async def _diagnostics(request: Request) -> Response:
    return await asyncio.to_thread(_diagnostic_catalogue, request)


def _diagnostic_id(request: Request) -> UUID:
    try:
        return UUID(request.path_params["diagnostic_id"])
    except ValueError:
        raise CaptureError("capture_not_found", 404) from None


@_source_read("diagnostics")
async def _diagnostic(request: Request) -> Response:
    source_id, diagnostic_id = _source_id(request), _diagnostic_id(request)
    capture, reported, observed_at = await asyncio.to_thread(store.diagnostic, source_id, diagnostic_id)
    data = _diagnostic_entry(capture, observed_at, detail=True, reported=reported)
    links = data.pop("links")
    scope = {"source_id": source_id, "diagnostic_id": diagnostic_id.hex, "view": "diagnostics"}
    return _history_reply(request, scope, links, data, navigation.capture_history(capture, observed_at))


@_capture_endpoint
async def _capture_reprocess(request: Request) -> Response:
    source, capture_id = await _available_source_id(request), _diagnostic_id(request)
    payload = await _read_envelope(request, 1024)
    revision = payload.get("input_revision")
    if set(payload) != {"attempt_id", "input_revision"} or type(revision) is not int or revision <= 0:
        raise CaptureError("invalid_reprocess_input")
    await asyncio.to_thread(store.reprocess, source, capture_id, revision, _reprocess_id(payload))
    return _ReadJSON({"status": "queued"}, status_code=202)


def _diagnostic_raw(request: Request) -> Response:
    scope = dict(request.path_params) | {"view": "raw"}
    links = {"self": request.url.path}
    try:
        source_id, diagnostic_id = _source_id(request), _diagnostic_id(request)
        with store.read_diagnostic(source_id, diagnostic_id) as read:
            capture, = read.captures
            links["diagnostic"] = f"{_source_link(source_id)}/diagnostics/{diagnostic_id.hex}"
            return _raw_reply(request, read, capture, scope, links)
    except CaptureError:
        return _metadata_error(scope, links, "not_found", 404)


@_source_read("raw")
async def _raw(request: Request) -> Response:
    return await asyncio.to_thread(_diagnostic_raw, request)


def _byte_range(value: str, size: int) -> tuple[int, int] | None:
    match = re.fullmatch(r"bytes=([0-9]{0,19})-([0-9]{0,19})", value, re.IGNORECASE)
    if not match or not size or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:
        length = int(last)
        return (max(0, size - length), size) if length else None
    start = int(first)
    stop = min(size, int(last) + 1) if last else size
    return (start, stop) if start < stop else None


def _raw_reply(
    request: Request, read: store.CaptureRead, capture: store.CaptureInput, scope: dict, links: dict,
) -> Response:
    if not capture.raw_available:
        return _metadata_error(scope, links, "content_removed", 410)
    size = capture.body_bytes
    selected = request.query_params.get("prefix_token")
    if selected is not None:
        match = re.fullmatch(rf"{capture.capture_id.hex}\.([0-9]{{1,8}})", selected)
        if match is None or int(match[1]) > size:
            return _metadata_error(
                scope, links, "read_changed", 409, token=f"{capture.capture_id.hex}.{size}",
            )
        size = int(match[1])
    complete = capture.completed_at is not None
    headers = {
        "Accept-Ranges": "bytes",
        "X-Raw-Prefix-Token": f"{capture.capture_id.hex}.{size}",
        "X-Raw-Prefix-Bytes": str(size),
        "X-Captured-Bytes": str(capture.body_bytes),
        "X-Capture-Complete": str(complete).lower(),
        "X-Raw-Prefix-Complete": str(complete and size == capture.body_bytes).lower(),
    }
    requested_range = request.headers.get("range")
    start, stop = 0, size
    status = 200
    if requested_range is not None:
        selected_range = _byte_range(requested_range, size)
        if selected_range is None:
            prefix = headers["X-Raw-Prefix-Token"]
            pinned = request.url.path + "?" + urlencode({"prefix_token": prefix})
            error = _metadata_error(scope, links | {"current": pinned}, "range_not_satisfiable", 416, token=prefix)
            error.headers.update(headers | {"Content-Range": f"bytes */{size}"})
            return error
        start, stop = selected_range
        headers["Content-Range"] = f"bytes {start}-{stop - 1}/{size}"
        status = 206
    headers["Content-Disposition"] = f'attachment; filename="capture-{capture.capture_id.hex}.bin"'
    headers["Content-Length"] = str(stop - start)
    # The response owns its bytes before the socket sends anything. Both route
    # snapshots release their connection even if the download stalls.
    body = b"" if request.method == "HEAD" else read.body(capture, start, stop)
    return Response(body, status, media_type="application/octet-stream", headers=headers)


def _leg_location(request: Request) -> tuple[str, Location, str | None]:
    source_id = _source_id(request)
    phase = request.path_params.get("phase")
    if phase not in {None, "request", "response"}:
        raise CaptureError("capture_not_found", 404)
    try:
        location = Location(*(UUID(request.path_params[key]) for key in ("session_id", "thread_id", "exchange_id")))
    except ValueError:
        raise CaptureError("capture_not_found", 404) from None
    return source_id, location, phase


def _nested_scope(source: str, location: Location, phase: str | None, view: str) -> dict:
    scope = {
        "source_id": source, "session_id": location.session_key.hex, "thread_id": location.thread_key.hex,
        "exchange_id": location.exchange_key.hex, "view": view,
    }
    if phase:
        scope["phase"] = phase
    return scope


def _exchange_view(request: Request, *, raw=False) -> Response:
    scope = dict(request.path_params) | {"view": "raw" if raw else "metadata"}
    links = {"self": request.url.path}
    try:
        source_id, location, phase = _leg_location(request)
    except CaptureError:
        return _metadata_error(scope, links, "not_found", 404)
    with store.read_exchange(source_id, location.exchange_key) as read:
        captures = read.captures
        if not captures:
            return _metadata_error(scope, links, "not_found", 404)
        current = captures[0].location
        assert current is not None
        links = _exchange_links(source_id, current.session_key.hex, current.thread_key.hex, current.exchange_key.hex)
        current_scope = _nested_scope(source_id, current, phase, scope["view"])
        observed_at = read.observed_at()
        by_phase = {record.phase: record for record in captures}
        response = by_phase.get("response")
        observed_response = response or by_phase["request"]
        response_state = navigation.response_state(observed_response, observed_at)
        interaction_id = next((capture.native_interaction_id for capture in captures if capture.native_interaction_id), None)
        if interaction_id:
            links["interaction"] = native_detail.interaction_link(source_id, interaction_id)
        if phase is None:
            record = by_phase.get("request") or by_phase["response"]
            phases = {
                phase: {"saved": phase in by_phase, "native_leg": phase in by_phase and by_phase[phase].native_leg}
                for phase in ("request", "response")
            }
            data = {
                "id": location.exchange_key.hex, "producer_instance_id": record.instance_id,
                "reported_id": record.exchange_id, "phases": phases, "response_state": response_state,
                "first_observed_at": min(record.created_at for record in captures).isoformat(),
                "last_observed_at": max(record.updated_at for record in captures).isoformat(),
            }
            if response is None:
                data["response_due_at"] = observations.missing_deadline(observed_response.created_at).isoformat()
            history = [item for record in captures for item in navigation.capture_history(record, observed_at)]
        else:
            links |= {"exchange": links["self"], "self": current.leg(source_id, phase)}
            capture = by_phase.get(phase)
            if raw:
                links |= {"phase": links["self"], "self": links["self"] + "/raw"}
                if current != location:
                    prefix = request.query_params.get("prefix_token")
                    current_raw = links["self"]
                    if prefix:
                        current_raw += "?" + urlencode({"prefix_token": prefix})
                    return _metadata_error(scope, links | {"current": current_raw}, "context_changed", 409)
                if capture is not None:
                    return _raw_reply(request, read, capture, current_scope, links)
            if capture is None:
                if current != location:
                    return _metadata_error(scope, links | {"current": links["self"]}, "context_changed", 409)
                token = _token(current_scope, response_state, observed_response.capture_id.hex)
                return _metadata_error(scope, links, f"{phase}_not_observed", 404, token=token)
            data = _diagnostic_entry(capture, observed_at, detail=True, reported=read.reported_context(capture))
            diagnostic_links = data.pop("links")
            links["diagnostic"] = diagnostic_links["self"]
            if capture.raw_available or "content" in diagnostic_links:
                links["content"] = links["self"] + "/content"
            if capture.raw_available:
                links["raw"] = f"{links['self']}/raw?prefix_token={capture.capture_id.hex}.{capture.body_bytes}"
                links["raw_diagnostic"] = diagnostic_links["raw"]
            data |= {"saved": True, "capture_mode": "capture_only"}
            history = navigation.capture_history(capture, observed_at)
    if current != location:
        token = _token(current_scope, data, links, navigation.latest_history(history))
        return _metadata_error(scope, links | {"current": links["self"]}, "context_changed", 409, token=token)
    return _history_reply(request, current_scope, links, data, history)


@_source_read("exchange")
async def _exchange_metadata(request: Request) -> Response:
    return await asyncio.to_thread(_exchange_view, request)


@_source_read("raw")
async def _exchange_raw(request: Request) -> Response:
    return await asyncio.to_thread(_exchange_view, request, raw=True)


def _content_json(request: Request, payload: dict, *, bounded: bool = True) -> Response:
    return _json_reply(request, payload, limit=content_view.READABLE_REPLY_BYTES if bounded else None)


def _content_page(
    request: Request, view: content_view.ContentView, envelope: dict, *, overview: bool,
) -> Response:
    links, scope, token = envelope["links"], envelope["scope"], envelope["change_token"]
    # The content token and route identify the ordering and parent.
    cursor_key = _token(links["self"])
    try:
        limit, offset = _paging(request, cursor_key, token)
    except CaptureError as exc:
        return _metadata_error(scope, links, exc.code, exc.status, token=token)

    entries = view.entries if overview else [(section, row) for section, row in view.entries if section != "tools"]

    def assemble(size: int) -> dict:
        records = entries[offset:offset + size]
        cursor = _cursor(cursor_key, token, offset + size) if offset + size < len(entries) and size else None
        page_links = links
        if cursor:
            search = urlencode({"expected_change_token": token, "limit": limit, "cursor": cursor})
            page_links = links | {"next": f"{links['self']}?{search}"}
        if overview:
            sectioned = {key: [] for key in ("context", "items", "tools")}
            for section, record in records:
                sectioned[section].append(record)
            payload = {"data": view.summary | sectioned}
        else:
            payload = {"items": [record for _, record in records]}
        return envelope | payload | {"links": page_links, "page": _page(limit, len(records), cursor)}

    count = min(limit, max(0, len(entries) - offset))
    payload = assemble(count)
    if count > 1 and len(_ReadJSON(payload).body) > content_view.READABLE_REPLY_BYTES:
        low, high = 1, count - 1
        while low < high:
            size = (low + high + 1) // 2
            if len(_ReadJSON(assemble(size)).body) <= content_view.READABLE_REPLY_BYTES:
                low = size
            else:
                high = size - 1
        payload = assemble(low)
    if count and len(_ReadJSON(payload).body) > content_view.READABLE_REPLY_BYTES:
        row = entries[offset][1]
        retained = {"item": row["links"]["self"]}
        if row["values"]:
            retained |= row["values"][0]["links"]
        return _metadata_error(scope, links | retained, "view_too_large", 422, token=token)
    return _content_json(request, payload)


def _content_read(request: Request, view_kind: str) -> Response:
    scope = dict(request.path_params) | {"view": "content"}
    try:
        if "capture_key" in request.path_params:
            identity = _capture_identity(request)
            source_id, location = identity.source_id, None
            phase = request.path_params["phase"]
            if phase not in {"request", "response"}:
                raise CaptureError("capture_not_found", 404)
            requested_leg = f"{_source_capture_link(identity)}/{phase}"
        else:
            source_id, location, phase = _leg_location(request)
            assert phase is not None
            scope = _nested_scope(source_id, location, phase, "content")
            requested_leg = location.leg(source_id, phase)
    except CaptureError:
        return _metadata_error(scope, {"self": request.url.path}, "not_found", 404)
    if view_kind in {"value", "download"}:
        identifier = request.path_params["value_id"]
        if not re.fullmatch(r"[0-9a-f]{64}", identifier):
            return _metadata_error(scope, {"restart": f"{requested_leg}/content"}, "not_found", 404)
        suffix = "/values/" + identifier
        if view_kind == "download":
            suffix += "/download"
    else:
        suffix = "/content"
        if view_kind in {"item", "items"}:
            suffix += "/items"
        if view_kind == "item":
            identifier = request.path_params["item_id"]
            if not re.fullmatch(r"[0-9a-f]{64}", identifier):
                return _metadata_error(scope, {"restart": f"{requested_leg}/content"}, "not_found", 404)
            suffix += "/" + identifier
    links = {"self": request.url.path, "restart": f"{requested_leg}/content"}
    try:
        if location is not None:
            capture_id, content, current = store.content(source_id, location, phase)
        else:
            capture_id, content = store.source_capture_content(identity, phase)
            current = None
    except store.ContextChanged as exc:
        leg = exc.location.leg(source_id, phase)
        current_target = leg + suffix
        if request.url.query:
            current_target += "?" + request.url.query
        return _metadata_error(scope, links | {"current": current_target}, "context_changed", 409)
    except CaptureError as exc:
        known = {"content_removed", "request_not_observed", "response_not_observed"}
        return _metadata_error(scope, links, exc.code if exc.code in known else "not_found", exc.status)

    leg = current.leg(source_id, phase) if current else requested_leg
    token = _read_token(content)
    if current != location:
        current_target = leg + suffix
        if request.url.query:
            current_target += "?" + request.url.query
        return _metadata_error(scope, links | {"current": current_target},
                               "context_changed", 409, token=token)

    endpoint = leg + suffix
    overview = f"{leg}/content"
    diagnostic = f"{_source_link(source_id)}/diagnostics/{capture_id.hex}"
    raw_link = f"{diagnostic}/raw"
    if (body_bytes := content["source"].get("body_bytes")) is not None:
        raw_link += f"?prefix_token={capture_id.hex}.{body_bytes}"
    pinned = f"{endpoint}?{urlencode({'expected_change_token': token})}"
    selected = pinned if view_kind in {"item", "value", "download"} else endpoint
    links = {
        "self": selected, "restart": overview, "current": selected, "diagnostic": diagnostic,
        "raw": raw_link,
        "items": f"{overview}/items?{urlencode({'expected_change_token': token})}",
    }
    expected = request.query_params.get("expected_change_token")
    if expected is not None and expected != token:
        return _metadata_error(scope, links, "read_changed", 409, token=token)

    view = content_view.ContentView(content, leg, token)
    envelope = {"scope": scope, "change_token": token, "links": links}
    if view_kind in {"overview", "items"}:
        return _content_page(request, view, envelope, overview=view_kind == "overview")

    if view_kind == "item":
        item = view.items.get(request.path_params["item_id"])
        if item is None:
            return _metadata_error(scope, links, "not_found", 404, token=token)
        value_links = item["values"][0]["links"] if item["values"] else {}
        return _content_json(request, envelope | {"data": item, "links": links | value_links})

    value = view.values.get(request.path_params["value_id"])
    if value is None:
        return _metadata_error(scope, links, "not_found", 404, token=token)
    if view_kind == "download":
        body, media_type, extension = value.download()
        etag = f'"{token}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"ETag": etag})
        return Response(body, media_type=media_type, headers={
            "Content-Disposition": f'attachment; filename="extracted-{value.id}.{extension}"', "ETag": etag,
        })
    return _content_json(request, envelope | {
        "data": value.full(),
        "links": links | value.links(leg, token),
    }, bounded=False)


def _content_endpoint(view_kind: str):
    @_source_read("content")
    async def content(request: Request) -> Response:
        return await asyncio.to_thread(_content_read, request, view_kind)
    return content

def _window(scope_key: str, token: str, offset: int, count: int) -> str:
    return base64.urlsafe_b64encode(_ReadJSON([scope_key, token, offset, count]).body).decode().rstrip("=")


def _window_selection(window: str, scope_key: str, token: str) -> tuple[int, int]:
    try:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", window):
            raise ValueError
        parent, state, offset, count = json.loads(
            base64.b64decode(window + "=" * (-len(window) % 4), altchars=b"-_"),
        )
        if (parent != scope_key or type(offset) is not int or not 0 <= offset < 2**31
                or type(count) is not int or not 0 <= count <= 200):
            raise ValueError
    except (ValueError, TypeError, binascii.Error, UnicodeError):
        raise CaptureError("invalid_page", 400) from None
    if token != state:
        raise CaptureError("read_changed", 409)
    return offset, count


def _endpoints(items: list[dict]) -> set[str]:
    return {
        item[role] for item in items for role in ("caller_entity_id", "callee_entity_id") if item[role]
    }


def _native_scope(request: Request) -> tuple[dict, dict, UUID | None]:
    source = _source_id(request)
    path = request.url.path
    scope = {"source_id": source, "view": "native"}
    links = {"self": path, "source": _source_link(source), "current": path}
    session = None
    if session_id := request.path_params.get("session_id"):
        try:
            session = UUID(session_id)
        except ValueError:
            raise CaptureError("not_found", 404) from None
        scope["session_id"] = session.hex
        links["session"] = _session_links(source, session.hex)["self"]
    return scope, links, session


def _native_list(request: Request, plural: str) -> Response:
    scope, links, session = _native_scope(request)
    root = links["source"]
    path = links["self"]
    window_scope = _token(scope, f"{root}/interactions", "first_observed_at_desc,id")
    is_interactions = plural == "interactions"
    scope_key = window_scope if is_interactions else _token(scope, path, "kind,display_name,id")
    with native_detail.read_native(scope["source_id"], session) as browse:
        exists, state = browse.state()
        token = _token(scope, state)
        if not exists:
            return _metadata_error(scope, links, "not_found", 404)
        supplied_window = request.query_params.get("interaction_window")
        if supplied_window is not None and not is_interactions:
            links["current"] = f"{root}/interactions"
        expected = request.query_params.get("expected_change_token")
        if expected is not None and expected != token:
            return _metadata_error(scope, links, "read_changed", 409, token=token)

        def envelope(kind: str, items: list[dict], facts: dict) -> dict:
            return {
                "scope": scope, "change_token": token, "items": items,
                "source_facts": {item["id"]: facts[item["id"]] for item in items},
                "links": links if kind == plural else {"self": f"{root}/{kind}"},
            }

        def match_payload(window: str, entities: list[dict], facts: dict) -> dict:
            return envelope("entities", entities, facts) | {
                "interaction_window": window,
                "links": {"catalogue": f"{root}/entities", "interactions": f"{root}/interactions"},
            }

        try:
            if supplied_window is not None:
                if session is not None or is_interactions or any(key in request.query_params for key in ("limit", "cursor")):
                    raise CaptureError("invalid_page", 400)
                offset, count = _window_selection(supplied_window, window_scope, token)
                items = browse.interactions(count, offset)
                if len(items) != count:
                    raise CaptureError("invalid_page", 400)
                entities = browse.entities(None, 0, endpoints=_endpoints(items))
                fact_map = browse.facts("entities", [entity["id"] for entity in entities])
                return _metadata_reply(request, match_payload(supplied_window, entities, fact_map), token)
            default, maximum = (50, 200) if is_interactions else (100, 500)
            limit, offset = _paging(request, scope_key, token, default=default, maximum=maximum)
        except CaptureError as exc:
            return _metadata_error(scope, links, exc.code, exc.status, token=token)

        items = browse.interactions(limit + 1, offset) if is_interactions else browse.entities(limit + 1, offset)
        facts = browse.facts(plural, [item["id"] for item in items])
        if is_interactions:
            entities = browse.entities(None, 0, endpoints=_endpoints(items[:limit]))
            entity_facts = browse.facts("entities", [entity["id"] for entity in entities])

        shown = min(limit, len(items))
        while True:
            selected = items[:shown]
            page_links = links.copy()
            continuation = _cursor(scope_key, token, offset + shown) if shown < len(items) else None
            if continuation:
                page_links["next"] = path + "?" + urlencode({"limit": limit, "cursor": continuation})
            payload = envelope(plural, selected, facts) | {
                "links": page_links, "page": _page(limit, shown, continuation),
            }
            matching_fits = True
            if is_interactions:
                window = _window(window_scope, token, offset, shown)
                payload["interaction_window"] = window
                page_links["entities"] = f"{root}/entities?" + urlencode({
                    "interaction_window": window, "expected_change_token": token,
                })
                endpoints = _endpoints(selected)
                matched = [entity for entity in entities if entity["id"] in endpoints]
                matching_fits = len(_ReadJSON(match_payload(window, matched, entity_facts)).body) <= _METADATA_REPLY_LIMIT
            if matching_fits and len(_ReadJSON(payload).body) <= _METADATA_REPLY_LIMIT:
                return _metadata_reply(request, payload, token)
            if shown <= 1:
                detail = {"detail": facts[selected[0]["id"]]["links"]["detail"]} if selected else {}
                return _metadata_error(scope, links | detail, "view_too_large", 422, token=token)
            shown //= 2


def _native_list_endpoint(plural: str):
    @_source_read("native")
    async def endpoint(request: Request) -> Response:
        return await asyncio.to_thread(_native_list, request, plural)
    return endpoint


def _evidence_key(scope: dict, path: str) -> str:
    return _token(scope, path, "origin_leg,ordinal,interaction_id,evidence_id")


def _legacy_interaction_page(request: Request, browse: native_detail.Browse, interaction_id: str) -> tuple[int, int]:
    # Validate the exact Source, record and captured state from the old URL.
    # Translate using evidence identities within the same read snapshot.
    previous = native_detail.Browse(browse.tx, browse.source_id)
    source_scope = {"source_id": browse.source_id, "view": "native"}
    path = native_detail.interaction_link(browse.source_id, interaction_id)
    key = _evidence_key(source_scope | {"interaction_id": interaction_id}, path)
    _, state = previous.state()
    token = _token(source_scope, state)
    expected = request.query_params.get("legacy_expected_change_token")
    if expected is not None and expected != token:
        raise CaptureError("read_changed", 409)
    limit, previous_offset = _paging(request, key, token, parameter="legacy_evidence_")
    offset = browse.scoped_evidence_offset(previous, interaction_id, previous_offset)
    if offset is None:
        raise CaptureError("read_changed", 409)
    return limit, offset


def _native_detail_read(request: Request, kind: str) -> Response:
    source_scope, links, session = _native_scope(request)
    source = source_scope["source_id"]
    record_id = request.path_params[f"{kind}_id"]
    scope = source_scope | {f"{kind}_id": record_id}
    path = links["self"]
    if not re.fullmatch(r"[0-9a-f]{32}", record_id):
        return _metadata_error(scope, links, "not_found", 404)
    key = _evidence_key(scope, path)
    legacy = request.query_params.get("legacy_evidence_cursor") is not None
    with native_detail.read_native(source, session) as browse:
        exists, state = browse.state()
        if not exists:
            return _metadata_error(scope, links, "not_found", 404)
        token = _token(source_scope, state)
        expected = request.query_params.get("expected_change_token")
        if expected is not None and expected != token:
            return _metadata_error(scope, links, "read_changed", 409, token=token)
        try:
            if legacy:
                if session is None or kind != "interaction" or "evidence_cursor" in request.query_params:
                    raise CaptureError("invalid_page", 400)
            else:
                limit, offset = _paging(request, key, token, parameter="evidence_")
            detail = browse.detail(kind, record_id)
            if detail is None:
                return _metadata_error(scope, links, "not_found", 404, token=token)
            if legacy:
                limit, offset = _legacy_interaction_page(request, browse, record_id)
                canonical = {"evidence_limit": limit, "expected_change_token": token}
                if offset:
                    canonical["evidence_cursor"] = _cursor(key, token, offset)
                links["current"] = path + "?" + urlencode(canonical)
        except CaptureError as exc:
            return _metadata_error(scope, links, exc.code, exc.status, token=token)
        data, facts = detail
        count, items = browse.evidence(kind, record_id, limit, offset)

    links |= facts.get("links", {})
    shown = len(items)
    while True:
        next_cursor = _cursor(key, token, offset + shown) if shown and offset + shown < count else None
        page_links = links.copy()
        if next_cursor:
            page_links["evidence_next"] = path + "?" + urlencode({
                "evidence_limit": limit, "evidence_cursor": next_cursor, "expected_change_token": token,
            })
        embedded = {
            "items": items[:shown], "count": count, "page": _page(limit, shown, next_cursor),
        }
        payload = {
            "data": data, "scope": scope, "links": page_links,
            "source_facts": {record_id: facts | {"source_id": source, "evidence": embedded}},
        }
        if len(_ReadJSON(payload | {"change_token": token}).body) <= _METADATA_REPLY_LIMIT:
            return _metadata_reply(request, payload, token)
        if shown <= 1:
            retained = {
                key: link for key, link in items[0]["links"].items()
                if key in {"leg", "content", "item", "diagnostic", "raw"}
            } if items else {}
            for leg in facts.get("legs", {}).values():
                retained |= leg["links"]
            return _metadata_error(scope, links | retained, "view_too_large", 422, token=token)
        shown //= 2


def _native_detail_endpoint(kind: str):
    @_source_read("native")
    async def endpoint(request: Request) -> Response:
        return await asyncio.to_thread(_native_detail_read, request, kind)
    return endpoint


@_source_read("interaction_analysis")
async def _native_analysis(request: Request) -> Response:
    source_id = await _available_source_id(request)
    object_id = request.path_params["interaction_id"]
    kind = request.path_params["analysis_kind"]
    history = request.url.path.endswith("/history")
    scope = dict(request.path_params) | {"view": "interaction_analysis", "history": history}
    links = {
        "self": request.url.path,
        "source": _source_link(source_id),
        "interaction": native_detail.interaction_link(source_id, object_id),
    }
    after_version, limit, expected = 0, 100, None
    if history:
        scope_key = _token(scope, request.url.path, "version_asc")
        try:
            if "after_version" in request.query_params:
                raise CaptureError("invalid_page", 400)
            limit, after_version, expected = _page_request(request, scope_key)
        except CaptureError as exc:
            return _metadata_error(scope, links, exc.code, exc.status)
        links["current"] = links["self"]
    elif "cursor" in request.query_params or "after_version" in request.query_params:
        return _metadata_error(scope, links, "invalid_page", 400)
    data = (
        await asyncio.to_thread(
            native_analysis.interaction, source_id, object_id, kind,
            history=history, after_version=after_version if history else None, limit=limit,
        )
        if re.fullmatch(r"[0-9a-f]{32}", object_id) else None
    )
    if data is None:
        return _metadata_error(scope, links, "not_found", 404)
    if history:
        token = _token(scope_key, data["publication_revision"], data["last_version"])
        if after_version and expected != token:
            return _metadata_error(scope, links, "read_changed", 409, token=token)
        cursor = None
        if next_key := data["next_key"]:
            cursor = _cursor(scope_key, token, next_key["version"])
            links["next"] = links["self"] + "?" + urlencode({"limit": limit, "cursor": cursor})
        items = data["items"]
        payload = {"items": items, "page": _page(limit, len(items), cursor), "scope": scope, "links": links}
    else:
        if kind == "risk":
            links["history"] = links["self"] + "/history"
        payload = {"data": data, "scope": scope, "links": links}
        token = _token(scope, data, links)
    return _metadata_reply(request, payload, token)


def _reprocess_id(payload: dict) -> UUID:
    value = payload.get("attempt_id")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise CaptureError("invalid_attempt_id")
    return UUID(hex=value)


@_capture_endpoint
async def _native_reprocess(request: Request) -> Response:
    source = await _available_source_id(request)
    interaction_id, phase = (request.path_params[key] for key in ("interaction_id", "phase"))
    if not re.fullmatch(r"[0-9a-f]{32}", interaction_id) or phase not in {"request", "response"}:
        raise CaptureError("not_found", 404)
    payload = await _read_envelope(request, 1024)
    revision, token = payload.get("publication_revision"), payload.get("publication_token")
    if (
        set(payload) != {"attempt_id", "publication_revision", "publication_token"}
        or type(revision) is not int or revision <= 0
        or not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token)
    ):
        raise CaptureError("invalid_reprocess_input")
    attempt = await asyncio.to_thread(
        attempts.reprocess, source, interaction_id, phase, revision, token, _reprocess_id(payload),
    )
    if attempt is None:
        raise CaptureError("not_found", 404)
    if not attempt:
        raise CaptureError("reprocess_input_changed", 409)
    return _ReadJSON({"status": "queued", "attempt_id": attempt.hex}, status_code=202)


@_source_read("entity_analysis")
async def _native_entity_analysis(request: Request) -> Response:
    source_id = await _available_source_id(request)
    entity_id = request.path_params["entity_id"]
    scope = dict(request.path_params) | {"view": "entity_analysis"}
    analysis_scope = request.query_params.get("analysis_scope", "")
    direction = request.query_params.get("direction")
    data_source = request.query_params.get("source", "")
    links = {
        "self": request.url.path,
        "source": _source_link(source_id),
        "entity": f"{_source_link(source_id)}/entities/{entity_id}",
    }
    if not re.fullmatch(r"[0-9a-f]{32}", entity_id):
        return _metadata_error(scope, links, "not_found", 404)
    if not re.fullmatch(r"[0-9a-f]{32}", analysis_scope) or direction not in {"fanin", "fanout"} or not data_source:
        return _metadata_error(scope, links, "invalid_analysis_scope", 400)
    links["self"] = links["current"] = native_analysis.entity_lineage_link(
        source_id, entity_id, analysis_scope, direction=direction, data_source=data_source,
    )
    data = await asyncio.to_thread(native_analysis.entity, source_id, entity_id, analysis_scope, direction, data_source)
    if data is None:
        return _metadata_error(scope, links, "not_found", 404)
    return _metadata_reply(request, {"data": data, "scope": scope, "links": links}, _token(scope, data, links))


@_source_read("source")
async def _catalogue_events(request: Request) -> Response:
    source = await _available_source_id(request) if "source_id" in request.path_params else None
    scope = {"view": "source", "source_id": source} if source else {"view": "sources"}
    links = _source_links(source) if source else {"self": "/api/sources"}
    if source:
        links["analysis"] = links["interactions"]
    tokens = {}
    names_state = _source_names_state(request, source)

    def read(native: bool, analysis: bool) -> tuple[dict, str]:
        (count, metadata, transition), registration, native_state, analysis_state = live.catalogue_state(
            source, native=native, analysis=analysis,
        )
        tokens["metadata"] = _token(count, metadata, registration, names_state)
        if native_state is not None:
            tokens["native"] = _token(*native_state)
        if analysis_state is not None:
            tokens["analysis"] = _token(analysis_state)
        priority = _token(count, transition, registration, tokens.get("native"), tokens.get("analysis"))
        return _invalidation(scope, links, tokens), priority

    return live.response(request.app.state.change_hub, read)


def _invalidation(scope: dict, links: dict, tokens: dict) -> dict:
    tokens = dict(sorted(tokens.items()))
    return {
        "scope": scope, "change_token": _token(scope, links, tokens),
        "tokens": tokens, "links": links,
    }


@_source_read("exchange")
async def _exchange_events(request: Request) -> Response:
    source = await _available_source_id(request)
    _, location, _ = _leg_location(request)
    tokens = {}

    def read(_native: bool, analysis: bool) -> tuple[dict, str]:
        current, state, transitions = live.exchange_state(source, location, analysis=analysis)
        target = current or location
        links = _exchange_links(source, target.session_key.hex, target.thread_key.hex, target.exchange_key.hex)
        if current and current != location:
            links["current"] = links["self"]
        scope = _nested_scope(source, location, None, "exchange")
        current_tokens = {key: _token(source, location.exchange_key.hex, value) for key, value in state.items()}
        for phase in ("request", "response"):
            analysis_key = f"{phase}_analysis"
            if not analysis and phase in state and analysis_key in tokens:
                current_tokens[analysis_key] = tokens[analysis_key]
            if f"{phase}_content" in current_tokens:
                links[f"{phase}_content"] = links[phase] + "/content"
        tokens.clear()
        tokens.update(current_tokens)
        priority_tokens = sorted((key, value) for key, value in tokens.items() if key.endswith(("_analysis", "_content")))
        priority = _token(links, transitions, priority_tokens)
        return _invalidation(scope, links, tokens), priority

    return live.response(request.app.state.change_hub, read)


def routes() -> list[Route]:
    return [
        Route(_PRODUCER, _register, methods=["PUT"]),
        Route(_REVIEWS, _create, methods=["POST"]),
        Route(_REVIEWS + "/{phase_id}/capture", _append, methods=["PATCH"]),
        Route(_REVIEWS + "/{phase_id}/ready", _ready, methods=["POST"]),
        Route(_REVIEWS + "/{phase_id}/decision", _decision, methods=["GET"]),
        Route(_REVIEWS + "/{phase_id}/cancel", _cancel, methods=["POST"]),
        Route("/api/sources/events", _catalogue_events, methods=["GET"]),
        Route("/api/sources", _catalogue_endpoint("sources"), methods=["GET"]),
        Route(_SOURCE + "/events", _catalogue_events, methods=["GET"]),
        Route(_SOURCE, _catalogue_endpoint("sources", detail=True), methods=["GET"]),
        Route(_SOURCE + "/interactions", _native_list_endpoint("interactions"), methods=["GET"]),
        Route(_SOURCE + "/entities", _native_list_endpoint("entities"), methods=["GET"]),
        Route(_SOURCE + "/interactions/{interaction_id}/analysis/classification/{phase}/reprocess", _native_reprocess, methods=["POST"]),
        Route(_SOURCE + "/interactions/{interaction_id}/analysis/{analysis_kind}/history", _native_analysis, methods=["GET"]),
        Route(_SOURCE + "/interactions/{interaction_id}/analysis/{analysis_kind}", _native_analysis, methods=["GET"]),
        Route(_SOURCE + "/interactions/{interaction_id}", _native_detail_endpoint("interaction"), methods=["GET"]),
        Route(_SOURCE + "/entities/{entity_id}/analysis/lineage", _native_entity_analysis, methods=["GET"]),
        Route(_SOURCE + "/entities/{entity_id}", _native_detail_endpoint("entity"), methods=["GET"]),
        Route(_SESSIONS, _catalogue_endpoint("sessions"), methods=["GET"]),
        Route(_SESSION, _catalogue_endpoint("sessions", detail=True), methods=["GET"]),
        Route(_THREADS, _catalogue_endpoint("threads"), methods=["GET"]),
        Route(_THREAD, _catalogue_endpoint("threads", detail=True), methods=["GET"]),
        Route(_SESSION + "/interactions", _session_interactions, methods=["GET"]),
        Route(_SESSION + "/interactions/{interaction_id}", _native_detail_endpoint("interaction"), methods=["GET"]),
        Route(_SESSION + "/flow", _session_flow, methods=["GET"]),
        Route(_SESSION + "/entities", _native_list_endpoint("entities"), methods=["GET"]),
        Route(_SESSION + "/entities/{entity_id}", _native_detail_endpoint("entity"), methods=["GET"]),
        Route(_SESSION + "/exchanges", _catalogue_endpoint("exchanges"), methods=["GET"]),
        Route(_THREAD + "/exchanges", _catalogue_endpoint("exchanges"), methods=["GET"]),
        Route(_EXCHANGE + "/events", _exchange_events, methods=["GET"]),
        Route(_EXCHANGE, _exchange_metadata, methods=["GET"]),
        Route(_LEG, _exchange_metadata, methods=["GET"]),
        Route(_LEG + "/content", _content_endpoint("overview"), methods=["GET"]),
        Route(_LEG + "/content/items", _content_endpoint("items"), methods=["GET"]),
        Route(_LEG + "/content/items/{item_id}", _content_endpoint("item"), methods=["GET"]),
        Route(_LEG + "/values/{value_id}", _content_endpoint("value"), methods=["GET"]),
        Route(_LEG + "/values/{value_id}/download", _content_endpoint("download"), methods=["GET"]),
        Route(_LEG + "/raw", _exchange_raw, methods=["GET"]),
        Route(_CAPTURES, _catalogue_endpoint("captures"), methods=["GET"]),
        Route(_SOURCE_CAPTURE, _source_capture, methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG, _source_capture, methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG + "/content", _content_endpoint("overview"), methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG + "/content/items", _content_endpoint("items"), methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG + "/content/items/{item_id}", _content_endpoint("item"), methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG + "/values/{value_id}", _content_endpoint("value"), methods=["GET"]),
        Route(_SOURCE_CAPTURE_LEG + "/values/{value_id}/download", _content_endpoint("download"), methods=["GET"]),
        Route(_SOURCE + "/diagnostics", _diagnostics, methods=["GET"]),
        Route(_SOURCE + "/diagnostics/{diagnostic_id}/reprocess", _capture_reprocess, methods=["POST"]),
        Route(_SOURCE + "/diagnostics/{diagnostic_id}", _diagnostic, methods=["GET"]),
        Route(_SOURCE + "/diagnostics/{diagnostic_id}/raw", _raw, methods=["GET"]),
    ]
