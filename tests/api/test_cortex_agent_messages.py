"""Native agent messages through public capture and Source reads."""

from __future__ import annotations

import httpx

from tests.api.test_cortex_capture import _COLLECTION
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_tool_publication import _tool_request


_MESSAGE = {
    "type": "agent_message", "id": "mail-1", "author": "writer", "recipient": "reviewer",
    "content": [
        {"type": "input_text", "text": "Please review"},
        {"type": "encrypted_content", "encrypted_content": "opaque-fixture"},
        {"type": "input_text", "text": "After the tests"},
    ],
}


def test_agent_message_keeps_supplied_part_order_and_opaque_value(api_server, configured_db):
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=_tool_request({"input": [_MESSAGE]})).status_code == 201
        view = api.get(_content_link(api, process)).json()["data"]
        item, = view["items"]
        assert item["kind"] == "agent_message" and item["provider_item_id"] == "mail-1"
        assert item["author"] == "writer" and item["recipient"] == "reviewer"
        assert item["speaker"] is None
        assert item["source"]["json_pointer"] == "/input/0"
        first, opaque, last = item["content"]
        assert (first["text"], last["text"]) == ("Please review", "After the tests")
        assert opaque["kind"] == "opaque" and opaque["native_type"] == "encrypted_content"
        encrypted, = [value for value in item["values"] if value["kind"] == "opaque"]
        assert encrypted["source_locations"][0]["json_pointer"] == "/input/0/content/1/encrypted_content"
        assert api.get(encrypted["links"]["full_value"]).json()["data"]["value"] == "opaque-fixture"
