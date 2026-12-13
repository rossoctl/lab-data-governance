"""Current request content via durable Create and the real capture processor."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx
import pytest

from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _diagnostics, _request


@contextmanager
def _processor(dsn: str, **settings: str):
    env = os.environ | {"DATABASE_URL": dsn, **settings}
    with subprocess.Popen(
        [sys.executable, "-m", "data_governance.processors.capture"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    ) as process:
        try:
            yield process
        finally:
            process.terminate()
            output, _ = process.communicate(timeout=10)
        assert process.returncode == 0, output


def _content_link(api, process, phase_id="request-1"):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        items = api.get(f"{_SOURCE}/diagnostics").json()["items"]
        capture = next(item for item in items if item["reported_phase_id"] == phase_id)
        if "content" in capture["links"]:
            return capture["links"]["content"]
        time.sleep(0.05)
    raise AssertionError("The capture processor did not publish a current content link")


def test_request_history_is_readable_after_worker_starts(api_server, configured_db):
    body = {
        "model": "pilot-model",
        "instructions": "Top-level instruction",
        "input": [
            {
                "type": "message", "role": "developer", "channel": "analysis",
                "speaker_id": "speaker-9", "id": "item-1", "content": "Declared history",
            },
            {"type": "function_call", "name": "lookup", "call_id": "Case", "arguments": '{ "x": 1 }'},
            {"type": "function_call_output", "call_id": "Case", "output": '{"text":true}'},
            {"type": "custom_tool_call", "name": "custom", "call_id": "case", "input": '{"keep":"literal"}'},
            {"type": "custom_tool_call_output", "call_id": "case", "output": [{"one": 1}, False, None]},
            {"type": "additional_tools", "tools": [{"type": "custom", "name": "later"}]},
        ],
        "tools": [
            {
                "type": "namespace", "name": "workspace", "description": "Namespace description",
                "tools": [{"type": "function", "name": "lookup", "parameters": {"type": "object"}}],
            },
        ],
    }
    envelope = _request(json.dumps(body).encode())
    envelope["headers"].update({"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]})
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
        with _processor(configured_db) as process:
            link = _content_link(api, process)
        assert "/sessions/" in link and "/threads/" in link and link.endswith("/request/content")
        reply = api.get(link)
        assert reply.status_code == 200, reply.text
        view = reply.json()["data"]
        assert view["status"] == "complete"
        assert view["schema_version"] == 1
        assert view["parser_version"] and view["mapping_version"]
        assert view["source"]["input_revision"] == 1
        instruction, message, call, output, custom, structured = view["items"]
        assert instruction["kind"] == "instruction" and instruction["speaker"] is None
        assert message["kind"] == "message" and message["speaker"] == {
            "role": "developer", "name": None, "id": "speaker-9", "channel": "analysis",
        }
        assert message["provider_item_id"] == "item-1" and message["id"] != "item-1"
        assert call["provenance"] == "history"
        assert call["input"]["literal"] == '{ "x": 1 }' and call["input"]["value"] == {"x": 1}
        assert output["output"]["literal"] == '{"text":true}' and output["output"]["value"] is None
        assert output["match"] == {"status": "matched", "item_id": call["id"]}
        assert custom["input"]["literal"] == '{"keep":"literal"}' and custom["input"]["value"] is None
        assert structured["output"]["value"] == [{"one": 1}, False, None]
        assert structured["match"] == {"status": "matched", "item_id": custom["id"]}
        assert [(tool["name"], tool["namespace"]) for tool in view["tools"]] == [
            ("workspace", None), ("lookup", "workspace"), ("later", None),
        ]
        assert view["tools"][0]["description"] == "Namespace description"


def test_request_coverage_preserves_reasoning_opaque_parts_and_unknown_inventory(api_server, configured_db):
    payload = {
        "previous_response_id": "response-unknown",
        "input": [
            {
                "type": "reasoning", "id": "reasoning-1",
                "summary": [{"type": "summary_text", "text": "Supplied summary"}],
                "encrypted_content": "opaque-blob",
            },
            {
                "type": "message", "role": "user",
                "content": [
                    {"type": "input_image", "file_id": "file-1"},
                    {"type": "future_type"},
                    {"type": "input_text", "text": "Preserved alongside opaque content"},
                ],
            },
            {"type": "item_reference", "id": "uncaptured-item"},
        ],
    }
    envelope = _request(json.dumps(payload).encode())
    envelope["headers"].update({"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db, CAPTURE_MAX_ITEMS="3") as process,
    ):
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        content = api.get(_content_link(api, process)).json()["data"]
        assert content["status"] == "limited"
        ref, reasoning, message = content["items"]
        assert ref["kind"] == "reference" and ref["availability"] == "unavailable"
        assert reasoning["kind"] == "reasoning" and reasoning["provider_item_id"] == "reasoning-1"
        assert [(part["kind"], part.get("text")) for part in reasoning["content"]] == [
            ("text", "Supplied summary"), ("opaque", None),
        ]
        opaque, unsupported, text = message["content"]
        assert opaque["kind"] == "opaque" and opaque["reference"]["file_id"] == "file-1"
        assert unsupported["native_type"] == "future_type"
        assert text["text"] == "Preserved alongside opaque content"
        assert opaque["source"]["json_pointer"] == "/input/1/content/0"
        assert opaque["source"]["generated"] is True
        assert opaque["source"]["input_revision"] == 1
        assert content["coverage"]["scope"] == "selected_content"
        assert content["coverage"]["inventory"] == "unknown"
        assert content["coverage"]["extraction_omitted"] is True
        assert content["coverage"]["counts"]["items"]["omitted"] == 1
        assert any(item["code"] == "item_limit" for item in content["diagnostics"])


def test_request_interpretation_cap_counts_decoded_body_and_framing(api_server, configured_db):
    prefix, suffix = b'{"input":"', b'"}'
    bodies = {}
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        with _processor(configured_db) as process:
            warmup = _request(b'{"input":"worker ready"}')
            warmup["headers"].update({"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]})
            assert api.post(_COLLECTION, json=warmup).status_code == 201
            _content_link(api, process)
        # Acceptance while the worker is stopped also exercises restart without
        # the notifications from these Create transactions.
        for size in (262_143, 262_144, 262_145):
            length, remainder = divmod(size - len(prefix) - len(suffix), 2)
            body = prefix + "é".encode() * length + b"x" * remainder + suffix
            assert len(body) == size
            bodies[size] = body
            envelope = _request(body) | {"id": f"request-{size}", "exchange_id": f"exchange-{size}"}
            envelope["headers"].update({"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]})
            assert api.post(_COLLECTION, json=envelope).status_code == 201
        unsupported = _request(b"a literal unsupported test") | {
            "id": "unsupported", "exchange_id": "unsupported", "content_type": "text/plain",
        }
        unsupported["headers"].update({"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]})
        assert api.post(_COLLECTION, json=unsupported).status_code == 201
        with _processor(configured_db) as process:
            for size, body in bodies.items():
                reply = api.get(_content_link(api, process, f"request-{size}")).json()
                view = reply["data"]
                assert view["source"]["body_bytes"] == size
                assert api.get(reply["links"]["raw"]).content == body
                if size <= 262_144:
                    item, = view["items"]
                    assert item["kind"] == "message" and item["speaker"] is None
                    preview, = item["values"]
                    assert preview["display_shortened"]
                    value = api.get(preview["links"]["full_value"]).json()["data"]
                    assert value["value"].encode() == body[len(prefix):-len(suffix)]
                    assert view["status"] == "complete"
                else:
                    assert view["status"] == "limited"
                    assert view["source"]["examined_bytes"] == 0
                    assert view["items"] == []
                    assert view["projection"] == view["analysis"] == "unavailable"
            rejected = api.get(_content_link(api, process, "unsupported")).json()["data"]
            assert rejected["status"] == "unsupported"
            assert rejected["projection"] == rejected["analysis"] == "unavailable"


@pytest.mark.parametrize("limit,settings,body,expected,omitted", [
    (
        "nesting_limit", {"CAPTURE_MAX_DEPTH": "8"},
        b'{"instructions":"keep instruction","unrelated":' + b'[' * 900 + b'0' + b']' * 900
        + b',"input":"keep prompt"}',
        [("/instructions", "keep instruction"), ("/input", "keep prompt")], 0,
    ),
    (
        "number_limit", {},
        b'{"input":[{"type":"message","content":"keep first"},'
        b'{"type":"function_call_output","call_id":"wide","output":{"value":' + b'1' * 5000
        + b'}},{"type":"message","content":"keep third"}]}',
        [("/input/0", "keep first"), ("/input/2", "keep third")], 1,
    ),
    (
        "json_node_limit", {"CAPTURE_MAX_JSON_NODES": "5"},
        b'{"input":[{"type":"message","content":"keep first"},{"type":"message","content":"beyond budget"}]}',
        [("/input/0", "keep first")], 1,
    ),
], ids=["nesting", "number", "nodes"])
def test_structural_limits_preserve_usable_content_and_original_locations(
    api_server, configured_db, limit, settings, body, expected, omitted,
):
    request = _request(body)
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db, **settings) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        view = api.get(_content_link(api, process)).json()["data"]
        assert view["status"] == "limited"
        assert view["coverage"]["inventory"] == "unknown"
        assert view["coverage"]["extraction_omitted"] is True
        assert view["coverage"]["counts"]["items"] == {
            "encountered": None, "accounted": len(expected) + omitted, "represented": len(expected),
            "reference_only": 0, "opaque": 0, "unsupported": 0, "omitted": omitted,
        }
        assert [(item["source"]["json_pointer"], item["content"][0]["text"]) for item in view["items"]] == expected
        assert limit in {diagnostic["code"] for diagnostic in view["diagnostics"]}
        capture = _diagnostics(api)["request-1"]
        interaction = api.get(capture["links"]["interaction"]).json()["data"]
        leg, = interaction["legs"]
        native = api.get(f"/api/payloads/{leg['payload_hash']}").json()["content"]
        assert [item["content"][0]["text"] for item in native["items"]] == [text for _, text in expected]
        assert api.get(capture["links"]["raw"]).content == body


def test_nested_guard_keeps_message_text_and_omits_structured_tool_value(api_server, configured_db):
    nested = b"[" * 65 + b"0" + b"]" * 65
    body = (
        b'{"input":[{"type":"message","role":"user","content":[{"type":"input_text","text":"complete text","opaque":'
        + nested + b'}],"opaque":' + nested + b'},'
        b'{"type":"function_call_output","call_id":"over-limit","output":{"intact":"not a standalone output",'
        b'"opaque":' + nested + b'}}]}'
    )
    request = _request(body)
    request["headers"] |= {"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        view = api.get(_content_link(api, process)).json()["data"]
        assert view["status"] == "limited"
        item, = view["items"]
        assert item["speaker"]["role"] == "user"
        part, = item["content"]
        assert part["text"] == "complete text"
        assert part["source"]["json_pointer"] == "/input/0/content/0"
        assert view["coverage"]["counts"]["items"]["omitted"] == 1
        assert view["coverage"]["inventory"] == "unknown"
        capture = _diagnostics(api)["request-1"]
        interaction = api.get(capture["links"]["interaction"]).json()["data"]
        leg, = interaction["legs"]
        native = api.get(f"/api/payloads/{leg['payload_hash']}").json()["content"]
        assert [entry["kind"] for entry in native["items"]] == ["message"]
        assert native["items"][0]["content"][0]["text"] == "complete text"
