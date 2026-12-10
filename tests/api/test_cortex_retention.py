"""Explicit retention through Capture controls, production workers, and Source reads."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import UUID

import httpx
import pytest

from data_governance.capture_source.protocol import CaptureError
from tests.api.test_cortex_capture import _ALLOW, _COLLECTION, _SOURCE, _request, _response
from tests.api.test_cortex_content import _content_link, _processor


def _operator(dsn, *arguments):
    result = subprocess.run(
        [sys.executable, "-m", "data_governance.processors.capture", *arguments],
        env=os.environ | {"DATABASE_URL": dsn}, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _diagnostic(api, phase_id):
    return next(
        item for item in api.get(_SOURCE + "/diagnostics").json()["items"]
        if item["reported_phase_id"] == phase_id
    )


def test_terminal_permission_does_not_release_live_or_queued_capture(api_server, configured_db):
    from data_governance.capture_source import retention

    body = b'{"input":"retention fixture"}'
    request = _request(body)
    request["headers"] |= {"X-Codex-Session-Id": ["retention"], "Thread-Id": ["fixture"]}
    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api:
        assert api.post(_COLLECTION, json=request).status_code == 201
        capture = _diagnostic(api, "request-1")
        capture_id = UUID(capture["id"])
        decision = f"{_COLLECTION}/request-1/decision"
        assert api.get(decision).json() == _ALLOW
        with pytest.raises(CaptureError, match="processing_pending"):
            retention.clean("cortex", capture_id)
        assert api.get(capture["links"]["raw"]).content == body

        with _processor(configured_db) as worker:
            _content_link(api, worker)
            assert api.post(_COLLECTION, json=_response(b"live response")).status_code == 201
            response = _diagnostic(api, "response-1")
            with pytest.raises(CaptureError, match="capture_active"):
                retention.clean("cortex", capture_id)
            assert api.get(response["links"]["raw"]).content == b"live response"
            assert api.get(capture["links"]["raw"]).content == body


def _drain_analysis(class_cursor=0, data_cursor=0, label_cursor=0, ready_cursor=0, risk_cursor=0):
    from data_governance.processors.classification import driver as classification
    from data_governance.processors.classification.detector import NullDetector
    from data_governance.processors.data_lineage import driver as data_lineage
    from data_governance.processors.label_lineage import driver as label_lineage
    from data_governance.processors.leg_ready import driver as readiness
    from data_governance.processors.risk.trace_trigger import driver as trace_risk
    from data_governance.risk.engine.observer import make_risk_observer
    from data_governance.risk.engine.opa import OpaDecision

    class Policy:
        def evaluate(self, *, interaction_id, opa_input):
            return OpaDecision("low", "allow", [], "Fixture verdict", ["0000"], 1.0, "fixture")

    return (
        classification.drain(class_cursor, detector=NullDetector()),
        data_lineage.drain(data_cursor),
        label_lineage.drain(label_cursor),
        readiness.drain(ready_cursor, make_risk_observer(Policy())),
        trace_risk.drain(risk_cursor),
    )


def test_cleanup_keeps_replay_and_native_payload_through_late_response(api_server, configured_db, monkeypatch):
    from data_governance.capture_source import retention
    from data_governance.processors.classification import driver as classification
    from data_governance.processors.classification.detector import NullDetector
    from tests.api.test_cortex_native_publication import _native

    started = Event()
    proceed = Event()

    class BlockingDetector(NullDetector):
        def detect(self, text):
            started.set()
            assert proceed.wait(8)
            return super().detect(text)

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    request = _request(json.dumps({
        "model": "model-fixture", "input": "old captured text",
        "client_metadata": {
            "x-codex-turn-metadata": json.dumps({"session_id": "canonical-retention"}),
        },
    }).encode())
    request["headers"] |= {"X-Codex-Session-Id": ["retention"], "Thread-Id": ["fixture"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db, DG_CAPTURE_RESPONSE_WINDOW_SECONDS="0") as worker,
    ):
        review = f"{_COLLECTION}/request-1"
        cancel = {"reason": "fixture control after Allow"}
        assert api.post(_COLLECTION, json=request).status_code == 201
        assert api.post(f"{review}/cancel", json=cancel).status_code == 200
        content_link = _content_link(api, worker)
        overview = api.get(content_link).json()
        item, = overview["data"]["items"]
        value_link = item["values"][0]["links"]["full_value"]
        assert api.get(value_link).json()["data"]["value"] == "old captured text"
        capture = _diagnostic(api, "request-1")
        capture_id = UUID(capture["id"])
        diagnostic_raw = capture["links"]["raw"]
        scoped_raw = api.get(content_link.removesuffix("/content")).json()["links"]["raw"]
        native = _native(api, "request-1")
        native_payload = native["data"]["legs"]["request"]["links"]["native_payload"]

        with pytest.raises(CaptureError, match="processing_pending"):
            retention.clean("cortex", capture_id)
        with ThreadPoolExecutor() as pool:
            running = pool.submit(classification.drain, 0, detector=BlockingDetector())
            try:
                assert started.wait(8)
                leg = api.get(native["links"]["classification"]).json()["data"]["legs"]["request"]
                assert leg["processing"] == "running"
                with pytest.raises(CaptureError, match="processing_pending"):
                    retention.clean("cortex", capture_id)
            finally:
                proceed.set()
            class_cursor = running.result()
        with pytest.raises(CaptureError, match="processing_pending"):
            retention.clean("cortex", capture_id)
        cursors = _drain_analysis(class_cursor=class_cursor)
        assert api.get(native["links"]["risk"]).json()["data"]["status"] == "current"
        assert _operator(configured_db, "cleanup", "cortex", capture_id.hex) == {
            "captures": 1, "removal": "bodies",
        }
        assert retention.clean("cortex", capture_id) == {"captures": 0, "removal": "bodies"}
        assert api.post(_COLLECTION, json=request).status_code == 200
        assert api.post(f"{review}/cancel", json=cancel).status_code == 200
        assert api.post(f"{review}/cancel", json={"reason": "different"}).status_code == 409
        assert api.post(_COLLECTION, json=_request(b"different")).status_code == 409
        assert api.post(_COLLECTION, json=request | {"id": "different"}).status_code == 409
        assert api.get(f"{review}/decision").json() == _ALLOW
        retained = api.get(capture["links"]["self"]).json()["data"]
        assert retained["cancelled_at"] == capture["cancelled_at"]
        assert retained["reported_identity"]["session_id"] == "canonical-retention"
        assert retained["reported_identity_state"]["state"] == "known"
        conflicts = retained["reported_identity_conflicts"]["session_id"]
        assert {claim["literal"] for claim in conflicts} == {"canonical-retention", "retention"}
        assert {claim["source"]["carrier"] for claim in conflicts} == {"body", "capture_envelope"}
        assert {claim["source"]["capture_id"] for claim in conflicts} == {capture_id.hex}

        for url in (diagnostic_raw, scoped_raw, value_link):
            removed = api.get(url)
            assert removed.status_code == 410
            assert removed.json()["error"]["code"] == "content_removed"
        assert api.get(native_payload).status_code == 200
        assert api.get(native["links"]["risk"]).json()["data"]["status"] == "current"

        response = _response(b'{"object":"response","output":[{"type":"message","role":"assistant","content":"late reply"}]}')
        assert api.post(_COLLECTION, json=response).status_code == 201
        response_review = f"{_COLLECTION}/response-1"
        assert api.post(f"{response_review}/ready", json={}).status_code == 200
        _content_link(api, worker, "response-1")
        corrected = _native(api, "request-1")
        assert corrected["data"]["legs"]["request"]["links"]["native_payload"] == native_payload
        assert corrected["data"]["legs"]["response"]["links"]["native_payload"]
        _drain_analysis(*cursors)

        response_capture = _diagnostic(api, "response-1")
        assert retention.clean("cortex", capture_id) == {"captures": 0, "removal": "bodies"}
        assert api.get(response_capture["links"]["raw"]).status_code == 200
        assert retention.clean("cortex", UUID(response_capture["id"])) == {"captures": 1, "removal": "bodies"}
        assert api.post(f"{response_review}/ready", json={}).status_code == 200
        assert api.post(_COLLECTION, json=response).status_code == 200
        response_capture = _diagnostic(api, "response-1")
        assert response_capture["raw"]["availability"] == "removed"
        assert api.get(native_payload).status_code == 200

        now = retention.observations.now
        monkeypatch.setattr(retention.observations, "now", lambda tx: now(tx) + timedelta(minutes=10))
        with pytest.raises(CaptureError, match="capture_referenced"):
            retention.clean("cortex", capture_id, metadata=True)
        assert _operator(configured_db, "retract", "cortex", capture_id.hex)["status"] == "withdrawn"
        assert api.get(diagnostic_raw).status_code == 410
        assert api.get(native_payload).status_code == 200


def test_metadata_release_does_not_reuse_raw_prefix_incarnation(api_server, configured_db, monkeypatch):
    from data_governance.capture_source import retention

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    request = _request(b'{"model":"fixture"}') | {"decision_timeout_ms": 1000}
    request["headers"] |= {"X-Codex-Session-Id": ["retention"], "Thread-Id": ["fixture"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as worker,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        leg_url = _content_link(api, worker).removesuffix("/content")
        old = _diagnostic(api, "request-1")
        raw = api.get(leg_url + "/raw")
        assert raw.status_code == 200
        token = raw.headers["X-Raw-Prefix-Token"]
        assert retention.clean("cortex", UUID(old["id"])) == {"captures": 1, "removal": "bodies"}
        with pytest.raises(CaptureError, match="capture_active"):
            retention.clean("cortex", UUID(old["id"]), metadata=True)

        now = retention.observations.now
        monkeypatch.setattr(retention.observations, "now", lambda tx: now(tx) + timedelta(minutes=10))
        assert retention.clean("cortex", UUID(old["id"]), metadata=True) == {"captures": 1, "removal": "metadata"}
        assert api.get(old["links"]["self"]).status_code == 404
        assert api.get(f"{_COLLECTION}/request-1/decision").status_code == 404
        assert api.get(leg_url + "/raw", params={"prefix_token": token}).status_code == 404

        new = _request(b'{"model":"update"}') | {"headers": request["headers"]}
        assert api.post(_COLLECTION, json=new).status_code == 201
        assert _content_link(api, worker).removesuffix("/content") == leg_url
        pinned = api.get(leg_url + "/raw", params={"prefix_token": token}, headers={"Range": "bytes=0-2"})
        assert pinned.status_code == 409
        assert pinned.json()["error"]["code"] == "read_changed"
        current = api.get(leg_url + "/raw", headers={"Range": "bytes=0-2"})
        assert current.status_code == 206
        assert current.content == b'{"m'
        assert current.headers["X-Raw-Prefix-Token"] != token
        assert api.get(old["links"]["raw"]).status_code == 404


def test_running_parser_blocks_cleanup_and_old_completion_stays_removed(api_server, configured_db, monkeypatch, tmp_path):
    from data_governance.capture_source import retention
    from tests.api.test_cortex_recovery import _started, _until, _worker

    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    program = """
