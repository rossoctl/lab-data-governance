"""`/risk/rules/written/*` and `/risk/destinations*` (issue #394, docs/policy-text-rules.md).

Mounted only with ``RISK_WRITTEN_POLICIES=on``:

- ``PUT /risk/rules/written/organisation``, ``PUT /risk/rules/written/agents/{namespace}/{name}``
  or ``/agents/{namespace}:{name}`` (an agent is its workload identity, :mod:`..rules.agents`:
  ``namespace/name``, as shown, or ``namespace:name``, as stored and as sentry names it; every
  agent a body names is taken in either form and stored ``namespace:name``, or the write refused):
  a policy version's rules for that scope, checked, compiled, published to
  OPA and stored, all or none (422 with every reason when refused, 502 when
  OPA does not take it); ``GET`` of the same path: what is stored.
- ``GET /risk/destinations``: every catalogue entry, the operator's and each
  writer's; ``GET /risk/destinations/resolve?host=``: what a host resolves
  to and which entry decided; ``PUT /risk/destinations/{source}``: replace
  that source's entries; ``DELETE /risk/destinations/{source}``: remove them.

**Who may write** (:mod:`.writers`): every ``PUT`` and ``DELETE`` needs a writer's
token (``Authorization: Bearer``; 401 without a valid one, 403 for every write when no
writer token is configured). The writer is the token's, never the body's: a body whose
``writer`` names another is refused (403), and the stored write records the token's.
Each writer owns what it wrote: a scope whose stored policy another writer wrote is not
replaced (403), and a writer's destination source is its own name, so
``PUT``/``DELETE /risk/destinations/{source}`` of any other source is refused (403).
The first write of a scope makes its writer the scope's. ``GET`` needs no token.
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Any

from sentry.data_rules.written import AGENT_NAME_FORM, agent_name_ok
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import BaseRoute, Route

from data_governance.risk import destinations
from data_governance.risk.api import http, writers
from data_governance.risk.rules import agents, written

log = logging.getLogger(__name__)

# This process's writes one at a time, so a waiting write holds no connection. A scope's
# owner is checked inside the write itself (sentry's may_replace), under sentry's writers'
# advisory lock and on the store's own connection: every replica's writes are serialised
# there, and one write takes one connection (#419's re-review).
_SCOPE_LOCK = threading.Lock()


class _Forbidden(Exception):
    pass


def _forbidden(detail: str) -> Response:
    return http.error_response(http.ApiError("forbidden", detail, status_code=403))


def _writer(request: Request) -> str | Response:
    """The writer the request's token names, or the refusal (module docstring)."""
    known = writers.tokens()
    if not known:
        log.warning("written policies: a write was refused: no writer token is configured "
                    "(Secret dg-writer-tokens, mounted at %s)", writers.tokens_dir())
        return _forbidden("no writer token is configured: every write is refused")
    writer = writers.writer_of(request.headers.get("authorization"), known)
    if writer is None:
        response = http.error_response(http.ApiError("unauthorized", "a writer's bearer token is required",
                                                     status_code=401))
        response.headers["WWW-Authenticate"] = "Bearer"
        return response
    return writer


def _write_owned(body: dict, *, writer: str, scope_kind: str, agent_name: str) -> written.Write:
    """:func:`written.write` of *body* as *writer*, refused (:class:`_Forbidden`) when
    another writer's policy is stored for the scope: checked by the store, under its writers'
    lock, before anything is composed or published."""

    def may_replace(stored_writer: str | None) -> None:
        if stored_writer is not None and stored_writer != writer:
            raise _Forbidden(f"this scope's policy was written by {stored_writer!r}; only it may replace it")

    with _SCOPE_LOCK:
        return written.write({**body, "writer": writer}, scope_kind=scope_kind, agent_name=agent_name,
                             may_replace=may_replace)


def _write_errors(body: dict, writer: str, scope_kind: str, agent_name: str, known: list[str]) -> list[str]:
    """The reasons a write refuses *body* (:func:`written.refusals`: the write check's, shape,
    schema, scope, and the compile stage's for the rules that pass it, a rule id clashing with the
    catalogue's, say; overnight r3, 2), but those already in *known*; nothing is published or
    stored. Checked as :data:`_NO_AGENT` (no agent known), only the compile checks that do not
    depend on the scope run: a key made from the stand-in names no rule the request named
    (#433 review 3)."""
    return [e for e in written.refusals({**body, "writer": writer}, scope_kind=scope_kind, agent_name=agent_name,
                                        scope_known=agent_name != _NO_AGENT)
            if e not in known]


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


