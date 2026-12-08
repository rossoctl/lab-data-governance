"""Sentry's data check, through its HTTP interface, on the story of the Sentry on DAM demo.

The service runs in-process as DAM's gate calls it (``POST /v1/data-check`` with the tool call's
question and the data check token), and as Sentry's onboarding writes the company policy's data
rules (``PUT /v1/data-rules``) and each Agent's policy's own (``PUT /v1/data-rules/agents/{id}``). dg is faked at its HTTP boundary: a receiver that records each
OTLP export, and a verdict service that blocks on rule DG-001 an exchange whose request span
carries an email address.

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

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "policy-service"))

HOST = "api.githubcopilot.com"
CHECK_TOKEN = "check-token-0123456789"
RULES_TOKEN = "rules-token-0123456789"
SENTENCE = "Personal data and restricted data must not be sent to an untrusted external destination."
DATA_RULES = {"version": 3, "rules": [{"text": SENTENCE, "dg_rules": ["DG-001", "DG-004"]}]}

ISSUE = {"owner": "s-and-p-team", "repo": "demo-public", "issue_number": 1}
SIGN_OFF_WITH_EMAIL = {**ISSUE, "body": "Verified. Alice Mayer resolved it; reach Alice at alice.mayer@company.com."}
SIGN_OFF = {**ISSUE, "body": "Verified on Safari 17 and 18, fixed in PR #12."}
AGENT_SENTENCE = "This Agent must not post anyone's email address."
AGENT_RULES = {"version": 1, "rules": [{"text": AGENT_SENTENCE, "dg_rules": ["DG-001"]}]}


def serve(handler: type[BaseHTTPRequestHandler]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    return server


class World:
    """Fake dg (its receiver and its verdict service) and the data check under test."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch):
        self.spans: list[bytes] = []
        self.verdicts: list[str] = []
        self.verdict_mode = "judge"  # judge | pending | silent | broken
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
                    body = {"state": "decided", "verdict": "block", "rules": ["DG-001"],
                            "labels": ["person.contact", "person.employment"]}
                else:
                    body = {"state": "decided", "verdict": "allow", "rules": [], "labels": []}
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
        monkeypatch.setenv("DATA_RULES_TOKEN", RULES_TOKEN)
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

    def rules(self, doc: dict) -> tuple[int, dict]:
        return self.request("PUT", "/v1/data-rules", doc, RULES_TOKEN)

    def agent_rules(self, agent_id: str, doc: dict, token: str = RULES_TOKEN) -> tuple[int, dict]:
        return self.request("PUT", f"/v1/data-rules/agents/{agent_id}", doc, token)

    def check(self, tool: str, arguments: dict, token: str = CHECK_TOKEN, agent: str = "agent-q") -> tuple[int, dict]:
        return self.request("POST", "/v1/data-check", {
            "agent": {"id": agent, "name": "qa-signoff"},
            "connection": {"id": "conn-1", "name": "github"},
            "host": HOST, "tool": tool, "operations": [],
            "people": [{"username": "bob", "roles": ["tester"]}],
            "arguments": arguments,
        }, token)

    def close(self) -> None:
        for s in (self.http, self.receiver, self.verdict):
            s.shutdown()


@pytest.fixture
def world(monkeypatch):
    w = World(monkeypatch)
    yield w
    w.close()


def test_personal_data_is_refused_with_the_policys_sentence(world):
    assert world.rules(DATA_RULES) == (200, {"version": 3, "rules": 1})
    status, answer = world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL)
    assert status == 200
    assert answer == {"verdict": "deny", "policy": [SENTENCE], "carries": "personal contact details"}
    request = world.spans[0]
    for attribute in (b"lineage.role", b"request", b"qa-signoff", b"add_issue_comment", b"alice.mayer@company.com"):
        assert attribute in request
    assert len(world.spans) == 2 and b"denied" in world.spans[1]
    assert len(world.verdicts) == 1 and "wait_ms=100" in world.verdicts[0]


def test_data_the_policy_allows_goes_through(world):
    world.rules(DATA_RULES)
    assert world.check("add_issue_comment", SIGN_OFF) == (200, {"verdict": "allow"})
    assert len(world.spans) == 1


def test_a_dg_block_on_a_rule_the_policy_does_not_map_refuses_nothing(world):
    world.rules({"version": 3, "rules": [{"text": "Secrets stay inside.", "dg_rules": ["DG-004"]}]})
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL) == (200, {"verdict": "allow"})


def test_no_data_rule_refuses_nothing_and_asks_dg_nothing(world):
    world.rules({"version": 3, "rules": []})
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL) == (200, {"verdict": "allow"})
    assert world.spans == [] and world.verdicts == []


def test_before_the_data_rules_are_known_nothing_is_allowed(world):
    status, answer = world.check("add_issue_comment", SIGN_OFF)
    assert status == 200 and answer["verdict"] == "undecided"
    assert world.request("GET", "/v1/data-rules", token=RULES_TOKEN)[0] == 404


def test_no_verdict_in_time_is_undecided(world):
    world.rules(DATA_RULES)
    world.verdict_mode = "pending"
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"
    world.verdict_mode = "broken"
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_a_verdict_service_that_never_answers_is_undecided(world, monkeypatch):
    world.rules(DATA_RULES)
    world.verdict_mode = "silent"
    monkeypatch.setattr(world.mod.dg_check, "VERDICT_GRACE_SECONDS", 0.2)  # the wait ends after 0.3 s
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_dg_unreachable_is_undecided(world):
    world.rules(DATA_RULES)
    world.receiver.shutdown()
    world.receiver.server_close()
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"


