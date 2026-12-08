"""Sentry's data check, through its HTTP interface, on the story of the Sentry on DAM demo.

The service runs in-process as DAM's gate calls it (``POST /v1/data-check`` with the tool call's
question and the data check token). dg holds the data rules; it is faked at its HTTP boundary: a
receiver that records each OTLP export, decoded with the OTLP protobuf, and a verdict service
whose answer each test sets, by default one that blocks, quoting the company policy's sentence, an
exchange whose request span carries an email address.

Run: ``.venv/bin/pytest demos/dam/tests``.
"""

from __future__ import annotations

import importlib
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "policy-service"))

HOST = "api.githubcopilot.com"
CHECK_TOKEN = "check-token-0123456789"
AGENT_ID = "agent-0a1b2c3d4e5f6a7b"
SENTENCE = "Personal data and restricted data must not be sent to an untrusted external destination."
EMAIL_SENTENCE = "Email addresses must never be posted to GitHub."
MASK_SENTENCE = "Phone numbers must be masked before they are sent to an external destination."

ISSUE = {"owner": "s-and-p-team", "repo": "demo-public", "issue_number": 1}
SIGN_OFF_WITH_EMAIL = {**ISSUE, "body": "Verified. Alice Mayer resolved it; reach Alice at alice.mayer@company.com."}
SIGN_OFF = {**ISSUE, "body": "Verified on Safari 17 and 18, fixed in PR #12."}

BLOCKED = {"state": "decided", "verdict": "block", "rules": ["org/R3"], "sentences": [SENTENCE],
           "labels": ["person.contact", "person.employment"]}
ALLOWED = {"state": "decided", "verdict": "allow", "rules": ["0000"], "labels": []}


