"""Durable background recovery through Cortex and Source APIs."""

import os
import selectors
import subprocess
import sys
import time
from contextlib import contextmanager

import httpx

from data_governance.processors.classification import driver as classification
from data_governance.processors.classification.detector import NullDetector
from tests.api.test_cortex_capture import _COLLECTION, _SOURCE, _request, _response
from tests.api.test_cortex_content import _content_link, _processor
from tests.api.test_cortex_native_publication import _native


@contextmanager
def _worker(dsn, program, **settings):
    env = os.environ | {"DATABASE_URL": dsn, "CLASSIFICATION_METRICS_PORT": "0", **settings}
    with subprocess.Popen(
        [sys.executable, "-c", program], stdout=subprocess.PIPE, text=True, env=env,
    ) as process:
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=8)


def _started(worker):
    with selectors.DefaultSelector() as selector:
        selector.register(worker.stdout, selectors.EVENT_READ)
        assert selector.select(timeout=8), "The worker did not start the input"
        assert worker.stdout.readline().strip() == "started"


def _until(read, *, status, field="status"):
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        result = read()
        if result[field] == status:
            return result
        time.sleep(0.05)
    raise AssertionError(f"Expected {status}, received {result}")


def _classification_read(api, links):
    return api.get(links["classification"]).json()["data"]


def _retry_input(read, failed):
    return {
        "attempt_id": failed["failure"]["attempt_id"],
        "publication_revision": read["publication_revision"],
        "publication_token": read["publication_token"],
    }


def _leg(api, links):
    return _classification_read(api, links)["legs"]["request"]


def _publish(api, process, phase_id, body):
    request = _request(body)
    request["id"] = phase_id
    request["exchange_id"] = phase_id.replace("request", "exchange")
    request["headers"] |= {"X-Codex-Session-Id": ["recovery"], "Thread-Id": ["fixture"]}
    assert api.post(_COLLECTION, json=request).status_code == 201
    _content_link(api, process, phase_id)
    return _native(api, phase_id)["links"]


def test_failed_classification_is_durable_and_later_payloads_progress(api_server, configured_db, monkeypatch):
    from data_governance.processors.label_lineage import driver as label_lineage
    from data_governance.processors.leg_ready import driver as readiness
    from data_governance.risk.engine.observer import make_risk_observer
    from data_governance.risk.engine.opa import OpaDecision

    class FailurePolicy:
        def evaluate(self, *, interaction_id, opa_input):
            flow = opa_input["flows"]["request"]
            if flow.get("classification_failure_reason") == "inference_failed":
                assert flow["data_items"] == []
                return OpaDecision("critical", "block", [], "Fixture failure rule", ["DG-failed"], 1.0, "fixture")
            return OpaDecision("low", "allow", [], "Fixture verdict", ["0000"], 1.0, "fixture")

    monkeypatch.setenv("RISK_INHERITED_LABELS", "on")
    class SelectiveDetector(NullDetector):
        def detect(self, text):
            if "first fixture" in text:
                raise RuntimeError("synthetic inference error")
            return super().detect(text)

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        first = _publish(api, process, "request-1", b'{"model":"fixture","input":"first fixture"}')
        second = _publish(api, process, "request-2", b'{"model":"fixture","input":"second fixture"}')
        cursor = classification.drain(0, detector=SelectiveDetector())

        failed = api.get(first["classification"]).json()["data"]["legs"]["request"]
        assert failed["status"] == "failed"
        assert failed["failure"]["reason"] == "inference_failed"
        assert failed["classification"] is None
        assert failed["readiness"]["classified"] is False
        label_lineage.drain(0)
        readiness.drain(0, make_risk_observer(FailurePolicy()))
        risk = api.get(first["risk"]).json()["data"]
        assert risk["status"] == "current"
        assert risk["result"]["classification_summary"]["request"]["classification_failure"]["reason"] == "inference_failed"
        assert risk["result"]["enforcement_type"] == "block"
        assert risk["result"]["triggered_rule_ids"] == ["DG-failed"]
        assert api.get(second["risk"]).json()["data"]["status"] == "current"
        assert api.get(second["classification"]).json()["data"]["legs"]["request"]["status"] == "current"
        assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
        classification.drain(cursor, detector=NullDetector())
        unchanged = api.get(first["classification"]).json()["data"]["legs"]["request"]
        assert unchanged["failure"] == failed["failure"]
        retry = _retry_input(_classification_read(api, first), failed)
        assert api.post(failed["links"]["reprocess"], json=retry).status_code == 202
        assert api.post(failed["links"]["reprocess"], json=retry).status_code == 409
        assert api.get(first["classification"]).json()["data"]["legs"]["request"]["status"] == "pending"
        assert api.get(first["risk"]).json()["data"]["status"] == "superseded"
        classification.drain(cursor, detector=NullDetector())
        recovered = api.get(first["classification"]).json()["data"]["legs"]["request"]
        assert recovered["status"] == "current"
        assert recovered["last_failure"] == failed["failure"]


