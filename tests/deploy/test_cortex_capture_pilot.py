"""Pilot launcher contract at the unchanged Cortex binary's config boundary."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys


LAUNCHER = Path(__file__).resolve().parents[2] / "deploy/cortex-capture-pilot/launch-cortex.py"
ORIGIN = "http://data-governance-ui.data-governance.svc.cluster.local:8080"


def test_launch_supplies_a_fresh_direct_dg_namespace_for_every_cortex_process(tmp_path):
    cortex = tmp_path / "cortex"
    cortex.write_text("#!/bin/sh\ncat \"$2\"\n")
    cortex.chmod(0o755)
    command = [sys.executable, str(LAUNCHER), "--binary", str(cortex),
               "--state", str(tmp_path), "--shared", str(tmp_path)]
    env = os.environ | {"DG_CAPTURE_ORIGIN": ORIGIN, "CORTEX_PROVIDER_HOST": "provider.invalid"}

    endpoints = []
    for _ in range(2):
        config = json.loads(subprocess.check_output(command, env=env, timeout=10))
        plugin, = config["pipeline"]["outbound"]["plugins"]
        assert plugin["name"] == "human-review"
        assert plugin["on_error"] == "enforce"
        assert plugin["config"]["protected_hosts"] == ["provider.invalid"]
        endpoint = plugin["config"]["endpoint"]
        assert re.fullmatch(rf"{re.escape(ORIGIN)}/api/v1/sources/cortex/instances/[a-f0-9]{{32}}", endpoint)
        assert config["listener"]["bind_loopback_only"] is True
        assert config["tls_bridge"]["fail_closed"] is True
        endpoints.append(endpoint)
    assert endpoints[0] != endpoints[1]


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


def test_render_and_launch_a_named_producer(tmp_path):
    result = subprocess.check_output([
        sys.executable, str(LAUNCHER.with_name("render.py")), "--name", "codex-cortex-pilot-b",
        "--codex-image", "localhost/codex:configured", "--cortex-image", "localhost/cortex:pinned",
        "--provider-host", "provider.invalid", "--model-secret", "pilot-model",
        "--source-id", "support-staging",
    ], timeout=10)
    _, pod = json.loads(result)["items"]
    sidecar = pod["spec"]["containers"][1]

    cortex = tmp_path / "cortex"
    cortex.write_text("#!/bin/sh\ncat \"$2\"\n")
    cortex.chmod(0o755)
    env = os.environ | {entry["name"]: entry["value"] for entry in sidecar["env"]}
    config = json.loads(subprocess.check_output([
        sys.executable, str(LAUNCHER), "--binary", str(cortex), "--state", str(tmp_path),
        "--shared", str(tmp_path), *sidecar["args"],
    ], env=env, timeout=10))
    plugin, = config["pipeline"]["outbound"]["plugins"]
    endpoint = plugin["config"]["endpoint"]
    assert re.fullmatch(rf"{re.escape(ORIGIN)}/api/v1/sources/support-staging/instances/[a-f0-9]{{32}}", endpoint)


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
