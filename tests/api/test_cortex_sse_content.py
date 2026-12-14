"""Responses SSE through capture controls, the production worker and current Source reads."""

from __future__ import annotations

import json

import httpx

from tests.api.test_cortex_capture import _ALLOW, _COLLECTION, _append, _diagnostics, _request
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _source_facts
from tests.api.test_cortex_response_content import _CONTEXT_HEADERS, _envelope


def _event(event_type, **data):
    payload = json.dumps({"type": event_type, **data}, ensure_ascii=False)
    return f"event: {event_type}\r\ndata: {payload}\r\n\r\n".encode()


def _sse(body, phase_id):
    return _envelope(body, id=phase_id, exchange_id=phase_id, content_type="text/event-stream; charset=utf-8")


def _typed(value):
    if isinstance(value, list):
        return [_typed(item) for item in value]
    if isinstance(value, dict):
        return {
            key: _typed(item) for key, item in value.items()
            if key not in {"source", "sources", "links", "values"} and (key != "id" or "order" not in value)
        }
    return value


def test_fragmented_sse_matches_equivalent_json_and_remains_open_until_ready(api_server, configured_db):
    phase_id = "response-fragmented"
    review = f"{_COLLECTION}/{phase_id}"
    envelope = {
        "object": "response", "id": "provider-response", "status": "completed", "model": "model",
        "client_metadata": {"agent_name": "Response reporter"},
        "instructions": [{"type": "message", "role": "developer", "content": "instructions"}],
        "tools": [{"type": "function", "name": "lookup"}],
        "previous_response_id": "previous", "conversation": {"id": "conversation"},
    }
    message = {"type": "message", "id": "message", "role": "assistant", "channel": "analysis"}
    call = {"type": "function_call", "id": "call-item", "call_id": "call", "name": "lookup"}
    output = {"type": "function_call_output", "id": "return", "call_id": "call", "output": [1, None, False]}
    custom = {"type": "custom_tool_call", "id": "custom", "call_id": "custom-call", "name": "inspect"}
    reason = {"type": "reasoning", "id": "reasoning"}
    sse = b"".join([
        _event("response.created", response=envelope | {"status": "in_progress", "output": []}),
        _event("response.output_item.added", output_index=1, item=call | {"arguments": ""}),
        _event("response.output_item.added", output_index=0, item=message | {"content": []}),
        _event("response.output_text.delta", item_id="message", content_index=0, delta="preliminary 🌍"),
        _event("response.output_text.done", item_id="message", content_index=0, text="authoritative 🌍"),
        _event("response.refusal.done", item_id="message", content_index=1, refusal="Cannot do that"),
        _event("response.function_call_arguments.delta", output_index=1, delta='{"old":true}'),
        _event("response.function_call_arguments.done", call_id="call", arguments='{ "new": true }'),
        _event("response.output_item.done", output_index=0, item={"id": "message"}),
        _event("response.output_item.done", output_index=1, item={"id": "call-item"}),
        _event("response.output_item.done", output_index=2, item=output),
        _event("response.output_item.added", output_index=3, item=custom),
        _event("response.custom_tool_call_input.delta", item_id="custom", delta='{"literal":true}'),
        _event("response.output_item.done", output_index=3, item={"id": "custom"}),
        _event("response.output_item.added", output_index=4, item=reason),
        _event("response.reasoning_summary_text.delta", item_id="reasoning", summary_index=0, delta="first"),
        _event("response.reasoning_summary_text.done", item_id="reasoning", summary_index=0, text="summary"),
        _event("response.output_item.done", output_index=4, item={"id": "reasoning", "encrypted_content": "opaque"}),
        _event("response.completed", response={"status": "completed", "output": []}),
    ])
    json_body = json.dumps(envelope | {"output": [
        message | {"content": [
            {"type": "output_text", "text": "authoritative 🌍"},
            {"type": "refusal", "refusal": "Cannot do that"},
        ]},
        call | {"arguments": '{ "new": true }'},
        output,
        custom | {"input": '{"literal":true}'},
        reason | {"summary": [{"type": "summary_text", "text": "summary"}], "encrypted_content": "opaque"},
    ]}).encode()
    # Include splits between CR and LF, within a field name, and within a UTF-8 character.
    split = sse.index("🌍".encode())
    splits = [0, 2, sse.index(b"\r\n") + 1, split + 1, split + 3, len(sse) - 3, len(sse)]
    chunks = [sse[start:end] for start, end in zip(splits, splits[1:])]
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_sse(chunks[0], phase_id)).status_code == 201
        for chunk in chunks[1:]:
            assert _append(api, review, chunk).status_code == 200
        worker_check = _request(b'{"input":"check worker"}') | {
            "headers": _CONTEXT_HEADERS, "exchange_id": phase_id,
        }
        assert api.post(_COLLECTION, json=worker_check).status_code == 201
        _content_link(api, process)
        open_capture = _diagnostics(api)[phase_id]
        assert open_capture["interpretation"]["status"] == "pending"
        assert open_capture["transport_eof_observed"] is False
        phase = api.get(open_capture["links"]["phase"]).json()
        pending_url = phase["links"]["self"] + "/content"
        assert phase["data"]["parsing_eligible"] is False
        pending = api.get(pending_url)
        assert pending.status_code == 200, pending.text
        assert pending.json()["data"]["status"] == "not_eligible"
        assert pending.json()["data"]["coverage"]["inventory"] == "unknown"
        assert pending.json()["data"]["items"] == []
        assert phase["links"]["content"] == pending_url
        assert api.get(open_capture["links"]["raw"]).content == sse

        assert api.post(f"{review}/ready", json={}).status_code == 200
        assert api.get(f"{review}/decision").json() == _ALLOW
        assert api.post(_COLLECTION, json=_envelope(json_body)).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        stream = api.get(_content_link(api, process, phase_id)).json()["data"]
        body = api.get(_content_link(api, process, "response-1")).json()["data"]
        assert stream["format"] == "responses_sse"
        assert stream["status"] == body["status"] == "complete"
        for key in ("model", "provider", "context", "tools", "items", "reported_identity"):
            assert _typed(stream[key]) == _typed(body[key])
        assert stream["source"]["transport_complete"] is True
        assert stream["reported_metadata"][0]["source"]["event_index"] == 0
        assert stream["model_claims"][0]["source"]["event_index"] == 0
        text = stream["items"][0]["content"][0]
        assert text["source"]["json_pointer"] == "/text"
        assert text["source"]["event_type"] == "response.output_text.done"
        assert text["source"]["capture_id"] == stream["source"]["capture_id"]
        assert text["source"]["input_revision"] == stream["source"]["input_revision"]
        assert [source["event_index"] for source in text["source"]["contributors"]] == [3]

        diagnostics = _diagnostics(api)
        native_stream = api.get(diagnostics[phase_id]["links"]["interaction"]).json()
        native_body = api.get(diagnostics["response-1"]["links"]["interaction"]).json()
        stream_leg, = [leg for leg in native_stream["data"]["legs"] if leg["leg_type"] == "response"]
        body_leg, = [leg for leg in native_body["data"]["legs"] if leg["leg_type"] == "response"]
        stream_facts = _source_facts(native_stream)
        body_facts = _source_facts(native_body)
        stream_capture, = [item for item in stream_facts["evidence"]["items"]
                           if item["evidence_kind"] == "captured" and item["origin_leg"] == "response"]
        body_capture, = [item for item in body_facts["evidence"]["items"]
                         if item["evidence_kind"] == "captured" and item["origin_leg"] == "response"]
        payload = api.get(stream_facts["legs"]["response"]["links"]["native_payload"]).json()["content"]
        assert payload == api.get(body_facts["legs"]["response"]["links"]["native_payload"]).json()["content"]
        assert stream_leg["payload_hash"] == body_leg["payload_hash"]
        assert stream_capture["capture_id"] != body_capture["capture_id"]
        assert stream_facts["model_claims"]["response"][0]["source"]["event_index"] == 0
        assert payload["items"][0]["content"][0]["text"] == "authoritative 🌍"
        assert payload["items"][2]["output"]["value"] == [1, None, False]