def serve(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    return server


def attributes(export: bytes) -> list[dict]:
    """Each span's attributes in one OTLP export, as dg's receiver reads them."""
    request = ExportTraceServiceRequest.FromString(export)
    out = []
    for rs in request.resource_spans:
        for ss in rs.scope_spans:
            for span in ss.spans:
                attrs = {}
                for kv in span.attributes:
                    which = kv.value.WhichOneof("value")
                    attrs[kv.key] = ([v.string_value for v in kv.value.array_value.values] if which == "array_value"
                                     else getattr(kv.value, which))
                out.append(attrs)
    return out


class World:
    """Fake dg (its receiver and its verdict service) and the data check under test."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, deny_on: str | None = None):
        self.spans: list[bytes] = []
        self.verdicts: list[str] = []
        self.verdict_mode = "judge"  # judge | pending | silent | broken
        self.on_email: dict = BLOCKED
        self.otherwise: dict = ALLOWED
        world = self

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - stdlib signature
                world.spans.append(self.rfile.read(int(self.headers["content-length"])))
                self.send_response(200)
                self.send_header("content-length", "0")
                self.end_headers()

            def log_message(self, *args):
                return

        class Verdict(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib signature
                world.verdicts.append(self.path)
                if world.verdict_mode == "silent":
                    time.sleep(1.5)
                    return
                if world.verdict_mode == "pending":
                    body = {"state": "pending"}
                elif world.verdict_mode == "broken":
                    body = "not a verdict"
                elif b"@company.com" in world.spans[-1]:
                    body = world.on_email
                else:
                    body = world.otherwise
                payload = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                return

        self.receiver, self.verdict = serve(Receiver), serve(Verdict)
        monkeypatch.setenv("DG_RECEIVER_URL", f"http://127.0.0.1:{self.receiver.server_port}/v1/traces")
        monkeypatch.setenv("DG_VERDICT_URL", f"http://127.0.0.1:{self.verdict.server_port}/enforce/v1")
        monkeypatch.setenv("DG_WAIT_MS", "100")
        monkeypatch.setenv("DATA_CHECK_TOKEN", CHECK_TOKEN)
        if deny_on is None:
            monkeypatch.delenv("DG_DENY_ON", raising=False)
        else:
            monkeypatch.setenv("DG_DENY_ON", deny_on)
        import dg_check
        import server
        importlib.reload(dg_check)
        self.mod = importlib.reload(server)
        self.http = serve(self.mod.Handler)
        self.base = f"http://127.0.0.1:{self.http.server_port}"

    def request(self, method: str, path: str, body: object | None = None, token: str | None = None) -> tuple[int, dict]:
        req = urllib.request.Request(self.base + path, method=method,
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"content-type": "application/json",
                                              **({"authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as err:
            return err.code, json.load(err)

    def check(self, tool: str, arguments: dict, token: str = CHECK_TOKEN, people: list | None = None,
              **question: object) -> tuple[int, dict]:
        return self.request("POST", "/v1/data-check", {
            "agent": {"id": AGENT_ID, "name": "qa-signoff"},
            "connection": {"id": "conn-1", "name": "github"},
            "host": HOST, "tool": tool, "operations": [],
            "people": [{"username": "bob", "roles": ["tester", "default-roles-platform"]}] if people is None else people,
            "arguments": arguments,
            **question,
        }, token)

    def request_attributes(self) -> dict:
        return attributes(self.spans[0])[0]

    def close(self) -> None:
        for s in (self.http, self.receiver, self.verdict):
            s.shutdown()


@pytest.fixture
def world(monkeypatch):
    w = World(monkeypatch)
    yield w
    w.close()


def test_personal_data_is_refused_with_the_policys_sentence(world):
    status, answer = world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL)
    assert status == 200
    assert answer == {"verdict": "deny", "policy": [SENTENCE], "carries": "personal contact details"}
    request = world.request_attributes()
    assert request["lineage.role"] == "request" and request["mcp.tool"] == "add_issue_comment"
    assert "alice.mayer@company.com" in request["input.value"]
    assert len(world.spans) == 2 and attributes(world.spans[1])[0]["lineage.outcome"] == "denied"
    assert len(world.verdicts) == 1 and "wait_ms=100" in world.verdicts[0]


def test_data_the_policy_allows_goes_through(world):
    assert world.check("add_issue_comment", SIGN_OFF) == (200, {"verdict": "allow"})
    assert len(world.spans) == 1


def test_the_processing_agent_is_the_agents_id(world):
    """dg's rules name an Agent by its DAM id, which the onboarder writes and the span carries."""
    world.check("add_issue_comment", SIGN_OFF)
    request = world.request_attributes()
    assert request["lineage.self.id"] == AGENT_ID
    assert request["lineage.self.namespace"] == "dam"


def test_each_persons_realm_roles_are_on_the_span(world):
    world.check("add_issue_comment", SIGN_OFF)
    request = world.request_attributes()
    assert request["lineage.principal.sub"] == "bob"
    assert request["lineage.principal.roles"] == ["default-roles-platform", "tester"]


def test_with_several_people_only_the_roles_each_holds_are_on_the_span(world):
    """An exception for a role is met only when every person the call is made for holds it."""
    world.check("add_issue_comment", SIGN_OFF, people=[
        {"username": "bob", "roles": ["tester", "default-roles-platform"]},
        {"username": "alice", "roles": ["developer", "default-roles-platform"]},
    ])
    request = world.request_attributes()
    assert request["lineage.principal.sub"] == "alice,bob"
    assert request["lineage.principal.roles"] == ["default-roles-platform"]


def test_a_call_nobody_is_behind_names_no_person(world):
    for people in ([], None):
        world.spans.clear()
        world.request("POST", "/v1/data-check", {
            "agent": {"id": AGENT_ID, "name": "qa-signoff"}, "connection": {"id": "c", "name": "github"},
            "host": HOST, "tool": "issue_read", "operations": [], "people": people, "arguments": ISSUE,
        }, CHECK_TOKEN)
        request = world.request_attributes()
        assert "lineage.principal.sub" not in request and "lineage.principal.roles" not in request


@pytest.mark.parametrize(("outcome", "asked"), [
    ("mask", "the policy asks to mask it"),
    ("redact", "the policy asks to redact it"),
    ("require_approval", "the policy asks for an approval first"),
    ("escalate", "the policy asks to escalate it"),
])
def test_an_outcome_this_version_does_not_carry_out_is_refused_and_named(world, outcome, asked):
    world.on_email = {"state": "decided", "verdict": outcome, "rules": ["org/R1"], "sentences": [MASK_SENTENCE],
                      "labels": ["person.contact"]}
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL) == (200, {
        "verdict": "deny", "policy": [MASK_SENTENCE],
        "carries": f"personal contact details, and {asked}, which is not done yet"})