def _named_scope_agent(body: Any) -> str:
    """The agent a write's own scope names, stored (``namespace:name``), whatever its length, or
    ``""`` when it names none, or one that is no workload identity."""
    scope = body.get("scope") if isinstance(body, dict) else None
    named = scope.get("processing_agents") if isinstance(scope, dict) else None
    if not (isinstance(named, list) and len(named) == 1 and isinstance(named[0], str)):
        return ""
    namespace, separator, name = named[0].partition(agents.SEPARATOR)  # as stored_body left it
    found = agents.identity(namespace, name) if separator else agents.UNKNOWN_AGENT
    return "" if found == agents.UNKNOWN_AGENT else found


def _scope_agent(body: Any) -> str:
    """:func:`_named_scope_agent`, when it is an agent name a write can have (sentry's length-aware
    ``agent_name_ok``), else ``""``: an overlength scope agent is no agent known, so a rule's own
    agent errors are still named and no mismatch with it is made up (#433 review 2, 11)."""
    found = _named_scope_agent(body)
    return found if agent_name_ok(found) else ""


# The agent an agent's write is checked as when neither its path nor its scope names a valid one:
# a check only, for the body's other errors; such a write is refused, so it is never stored.
_NO_AGENT = "no-agent:checked"


def _submitted_scope_errors(body: dict) -> list[str]:
    """The submitted scope of an agent's write on its own, apart from whether it agrees with the
    path (#420 review 4, 11): an agent's scope, naming its one agent. An agent it names that is
    no workload identity is :func:`agents.stored_body`'s to report."""
    scope = body.get("scope")
    named = scope.get("processing_agents") if isinstance(scope, dict) else None
    if not isinstance(scope, dict) or scope.get("kind") != written.AGENT:
        return ['scope must be {"kind": "agent", "processing_agents": ["<namespace>/<name>"]}, as the path says']
    if set(scope) != {"kind", "processing_agents"} or not (isinstance(named, list) and len(named) == 1):
        return ['scope: an agent\'s write names its one agent, {"kind": "agent", "processing_agents": '
                '["<namespace>/<name>"]}']
    found = _named_scope_agent(body)
    if found and not agent_name_ok(found):
        return [f"scope.processing_agents[0]: {found[:200]!r} is not an agent name ({AGENT_NAME_FORM})"]
    return []


def _names_one_agent(agents_field: Any) -> bool:
    """Whether a rule's ``processing_agents`` has the one shape an agent's scope can set,
    ``[{"agent_name": "<agent>"}]``: what remains to check is only which agent it names."""
    return (isinstance(agents_field, list) and len(agents_field) == 1 and isinstance(agents_field[0], dict)
            and set(agents_field[0]) == {"agent_name"} and isinstance(agents_field[0]["agent_name"], str))


def _checked_without_agent(body: dict) -> tuple[dict, list[str]]:
    """*body* as checked when no valid agent is known (:data:`_NO_AGENT`), its scope that
    agent's, and the reasons a rule's ``processing_agents`` is wrong for every scope. Only the
    comparison with an agent no one knows is skipped: a rule's ``processing_agents`` of the one
    shape a scope sets, naming an agent name (sentry's ``agent_name_ok``), names that agent;
    one naming something that is no agent name (overlength, malformed) is reported as such
    (#433 review, 12); any other shape (an explicit null, an object where a list is required,
    two agents, ...) is kept, so the write check reports it (#420 review 5, 13)."""
    rules, errors = body.get("rules"), []
    if isinstance(rules, list):
        checked = []
        for i, rule in enumerate(rules):
            named = rule.get("processing_agents") if isinstance(rule, dict) else None
            if not _names_one_agent(named):
                checked.append(rule)
                continue
            name = named[0]["agent_name"]
            if not agent_name_ok(name):
                errors.append(f"rules[{i}].processing_agents[0].agent_name: {name[:200]!r} is not an agent name "
                              f"({AGENT_NAME_FORM})")
            checked.append({**rule, "processing_agents": [{"agent_name": _NO_AGENT}]})
        rules = checked
    return ({**body, "scope": {"kind": written.AGENT, "processing_agents": [_NO_AGENT]},
             **({"rules": rules} if rules is not None else {})}, errors)


