"""`/risk/rules/written/*` and `/risk/destinations*` (issue #394, docs/policy-text-rules.md).

Mounted only with ``RISK_WRITTEN_POLICIES=on``:

- ``PUT /risk/rules/written/organisation``, ``PUT /risk/rules/written/agents/{agent}``:
  a policy version's rules for that scope, checked, compiled, published to
  OPA and stored, all or none (422 with every reason when refused, 502 when
  OPA does not take it); ``GET`` of the same path: what is stored.
- ``GET /risk/destinations``: every catalogue entry, the operator's and each
  writer's; ``GET /risk/destinations/resolve?host=``: what a host resolves
  to and which entry decided; ``PUT /risk/destinations/{source}``: replace
  that source's entries; ``DELETE /risk/destinations/{source}``: remove them.
"""

from __future__ import annotations

import json
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from data_governance import db
from data_governance.risk import destinations
from data_governance.risk.api import http
from data_governance.risk.rules import written


async def _body(request: Request) -> Any:
    try:
        return json.loads(await request.body())
    except (ValueError, UnicodeDecodeError) as exc:
        raise http.ApiError("bad request", f"the body is not JSON: {exc}") from exc


def _refused(errors: list[str]) -> Response:
    """FR-DAS-081's triple, with every reason as a list beside it."""
    response = http.error_response(http.ApiError("write refused", "; ".join(errors), status_code=422))
    body = json.loads(response.body)
    return Response(json.dumps({**body, "errors": errors}), status_code=422, media_type="application/json")


async def _put_rules(request: Request, scope_kind: str, agent_name: str = "") -> Response:
    try:
        body = await _body(request)
    except http.ApiError as exc:
        return http.error_response(exc)
    try:
        new = await run_in_threadpool(written.write, body, scope_kind=scope_kind, agent_name=agent_name)
    except written.WriteRefused as exc:
        return _refused(exc.errors)
    except written.PublishFailed as exc:
        return http.error_response(http.ApiError("publish failed", str(exc), status_code=502))
    return http.json_ok(new.answer())


async def _get_rules(scope_kind: str, agent_name: str = "") -> Response:
    found = await run_in_threadpool(written.stored, scope_kind, agent_name)
    if found is None:
        return http.error_response(http.ApiError("not found", "no policy has been written for this scope",
                                                 status_code=404))
    return http.json_ok(found.stored_form())


async def _organisation_handler(request: Request) -> Response:
    if request.method == "PUT":
        return await _put_rules(request, written.ORGANISATION)
    return await _get_rules(written.ORGANISATION)


async def _agent_handler(request: Request) -> Response:
    agent = request.path_params["agent_name"]
    if request.method == "PUT":
        return await _put_rules(request, written.AGENT, agent)
    return await _get_rules(written.AGENT, agent)


def _all_entries() -> list[dict[str, Any]]:
    return [e.as_dict() for e in destinations.current().entries]


async def _destinations_handler(_request: Request) -> Response:
    return http.json_ok({"entries": await run_in_threadpool(_all_entries)})


async def _resolve_handler(request: Request) -> Response:
    host = request.query_params.get("host")
    if not host:
        return http.error_response(http.ApiError("bad request", "host is required"))
    resolved = (await run_in_threadpool(destinations.current)).resolve(host)
    return http.json_ok({
        "host": host,
        "data_destination": resolved.destination_fields(),
        "entry": resolved.entry.as_dict() if resolved.entry else None,
    })


def _replace(source: str, entries: Any) -> list[destinations.Entry]:
    with db.transaction() as tx:
        return destinations.replace_written(tx, source, entries)


def _remove(source: str) -> int:
    with db.transaction() as tx:
        return destinations.remove_written(tx, source)


async def _source_handler(request: Request) -> Response:
    source = request.path_params["source"]
    try:
        if request.method == "DELETE":
            removed = await run_in_threadpool(_remove, source)
            return http.json_ok({"source": source, "removed": removed})
        body = await _body(request)
        if not isinstance(body, dict) or set(body) != {"entries"}:
            return _refused(['the body is {"entries": [...]}'])
        entries = await run_in_threadpool(_replace, source, body["entries"])
    except http.ApiError as exc:
        return http.error_response(exc)
    except destinations.EntryRefused as exc:
        return _refused(str(exc).split("; "))
    return http.json_ok({"source": source, "entries": [e.as_dict() for e in entries]})


def routes() -> list[BaseRoute]:
    """Literal paths before ``{param}`` ones (``resolve`` before ``{source}``)."""
    return [
        Route("/risk/rules/written/organisation", endpoint=_organisation_handler, methods=["GET", "PUT"]),
        Route("/risk/rules/written/agents/{agent_name:str}", endpoint=_agent_handler, methods=["GET", "PUT"]),
        Route("/risk/destinations", endpoint=_destinations_handler, methods=["GET"]),
        Route("/risk/destinations/resolve", endpoint=_resolve_handler, methods=["GET"]),
        Route("/risk/destinations/{source:str}", endpoint=_source_handler, methods=["PUT", "DELETE"]),
    ]
