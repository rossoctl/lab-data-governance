"""Current Responses JSON reads through capture controls and the production worker."""

from __future__ import annotations

import json
import time

import httpx
import pytest

from data_governance import db
from tests.api.test_cortex_capture import _ALLOW, _COLLECTION, _append, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor


_CONTEXT_HEADERS = {"X-Codex-Session-Id": ["session-fixture"], "Thread-Id": ["thread-fixture"]}
_RESPONSE = f"{_COLLECTION}/response-1"


def _envelope(body: bytes, **fields):
    return _response(body, content_type="application/json", headers=_CONTEXT_HEADERS) | fields


def test_open_response_is_raw_only_until_ready(api_server, configured_db):
    body = (
        b'{"object":"response","status":"completed","model":"returned-model",'
        b'"output":[{"type":"message","content":"generated"}]}'
    )
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_envelope(body[:-2])).status_code == 201
        assert _append(api, _RESPONSE, body[-2:]).status_code == 200
        with db.transaction() as tx:
            tx.execute(
                "UPDATE capture_inputs SET updated_at = updated_at - interval '11 minutes' WHERE phase = 'response'",
            )
        request = _request(b'{"input":"worker ready"}') | {"headers": _CONTEXT_HEADERS}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        open_response = _diagnostics(api)["response-1"]
        assert open_response["interpretation"]["status"] == "pending"
        assert "content" not in open_response["links"]
        assert open_response["transport_eof_observed"] is False
        assert api.get(open_response["links"]["raw"]).content == body

        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 200
        assert api.get(f"{_RESPONSE}/decision").json() == _ALLOW
        response = api.get(_content_link(api, process, "response-1"))
        assert response.status_code == 200
        view = response.json()["data"]
        assert view["format"] == "responses_json" and view["status"] == "complete"
        assert view["source"]["input_revision"] == _diagnostics(api)["response-1"]["input_revision"] == 3
        assert view["source"]["transport_complete"] is True
        assert view["provider"]["status"] == "completed"
        assert view["model"] == "returned-model"
        assert view["items"][0]["content"][0]["text"] == "generated"
        assert api.post(f"{_RESPONSE}/cancel", json={"reason": "client ended"}).status_code == 200
        assert api.get(f"{_RESPONSE}/decision").json() == _ALLOW
        assert api.get(_content_link(api, process, "response-1")).json()["data"] == view


@pytest.mark.parametrize(
    ("body", "expected_status", "expected_text", "unknown_inventory"),
    [
        (
            b'{"object":"response","status":"completed","output":[{"type":"message","content":"ready"}]}',
            "completed", "ready", False,
        ),
        (
            b'{"object":"response","status":"in_progress","output":[{"type":"message","content":"known"},'
            b'{"type":"message","content":"unfinished \xc3',
            "in_progress", "known", True,
        ),
        (b'{"obj', "unknown", None, True),
    ],
)
def test_cancel_preserves_partial_json_without_transport_eof(
    api_server, configured_db, body, expected_status, expected_text, unknown_inventory,
):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_envelope(body)).status_code == 201
        assert api.post(f"{_RESPONSE}/cancel", json={"reason": "client disconnected"}).status_code == 200
        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 409
        permission = api.get(f"{_RESPONSE}/decision").json()
        assert (permission["action"], permission["state"]) == ("deny", "cancelled")
        reply = api.get(_content_link(api, process, "response-1")).json()
        view = reply["data"]
        assert view["status"] == "partial"
        assert view["source"]["ending"] == "partial"
        assert view["source"]["transport_complete"] is False
        assert view["source"]["input_revision"] == 2
        assert view["source"]["examined_bytes"] == len(body)
        assert view["provider"]["status"] == expected_status
        assert view["provider"]["error"] is None
        assert view["coverage"]["inventory"] == ("unknown" if unknown_inventory else "known")
        codes = {diagnostic["code"] for diagnostic in view["diagnostics"]}
        assert "capture_ended_without_eof" in codes
        assert ("incomplete_json" in codes) is unknown_inventory
        assert codes.isdisjoint({"malformed_json", "invalid_utf8", "missing_protocol_completion"})
        if expected_text is None:
            assert view["items"] == []
            assert view["projection"] == view["analysis"] == "unavailable"
        else:
            message, = view["items"]
            assert message["content"][0]["text"] == expected_text
        raw = api.get(reply["links"]["raw"])
        assert raw.content == body and raw.headers["X-Capture-Complete"] == "false"