async def _put_rules(request: Request, scope_kind: str, agent_name: str = "",
                     path_errors: tuple[str, ...] = ()) -> Response:
    """One write. *path_errors*: why the path's agent is refused; the body is still read and
    checked, so the 422 names every reason, the path's and the body's (#420 review 3, 10)."""
    writer = _writer(request)
    if isinstance(writer, Response):
        return writer
    try:
        body = await _body(request)
    except http.ApiError as exc:
        return http.error_response(exc)
    if not isinstance(body, dict):
        return _refused(["the body is a write: {policy, scope, rules, unclear}"])
    if "writer" in body and body["writer"] != writer:
        return _forbidden("the body's writer is not the token's: a writer writes as itself")
    body, errors = agents.stored_body(body)  # each agent as stored, namespace:name
    errors = [*path_errors, *errors]
    if errors:
        # Every reason at once (#419's re-review, P3): an agent named otherwise than
        # namespace/name never hides another rule's error, which the write check names.
        if not path_errors:
            return _refused(errors + await run_in_threadpool(_write_errors, body, writer, scope_kind, agent_name,
                                                             errors))
        # The path's agent refused: the submitted scope is checked on its own (#420 review 4,
        # 11), and the rest of the body as a write for the agent that scope names (its scope is
        # then not reported as the path's mismatch), or, when it names no valid one, for an
        # agent no write can name, so an error of the scope never hides a rule's.
        errors += [e for e in _submitted_scope_errors(body) if e not in errors]
        checked_as = _scope_agent(body)
        checked, own = (body, []) if checked_as else _checked_without_agent(body)
        errors += [e for e in own if e not in errors]
        return _refused(errors + await run_in_threadpool(_write_errors, checked, writer, written.AGENT,
                                                         checked_as or _NO_AGENT, errors))
    try:
        new = await run_in_threadpool(_write_owned, body, writer=writer, scope_kind=scope_kind,
                                      agent_name=agent_name)
    except _Forbidden as exc:
        return _forbidden(str(exc))
    except written.WriteRefused as exc:
        return _refused(exc.errors)
    except written.PublishFailed as exc:
        return http.error_response(http.ApiError("publish failed", str(exc), status_code=502))
    return http.json_ok(agents.presented_body(new.answer()))


async def _get_rules(scope_kind: str, agent_name: str = "") -> Response:
    found = await run_in_threadpool(written.stored, scope_kind, agent_name)
    if found is None:
        return http.error_response(http.ApiError("not found", "no policy has been written for this scope",
                                                 status_code=404))
    return http.json_ok(agents.presented_body(found.stored_form()))


async def _organisation_handler(request: Request) -> Response:
    if request.method == "PUT":
        return await _put_rules(request, written.ORGANISATION)
    return await _get_rules(written.ORGANISATION)


async def _agent_handler(request: Request) -> Response:
    if request.method == "PUT":
        writer = _writer(request)  # a write without a writer's token is refused before anything is read
        if isinstance(writer, Response):
            return writer
    params = request.path_params
    named = params["agent"] if "agent" in params else f"{params['namespace']}/{params['name']}"
    try:
        agent = agents.stored(named)
    except agents.AgentNameRefused as exc:
        if request.method == "PUT":
            # The body is still checked: one 422 with every reason (#420 review 3, 10).
            return await _put_rules(request, written.AGENT, "", path_errors=(str(exc),))
        return http.error_response(http.ApiError("bad request", str(exc)))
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


async def _source_handler(request: Request) -> Response:
    source = request.path_params["source"]
    writer = _writer(request)
    if isinstance(writer, Response):
        return writer
    if source != writer and source != destinations.OPERATOR:
        return _forbidden(f"a writer writes its own source, {writer!r}, not {source!r}")
    try:
        if request.method == "DELETE":
            removed = await run_in_threadpool(destinations.remove_written, source)
            return http.json_ok({"source": source, "removed": removed})
        body = await _body(request)
        if not isinstance(body, dict) or set(body) != {"entries"}:
            return _refused(['the body is {"entries": [...]}'])
        entries = await run_in_threadpool(destinations.replace_written, source, body["entries"])
    except http.ApiError as exc:
        return http.error_response(exc)
    except destinations.EntryRefused as exc:
        return _refused(str(exc).split("; "))
    return http.json_ok({"source": source, "entries": [e.as_dict() for e in entries]})


def routes() -> list[BaseRoute]:
    """Literal paths before ``{param}`` ones (``resolve`` before ``{source}``)."""
    if not writers.tokens():
        log.error("written policies are on and no writer token is configured (Secret dg-writer-tokens, "
                  "mounted at %s): every write is refused until one is", writers.tokens_dir())
    return [
        Route("/risk/rules/written/organisation", endpoint=_organisation_handler, methods=["GET", "PUT"]),
        Route("/risk/rules/written/agents/{namespace:str}/{name:str}", endpoint=_agent_handler,
              methods=["GET", "PUT"]),
        # The stored form in one segment, namespace:name (#420 review 4, 8).
        Route("/risk/rules/written/agents/{agent:str}", endpoint=_agent_handler, methods=["GET", "PUT"]),
        Route("/risk/destinations", endpoint=_destinations_handler, methods=["GET"]),
        Route("/risk/destinations/resolve", endpoint=_resolve_handler, methods=["GET"]),
        Route("/risk/destinations/{source:str}", endpoint=_source_handler, methods=["PUT", "DELETE"]),
    ]