def test_cancelled_sse_preserves_neighbors_and_rejects_conflicting_bindings(api_server, configured_db):
    call = {"type": "function_call", "id": "call-item", "call_id": "call", "name": "lookup", "arguments": ""}
    output = {"type": "function_call_output", "id": "output-item", "call_id": "call", "output": {"ok": True}}
    body = b"".join([
        _event("response.created", response={"model": "retained"}),
        _event("response.output_item.added", output_index=0, item=call),
        b"event: response.output_text.delta\rdata: {\"malformed\":\r\r",
        _event("response.output_item.added", output_index=1, item=output),
        _event("response.output_item.done", output_index=1, item={"call_id": "call", "output": {"ok": False}}),
        _event("response.function_call_arguments.delta", output_index=1, item_id="call-item", delta="wrong"),
        _event("response.function_call_arguments.delta", output_index=0, call_id="other", delta="wrong"),
        _event("response.function_call_arguments.delta", call_id="call", delta='{"known":'),
        _event("response.future.event", value="unselected"),
        _event("response.function_call_arguments.delta", item_id="call-item", delta='true}'),
        _event("response.function_call_arguments.done", output_index=0),
        _event("response.completed", response={"output": []}),
        b'data: {"type":"response.output_text.delta","delta":"unfinished \xc3',
    ])
    phase_id = "response-cancelled"
    review = f"{_COLLECTION}/{phase_id}"
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_sse(body, phase_id)).status_code == 201
        assert api.post(f"{review}/cancel", json={}).status_code == 200
        reply = api.get(_content_link(api, process, phase_id)).json()
        view = reply["data"]
        assert view["status"] == "partial"
        assert view["source"]["transport_complete"] is False
        assert view["source"]["examined_bytes"] == len(body)
        assert view["provider"]["status"] == "completed" and view["provider"]["error"] is None
        assert view["provider"]["sources"]["status"]["json_pointer"] == "/type"
        call_item, return_item = view["items"]
        assert call_item["status"] == "incomplete"
        assert call_item["input"]["status"] == "complete"
        assert call_item["input"]["literal"] == '{"known":true}'
        assert call_item["input"]["value"] == {"known": True}
        assert return_item["output"]["value"] == {"ok": False}
        assert return_item["call_id"] == call_item["call_id"] == "call"
        assert view["coverage"]["inventory"] == "unknown"
        diagnostics = {(item["code"], item["source"].get("event_index")) for item in view["diagnostics"]}
        assert diagnostics >= {
            ("malformed_sse_event", 2),
            ("conflicting_sse_binding", 5),
            ("conflicting_sse_binding", 6),
            ("unsupported_sse_event", 8),
            ("incomplete_sse_frame", 12),
        }
        assert ("conflicting_sse_binding", 4) not in diagnostics
        assert ("malformed_sse_event", 12) not in diagnostics
        assert api.get(reply["links"]["raw"]).content == body


