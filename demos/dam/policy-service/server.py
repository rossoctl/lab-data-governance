"""Sentry's data check for DAM: the bridge between DAM's egress gate and dg.

DAM decides who may make which tool call itself, in its own policy. For an agent with Sentry on,
once DAM's policy allows a call, or before it asks someone to approve it, DAM's gate asks this
service about the data the call carries. The service emits the lineage request span to dg's
receiver, with the agent and the people the call is made for, and waits for dg's verdict
(``dg_check.py``). dg holds the data rules themselves: Sentry's onboarding writes the company
security policy's and each Agent's policy's to dg's API, and dg enforces them for this agent's
calls.

Endpoints, all JSON:

- ``POST /v1/data-check`` (bearer ``DATA_CHECK_TOKEN``, which DAM's gate presents), with
  ``{agent: {id, name}, connection: {id, name}, host, tool, operations, people, arguments}``.
  Answers 200 with ``{"verdict": "allow"}``, ``{"verdict": "deny", "policy": [sentence, ...],
  "carries": "<what data, in plain words>"}`` or ``{"verdict": "undecided", "reason": ...}``.
- ``GET /healthz``: the service is up.

Fails closed: a check whose exchange with dg fails or gets no verdict in time is undecided, and so
is a refusal that quotes no sentence of a policy (dg still enforcing its shipped rules, before
Sentry first wrote the company policy's).

Standard library only, so it runs from a ConfigMap on a stock python image.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import dg_check

LOG = logging.getLogger("sentry-data-check")
PORT = int(os.environ.get("PORT", "9191"))
# The bearer DAM's gate presents. Never logged.
DATA_CHECK_TOKEN = os.environ.get("DATA_CHECK_TOKEN", "")
MAX_QUESTION_BYTES = 4 * 1024 * 1024


def valid_question(doc: Any) -> dict[str, Any] | None:
    """The gate's question, or None when it lacks what the check needs."""
    if not isinstance(doc, dict):
        return None
    agent, connection = doc.get("agent"), doc.get("connection")
    if not isinstance(agent, dict) or not isinstance(agent.get("id"), str) or not isinstance(agent.get("name"), str):
        return None
    if not isinstance(connection, dict) or not isinstance(connection.get("name"), str):
        return None
    if not isinstance(doc.get("host"), str) or not isinstance(doc.get("tool"), str) or not doc["tool"]:
        return None
    if not isinstance(doc.get("operations", []), list):
        return None
    people = doc.get("people")
    if people is not None and not isinstance(people, list):
        return None
    return doc


def check(question: dict[str, Any]) -> dict[str, Any]:
    """dg's verdict on one tool call's arguments, for its Agent (by id: the name dg's rules give
    it) and the people it is made for."""
    return dg_check.judge(question["agent"]["id"], question["connection"]["name"], question["host"],
                          question["tool"], question.get("arguments"), people_of(question))


def people_of(question: dict[str, Any]) -> list[dict[str, Any]]:
    """The people the call is made for, each {username, roles}; none for a call nobody is behind."""
    out = []
    for person in question.get("people") or []:
        if not isinstance(person, dict) or not isinstance(person.get("username"), str) or not person["username"]:
            continue
        roles = person.get("roles")
        out.append({"username": person["username"],
                    "roles": [r for r in roles if isinstance(r, str) and r] if isinstance(roles, list) else []})
    return out


def _bearer_is(header: str | None, token: str) -> bool:
    return bool(token) and hmac.compare_digest((header or "").encode(), f"Bearer {token}".encode())


class Handler(BaseHTTPRequestHandler):
    server_version = "sentry-data-check/0.3"

    def _answer(self, status: int, body: Any) -> None:
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _read_json(self) -> Any:
        length = int(self.headers.get("content-length") or 0)
        if length <= 0 or length > MAX_QUESTION_BYTES:
            raise ValueError("no body, or one too large")
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:  # noqa: N802 - stdlib signature
        if self.path == "/healthz":
            self._answer(200, {"ok": True})
        else:
            self._answer(404, {"error": "not found"})

    def do_PUT(self) -> None:  # noqa: N802 - stdlib signature
        self._answer(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib signature
        if self.path != "/v1/data-check":
            self._answer(404, {"error": "not found"})
            return
        if not _bearer_is(self.headers.get("authorization"), DATA_CHECK_TOKEN):
            self._answer(401, {"error": "unauthorized"})
            return
        try:
            question = valid_question(self._read_json())
        except (ValueError, UnicodeDecodeError):
            question = None
        if question is None:
            self._answer(400, {"error": "expected {agent, connection, host, tool, operations, people, arguments}"})
            return
        verdict = check(question)
        answer = {k: v for k, v in verdict.items() if k in ("verdict", "policy", "carries", "reason")}
        LOG.info(json.dumps({
            "event": "data-check",
            "verdict": answer["verdict"],
            "agent": question["agent"]["id"],
            "agent_name": question["agent"]["name"],
            "connection": question["connection"].get("id"),
            "host": question["host"],
            "tool": question["tool"],
            "operations": question.get("operations", []),
            "people": [p.get("username") for p in question.get("people") or [] if isinstance(p, dict)],
            "dg": verdict.get("dg", {}),
            "reason": answer.get("reason"),
        }))
        self._answer(200, answer)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
        return  # one JSON line per check is logged in do_POST


def main() -> None:
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    LOG.info(json.dumps({"event": "listening", "port": PORT}))
    server.serve_forever()


if __name__ == "__main__":
    main()
