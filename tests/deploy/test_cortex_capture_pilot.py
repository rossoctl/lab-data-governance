"""Pilot launcher contract at the unchanged Cortex binary's config boundary."""
from __future__ import annotations

import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest


LAUNCHER = Path(__file__).resolve().parents[2] / "deploy/cortex-capture-pilot/launch-cortex.py"
ORIGIN = "http://data-governance-ui.data-governance.svc.cluster.local:8080"
POD = "codex-cortex-pilot-b"


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("pilot_launcher", LAUNCHER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cortex = tmp_path / "cortex"
    cortex.write_text("#!/bin/sh\ncat \"$2\"\n")
    cortex.chmod(0o755)
    monkeypatch.delenv("DG_CAPTURE_SOURCE_ID", raising=False)
    monkeypatch.delenv("DG_CAPTURE_SOURCE_DISPLAY_NAME", raising=False)
    monkeypatch.setenv("DG_CAPTURE_ORIGIN", ORIGIN)
    monkeypatch.setenv("CORTEX_PROVIDER_HOST", "provider.invalid")

    launcher = SimpleNamespace(requests=[], outcomes=[], signals={}, on_request=None)

    def open_registration(request, timeout):
        assert request.method == "PUT"
        assert request.get_header("Content-type") == "application/json"
        launcher.requests.append((request.full_url, json.loads(request.data)))
        if launcher.on_request is not None:
            launcher.on_request()
        status = launcher.outcomes.pop(0) if launcher.outcomes else 201
        if isinstance(status, URLError):
            raise status
        if status not in (200, 201):
            raise HTTPError(request.full_url, status, "", {}, None)
        source_id, _, instance_id = request.full_url.rsplit("/", 3)[1:]
        reply = BytesIO(json.dumps({"source_id": source_id, "instance_id": instance_id}).encode())
        reply.status = status
        return reply

    monkeypatch.setattr(module, "build_opener", lambda *a: SimpleNamespace(open=open_registration))
    monkeypatch.setattr(module, "socket", SimpleNamespace(gethostname=lambda: POD))
    monkeypatch.setattr(module, "signal", SimpleNamespace(
        signal=launcher.signals.__setitem__, SIGTERM=signal.SIGTERM, SIGINT=signal.SIGINT,
    ))

    def run(*args):
        monkeypatch.setattr(sys, "argv", [str(LAUNCHER), "--binary", str(cortex),
                                         "--state", str(tmp_path), "--shared", str(tmp_path), *args])
        return module.main()

    launcher.run = run
    return launcher


def test_launch_registers_the_same_source_with_a_fresh_instance_on_restart(launcher, capfd):
    launcher.outcomes.extend([URLError("connection refused"), 503, 200])

    endpoints = []
    for _ in range(2):
        assert launcher.run() == 0
        config = json.loads(capfd.readouterr().out)
        plugin, = config["pipeline"]["outbound"]["plugins"]
        assert plugin["name"] == "human-review"
        assert plugin["on_error"] == "enforce"
        assert plugin["config"]["protected_hosts"] == ["provider.invalid"]
        endpoint = plugin["config"]["endpoint"]
        assert re.fullmatch(rf"{re.escape(ORIGIN)}/api/v1/sources/{POD}/instances/[a-f0-9]{{32}}", endpoint)
        assert config["listener"]["bind_loopback_only"] is True
        assert config["tls_bridge"]["fail_closed"] is True
        endpoints.append(endpoint)
    assert endpoints[0] != endpoints[1]
    first, second = endpoints
    assert launcher.requests == [(endpoint, {"display_name": POD}) for endpoint in (first, first, first, second)]


def test_bare_pod_can_keep_the_legacy_source_id_via_image_environment(launcher, monkeypatch):
    monkeypatch.setenv("DG_CAPTURE_SOURCE_ID", "cortex")
    assert launcher.run() == 0
    endpoint, payload = launcher.requests[0]
    assert re.fullmatch(rf"{re.escape(ORIGIN)}/api/v1/sources/cortex/instances/[a-f0-9]{{32}}", endpoint)
    assert payload == {"display_name": POD}


def test_registration_rejection_fails_without_launching_cortex(launcher, capsys, tmp_path):
    launcher.outcomes.append(422)
    assert launcher.run() == 1
    assert "HTTP 422" in capsys.readouterr().err
    assert len(launcher.requests) == 1
    assert not (tmp_path / "config.yaml").exists()


def test_shutdown_during_registration_clears_stale_readiness(launcher, tmp_path):
    launcher.outcomes.append(503)
    readiness = [tmp_path / name for name in ("ca.pem", "instance", "producer.json")]
    for path in readiness:
        path.write_text("stale")
    def stop():
        assert not any(path.exists() for path in readiness)
        launcher.signals[signal.SIGTERM]()

    launcher.on_request = stop
    assert launcher.run() == 0
    assert len(launcher.requests) == 1
    assert not (tmp_path / "config.yaml").exists()


def test_render_isolates_the_new_pod_and_admits_only_pilot_traffic():
    render = LAUNCHER.with_name("render.py")
    document = json.loads(subprocess.check_output([
        sys.executable, str(render), "--name", "codex-cortex-pilot-b",
        "--codex-image", "localhost/codex:configured", "--cortex-image", "localhost/cortex:pinned",
        "--provider-host", "provider.invalid", "--model-secret", "pilot-model",
        "--codex-home", "/var/lib/custom-pilot",
    ], timeout=10))
    resources = {item["kind"]: item for item in document["items"]}
    pod = resources["Pod"]
    assert pod["metadata"]["name"] == "codex-cortex-pilot-b"
    assert pod["metadata"]["namespace"] == "harnesses"
    codex, cortex = pod["spec"]["containers"]
    assert (codex["image"], cortex["image"]) == ("localhost/codex:configured", "localhost/cortex:pinned")
    volumes = {volume["name"]: volume for volume in pod["spec"]["volumes"]}
    assert volumes["home"]["emptyDir"] == {}
    assert codex["workingDir"] == "/var/lib/custom-pilot"
    assert {entry["name"]: entry["value"] for entry in codex["env"]}["HOME"] == "/var/lib/custom-pilot"
    assert volumes["model-credentials"]["secret"]["secretName"] == "pilot-model"
    assert {mount["name"] for mount in cortex["volumeMounts"]}.isdisjoint({"home", "model-credentials"})
    assert "cortex-state" not in {mount["name"] for mount in codex["volumeMounts"]}
    assert {entry["name"]: entry["value"] for entry in cortex["env"]} == {
        "DG_CAPTURE_ORIGIN": ORIGIN, "CORTEX_PROVIDER_HOST": "provider.invalid",
    }
    assert "args" not in cortex
    policy = resources["NetworkPolicy"]
    assert policy["metadata"]["namespace"] == "data-governance"
    ingress, = policy["spec"]["ingress"]
    assert ingress["ports"] == [{"port": 8080, "protocol": "TCP"}]
    peer, = ingress["from"]
    assert peer["namespaceSelector"]["matchLabels"] == {"kubernetes.io/metadata.name": "harnesses"}
    assert peer["podSelector"]["matchLabels"].items() <= pod["metadata"]["labels"].items()


def test_render_can_target_an_isolated_dg_service():
    result = subprocess.check_output([
        sys.executable, str(LAUNCHER.with_name("render.py")), "--name", "codex-cortex-pilot-a",
        "--codex-image", "localhost/codex:configured", "--cortex-image", "localhost/cortex:pinned",
        "--provider-host", "provider.invalid", "--model-secret", "pilot-model", "--dg-service", "dg399-preview-api",
    ], timeout=10)
    policy, pod = json.loads(result)["items"]
    assert policy["metadata"]["name"] == "dg399-preview-api-cortex-pilot-ingress"
    assert policy["spec"]["podSelector"]["matchLabels"]["app.kubernetes.io/name"] == "dg399-preview-api"
    cortex = pod["spec"]["containers"][1]
    assert cortex["env"][0]["value"] == "http://dg399-preview-api.data-governance.svc.cluster.local:8080"


def test_render_and_launch_a_named_producer(launcher, capfd, monkeypatch):
    result = subprocess.check_output([
        sys.executable, str(LAUNCHER.with_name("render.py")), "--name", "codex-cortex-pilot-b",
        "--codex-image", "localhost/codex:configured", "--cortex-image", "localhost/cortex:pinned",
        "--provider-host", "provider.invalid", "--model-secret", "pilot-model",
        "--source-id", "cortex", "--display-name", "Bookshop pilot",
    ], timeout=10)
    _, pod = json.loads(result)["items"]
    sidecar = pod["spec"]["containers"][1]

    monkeypatch.setenv("DG_CAPTURE_SOURCE_ID", "image-default")
    monkeypatch.setenv("DG_CAPTURE_SOURCE_DISPLAY_NAME", "Other")
    assert launcher.run(*sidecar["args"]) == 0
    config = json.loads(capfd.readouterr().out)
    plugin, = config["pipeline"]["outbound"]["plugins"]
    endpoint = plugin["config"]["endpoint"]
    assert re.fullmatch(rf"{re.escape(ORIGIN)}/api/v1/sources/cortex/instances/[a-f0-9]{{32}}", endpoint)
    assert launcher.requests == [(endpoint, {"display_name": "Bookshop pilot"})]


def test_preview_uses_only_its_private_postgres_and_renamed_workloads():
    source_names = '{"cortex":"Bookshop pilot","support-staging":"Support staging"}'
    result = subprocess.check_output([
        sys.executable, str(LAUNCHER.with_name("render-preview.py")),
        "--image", "localhost/dg:matching",
    ], env=os.environ | {"DG_CORTEX_SOURCE_NAMES": source_names}, timeout=10)
    objects = json.loads(result)["items"]
    assert {(item["kind"], item["metadata"]["name"]) for item in objects} == {
        ("Service", "dg399-preview-postgres"), ("StatefulSet", "dg399-preview-postgres"),
        ("Service", "dg399-preview-api"), ("Deployment", "dg399-preview-api"),
        ("Deployment", "dg399-preview-worker"), ("NetworkPolicy", "dg399-preview-postgres-ingress"),
    }
    deployments = [item for item in objects if item["kind"] == "Deployment"]
    for deployment in deployments:
        spec = deployment["spec"]["template"]["spec"]
        for container in spec["initContainers"] + spec["containers"]:
            assert container["image"] == "localhost/dg:matching"
            env = {item["name"]: item for item in container["env"]}
            assert "@dg399-preview-postgres:5432/" in env["DATABASE_URL"]["value"]
            assert env["POSTGRES_PASSWORD"]["valueFrom"]["secretKeyRef"]["name"] == "dg399-preview-postgres"
            if container["name"] == "ui":
                assert env["DG_CORTEX_SOURCE_NAMES"]["value"] == source_names
            else:
                assert "DG_CORTEX_SOURCE_NAMES" not in env
    assert all(resource["metadata"]["namespace"] == "data-governance" for resource in objects)