def test_sse_trace_and_event_limits_preserve_full_values_and_count_omissions(api_server, configured_db):
    phase_id = "response-guarded"
    review = f"{_COLLECTION}/{phase_id}"
    body = b"".join([
        _event("response.output_item.added", output_index=0,
               item={"type": "message", "id": "item", "role": "assistant"}),
        _event("response.output_text.delta", item_id="item", delta="first"),
        _event("response.output_text.delta", item_id="item", delta=" second"),
        _event("response.output_text.delta", item_id="item", delta=" third"),
        _event("response.output_text.done", item_id="item", text="authoritative"),
        _event("response.output_item.done", item={"id": "item", "content": [{"type": "output_text"}]}),
        _event("response.completed", response={"output": []}),
        _event("response.future.event", value=1),
        _event("response.future.event", value=2),
    ])
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(
            configured_db, CAPTURE_MAX_SSE_EVENTS="7",
            CAPTURE_MAX_CONTRIBUTORS="1", CAPTURE_MAX_CONTRIBUTORS_PER_VALUE="1",
        ) as process,
    ):
        assert api.post(_COLLECTION, json=_sse(body, phase_id)).status_code == 201
        assert api.post(f"{review}/ready", json={}).status_code == 200
        reply = api.get(_content_link(api, process, phase_id)).json()
        view = reply["data"]
        assert view["status"] == "limited"
        assert view["provider"]["status"] == "completed"
        part, = view["items"][0]["content"]
        assert part["text"] == "authoritative"
        assert part["source"]["event_index"] == 4
        assert part["source"]["trace_limited"] is True
        assert part["source"]["contributors_omitted"] >= 2
        assert [source["event_index"] for source in part["source"]["contributors"]] == [2]
        value, = view["items"][0]["values"]
        full = api.get(value["links"]["full_value"]).json()["data"]
        assert full["value"] == "authoritative"
        assert full["trace_limited"] is True
        assert full["contributors_omitted"] == part["source"]["contributors_omitted"]
        assert [source["event_index"] for source in full["source_locations"]] == [4, 2]
        assert view["coverage"]["inventory"] == "unknown"
        assert view["coverage"]["trace_limited"] is True
        assert view["coverage"]["events_omitted"] == 2
        assert view["coverage"]["extraction_omitted"] is True
        assert any(d["code"] == "sse_event_limit" and d["source"]["event_index"] == 7
                   for d in view["diagnostics"])
        assert api.get(reply["links"]["raw"]).content == body