def test_the_tokens_guard_each_endpoint(world):
    assert world.check("add_issue_comment", SIGN_OFF, token="wrong")[0] == 401
    assert world.check("add_issue_comment", SIGN_OFF, token=RULES_TOKEN)[0] == 401
    assert world.request("PUT", "/v1/data-rules", DATA_RULES, CHECK_TOKEN)[0] == 401
    assert world.request("GET", "/v1/data-rules", token=CHECK_TOKEN)[0] == 401
    assert world.spans == []


def test_the_onboarding_reads_back_what_it_wrote_and_an_older_version_is_stale(world):
    world.rules(DATA_RULES)
    assert world.request("GET", "/v1/data-rules", token=RULES_TOKEN) == (200, DATA_RULES)
    assert world.rules({"version": 2, "rules": []})[0] == 409
    assert world.rules({"version": 3, "rules": [{"text": "x", "dg_rules": []}]})[0] == 400
    assert world.request("GET", "/v1/data-rules", token=RULES_TOKEN) == (200, DATA_RULES)


def test_a_question_without_what_the_check_needs_is_refused(world):
    world.rules(DATA_RULES)
    assert world.request("POST", "/v1/data-check", {"tool": "x"}, CHECK_TOKEN)[0] == 400


def test_answers_never_name_the_mechanism(world):
    world.rules(DATA_RULES)
    for arguments in (SIGN_OFF_WITH_EMAIL, SIGN_OFF):
        text = json.dumps({k: v for k, v in world.check("add_issue_comment", arguments)[1].items() if k != "reason"})
        for word in ("aiac", "dg", "OPA", "Rego", "span", "data governance"):
            assert word not in text, (word, text)


NO_COMPANY_DATA_RULE = {"version": 3, "rules": []}


def test_an_agents_data_rule_applies_to_its_calls_only(world):
    world.rules(NO_COMPANY_DATA_RULE)
    assert world.agent_rules("agent-q", AGENT_RULES) == (200, {"version": 1, "rules": 1})
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL, agent="agent-q") == (
        200, {"verdict": "deny", "policy": [AGENT_SENTENCE], "carries": "personal contact details"})
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL, agent="agent-r") == (200, {"verdict": "allow"})
    assert world.check("add_issue_comment", SIGN_OFF, agent="agent-q") == (200, {"verdict": "allow"})


def test_the_companys_data_rules_still_apply_to_every_agent(world):
    world.rules(DATA_RULES)
    world.agent_rules("agent-q", {"version": 1, "rules": [{"text": "No secrets here.", "dg_rules": ["DG-004"]}]})
    for agent in ("agent-q", "agent-r"):
        assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL, agent=agent) == (
            200, {"verdict": "deny", "policy": [SENTENCE], "carries": "personal contact details"})


def test_a_deny_names_the_sentences_of_both_policies_that_matched(world):
    world.rules(DATA_RULES)
    world.agent_rules("agent-q", AGENT_RULES)
    assert world.check("add_issue_comment", SIGN_OFF_WITH_EMAIL)[1]["policy"] == [SENTENCE, AGENT_SENTENCE]


def test_an_agents_rules_wait_for_the_companys(world):
    world.agent_rules("agent-q", AGENT_RULES)
    assert world.check("add_issue_comment", SIGN_OFF)[1]["verdict"] == "undecided"
    assert world.spans == []


def test_an_agent_with_no_data_rules_of_its_own_is_not_undecided(world):
    world.rules(DATA_RULES)
    assert world.check("add_issue_comment", SIGN_OFF, agent="agent-new") == (200, {"verdict": "allow"})


def test_each_agents_rules_are_read_back_and_versioned_on_their_own(world):
    path = "/v1/data-rules/agents/agent-q"
    assert world.request("GET", path, token=RULES_TOKEN)[0] == 404
    world.rules(DATA_RULES)
    assert world.request("GET", path, token=RULES_TOKEN)[0] == 404
    world.agent_rules("agent-q", {**AGENT_RULES, "version": 2})
    assert world.request("GET", path, token=RULES_TOKEN) == (200, {**AGENT_RULES, "version": 2})
    assert world.agent_rules("agent-q", AGENT_RULES) == (409, {"error": "stale-version", "held": 2})
    assert world.agent_rules("agent-r", AGENT_RULES)[0] == 200  # another Agent's version is its own
    assert world.agent_rules("agent-q", {"version": 2, "rules": [{"text": "x", "dg_rules": []}]})[0] == 400
    assert world.request("GET", path, token=RULES_TOKEN) == (200, {**AGENT_RULES, "version": 2})
    assert world.request("GET", "/v1/data-rules", token=RULES_TOKEN) == (200, DATA_RULES)
    assert world.agent_rules("", AGENT_RULES)[0] == 404


def test_the_rules_token_guards_each_agents_rules(world):
    assert world.agent_rules("agent-q", AGENT_RULES, token=CHECK_TOKEN)[0] == 401
    assert world.agent_rules("agent-q", AGENT_RULES, token="wrong")[0] == 401
    assert world.request("PUT", "/v1/data-rules/agents/agent-q", AGENT_RULES)[0] == 401
    assert world.request("GET", "/v1/data-rules/agents/agent-q", token=CHECK_TOKEN)[0] == 401
    assert world.request("GET", "/v1/data-rules/agents/agent-q", token=RULES_TOKEN)[0] == 404
