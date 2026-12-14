"""Byte-exact inspection through both public Cortex Source addresses."""

import httpx

from tests.api.test_cortex_capture import _COLLECTION, _append, _diagnostics, _request, _response
from tests.api.test_cortex_content import _content_link, _processor


def test_raw_ranges_stay_with_the_selected_prefix_while_capture_grows(api_server, configured_db):
    request = _request(b'{"input":"raw fixture"}') | {
        "headers": {"X-Codex-Session-Id": ["raw-session"], "X-Codex-Thread-Id": ["raw-thread"]},
    }
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        assert api.post(_COLLECTION, json=_response(b"\xffab")).status_code == 201
        assert _append(api, f"{_COLLECTION}/response-1", b"c\x00").status_code == 200
        diagnostic = _diagnostics(api)["response-1"]
        nested = api.get(diagnostic["links"]["phase"]).json()["links"]["raw"]
        raw = diagnostic["links"]["self"] + "/raw"
        snapshot = api.get(raw)
        assert snapshot.status_code == 200
        assert snapshot.content == b"\xffabc\x00"
        assert snapshot.headers["X-Raw-Prefix-Bytes"] == "5"
        for link in (nested, diagnostic["links"]["raw"]):
            first = api.get(link, headers={"Range": "bytes=1-3"})
            assert first.status_code == 206
            assert first.headers["Content-Range"] == "bytes 1-3/5"
            assert first.headers["Content-Type"] == "application/octet-stream"
            assert first.content == b"abc"

        assert _append(api, f"{_COLLECTION}/response-1", b"later").status_code == 200
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200

        suffix = api.get(nested, headers={"Range": "bytes=-2"})
        assert suffix.status_code == 206
        assert suffix.content == b"c\x00"
        assert suffix.headers["Content-Range"] == "bytes 3-4/5"
        assert suffix.headers["X-Captured-Bytes"] == "10"
        assert suffix.headers["X-Capture-Complete"] == "true"
        assert suffix.headers["X-Raw-Prefix-Complete"] == "false"
        assert suffix.headers["X-Raw-Prefix-Token"] == snapshot.headers["X-Raw-Prefix-Token"]

        beyond = api.get(nested, headers={"Range": "bytes=5-"})
        assert beyond.status_code == 416
        assert beyond.headers["Content-Range"] == "bytes */5"
        error = beyond.json()
        assert error["error"] == {"code": "range_not_satisfiable", "message": "The byte range is outside the selected Raw prefix."}
        assert error["scope"]["exchange_id"] and error["scope"]["phase"] == "response"
        assert error["change_token"] == snapshot.headers["X-Raw-Prefix-Token"]
        assert api.get(error["links"]["current"]).content == snapshot.content
        current = api.get(raw, headers={"Range": "bytes=5-"})
        assert current.status_code == 206
        assert current.content == b"later"
        assert current.headers["Content-Range"] == "bytes 5-9/10"
        assert current.headers["X-Raw-Prefix-Complete"] == "true"


def test_raw_rejects_a_prefix_from_another_capture_incarnation(api_server):
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=_response(b"")).status_code == 201
        first = _diagnostics(api)["response-1"]
        empty = api.get(first["links"]["raw"], headers={"Range": "bytes=0-0"})
        assert empty.status_code == 416
        assert empty.headers["Content-Range"] == "bytes */0"
        assert empty.json()["scope"]["diagnostic_id"] == first["id"]
        assert empty.json()["change_token"] == empty.headers["X-Raw-Prefix-Token"]

        assert api.post(_COLLECTION, json=_response(b"", id="response-2", exchange_id="exchange-2")).status_code == 201
        second = _diagnostics(api)["response-2"]
        old_token = first["raw"]["prefix_token"]
        changed = api.get(second["links"]["self"] + "/raw", params={"prefix_token": old_token})
        assert changed.status_code == 409
        assert changed.json()["error"]["code"] == "read_changed"


def test_unread_raw_download_keeps_a_fixed_end_while_capture_and_processing_progress(api_server, configured_db):
    initial = b"\x00\xff" * (3 * 1024 * 1024)
    review = f"{_COLLECTION}/response-1"
    base = f"http://127.0.0.1:{api_server.port}"
    with (
        httpx.Client(base_url=base) as api,
        httpx.Client(base_url=base) as reader,
        _processor(configured_db) as process,
    ):
        request = _request(b'{"input":"concurrent raw fixture"}') | {
            "headers": {"X-Codex-Session-Id": ["raw-session"], "X-Codex-Thread-Id": ["raw-thread"]},
        }
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, process)
        assert api.post(_COLLECTION, json=_response(initial)).status_code == 201
        raw = _diagnostics(api)["response-1"]["links"]["self"] + "/raw"

        with reader.stream("GET", raw) as download:
            assert download.status_code == 200
            assert download.headers["X-Raw-Prefix-Bytes"] == str(len(initial))
            assert download.headers["X-Raw-Prefix-Complete"] == "false"
            assert _append(api, review, b"later").status_code == 200
            assert api.post(review + "/ready", json={}).status_code == 200

            projected = api.get(_content_link(api, process, "response-1")).json()
            assert projected["data"]["status"] == "limited"
            assert download.read() == initial

        current = api.get(raw, headers={"Range": f"bytes={len(initial)}-"})
        assert current.content == b"later"
        assert current.headers["X-Raw-Prefix-Complete"] == "true"
