"""Typed extracted content through Capture, the processor, and scoped public reads."""

from __future__ import annotations

import json

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _request
from tests.api.test_cortex_content import _content_link, _processor


def test_current_items_link_to_exact_typed_values_and_downloads(api_server, configured_db):
    instructions = "Inspect this long instruction. " * 400
    literal = '{"answer":true}'
    structured = [{"answer": True}, None]
    description = "Definition body. " * 500
    source = {
        "instructions": instructions,
        "input": [
            {"type": "function_call_output", "call_id": "text", "output": literal},
            {"type": "function_call_output", "call_id": "json", "output": structured},
            {"type": "message", "role": "user", "content": [
                {"type": "input_image", "image_url": "https://external.invalid/image"},
            ]},
        ],
        "tools": [{"type": "function", "name": "fixture", "description": description}],
    }
    envelope = _request(json.dumps(source).encode())
    envelope["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        overview = api.get(_content_link(api, process)).json()
        token = overview["change_token"]
        listing = api.get(overview["links"]["items"]).json()
        assert listing["change_token"] == token
        assert [item["kind"] for item in listing["items"]] == [
            "instruction", "tool_output", "tool_output", "message",
        ]
        assert instructions not in json.dumps(overview)
        assert description not in json.dumps(overview)
        tool, = overview["data"]["tools"]
        assert tool["name"] == "fixture"
        leg = overview["links"]["self"].removesuffix("/content")
        for entry, name, kind, expected, pointer in [
            (listing["items"][0], "Text", "text", instructions, "/instructions"),
            (listing["items"][1], "Reported output", "text", literal, "/input/0/output"),
            (listing["items"][2], "Reported output", "json", structured, "/input/1/output"),
            (listing["items"][3], "Reference", "reference", {
                "image_url": "https://external.invalid/image",
            }, "/input/2/content/0"),
            (tool, "Description", "text", description, "/tools/0/description"),
        ]:
            assert entry["links"]["self"].split("?", 1)[0] == f"{leg}/content/items/{entry['id']}"
            detail = api.get(entry["links"]["self"]).json()
            assert detail["data"]["id"] == entry["id"]
            preview, = [value for value in detail["data"]["values"] if value["label"] == name]
            assert detail["change_token"] == token
            full = api.get(preview["links"]["full_value"]).json()
            assert full["change_token"] == token
            assert full["data"]["kind"] == kind and full["data"]["value"] == expected
            assert full["data"]["source_locations"][0]["json_pointer"] == pointer
            download = api.get(full["links"]["download"])
            assert download.headers["content-disposition"].startswith("attachment;")
            if kind == "text":
                assert download.headers["content-type"].startswith("text/plain")
                assert download.content == expected.encode()
            else:
                assert download.headers["content-type"] == "application/json"
                assert download.json() == expected
        preview = api.get(listing["items"][0]["links"]["self"]).json()["data"]["values"][0]
        assert preview["display_shortened"]
        assert preview["size"] == {"characters": len(instructions), "encoded_bytes": len(instructions)}


def test_content_links_pin_selection_across_pages_and_unrelated_capture_growth(api_server, configured_db):
    from tests.api.test_cortex_capture import _append, _response

    envelope = _request(b'{"instructions":"first","input":"second"}')
    envelope["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        overview = api.get(_content_link(api, process)).json()
        first = api.get(overview["links"]["items"] + "&limit=1").json()
        last = api.get(first["links"]["next"]).json()
        assert first["items"][0]["kind"] == "instruction" and first["page"]["has_more"]
        assert last["items"][0]["kind"] == "message" and not last["page"]["has_more"]
        assert first["change_token"] == last["change_token"] == overview["change_token"]

        assert api.post(_COLLECTION, json=_response(b"first bytes")).status_code == 201
        assert _append(api, f"{_COLLECTION}/response-1", b"more bytes").status_code == 200
        selected = first["items"][0]
        for link in [selected["links"]["self"], *selected["values"][0]["links"].values()]:
            current = api.get(link)
            assert current.status_code == 200
            etag = current.headers["etag"]
            assert api.get(link, headers={"If-None-Match": etag}).status_code == 304
            outdated = link.split("?", 1)[0] + "?expected_change_token=stale"
            stale = api.get(outdated)
            assert stale.status_code == 409
            error = stale.json()
            assert error["error"]["code"] == "read_changed"
            assert error["change_token"] == overview["change_token"]
            assert error["links"]["restart"] == overview["links"]["self"]
            assert api.get(error["links"]["current"]).status_code == 200


def test_removed_capture_keeps_an_explicit_removed_content_selection(api_server, configured_db):
    import psycopg

    envelope = _request(b'{"instructions":"retention fixture"}')
    envelope["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        overview_link = _content_link(api, process)
        overview = api.get(overview_link).json()
        item, = overview["data"]["items"]
        # Simulate retention aging out the original captured body.
        with psycopg.connect(configured_db) as connection:
            capture_id = overview["data"]["source"]["capture_id"]
            connection.execute("DELETE FROM capture_chunks WHERE capture_id = %s", (capture_id,))
            connection.execute("UPDATE capture_inputs SET raw_available = false WHERE capture_id = %s", (capture_id,))
        leg = api.get(overview_link.removesuffix("/content")).json()
        assert leg["links"]["content"] == overview_link
        for link in [overview_link, item["links"]["self"], *item["values"][0]["links"].values()]:
            removed = api.get(link)
            assert removed.status_code == 410
            assert removed.json()["error"]["code"] == "content_removed"
            assert "retention fixture" not in removed.text


def test_full_values_and_native_report_variants_keep_exact_json_numbers(api_server, configured_db):
    from decimal import Decimal

    from data_governance.processors.classification import driver as classification
    from data_governance.processors.classification.detector import NullDetector
    from tests.api.test_cortex_tool_reports import _native_tools, _source_tool

    classified = []

    class RecordingDetector(NullDetector):
        def detect(self, text):
            classified.append(text)
            return super().detect(text)

    body = b'''{"input":[
        {"type":"function_call_output","call_id":"precise","output":0.123456789012345678901},
        {"type":"function_call_output","call_id":"precise","output":0.123456789012345678902},
        {"type":"function_call_output","call_id":"precise","output":1e-400},
        {"type":"function_call_output","call_id":"precise","output":1e5000}
    ]}'''
    envelope = _request(body)
    envelope["headers"].update({"X-Codex-Session-Id": ["session"], "Thread-Id": ["thread"]})
    expected = [
        Decimal("0.123456789012345678901"), Decimal("0.123456789012345678902"),
        Decimal("1e-400"), Decimal("1e5000"),
    ]
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=envelope).status_code == 201
        overview = api.get(_content_link(api, process)).json()
        for item, number in zip(overview["data"]["items"], expected, strict=True):
            value = next(entry for entry in item["values"] if entry["label"] == "Reported output")
            selected = api.get(value["links"]["full_value"])
            data = json.loads(selected.content, parse_float=Decimal)["data"]
            assert isinstance(data["value"], Decimal) and data["value"] == number
            assert json.loads(data["value_json"], parse_float=Decimal) == number
            download = api.get(selected.json()["links"]["download"])
            assert json.loads(download.content, parse_float=Decimal) == number
        report, = _native_tools(api)
        _, facts, _ = _source_tool(api, report["id"])
        hashes = {item["variant_hashes"]["output"] for item in facts["evidence"]["items"]}
        assert len(hashes) == 4
        returned, = report["legs"]
        payload = api.get(f"/api/payloads/{returned['payload_hash']}")
        assert len(payload.content) < 4096
        assert set(json.loads(payload.content, parse_float=Decimal)["content"]["outputs"]) == set(expected)

        later = _request(b'{"input":"A later payload remains classifiable."}') | {
            "id": "later", "exchange_id": "later", "headers": envelope["headers"],
        }
        assert api.post(_COLLECTION, json=later).status_code == 201
        _content_link(api, process, "later")
        classification.drain(0, detector=RecordingDetector())
        outputs = [json.loads(text, parse_float=Decimal)["outputs"] for text in classified
                   if text.startswith('{"outputs":')]
        assert len(outputs) == 1
        assert set(outputs[0]) == set(expected)
        assert any("A later payload remains classifiable." in text for text in classified)