def test_response_context_and_incomplete_provider_outcome_survive_bad_parts(api_server, configured_db):
    payload = {
        "object": "response",
        "id": "provider-response",
        "model": "response-model",
        "status": "incomplete",
        "incomplete_details": {"reason": "max_output_tokens"},
        "instructions": [
            {"type": "message", "role": "developer", "content": "Retained instructions"},
            {"type": "function_call", "call_id": "history", "name": "lookup", "arguments": '{"query":"old"}'},
            {"type": "additional_tools", "tools": [{"type": "function", "name": "extra"}]},
        ],
        "tools": [{"type": "function", "name": "lookup"}],
        "previous_response_id": "prior",
        "conversation": {"id": "conversation"},
        "client_metadata": {"agent_name": "Response reporter"},
        "output": [
            {
                "type": "message", "id": "provider-item", "role": "assistant", "channel": "analysis",
                "speaker_id": "declared-speaker", "phase": "commentary", "content": [
                    {"type": "output_text", "text": "Generated\ntext"},
                    {"type": "future_type", "raw": "kept in Raw"},
                    {"type": "output_text", "text": 42},
                    {"type": "refusal", "refusal": "Literal refusal."},
                ],
            },
            {
                "type": "reasoning",
                "summary": [{"type": "summary_text", "text": "Supplied summary"}],
                "encrypted_content": "opaque",
            },
            {"type": "function_call", "call_id": "proposed", "name": "lookup", "arguments": '{ "new": true }'},
        ],
    }
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_envelope(json.dumps(payload).encode(), status_code=200)).status_code == 201
        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 200
        view = api.get(_content_link(api, process, "response-1")).json()["data"]
        assert api.get(f"{_RESPONSE}/decision").json() == _ALLOW
        assert view["status"] == "partial" and view["source"]["transport_complete"] is True
        assert view["model"] == "response-model"
        assert view["reported_identity"]["agent_name"] == "Response reporter"
        provider = view["provider"]
        assert (provider["status"], provider["response_id"], provider["http_status"]) == (
            "incomplete", "provider-response", 200,
        )
        assert provider["incomplete_reason"] == "max_output_tokens"
        assert provider["sources"]["incomplete_reason"]["json_pointer"] == "/incomplete_details/reason"

        context, old_call, prior, conversation = view["context"]
        assert context["content"][0]["text"] == "Retained instructions"
        assert context["speaker"]["role"] == "developer"
        assert old_call["provenance"] == "history"
        assert prior["reference"] == {"type": "response", "id": "prior"}
        assert conversation["reference"] == {"type": "conversation", "id": "conversation"}
        assert [tool["name"] for tool in view["tools"]] == ["lookup", "extra"]
        assert view["tools"][1]["source"]["json_pointer"] == "/instructions/2/tools/0"

        message, reasoning, new_call = view["items"]
        assert message["kind"] == "message" and message["speaker"]["channel"] == "analysis"
        assert message["speaker"]["phase"] == "commentary"
        assert message["speaker"]["id"] == "declared-speaker" and message["provider_item_id"] == "provider-item"
        text, future, malformed, refusal = message["content"]
        assert text["text"] == "Generated\ntext"
        assert future["native_type"] == "future_type" and future["disposition"] == "unsupported"
        assert malformed["disposition"] == "unsupported"
        assert refusal["kind"] == "refusal" and refusal["text"] == "Literal refusal."
        assert refusal["source"]["json_pointer"] == "/output/0/content/3"
        assert reasoning["kind"] == "reasoning"
        assert [part["kind"] for part in reasoning["content"]] == ["text", "opaque"]
        assert reasoning["content"][0]["text"] == "Supplied summary"
        assert new_call["provenance"] == "proposed" and new_call["input"]["value"] == {"new": True}
        assert {
            (item["code"], item["source"]["json_pointer"]) for item in view["diagnostics"]
        } >= {
            ("unsupported_content", "/output/0/content/1"),
            ("malformed_content", "/output/0/content/2"),
        }