def test_labels_remain_available_when_classification_fails_on_the_other_leg(api_server, configured_db):
    from data_governance.processors.label_lineage import driver as label_lineage

    value = "123-45-6789"

    class SelectiveDetector:
        def detect(self, text):
            if "failed response" in text:
                raise RuntimeError("synthetic inference error")
            start = text.index(value)
            return [(start, start + len(value), "SSN")]

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api,
        _processor(configured_db) as process,
    ):
        links = _publish(api, process, "request-1", b'{"model":"fixture","input":"Account 123-45-6789"}')
        response = _response(
            b'{"object":"response","model":"fixture","output":[{"type":"message","content":"failed response"}]}',
            exchange_id="exchange-1",
        )
        assert api.post(_COLLECTION, json=response).status_code == 201
        assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
        _content_link(api, process, "response-1")

        classification.drain(0, detector=SelectiveDetector())
        label_lineage.drain(0)

        read = _classification_read(api, links)
        assert read["legs"]["request"]["status"] == "current"
        failed = read["legs"]["response"]
        assert failed["status"] == "failed"
        labels = api.get(links["labels"]).json()["data"]
        assert labels["status"] == "current"
        legs = {leg["leg_type"]: leg for leg in labels["result"]["legs"]}
        assert [(label["entity_type"], label["text"]) for label in legs["request"]["labels"]] == [("SSN", value)]
        assert legs["response"]["found"] is None

        assert api.post(failed["links"]["reprocess"], json=_retry_input(read, failed)).status_code == 202
        assert api.get(links["labels"]).json()["data"]["status"] == "superseded"


def test_capture_worker_loss_keeps_queued_work_and_requires_explicit_reprocess(api_server, configured_db):
    program = """
import signal
from data_governance.processors.capture import __main__, driver

interpret = driver.interpret
def pause(capture, ending, body, limits, *, failure_code=None):
    if capture.phase_id == "request-1" and failure_code is None:
        print("started", flush=True)
        signal.pause()
    return interpret(capture, ending, body, limits, failure_code=failure_code)
driver.interpret = pause
raise SystemExit(__main__.main())
"""
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _worker(configured_db, program) as worker,
    ):
        try:
            assert api.post(_COLLECTION, json=_request(b'{"input":"first parse"}')).status_code == 201
            _started(worker)
            later = _request(b'{"input":"later parse"}') | {"id": "request-2", "exchange_id": "exchange-2"}
            later["headers"] |= {"X-Codex-Session-Id": ["recovery"], "Thread-Id": ["fixture"]}
            assert api.post(_COLLECTION, json=later).status_code == 201
            diagnostics = {item["reported_phase_id"]: item for item in api.get(_SOURCE + "/diagnostics").json()["items"]}
            assert diagnostics["request-1"]["processing"]["state"] == "running"
            assert diagnostics["request-2"]["processing"]["state"] == "queued"
            time.sleep(0.1)
            assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
            assert api.get(diagnostics["request-1"]["links"]["raw"]).content == b'{"input":"first parse"}'
        finally:
            worker.kill()

    with httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}") as api, _processor(configured_db) as process:
        _content_link(api, process, "request-2")
        diagnostic_url = diagnostics["request-1"]["links"]["self"]
        failed = api.get(diagnostic_url).json()
        assert failed["data"]["processing"]["state"] == "failed"
        failure = failed["data"]["processing"]["last_failure"]
        assert failure["reason"] == "worker_lost"
        retry = {"attempt_id": failure["attempt_id"], "input_revision": failed["data"]["input_revision"]}
        assert api.post(failed["links"]["reprocess"], json=retry).status_code == 202
        assert api.post(failed["links"]["reprocess"], json=retry).status_code == 409
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            recovered = api.get(diagnostic_url).json()["data"]
            if recovered["processing"]["state"] == "complete":
                break
            time.sleep(0.05)
        assert recovered["processing"]["state"] == "complete"
        assert recovered["processing"]["last_failure"] == failure


_CLASSIFIER = """
from data_governance.processors.classification import __main__
raise SystemExit(__main__.main())
"""