def test_ready_and_cancel_apply_the_same_sse_whole_phase_cap(api_server, configured_db):
    prefix = (
        b'data: {"type":"response.completed",\n'
        b'data: "response":{"output":[{"type":"message","role":"assistant",'
        b'"content":[{"type":"output_text","text":"'
    )
    repeated = "é".encode() * 1024
    suffix = b'"}]}]}}\n\n'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for operation in ("ready", "cancel"):
            for size in (262_144, 262_145):
                phase_id = f"{operation}-{size}"
                review = f"{_COLLECTION}/{phase_id}"
                initial = prefix + b"x" * (size - len(prefix) - 2 * len(repeated) - len(suffix))
                whole = initial + repeated + repeated + suffix
                assert len(whole) == size
                assert api.post(_COLLECTION, json=_sse(initial, phase_id)).status_code == 201
                assert _append(api, review, repeated).status_code == 200
                assert _append(api, review, repeated).status_code == 200
                assert _append(api, review, suffix).status_code == 200
                assert api.post(f"{review}/{operation}", json={}).status_code == 200
                reply = api.get(_content_link(api, process, phase_id)).json()
                view = reply["data"]
                assert view["source"]["body_bytes"] == size
                assert view["source"]["input_revision"] == 5
                assert view["source"]["transport_complete"] == (operation == "ready")
                assert api.get(reply["links"]["raw"]).content == whole
                if size == 262_144:
                    assert view["status"] == ("complete" if operation == "ready" else "partial")
                    assert view["source"]["examined_bytes"] == size
                    value, = view["items"][0]["values"]
                    assert value["display_shortened"]
                    full = api.get(value["links"]["full_value"]).json()["data"]
                    assert full["value"].encode() == whole[len(prefix):-len(suffix)]
                else:
                    assert view["status"] == "limited"
                    assert view["source"]["examined_bytes"] == 0
                    assert view["items"] == []
                    assert view["projection"] == view["analysis"] == "unavailable"
                    assert view["coverage"]["inventory"] == "unknown"
                    assert view["diagnostics"][0]["code"] == "phase_byte_limit"


def test_malformed_terminal_snapshot_preserves_completed_output(api_server, configured_db):
    message = {"type": "message", "id": "item", "role": "assistant"}
    neighbor = message | {"id": "neighbor"}
    body = b"".join([
        _event("response.output_item.done", output_index=0,
               item=message | {"content": [{"type": "output_text", "text": "retained"}]}),
        _event("response.output_item.done", output_index=1,
               item=neighbor | {"content": [{"type": "output_text", "text": "neighbor retained"}]}),
        _event("response.completed", response={"output": [
            message | {"content": 42},
            neighbor | {"content": [{"type": "output_text", "text": None}]},
        ]}),
    ])
    phase_id = "response-malformed-snapshot"
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_sse(body, phase_id)).status_code == 201
        assert api.post(f"{_COLLECTION}/{phase_id}/ready", json={}).status_code == 200
        view = api.get(_content_link(api, process, phase_id)).json()["data"]
        assert [(part["text"], part["source"]["event_index"])
                for item in view["items"] for part in item["content"]] == [
            ("retained", 0), ("neighbor retained", 1),
        ]
        assert any(diagnostic["code"] == "malformed_sse_event" for diagnostic in view["diagnostics"])