def test_provider_error_envelopes_preserve_typed_codes_and_permission(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for index, code in enumerate(("rate_limited", 429, None, {"unexpected": True})):
            phase_id = f"response-error-{index}"
            review = f"{_COLLECTION}/{phase_id}"
            body = json.dumps({
                "id": "provider-error",
                "model": "response-model",
                "instructions": "Supplied context",
                "error": {"type": "rate_limit", "code": code, "message": "Try again later"},
            }).encode()
            envelope = _envelope(body, id=phase_id, exchange_id=phase_id, status_code=429)
            assert api.post(_COLLECTION, json=envelope).status_code == 201
            assert api.post(f"{review}/ready", json={}).status_code == 200
            view = api.get(_content_link(api, process, phase_id)).json()["data"]
            assert api.get(f"{review}/decision").json() == _ALLOW
            assert view["format"] == "error_json" and view["source"]["transport_complete"] is True
            assert view["provider"]["status"] == "failed" and view["provider"]["http_status"] == 429
            assert view["provider"]["response_id"] == "provider-error"
            assert view["provider"]["error"]["code"] == code
            assert type(view["provider"]["error"]["code"]) is type(code)
            assert view["context"][0]["content"][0]["text"] == "Supplied context"
            error, = view["items"]
            assert error["kind"] == "error" and error["source"]["json_pointer"] == "/error"
            assert error["error"]["message"] == "Try again later"
            codes = {item["code"] for item in view["diagnostics"]}
            assert ("malformed_error_code" in codes) == isinstance(code, dict)


def test_response_interpretation_cap_counts_initial_and_all_accepted_chunks(api_server, configured_db):
    prefix = b'{"object":"response","status":"completed","output":[{"type":"message","content":"'
    repeated = "é".encode() * 1024
    suffix = b'"}]}'
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for size in (262_143, 262_144, 262_145):
            phase_id = f"response-{size}"
            review = f"{_COLLECTION}/{phase_id}"
            initial = prefix + b"x" * (size - len(prefix) - 2 * len(repeated) - len(suffix))
            whole = initial + repeated + repeated + suffix
            assert len(whole) == size
            envelope = _envelope(initial, id=phase_id, exchange_id=phase_id)
            assert api.post(_COLLECTION, json=envelope).status_code == 201
            assert _append(api, review, repeated).status_code == 200
            assert _append(api, review, repeated).status_code == 200
            assert _append(api, review, suffix).status_code == 200
            assert api.post(f"{review}/ready", json={}).status_code == 200
            assert api.get(f"{review}/decision").json() == _ALLOW
            reply = api.get(_content_link(api, process, phase_id)).json()
            view = reply["data"]
            assert view["source"]["body_bytes"] == size
            assert view["source"]["input_revision"] == 5
            assert api.get(reply["links"]["raw"]).content == whole
            if size <= 262_144:
                assert view["status"] == "complete"
                message, = view["items"]
                preview, = message["values"]
                assert preview["display_shortened"]
                full = api.get(preview["links"]["full_value"]).json()["data"]
                assert full["value"].encode() == whole[len(prefix):-len(suffix)]
            else:
                assert view["status"] == "limited"
                assert view["source"]["examined_bytes"] == 0
                assert view["items"] == []
                assert view["projection"] == view["analysis"] == "unavailable"
                assert view["coverage"]["inventory"] == "unknown"
                assert view["diagnostics"][0]["code"] == "phase_byte_limit"


def test_ready_with_malformed_json_leaves_permission_and_raw_available(api_server, configured_db):
    body = b'{"object":"response","status":"completed","output":['
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_envelope(body)).status_code == 201
        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 200
        reply = api.get(_content_link(api, process, "response-1")).json()
        assert api.get(f"{_RESPONSE}/decision").json() == _ALLOW
        assert reply["data"]["status"] == "failed"
        assert reply["data"]["source"]["transport_complete"] is True
        assert reply["data"]["provider"]["status"] == "unknown"
        assert reply["data"]["diagnostics"][0]["code"] == "malformed_json"
        assert api.get(reply["links"]["raw"]).content == body