def test_classification_worker_loss_distinguishes_running_and_queued(api_server, configured_db):
    paused = """
import threading
from data_governance.processors.classification import __main__

class Paused:
    def detect(self, text):
        print("started", flush=True)
        threading.Event().wait()

__main__._build_detector = Paused
raise SystemExit(__main__.main())
"""
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
    ):
        first = _publish(api, process, "request-1", b'{"input":"slow fixture"}')
        with _worker(configured_db, paused) as worker:
            try:
                _started(worker)
                later = _publish(api, process, "request-2", b'{"input":"queued fixture"}')
                assert _leg(api, first)["processing"] == "running"
                assert _leg(api, first)["status"] == "pending"
                assert _leg(api, later)["processing"] == "queued"
                assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
            finally:
                worker.kill()
                worker.wait(timeout=8)

        with _worker(configured_db, _CLASSIFIER, CLASSIFICATION_SKIP_MODEL="1"):
            failed = _until(lambda: _leg(api, first), status="failed")
            assert failed["failure"]["reason"] == "worker_lost"
            assert _until(lambda: _leg(api, later), status="current")["classification"] is not None
            read = api.get(first["classification"]).json()["data"]
            assert read["legs"]["request"]["failure"] == failed["failure"]
            retry = _retry_input(read, failed)
            assert api.post(failed["links"]["reprocess"], json=retry).status_code == 202
            current = _until(lambda: _leg(api, first), status="current")
            assert current["last_failure"] == failed["failure"]


def test_model_load_failure_is_published_as_failure_evidence(api_server, configured_db):
    missing_model = """
from data_governance.processors.classification import __main__

def unavailable():
    raise RuntimeError("synthetic failed model load")

__main__._build_detector = unavailable
raise SystemExit(__main__.main())
"""
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
    ):
        links = _publish(api, process, "request-1", b'{"input":"model failure fixture"}')
        with _worker(configured_db, missing_model):
            failed = _until(lambda: _leg(api, links), status="failed")
            assert failed["failure"]["reason"] == "model_load_failed"
            assert failed["classification"] is None


def test_classification_retry_cannot_publish_after_dependency_changes(api_server, configured_db, tmp_path):
    from tests.api.test_cortex_capture import _response

    release = tmp_path / "release"
    paused = f"""
import time
from pathlib import Path
from data_governance.processors.classification import __main__

class Paused:
    def detect(self, text):
        if "first fixture" in text:
            print("started", flush=True)
            while not Path({str(release)!r}).exists():
                time.sleep(0.05)
        return []

__main__._build_detector = Paused
raise SystemExit(__main__.main())
"""

    class Broken:
        def detect(self, text):
            raise RuntimeError("synthetic inference failure")

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
    ):
        links = _publish(api, process, "request-1", b'{"model":"asked","input":"first fixture"}')
        classification.drain(0, detector=Broken())
        read = api.get(links["classification"]).json()["data"]
        failed = read["legs"]["request"]
        retry = _retry_input(read, failed)
        reprocess = failed["links"]["reprocess"]
        assert api.post(reprocess, json=retry).status_code == 202

        with _worker(configured_db, paused) as worker:
            try:
                _started(worker)
                response = _response(b'{"object":"response","model":"actual","output":[{"type":"message","content":"corrected response"}]}')
                assert api.post(_COLLECTION, json=response).status_code == 201
                assert api.post(f"{_COLLECTION}/response-1/ready", json={}).status_code == 200
                _content_link(api, process, "response-1")
                current = api.get(links["classification"]).json()["data"]
                assert current["publication_revision"] > read["publication_revision"]
                assert current["legs"]["request"]["status"] == "superseded"
                assert api.post(reprocess, json=retry).status_code == 409
            finally:
                release.touch()
            previous = _until(lambda: _leg(api, links), status="failed")
            assert previous["failure"] == failed["failure"]
            assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"
            assert api.post(reprocess, json=_retry_input(current, previous)).status_code == 202
            assert _until(lambda: _leg(api, links), status="current")["last_failure"] == failed["failure"]