def test_terminal_frame_keeps_output_and_provenance_at_nested_guard(api_server, configured_db):
    nested = b"[" * 65 + b"0" + b"]" * 65
    response = (
        b'{"object":"response","status":"completed","id":"provider","output":['
        b'{"type":"message","content":[{"type":"output_text","text":"first","opaque":' + nested + b'},'
        b'{"type":"output_text","text":' + b'1' * 257 + b'},{"type":"output_text","text":"third"}]},'
        b'{"type":"function_call_output","call_id":"over-limit","output":' + nested + b'}],'
        b'"opaque":' + nested + b'}'
    )
    event = b'data: {"type":"response.completed","response":' + response + b'}\n\n'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        views = {}
        for phase, body, media_type in [
            ("stream", event, "text/event-stream"), ("json", response, "application/json"),
        ]:
            envelope = _envelope(body, id=phase, exchange_id=phase, content_type=media_type)
            assert api.post(_COLLECTION, json=envelope).status_code == 201
            assert api.post(f"{_COLLECTION}/{phase}/ready", json={}).status_code == 200
            view = api.get(_content_link(api, process, phase)).json()["data"]
            views[phase] = view
            assert view["status"] == "limited"
            assert view["provider"]["status"] == "completed"
            assert view["provider"]["response_id"] == "provider"
            item, = view["items"]
            assert [part["text"] for part in item["content"]] == ["first", "third"]
            assert view["coverage"]["counts"]["items"]["omitted"] == 1
            assert view["coverage"]["counts"]["parts"]["omitted"] == 1
            assert "missing_protocol_completion" not in {diagnostic["code"] for diagnostic in view["diagnostics"]}
        stream = views["stream"]
        status_source = stream["provider"]["sources"]["status"]
        assert (status_source["event_index"], status_source["event_type"], status_source["json_pointer"]) == (
            0, "response.completed", "/response/status",
        )
        assert not stream["coverage"].get("events_omitted")
        parts = stream["items"][0]["content"]
        assert [(part["source"]["content_index"], part["source"]["json_pointer"]) for part in parts] == [
            (0, "/response/output/0/content/0"), (2, "/response/output/0/content/2"),
        ]
        assert stream["coverage"]["counts"] == views["json"]["coverage"]["counts"]


def test_structural_guards_recover_item_part_delta_and_error_events(api_server, configured_db):
    nested = b"[" * 65 + b"0" + b"]" * 65
    body = b"".join([
        b'data: {"type":"response.output_item.done","output_index":0,"item":'
        b'{"type":"message","id":"message","content":"hello","extra":' + nested + b'}}\n\n',
        _event("response.output_item.added", output_index=1, item={"type": "message", "id": "parts"}),
        b'data: {"type":"response.content_part.done","item_id":"parts","content_index":2,'
        b'"part":{"type":"output_text","text":"part","extra":' + nested + b'}}\n\n',
        b'data: {"type":"response.output_text.delta","item_id":"parts","content_index":3,'
        b'"delta":"delta","extra":' + nested + b'}\n\n',
        b'data: {"type":"response.output_text.done","item_id":"parts","content_index":'
        + b'1' * 257 + b',"text":"invalid index cannot overwrite other parts"}\n\n',
        _event("response.output_item.added", output_index=2,
               item={"type": "function_call", "id": "call", "call_id": "call", "name": "lookup"}),
        b'data: {"type":"response.function_call_arguments.done","item_id":"call","arguments":' + nested + b'}\n\n',
        b'data: {"type":"error","error":{"code":429,"message":"rate limited"},"extra":' + nested + b'}\n\n',
    ])
    phase = "guarded-events"
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_sse(body, phase)).status_code == 201
        assert api.post(f"{_COLLECTION}/{phase}/ready", json={}).status_code == 200
        view = api.get(_content_link(api, process, phase)).json()["data"]
        assert view["status"] == "limited"
        assert view["coverage"]["inventory"] == "unknown"
        assert view["coverage"]["events_omitted"] == 2
        snapshot, selected, call, error = view["items"]
        assert snapshot["status"] == "complete"
        assert snapshot["content"][0]["text"] == "hello"
        assert snapshot["source"]["event_index"] == 0
        assert [(part["text"], part["source"]["content_index"], part["source"]["event_index"])
                for part in selected["content"]] == [("part", 2, 2), ("delta", 3, 3)]
        assert call["input"]["availability"] == "unavailable"
        assert call["input"]["status"] != "complete"
        assert error["error"]["code"] == view["provider"]["error"]["code"] == 429
        assert view["provider"]["status"] == "failed"