def test_each_phase_keeps_its_own_result_when_its_pair_is_limited(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for limited_phase in ("request", "response"):
            request_id = f"request-limited-{limited_phase}"
            response_id = f"response-limited-{limited_phase}"
            request_body = b'{"input":"request text"}'
            response_body = b'{"object":"response","status":"completed","output":[{"type":"message","content":"reply"}]}'
            if limited_phase == "request":
                request_body += b" " * (262_145 - len(request_body))
            else:
                response_body += b" " * (262_145 - len(response_body))
            request = _request(request_body) | {
                "id": request_id, "exchange_id": limited_phase, "headers": _CONTEXT_HEADERS,
            }
            response = _envelope(response_body, id=response_id, exchange_id=limited_phase)
            assert api.post(_COLLECTION, json=request).status_code == 201
            assert api.post(_COLLECTION, json=response).status_code == 201
            review = f"{_COLLECTION}/{response_id}"
            if limited_phase == "response":
                assert api.post(f"{review}/cancel", json={"reason": "client ended"}).status_code == 200
                assert api.get(f"{review}/decision").json()["state"] == "cancelled"
            else:
                assert api.post(f"{review}/ready", json={}).status_code == 200

            request_link = _content_link(api, process, request_id)
            response_link = _content_link(api, process, response_id)
            assert request_link.rsplit("/", 2)[0] == response_link.rsplit("/", 2)[0]
            for phase, link, body, expected_text in (
                ("request", request_link, request_body, "request text"),
                ("response", response_link, response_body, "reply"),
            ):
                reply = api.get(link).json()
                view = reply["data"]
                assert api.get(reply["links"]["raw"]).content == body
                if phase == limited_phase:
                    assert view["status"] == "limited"
                    assert view["projection"] == view["analysis"] == "unavailable"
                else:
                    assert view["status"] == "complete"
                    assert view["items"][0]["content"][0]["text"] == expected_text


@pytest.mark.parametrize(
    ("body", "expected_status", "headers"),
    [
        (b'{"object":"response","status":"completed","output":[{"type":"message","content":"reply"}]}', "complete", {}),
        (b'{"object":"chat.completion","choices":[{"message":{"content":"other grammar"}}]}',
         "unsupported", _CONTEXT_HEADERS),
    ],
)
def test_response_first_preserves_pending_then_stored_interpretation(
    api_server, configured_db, body, expected_status, headers,
):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_envelope(body, headers=headers)).status_code == 201
        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 200
        pending = _diagnostics(api)["response-1"]
        assert pending["interpretation"]["status"] == "pending"
        assert pending["paired_capture_id"] is None and "content" not in pending["links"]
        assert api.get(pending["links"]["raw"]).content == body

        with _processor(configured_db) as process:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and process.poll() is None:
                standalone = _diagnostics(api)["response-1"]
                if standalone["interpretation"]["status"] == expected_status:
                    break
                time.sleep(0.05)
            else:
                pytest.fail("Response-first capture did not publish its interpretation status")

            assert standalone["paired_capture_id"] is None
            assert api.get(standalone["links"]["raw"]).content == body
            if expected_status == "unsupported":
                reply = api.get(standalone["links"]["content"]).json()
                view = reply["data"]
                assert view["status"] == "unsupported"
                assert view["projection"] == view["analysis"] == "unavailable"
                assert view["diagnostics"][0]["code"] == "unsupported_format"
                assert view["source"]["input_revision"] == standalone["input_revision"]
            else:
                assert "content" not in standalone["links"]

            request = _request(b'{"input":"historical request"}') | {"headers": _CONTEXT_HEADERS}
            assert api.post(_COLLECTION, json=request).status_code == 201
            request_view = api.get(_content_link(api, process)).json()["data"]
            assert request_view["items"][0]["content"][0]["text"] == "historical request"
            current = _diagnostics(api)["response-1"]
            assert current["paired_capture_id"] == _diagnostics(api)["request-1"]["id"]
            assert current["interpretation"]["status"] == expected_status
            assert current["input_revision"] == standalone["input_revision"]


