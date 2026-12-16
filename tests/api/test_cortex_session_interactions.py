"""Session interaction reading order through capture, worker, and public Source reads."""

from __future__ import annotations

import json

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_retention import _operator
from tests.api.test_cortex_tool_publication import _tool_request


def _capture(api, process, exchange, *, session="reading", thread="parent", output=None, items=None, **claims):
    body = {
        "model": "fixture-model",
        "input": items if items is not None else "fixture",
        "client_metadata": {"x-codex-turn-metadata": json.dumps({
            "session_id": session, "thread_id": thread, **claims,
        })},
    }
    request_id = exchange + "-request"
    request = _tool_request(body, request_id, session=session, thread=thread) | {"exchange_id": exchange}
    assert api.post(_COLLECTION, json=request).status_code == 201
    _content_link(api, process, request_id)
    if output is not None:
        response_id = exchange + "-response"
        response = _response(
            json.dumps({"object": "response", "status": "completed", "output": output}).encode(),
            content_type="application/json",
        ) | {"id": response_id, "exchange_id": exchange}
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/{response_id}/ready", json={}).status_code == 200
        _content_link(api, process, response_id)
    interaction_id = _diagnostics(api)[request_id]["links"]["interaction"].rsplit("/", 1)[-1]
    return f'{_session(api, session)["links"]["interactions"]}/{interaction_id}'


def _session(api, label):
    sessions = api.get(f"{_SOURCE}/sessions").json()["items"]
    return next(session for session in sessions if session["reported_id"] == label)