def test_guarded_json_boundaries_keep_valid_values_and_reject_malformed_frames(api_server, configured_db):
    depth = b"[" * 65 + b"0" + b"]" * 65
    number = b"1" * 257
    nodes = b"[0," + b"0," * 40
    cases = [
        ("nesting", "nesting_limit", {}, depth, b"[" * 65 + b"0," + b"]" * 65),
        ("number", "number_limit", {}, number, b'{"big":' + number + b' "missing-comma":0}'),
        ("nodes", "json_node_limit", {"CAPTURE_MAX_JSON_NODES": "32"}, nodes + b"0]", nodes + br'"bad\q"]'),
    ]
    original = b'{"type":"message","id":"item","content":"original"}'
    replacement = b'{"type":"message","id":"item","content":"replacement"}'
    first = b'data: {"type":"response.output_item.done","output_index":0,"item":' + original + b'}\n\n'
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        for case, guard, settings, valid, malformed in cases:
            with _processor(configured_db, **settings) as process:
                for mode in ("good-json", "good-sse", "bad-sse", "bad-json"):
                    phase = f"{case}-{mode}"
                    if mode == "bad-json":
                        body = (
                            b'{"object":"response","output":[' + original + b','
                            + replacement[:-1] + b',"opaque":' + malformed + b'}]}'
                        )
                    else:
                        opaque = malformed if mode == "bad-sse" else valid
                        body = (
                            b'{"object":"response","status":"completed","output":[' + replacement
                            + b'],"opaque":' + opaque + b'}'
                        )
                    media_type = "application/json"
                    if mode.endswith("sse"):
                        media_type = "text/event-stream"
                        body = first + b'event: response.completed\ndata: {"type":"response.completed","response":' + body + b'}\n\n'
                    assert api.post(_COLLECTION, json=_envelope(
                        body, id=phase, exchange_id=phase, content_type=media_type,
                    )).status_code == 201
                    assert api.post(f"{_COLLECTION}/{phase}/ready", json={}).status_code == 200
                    reply = api.get(_content_link(api, process, phase)).json()
                    view = reply["data"]
                    assert api.get(reply["links"]["raw"]).content == body
                    assert view["coverage"]["inventory"] == "unknown"
                    diagnostics = {diagnostic["code"]: diagnostic for diagnostic in view["diagnostics"]}
                    assert guard in diagnostics
                    item, = view["items"]
                    part, = item["content"]
                    if mode.startswith("good"):
                        assert view["status"] == "limited"
                        assert part["text"] == "replacement"
                        assert view["provider"]["status"] == "completed"
                    else:
                        assert part["text"] == "original"
                        assert view["provider"]["status"] == "unknown"
                        if mode == "bad-sse":
                            assert part["source"]["event_index"] == 0
                            source = diagnostics["malformed_sse_event"]["source"]
                            assert (source["event_index"], source["json_pointer"]) == (1, "/response/opaque")
                            assert "missing_protocol_completion" in diagnostics
                        else:
                            assert view["status"] == "failed"
                            assert "malformed_json" in diagnostics