def test_only_supplied_valid_function_arguments_offer_a_parsed_value(api_server, configured_db):
    calls = [
        {"type": "function_call", "name": "lookup", "call_id": "absent"},
        {"type": "function_call", "name": "lookup", "call_id": "literal-null", "arguments": "null"},
        {"type": "function_call", "name": "lookup", "call_id": "non-string-null", "arguments": None},
    ]
    body = json.dumps({"object": "response", "output": calls}).encode()
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_envelope(body)).status_code == 201
        assert api.post(f"{_RESPONSE}/ready", json={}).status_code == 200
        missing, literal, malformed = api.get(_content_link(api, process, "response-1")).json()["data"]["items"]

        missing_detail = api.get(missing["links"]["self"]).json()
        assert missing_detail["data"]["input"]["availability"] == "unavailable"
        assert missing_detail["data"]["values"] == []
        assert "download" not in missing_detail["links"]

        assert literal["input"]["availability"] == "supplied"
        assert literal["input"]["literal"] == "null"
        parsed, = [value for value in literal["values"] if value["label"] == "Parsed arguments"]
        assert api.get(parsed["links"]["full_value"]).json()["data"]["value"] is None
        download = api.get(parsed["links"]["download"])
        assert download.status_code == 200
        assert download.content == b"null"

        assert malformed["input"]["availability"] == "supplied"
        assert malformed["input"]["status"] == "malformed"
        assert malformed["values"] == []


def test_ready_and_cancel_keep_closed_provider_values_before_unfinished_field(api_server, configured_db):
    prefix = b'{"object":"response","output":[{"type":"message","content":"complete neighbor"}]'
    outcomes = {
        "error": (b',"error":{"code":429,"message":"rate limited"}', "failed"),
        "incomplete": (b',"status":"incomplete","incomplete_details":{"reason":"max_output_tokens"}', "incomplete"),
        "without_status": (b"", "unknown"),
    }
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        for name, (metadata, provider_status) in outcomes.items():
            for ending in ("ready", "cancel"):
                phase = f"{name}-{ending}"
                body = prefix + metadata + b',"unrelated":{"unfinished":'
                assert api.post(_COLLECTION, json=_envelope(body, id=phase, exchange_id=phase)).status_code == 201
                eof = ending == "ready"
                control = {} if eof else {"reason": "client disconnected"}
                assert api.post(f"{_COLLECTION}/{phase}/{ending}", json=control).status_code == 200
                view = api.get(_content_link(api, process, phase)).json()["data"]
                assert view["status"] == ("failed" if eof else "partial")
                assert view["source"]["transport_complete"] is eof
                assert view["coverage"]["inventory"] == "unknown"
                assert view["provider"]["status"] == provider_status
                assert view["items"][0]["content"][0]["text"] == "complete neighbor"
                codes = {diagnostic["code"] for diagnostic in view["diagnostics"]}
                assert ("malformed_json" in codes) is eof
                assert ("incomplete_json" in codes) is not eof
                assert ("missing_protocol_completion" in codes) is (eof and name == "without_status")
                if name == "error":
                    assert view["provider"]["error"]["code"] == 429
                    assert view["items"][1]["error"]["code"] == 429
                elif name == "incomplete":
                    assert view["provider"]["incomplete_reason"] == "max_output_tokens"


def test_node_guard_keeps_closed_message_fields_before_array_tail(api_server, configured_db):
    prefix = (
        b'{"object":"response","status":"completed","output":[{"type":"message","id":"item",'
        b'"content":[{"type":"output_text","text":"hello"}],"unrelated":['
    )
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        for phase, size, settings in (
            ("small-budget", 20, {"CAPTURE_MAX_JSON_NODES": "12"}),
            ("default-budget", 100_000, {}),
        ):
            suffix = b"0," * size + b'0]}]}'
            with _processor(configured_db, **settings) as process:
                for case, tail in (("unrelated", suffix), ("repeated-id", suffix[:-3] + br',"\u0069d":"later"}]}')):
                    phase_id = f"{phase}-{case}"
                    request = _envelope(prefix + tail, id=phase_id, exchange_id=phase_id)
                    assert api.post(_COLLECTION, json=request).status_code == 201
                    assert api.post(f"{_COLLECTION}/{phase_id}/ready", json={}).status_code == 200
                    view = api.get(_content_link(api, process, phase_id)).json()["data"]
                    assert view["status"] == "limited"
                    assert view["coverage"]["inventory"] == "unknown"
                    assert view["source"]["examined_bytes"] == len(prefix + tail)
                    assert "json_node_limit" in {diagnostic["code"] for diagnostic in view["diagnostics"]}
                    if case == "repeated-id":
                        assert view["items"] == []
                    else:
                        item, = view["items"]
                        assert item["provider_item_id"] == "item"
                        assert item["content"][0]["text"] == "hello"