def test_removed_capture_is_fenced_and_reused_external_id_gets_a_new_input(api_server, configured_db, tmp_path):
    import psycopg

    release = tmp_path / "release"
    program = f"""
import time
from pathlib import Path
from data_governance.processors.capture import __main__, driver

interpret = driver.interpret
def pause(capture, ending, body, limits, *, failure_code=None):
    if body == b'{{"input":"old fixture"}}' and failure_code is None:
        print("started", flush=True)
        while not Path({str(release)!r}).exists():
            time.sleep(0.05)
    return interpret(capture, ending, body, limits, failure_code=failure_code)
driver.interpret = pause
raise SystemExit(__main__.main())
"""

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _worker(configured_db, program) as worker,
    ):
        try:
            old = _request(b'{"input":"old fixture"}')
            old["headers"] |= {"X-Codex-Session-Id": ["recovery"], "Thread-Id": ["fixture"]}
            assert api.post(_COLLECTION, json=old).status_code == 201
            _started(worker)
            diagnostic = api.get(_SOURCE + "/diagnostics").json()["items"][0]
            with psycopg.connect(configured_db) as conn:
                conn.execute("DELETE FROM capture_chunks WHERE capture_id = %s", (diagnostic["id"],))
                conn.execute("UPDATE capture_inputs SET raw_available = false WHERE capture_id = %s", (diagnostic["id"],))
            removed = api.get(diagnostic["links"]["self"]).json()
            assert removed["data"]["processing"]["state"] == "unavailable"
            assert api.get(diagnostic["links"]["raw"]).status_code == 410
            assert api.post(_COLLECTION, json=old).status_code == 200
            assert api.get(f"{_COLLECTION}/request-1/decision").json()["action"] == "allow"

            with psycopg.connect(configured_db) as conn:
                conn.execute("DELETE FROM capture_inputs WHERE capture_id = %s", (diagnostic["id"],))
            replacement = _request(b'{"input":"new fixture"}') | {"headers": old["headers"]}
            assert api.post(_COLLECTION, json=replacement).status_code == 201
        finally:
            release.touch()

        _content_link(api, worker)
        new = api.get(_SOURCE + "/diagnostics").json()["items"][0]
        assert new["id"] != diagnostic["id"]
        assert new["processing"]["state"] == "complete"
        assert api.get(diagnostic["links"]["self"]).status_code == 404
        assert api.get(new["links"]["raw"]).content == b'{"input":"new fixture"}'

        class ReplacementOnly:
            def detect(self, text):
                assert "new fixture" in text
                return []

        classification.drain(0, detector=ReplacementOnly())
        assert _leg(api, _native(api, "request-1")["links"])["status"] == "current"


def test_live_worker_keeps_ownership_until_its_session_is_lost(api_server, configured_db, tmp_path):
    import psycopg

    release = tmp_path / "release"
    paused = f"""
import time
from pathlib import Path
from data_governance.processors.classification import __main__

class Paused:
    def detect(self, text):
        print("started", flush=True)
        while not Path({str(release)!r}).exists():
            time.sleep(0.05)
        return []

__main__._build_detector = Paused
raise SystemExit(__main__.main())
"""
    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
    ):
        links = _publish(api, process, "request-1", b'{"input":"supervised fixture"}')
        with _worker(configured_db, paused) as old:
            try:
                _started(old)
                with _worker(configured_db, _CLASSIFIER, CLASSIFICATION_SKIP_MODEL="1") as replacement:
                    running = _leg(api, links)
                    assert running["status"] == "pending"
                    # Permit more than one attempt to acquire the worker lock.
                    time.sleep(1.2)
                    assert replacement.poll() is None
                    assert _leg(api, links) == running

                    with psycopg.connect(configured_db, autocommit=True) as conn:
                        (terminated,) = conn.execute(
                            """
                            SELECT pg_terminate_backend(pid)
                            FROM pg_locks
                            WHERE locktype = 'advisory' AND granted AND objsubid = 1
                              AND (classid::bigint << 32 | objid::bigint) = hashtextextended(%s, 0)
                              AND database = (SELECT oid FROM pg_database WHERE datname = current_database())
                            """,
                            ("dg_classification_processor",),
                        ).fetchone()
                        assert terminated
                    failed = _until(lambda: _leg(api, links), status="failed")
                    assert failed["failure"]["reason"] == "worker_lost"
                    assert failed["failure"]["attempt_id"] == running["attempt_id"]
                    release.touch()
                    assert old.wait(timeout=8) != 0
                    assert _leg(api, links) == failed
            finally:
                release.touch()


def test_native_retry_rejects_reused_source_publication_with_the_same_payload(api_server, configured_db):
    import psycopg

    class Broken:
        def detect(self, text):
            raise RuntimeError("synthetic inference failure")

    with (
        httpx.Client(base_url=f"http://127.0.0.1:{api_server.port}", timeout=2) as api,
        _processor(configured_db) as process,
    ):
        body = b'{"input":"identical fixture bytes"}'
        links = _publish(api, process, "request-1", body)
        classification.drain(0, detector=Broken())
        first = _classification_read(api, links)
        failure = first["legs"]["request"]

        # Simulate expiry after which external IDs may be reused, keeping the
        # content-addressed native payload and its failure.
        with psycopg.connect(configured_db) as conn:
            conn.execute("DELETE FROM capture_publications WHERE interaction_id = %s", (first["interaction_id"],))
            conn.execute("DELETE FROM capture_inputs WHERE capture_id = %s", (failure["capture_id"],))

        links = _publish(api, process, "request-1", body)
        second = _classification_read(api, links)
        current = second["legs"]["request"]
        assert second["interaction_id"] == first["interaction_id"]
        assert second["publication_revision"] == first["publication_revision"]
        assert current["payload_hash"] == failure["payload_hash"]
        assert current["failure"] == failure["failure"]
        assert second["publication_token"] != first["publication_token"]
        assert api.post(current["links"]["reprocess"], json=_retry_input(first, failure)).status_code == 409
        assert api.post(current["links"]["reprocess"], json=_retry_input(second, current)).status_code == 202