import os
import time
from pathlib import Path
from data_governance.processors.capture import __main__, driver

complete = driver._complete
gates = Path(os.environ["CAPTURE_TEST_GATES"])

def wait_for(name):
    while not (gates / name).exists():
        time.sleep(0.01)

def replay(*args, **kwargs):
    print("started", flush=True)
    wait_for("publish")
    complete(*args, **kwargs)
    wait_for("repeat")
    complete(*args, **kwargs)
    print("started", flush=True)

driver._complete = replay
raise SystemExit(__main__.main())
"""
    request = _request(b'{"model":"retained metadata"}')
    request["headers"] |= {"X-Codex-Session-Id": ["retention"], "Thread-Id": ["fixture"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _worker(configured_db, program, CAPTURE_TEST_GATES=str(tmp_path)) as worker,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        _started(worker)
        capture = _diagnostic(api, "request-1")
        assert capture["processing"]["state"] == "running"
        capture_id = UUID(capture["id"])
        with pytest.raises(CaptureError, match="processing_pending"):
            retention.clean("cortex", capture_id)
        (tmp_path / "publish").touch()
        _until(lambda: _diagnostic(api, "request-1")["processing"], status="complete", field="state")
        assert retention.clean("cortex", capture_id)["captures"] == 1
        (tmp_path / "repeat").touch()
        _started(worker)
        after = _diagnostic(api, "request-1")
        assert after["id"] == capture["id"]
        assert after["processing"]["state"] == "unavailable"
        assert after["raw"]["availability"] == "removed"
        for link in (after["links"]["content"], capture["links"]["raw"]):
            removed = api.get(link)
            assert removed.status_code == 410
            assert removed.json()["error"]["code"] == "content_removed"


def test_cleanup_and_retraction_serialize_on_the_same_capture(api_server, configured_db, monkeypatch):
    monkeypatch.setenv("DG_CAPTURE_RESPONSE_WINDOW_SECONDS", "0")
    request = _request(b'{"model":"metadata fixture"}')
    request["headers"] |= {"X-Codex-Session-Id": ["retention"], "Thread-Id": ["fixture"]}
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as worker,
    ):
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, worker)
        capture = _diagnostic(api, "request-1")
        with ThreadPoolExecutor() as pool:
            cleanup = pool.submit(_operator, configured_db, "cleanup", "cortex", capture["id"])
            retract = pool.submit(_operator, configured_db, "retract", "cortex", capture["id"])
            assert cleanup.result() == {"captures": 1, "removal": "bodies"}
            assert retract.result()["status"] == "withdrawn"
        assert api.get(capture["links"]["raw"]).status_code == 410
        assert api.get(capture["links"]["self"]).json()["data"]["raw"]["availability"] == "removed"
        assert api.get(f"{_COLLECTION}/request-1/decision").json() == _ALLOW


def test_fractional_provider_time_survives_cleanup_and_late_pairing(api_server, configured_db, monkeypatch):
    from decimal import Decimal

    from tests.api.test_cortex_native_publication import _native, _source_facts
    from tests.api.test_cortex_response_content import _envelope

    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    literal = "1700000000.50000000001"
    response = _envelope(
        b'{"object":"response","created_at":' + literal.encode()
        + b',"output":[{"type":"function_call","id":"proposal","call_id":"call","name":"lookup","arguments":"{}"}]}',
    )
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as worker,
    ):
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        content = _content_link(api, worker, "response-1")
        document = api.get(content)
        stamp, = json.loads(document.content, parse_float=Decimal)["data"]["provider"]["timestamps"]
        assert stamp["value"] == Decimal(literal)
        assert stamp["clock"] == "provider" and stamp["units"] == "unix_seconds"
        assert stamp["source"]["json_pointer"] == "/created_at"
        capture = _diagnostic(api, "response-1")
        native_url = capture["links"]["interaction"]

        def fact_timestamps():
            detail = json.loads(api.get(native_url).content, parse_float=Decimal)
            facts = _source_facts(detail)
            captured, = [item for item in facts["evidence"]["items"]
                         if item["evidence_kind"] == "captured" and item["origin_leg"] == "response"]
            proposed, = [item for item in facts["evidence"]["items"] if item["evidence_kind"] == "related_proposal"]
            return captured["supplied_timestamps"], proposed["timing"]["response_supplied"]

        assert fact_timestamps() == ([stamp], [stamp])
        _drain_analysis()
        assert _operator(configured_db, "cleanup", "cortex", capture["id"]) == {"captures": 1, "removal": "bodies"}
        assert api.get(capture["links"]["raw"]).status_code == 410

        request = _request(b'{"input":"late context"}')
        request["headers"] |= {"X-Codex-Session-Id": ["late-context"], "Thread-Id": ["thread"]}
        assert api.post(_COLLECTION, json=request).status_code == 201
        _content_link(api, worker)
        assert _native(api, "request-1")["data"]["id"] == native_url.rsplit("/", 1)[-1]
        assert fact_timestamps() == ([stamp], [stamp])