def test_session_interactions_are_oldest_first_and_page_within_session(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        first = _capture(api, process, "first")
        second = _capture(api, process, "second")
        other = _capture(api, process, "other", session="other")

        session = _session(api, "reading")
        link = session["links"]["interactions"]
        assert api.get(session["links"]["self"]).json()["links"]["interactions"] == link
        oldest = api.get(link, params={"limit": 1})
        assert oldest.status_code == 200, oldest.text
        page = oldest.json()
        row, = page["items"]
        assert row == {
            "id": first.rsplit("/", 1)[-1], "summary": "LLM exchange",
            "first_observed_at": row["first_observed_at"], "depth": 0,
            "display_parent_id": None, "relationship": None, "links": {"detail": first},
            "caller": {"id": row["caller"]["id"], "display_name": "parent"},
            "callee": {"id": row["callee"]["id"], "display_name": "fixture-model"},
        }
        assert page["links"]["self"] == link
        next_page = api.get(page["links"]["next"])
        newest, = next_page.json()["items"]
        assert newest["links"]["detail"] == second
        assert row["first_observed_at"] < newest["first_observed_at"]
        assert next_page.json()["change_token"] == page["change_token"]
        assert next_page.json()["page"]["has_more"] is False
        assert api.get(link, params={"limit": 1}, headers={
            "If-None-Match": oldest.headers["ETag"],
        }).status_code == 304

        other_link = _session(api, "other")["links"]["interactions"]
        assert api.get(other_link).json()["items"][0]["links"]["detail"] == other
        assert api.get(f'{link}/{other.rsplit("/", 1)[-1]}').status_code == 404
        assert api.get(other_link, params={"cursor": page["page"]["next_cursor"]}).status_code == 400
        assert api.get(f"{_SOURCE}/sessions/{'0' * 32}/interactions").status_code == 404
        assert api.get(link.replace("/cortex/", "/foreign/")).status_code == 404

        _capture(api, process, "unrelated", session="other")
        assert api.get(link).json()["change_token"] == page["change_token"]
        _capture(api, process, "later")
        stale = api.get(page["links"]["next"])
        assert stale.status_code == 409
        error = stale.json()
        assert error["error"]["code"] == "read_changed"
        assert error["change_token"] != page["change_token"]
        assert api.get(error["links"]["current"], params={
            "expected_change_token": error["change_token"],
        }).status_code == 200
        assert api.get(link, params={"expected_change_token": page["change_token"]}).status_code == 409


def _call(call_id, name="spawn_agent", namespace="collaboration"):
    return {
        "type": "function_call", "id": "item-" + call_id, "call_id": call_id, "name": name,
        "namespace": namespace, "arguments": "{}",
    }


def _result(call_id, path):
    return {"type": "function_call_output", "call_id": call_id, "output": json.dumps({"task_name": path})}


def _proposals(api, owner):
    document = api.get(owner).json()
    return [
        f'{owner.rsplit("/", 1)[0]}/{row["links"]["interaction"].rsplit("/", 1)[-1]}'
        for row in document["source_facts"][document["data"]["id"]]["evidence"]["items"]
        if row["evidence_kind"] == "related_proposal"
    ]


def _child_claims(name="/root/reviewer", turn="original", parent="parent"):
    return {"agent_name": name, "parent_thread_id": parent, "parent_turn_id": turn}


def _reading_view(api):
    return api.get(_session(api, "reading")["links"]["interactions"]).json()["items"]


def test_spawn_groups_whole_child_thread_and_keeps_authoritative_message_pair(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        parent = _capture(api, process, "origin", agent_name="/root", turn_id="original", output=[_call("spawn")])
        spawn, = _proposals(api, parent)
        child = _capture(api, process, "child", thread="reviewer", turn_id="child-entry", **_child_claims())
        assert next(row for row in _reading_view(api) if row["links"]["detail"] == child)["depth"] == 0

        returned = _capture(api, process, "returned", agent_name="/root", turn_id="original",
                            items=[_result("spawn", "/root/reviewer")])
        _capture(api, process, "replayed", agent_name="/root", turn_id="original",
                 items=[_result("spawn", "/root/reviewer")])
        _capture(api, process, "followup", agent_name="/root", turn_id="later",
                 output=[_call("followup", name="followup_task")])
        message = {
            "type": "agent_message", "id": "child-report", "author": "/root/reviewer", "recipient": "/root",
            "content": [{"type": "input_text", "text": "Fixture report"}],
        }
        later = _capture(
            api, process, "child-later", thread="reviewer", turn_id="child-later",
            items=[message | {"id": "unknown-author", "author": "unknown-thread"}],
            output=[_call("exec", name="exec_command", namespace="functions")],
            **_child_claims(turn="later", parent="followup-sender"),
        )
        exec_tool, = _proposals(api, later)
        _capture(api, process, "received-by-parent", agent_name="/root", turn_id="later", items=[message])
        rows = _reading_view(api)
        by_link = {row["links"]["detail"]: row for row in rows}
        assert rows[0]["links"]["detail"] == parent
        assert by_link[spawn]["spawned_agent_name"] == "/root/reviewer"
        assert by_link[spawn]["depth"] == by_link[returned]["depth"] == 0
        for link in (child, later, exec_tool):
            entry = by_link[link]
            assert entry["depth"] == 1, entry
            assert entry["relationship"] == "spawned_thread"
            assert entry["display_parent_id"] == by_link[spawn]["id"]
            assert api.get(link).json()["data"]["parent_interaction_id"] is None
        messages = [row for row in rows if row["summary"] == "Agent message"]
        outer, = [row for row in messages if row["caller"]["display_name"] == "/root/reviewer"]
        assert outer["display_parent_id"] == by_link[spawn]["id"]
        inner, = [row for row in messages if row["display_parent_id"] == outer["id"]]
        assert inner["depth"] == 2 and inner["relationship"] == "native_parent"
        assert api.get(inner["links"]["detail"]).json()["data"]["parent_interaction_id"] == outer["id"]
        unknown, = [row for row in messages if row["caller"]["display_name"] == "Unknown agent"]
        assert unknown["depth"] == 0

        ordered_links = [row["links"]["detail"] for row in rows]
        assert ordered_links[:8] == [
            parent, spawn, child, later, exec_tool, outer["links"]["detail"], inner["links"]["detail"], returned,
        ]

        url = _session(api, "reading")["links"]["interactions"]
        first_page = api.get(url, params={"limit": 2}).json()
        next_page = api.get(first_page["links"]["next"]).json()
        assert next_page["items"] == rows[2:4]


def test_session_ignores_other_turn_namespace_and_conflicting_returns(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        parent = _capture(
            api, process, "origin", agent_name="/root", turn_id="original",
            output=[_call("real"), _call("other-namespace", namespace="other")],
        )
        real, other_namespace = _proposals(api, parent)
        first_child = _capture(api, process, "reviewer", thread="reviewer", **_child_claims())
        second_child = _capture(api, process, "calculator", thread="calc", **_child_claims("/root/calculator"))

        def rows():
            return {row["links"]["detail"]: row for row in _reading_view(api)}

        _capture(api, process, "foreign-session", session="foreign", agent_name="/root", turn_id="original",
                 items=[_result("real", "/root/reviewer")])
        _capture(api, process, "foreign-thread", thread="different", agent_name="/root", turn_id="original",
                 items=[_result("real", "/root/reviewer")])
        _capture(api, process, "different-turn", agent_name="/root", turn_id="different",
                 items=[_result("real", "/root/reviewer")])
        _capture(api, process, "namespace-report", agent_name="/root", turn_id="original",
                 items=[_result("other-namespace", "/root/calculator")])
        assert rows()[first_child]["depth"] == rows()[second_child]["depth"] == 0
        assert "spawned_agent_name" not in rows()[real] and "spawned_agent_name" not in rows()[other_namespace]

        _capture(api, process, "direct-report", agent_name="/root", turn_id="original",
                 items=[_result("real", "/root/reviewer")])
        assert rows()[first_child]["display_parent_id"] == rows()[real]["id"]

        _capture(api, process, "conflicting-report", agent_name="/root", turn_id="original",
                 items=[_result("real", "/root/calculator")])
        assert rows()[first_child]["depth"] == rows()[second_child]["depth"] == 0
        assert "spawned_agent_name" not in rows()[real]


def test_duplicate_spawn_paths_or_child_threads_leave_activity_ungrouped(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        _capture(
            api, process, "origin", agent_name="/root", turn_id="original",
            output=[_call("first"), _call("second"), _call("third"), _call("duplicate-keys")],
        )
        child = _capture(api, process, "reviewer", thread="reviewer", **_child_claims())
        first_copy = _capture(api, process, "one-copy", thread="copy-1", **_child_claims("/root/copy"))
        second_copy = _capture(api, process, "another-copy", thread="copy-2", **_child_claims("/root/copy"))
        malformed_child = _capture(api, process, "malformed", thread="malformed", **_child_claims("/root/malformed"))
        _capture(api, process, "report", agent_name="/root", turn_id="original", items=[
            _result("first", "/root/reviewer"), _result("second", "/root/reviewer"),
            _result("third", "/root/copy"),
            {"type": "function_call_output", "call_id": "duplicate-keys",
             "output": '{"task_name":"/root/other","task_name":"/root/malformed"}'},
        ])
        rows = {row["links"]["detail"]: row for row in _reading_view(api)}
        for link in (child, first_copy, second_copy, malformed_child):
            assert rows[link]["depth"] == 0
        assert all("spawned_agent_name" not in row for row in rows.values())


def test_historical_and_withdrawn_returns_do_not_establish_a_spawn(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        parent_claims = {"agent_name": "/root", "turn_id": "original"}
        report = _result("reused", "/root/reviewer")
        _capture(api, process, "historical", items=[report], **parent_claims)
        parent = _capture(api, process, "proposal", output=[_call("reused")], **parent_claims)
        spawn, = _proposals(api, parent)
        child = _capture(api, process, "child", thread="reviewer", **_child_claims())

        def child_row():
            return next(row for row in _reading_view(api) if row["links"]["detail"] == child)

        assert child_row()["depth"] == 0
        _capture(api, process, "current", items=[report], **parent_claims)
        assert child_row()["display_parent_id"] == spawn.rsplit("/", 1)[-1]

        return_capture = _diagnostics(api)["current-request"]["id"]
        assert _operator(configured_db, "retract", "cortex", return_capture)["status"] == "withdrawn"
        assert child_row()["depth"] == 0


def test_cyclic_spawn_claims_do_not_hide_or_nest_interactions(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        origin_a = _capture(api, process, "origin-a", thread="a", turn_id="turn-a", output=[_call("to-b")])
        origin_b = _capture(api, process, "origin-b", thread="b", turn_id="turn-b", output=[_call("to-a")])
        spawn_b, = _proposals(api, origin_a)
        spawn_a, = _proposals(api, origin_b)
        report_b = _capture(api, process, "to-b", thread="a", turn_id="turn-a", items=[_result("to-b", "/root/b")])
        report_a = _capture(api, process, "to-a", thread="b", turn_id="turn-b", items=[_result("to-a", "/root/a")])
        author_a = _capture(api, process, "author-a", thread="a", agent_name="/root/a",
                            parent_thread_id="b", parent_turn_id="turn-b")
        author_b = _capture(api, process, "author-b", thread="b", agent_name="/root/b",
                            parent_thread_id="a", parent_turn_id="turn-a")
        rows = _reading_view(api)
        assert {row["links"]["detail"] for row in rows} == {
            origin_a, origin_b, spawn_a, spawn_b, report_a, report_b, author_a, author_b,
        }
        assert all(row["depth"] == 0 and "spawned_agent_name" not in row for row in rows)

        assert _operator(configured_db, "retract", "cortex", _diagnostics(api)["to-a-request"]["id"])[
            "status"
        ] == "withdrawn"
        rows = {row["links"]["detail"]: row for row in _reading_view(api)}
        assert rows[spawn_b]["spawned_agent_name"] == "/root/b"
        assert rows[author_b]["display_parent_id"] == rows[spawn_b]["id"]
