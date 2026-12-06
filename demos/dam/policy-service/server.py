"""Sentry's data check for DAM: the bridge between DAM's egress gate and dg.

DAM decides who may make which tool call itself, in its own policy. For an agent with Sentry on,
once DAM's policy allows a call, or before it asks someone to approve it, DAM's gate asks this
service about the data the call carries. The service applies the company security policy's data
rules: it emits the lineage request span to dg's receiver and waits for dg's verdict
(``dg_check.py``), and only the dg rules the company policy maps onto can refuse.

Endpoints, all JSON:

- ``POST /v1/data-check`` (bearer ``DATA_CHECK_TOKEN``, which DAM's gate presents), with
  ``{agent: {id, name}, connection: {id, name}, host, tool, operations, people, arguments}``.
  Answers 200 with ``{"verdict": "allow"}``, ``{"verdict": "deny", "policy": [sentence, ...],
  "carries": "<what data, in plain words>"}`` or ``{"verdict": "undecided", "reason": ...}``.
- ``PUT /v1/data-rules`` (bearer ``DATA_RULES_TOKEN``, which Sentry's onboarding presents), with
  ``{version, rules: [{text, dg_rules: [...]}]}``: the data rules of one company policy version,
  held in memory. An older version than the one held is refused (409).
- ``GET /v1/data-rules`` (the same bearer): the rules held, or 404 before the first write, so the
  onboarding writes them again after a restart.
- ``GET /healthz``: the service is up.

Fails closed: before the data rules are known, every check is undecided, as is a check whose
exchange with dg fails or gets no verdict in time. A company policy with no data rule refuses
nothing, and the check then does not ask dg.

Standard library only, so it runs from a ConfigMap on a stock python image.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import dg_check

LOG = logging.getLogger("sentry-data-check")
PORT = int(os.environ.get("PORT", "9191"))
# The bearer DAM's gate presents. Never logged.
DATA_CHECK_TOKEN = os.environ.get("DATA_CHECK_TOKEN", "")
# The bearer Sentry's onboarding presents to write the data rules. Never logged.
DATA_RULES_TOKEN = os.environ.get("DATA_RULES_TOKEN", "")
MAX_QUESTION_BYTES = 4 * 1024 * 1024
MAX_RULES = 200


class DataRules:
    """The company security policy's data rules, as the onboarding last wrote them: None until the
    first write, then {version, rules}."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._held: dict[str, Any] | None = None

    def get(self) -> dict[str, Any] | None:
        with self._lock:
            return self._held

    def put(self, version: int, rules: list[dict[str, Any]]) -> bool:
        with self._lock:
            if self._held is not None and version < self._held["version"]:
                return False
            self._held = {"version": version, "rules": rules}
            return True

    def by_dg_rule(self) -> dict[str, str] | None:
        """Each dg rule id the policy maps onto, with the sentence it comes from; None when unknown."""
        held = self.get()
        if held is None:
            return None
        out: dict[str, str] = {}
        for rule in held["rules"]:
            for dg_rule in rule["dg_rules"]:
                out.setdefault(dg_rule, rule["text"])
        return out


RULES = DataRules()


def valid_rules(doc: Any) -> tuple[int, list[dict[str, Any]]] | None:
    """The write's version and rules, or None when it is not ``{version: int, rules: [{text, dg_rules}]}``."""
    if not isinstance(doc, dict) or not isinstance(doc.get("version"), int) or isinstance(doc["version"], bool):
        return None
    rules = doc.get("rules")
    if not isinstance(rules, list) or len(rules) > MAX_RULES:
        return None
    out = []
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("text"), str) or not rule["text"].strip():
            return None
        ids = rule.get("dg_rules")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
            return None
        out.append({"text": rule["text"], "dg_rules": sorted(set(ids))})
    return doc["version"], out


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
    """The verdict for one tool call: the data rules held, then dg's verdict on its arguments."""
    policy = RULES.by_dg_rule()
    if policy is None:
        return {"verdict": "undecided", "reason": "the company security policy's data rules are not known yet"}
    if not policy:
        return {"verdict": "allow"}
    return dg_check.judge(question["agent"]["name"], question["connection"]["name"], question["host"],
                          question["tool"], question.get("arguments"), policy)


def _bearer_is(header: str | None, token: str) -> bool:
    return bool(token) and hmac.compare_digest((header or "").encode(), f"Bearer {token}".encode())


class Handler(BaseHTTPRequestHandler):
    server_version = "sentry-data-check/0.2"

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
        elif self.path == "/v1/data-rules":
            if not _bearer_is(self.headers.get("authorization"), DATA_RULES_TOKEN):
                self._answer(401, {"error": "unauthorized"})
                return
            held = RULES.get()
            self._answer(200, held) if held is not None else self._answer(404, {"error": "no data rules yet"})
        else:
            self._answer(404, {"error": "not found"})

    def do_PUT(self) -> None:  # noqa: N802 - stdlib signature
        if self.path != "/v1/data-rules":
            self._answer(404, {"error": "not found"})
            return
        if not _bearer_is(self.headers.get("authorization"), DATA_RULES_TOKEN):
            self._answer(401, {"error": "unauthorized"})
            return
        try:
            found = valid_rules(self._read_json())
        except (ValueError, UnicodeDecodeError):
            found = None
        if found is None:
            self._answer(400, {"error": "expected {version, rules: [{text, dg_rules}]}"})
            return
        version, rules = found
        if not RULES.put(version, rules):
            self._answer(409, {"error": "stale-version", "held": RULES.get()["version"]})
            return
        LOG.info(json.dumps({"event": "data-rules", "version": version, "rules": len(rules),
                             "dg_rules": sorted({d for r in rules for d in r["dg_rules"]})}))
        self._answer(200, {"version": version, "rules": len(rules)})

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