def test_the_deny_on_can_be_narrowed_to_a_block(monkeypatch):
    w = World(monkeypatch, deny_on="block")
    try:
        w.on_email = {"state": "decided", "verdict": "mask", "rules": ["org/R1"], "sentences": [MASK_SENTENCE],
                      "labels": ["person.contact"]}
        assert w.check("add_issue_comment", SIGN_OFF_WITH_EMAIL) == (200, {"verdict": "allow"})
    finally:
        w.close()


def test_a_deny_quotes_every_sentence_dg_gives_once(world):
    world.on_email = {**BLOCKED, "rules": ["org/R1", "agent/x/R1", "org/R2"],
                      "sentences": [SENTENCE, EMAIL_SENTENCE, SENTENCE]}
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL)[1]["policy"] == [SENTENCE, EMAIL_SENTENCE]


def test_a_refusal_no_policy_sentence_states_is_undecided(world):
    """Before Sentry first writes the company policy's rules, dg enforces its shipped ones, which
    quote no sentence of a policy: the call is refused, never with a reason the policy does not give."""
    world.on_email = {"state": "decided", "verdict": "block", "rules": ["DG-001"], "labels": ["person.contact"]}
    status, answer = world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL)
    assert status == 200 and answer["verdict"] == "undecided"


def test_no_verdict_in_time_is_undecided(world):
    world.verdict_mode = "pending"
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"
    world.verdict_mode = "broken"
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_a_verdict_service_that_never_answers_is_undecided(world, monkeypatch):
    world.verdict_mode = "silent"
    monkeypatch.setattr(world.mod.dg_check, "VERDICT_GRACE_SECONDS", 0.2)  # the wait ends after 0.3 s
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_dg_unreachable_is_undecided(world):
    world.receiver.shutdown()
    world.receiver.server_close()
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_the_token_guards_the_check(world):
    assert world.check("add_issue_comment", SIGN_OFF, token="wrong")[0] == 401
    assert world.request("POST", "/v1/data-check", {"tool": "x"})[0] == 401
    assert world.spans == []


def test_the_data_rules_endpoints_are_gone(world):
    """dg holds the data rules now; the check holds none."""
    for method in ("GET", "PUT"):
        for path in ("/v1/data-rules", f"/v1/data-rules/agents/{AGENT_ID}"):
            body = {"version": 1, "rules": []} if method == "PUT" else None
            assert world.request(method, path, body, CHECK_TOKEN)[0] == 404


def test_a_question_without_what_the_check_needs_is_refused(world):
    assert world.request("POST", "/v1/data-check", {"tool": "x"}, CHECK_TOKEN)[0] == 400


def test_answers_never_name_the_mechanism(world):
    for on_email in (BLOCKED, {**BLOCKED, "verdict": "require_approval"}):
        world.on_email = on_email
        for arguments in (SIGN_OFF_WITH_EMAIL, SIGN_OFF):
            text = json.dumps({k: v for k, v in world.check("add_issue_comment", arguments)[1].items()
                               if k != "reason"})
            for word in ("aiac", "dg", "OPA", "Rego", "span", "data governance", "require_approval"):
                assert word not in text, (word, text)
