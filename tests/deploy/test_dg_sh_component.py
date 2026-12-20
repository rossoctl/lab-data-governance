"""Drive dg.sh through real Kubernetes/runtime process boundaries and forwards."""
from __future__ import annotations
import copy
import json
import os
import signal
import socket
import subprocess
import sys
import shutil
from pathlib import Path
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy/dg.sh"


@pytest.fixture
def sandbox(tmp_path):
    binary = tmp_path / "bin"
    binary.mkdir()
    state_path, log = tmp_path / "state.json", tmp_path / "calls.jsonl"
    kubectl = binary / "kubectl"
    kubectl.write_text(f"#!{sys.executable}\n" + Path(__file__).with_name("fake_component_kubectl.py").read_text())
    kubectl.chmod(0o755)
    state_path.write_text(json.dumps({"StorageClass//standard": {
        "apiVersion": "storage.k8s.io/v1", "kind": "StorageClass",
        "metadata": {"name": "standard", "annotations": {"storageclass.kubernetes.io/is-default-class": "true"}}}}))
    build = binary / "build"
    build.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$BUILD_LOG"\nexit "${BUILD_FAILS:-0}"\n')
    build.chmod(0o755)
    env = {key: value for key, value in os.environ.items() if not key.startswith(("DG_", "KIND_", "COLLECTOR_", "IMAGE_"))}
    env |= {"PATH": f"{binary}:{os.environ['PATH']}", "KUBE_STATE": str(state_path),
            "KUBECTL_LOG": str(log), "DG_INSTALLER_PYTHON": sys.executable,
            "DG_STATE_DIR": str(tmp_path / "forwards"), "DG_BIND_ADDRESS": "127.0.0.11",
            "DG_BUILD_AND_LOAD": str(build), "BUILD_LOG": str(tmp_path / "build.log")}
    class Fixture:
        def tool(self, name, body):
            path = binary / name
            path.write_text("#!/usr/bin/env bash\n" + body)
            path.chmod(0o755)
            return str(path)
        def run(self, *args, **overrides):
            return subprocess.run(["bash", str(SCRIPT), *args], env=env | overrides, text=True, capture_output=True, timeout=45)
        def run_helper(self, script, *args, **overrides):
            return subprocess.run(["bash", str(script), *args], env=env | overrides, text=True, capture_output=True, timeout=45)
        def state(self):
            return json.loads(state_path.read_text())
        def write(self, state):
            state_path.write_text(json.dumps(state))
        def calls(self):
            return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        def install(self, *args, **overrides):
            result = self.run("component", "install", "--no-build", *args, **overrides)
            assert result.returncode == 0, result.stdout + result.stderr
            return result
    yield Fixture()
    for path in (tmp_path / "forwards").glob("*.json"):
        for entry in json.loads(path.read_text()).get("forwards", []):
            try:
                os.kill(entry["pid"], signal.SIGTERM)
            except ProcessLookupError:
                pass


def record(sandbox, namespace="data-governance"):
    return json.loads(sandbox.state()[f"ConfigMap/{namespace}/dg-installation"]["data"]["installation.json"])


def mutations(sandbox):
    return [call for call in sandbox.calls() if call["args"][0] in {"apply", "delete", "label", "rollout"}]


def test_default_standalone_installs_all_shipped_workloads_and_dependencies(sandbox):
    result = sandbox.install()
    state = sandbox.state()
    assert "http://127.0.0.11:8080/" in result.stdout
    expected = {doc["metadata"]["name"] for path in (ROOT / "deploy/k8s").glob("*.yaml")
                for doc in yaml.safe_load_all(path.read_text()) if doc and doc["kind"] == "Deployment"}
    assert {key.split("/")[-1] for key in state if key.startswith("Deployment/")} == expected | {"dg-otel-collector"}
    assert record(sandbox)["mode"] == "standalone" and record(sandbox)["state"] == "ready"
    assert "ConfigMap/data-governance/opa-policy" in state
    assert not any(key.startswith(("HTTPRoute/", "ReferenceGrant/")) for key in state)
    peer = state["NetworkPolicy/data-governance/data-governance-receiver-ingress"]["spec"]["ingress"][0]["from"][0]
    assert peer["podSelector"]["matchLabels"]["app.kubernetes.io/name"] == "dg-otel-collector"
    waits = [call["args"][2] for call in sandbox.calls() if call["args"][:2] == ["rollout", "status"]]
    assert waits[:2] == ["statefulset/data-governance-postgres", "deployment/data-governance-receiver"]
    assert {"deployment/opa", "deployment/dg-otel-collector"} <= set(waits)


@pytest.mark.parametrize("prefix", [True, False])
def test_namespace_port_flag_placement_and_reinstall(sandbox, prefix):
    options = ("--namespace", "dg-experiment", "--ui-port", "8081")
    command = options + ("component", "install", "--no-build") if prefix else ("component", "install", "--no-build") + options
    result = sandbox.run(*command)
    assert result.returncode == 0, result.stderr
    assert "http://127.0.0.11:8081/" in result.stdout
    state = sandbox.state()
    assert not any("/data-governance/" in key or key == "Namespace//data-governance" for key in state)
    assert ".dg-experiment.svc.cluster.local:4317" in state["ConfigMap/dg-experiment/dg-otel-collector-config"]["data"]["config.yaml"]
    result = sandbox.run("component", "reinstall", "--no-build", "--namespace", "dg-experiment")
    assert result.returncode == 0, result.stderr
    assert record(sandbox, "dg-experiment")["settings"]["ui_port"] == 8081


@pytest.mark.parametrize("options", [("--namespace", "DG"), ("--namespace", "-bad"),
    ("--namespace", "x" * 64), ("--ui-port", "0"), ("--ui-port", "65536"),
    ("--ui-port", "abc"), ("--no-build", "--reuse-classification")])
def test_invalid_inputs_fail_before_mutation(sandbox, options):
    assert sandbox.run("component", "install", *options).returncode != 0
    assert not mutations(sandbox)


def test_port_collision_fails_before_mutation(sandbox):
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.11", 8080))
        listener.listen()
        result = sandbox.run("component", "install")
    assert result.returncode != 0 and "--ui-port" in result.stderr and "unavailable" in result.stderr
    assert not mutations(sandbox)


@pytest.mark.parametrize("failure", [{"FAIL_ROLLOUT": "opa"}, {"FAIL_ROLLOUT": "dg-otel-collector"},
    {"FAIL_ROLLOUT": "data-governance-receiver"}, {"FAIL_ROLLOUT": "data-governance-classification"},
    {"FAIL_PVC": "1"}, {"FAIL_POLICY": "1"}, {"FAIL_APPLY": "1"}])
def test_required_failure_never_reports_success(sandbox, failure):
    result = sandbox.run("component", "install", "--no-build", **failure)
    assert result.returncode != 0 and "component install: done." not in result.stdout
    if "FAIL_APPLY" not in failure:
        assert record(sandbox)["state"] == "failed"


def test_install_gives_the_onboarder_a_writer_token_and_keeps_the_secret_as_the_operator_left_it(sandbox):
    """#419's review, S1: Secret dg-writer-tokens holds one token per policy writer; install creates it with one for
    Sentry's onboarder ("sentry") and never changes it after, so a writer the operator added stays."""
    sandbox.install()
    state = sandbox.state()
    tokens = state["Secret/data-governance/dg-writer-tokens"]
    assert set(tokens["data"]) == {"sentry"} and tokens["data"]["sentry"]
    tokens["data"]["operator-tool"] = "dG9rZW4="
    sandbox.write(state)
    sandbox.install()
    assert sandbox.state()["Secret/data-governance/dg-writer-tokens"]["data"] == tokens["data"]
    status = sandbox.run("component", "status")
    assert "dg-writer-tokens: required credentials MISSING" not in status.stdout


def test_rerun_and_retained_data_preserve_secrets_and_unrelated_resources(sandbox):
    sandbox.install("--namespace", "custom")
    state = sandbox.state()
    credential = state["Secret/custom/data-governance-postgres"]["data"]
    bearer = state["Secret/custom/dg-verdict-secret"]["data"]
    pvc = state["PersistentVolumeClaim/custom/data-data-governance-postgres-0"]
    state["ConfigMap/custom/unrelated"] = {"kind": "ConfigMap", "metadata": {"name": "unrelated", "namespace": "custom"}, "data": {"keep": "yes"}}
    sandbox.write(state)
    sandbox.install("--namespace", "custom")
    assert sandbox.state()["Secret/custom/data-governance-postgres"]["data"] == credential
    result = sandbox.run("component", "uninstall", "--namespace", "custom", "--keep-data")
    assert result.returncode == 0, result.stderr
    state = sandbox.state()
    assert not any(key.startswith(("Deployment/custom/", "StatefulSet/custom/")) for key in state)
    assert state["PersistentVolumeClaim/custom/data-data-governance-postgres-0"] == pvc
    assert state["Secret/custom/dg-verdict-secret"]["data"] == bearer
    assert record(sandbox, "custom")["state"] == "retained"
    sandbox.install("--namespace", "custom")
    assert sandbox.state()["Secret/custom/data-governance-postgres"]["data"] == credential
    result = sandbox.run("component", "uninstall", "--namespace", "custom")
    assert result.returncode == 0, result.stderr
    assert "ConfigMap/custom/unrelated" in sandbox.state()
    assert not any(key.startswith(("Secret/custom/", "PersistentVolumeClaim/custom/")) for key in sandbox.state())


def test_status_all_replicas_and_read_only(sandbox):
    sandbox.install()
    before = len(sandbox.calls())
    result = sandbox.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "deployment/opa: ready" in result.stdout and "deployment/dg-otel-collector: ready" in result.stdout
    assert not any(call["args"][0] in {"apply", "delete", "label", "rollout"} for call in sandbox.calls()[before:])
    state = sandbox.state()
    state["Deployment/data-governance/data-governance-verdict"]["status"]["readyReplicas"] = 1
    sandbox.write(state)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "(1/2)" in result.stdout


def test_missing_installation_and_api_errors(sandbox):
    result = sandbox.run("component", "status")
    assert result.returncode == 0 and "NOT installed" in result.stdout
    result = sandbox.run("component", "status", GET_FAILS="1")
    assert result.returncode != 0 and "refused" in result.stderr


def test_wrong_mode_or_ownership_does_not_teardown(sandbox):
    sandbox.install()
    before = len(mutations(sandbox))
    result = sandbox.run("component", "uninstall", "--for-rossoctl")
    assert result.returncode != 0 and "matching --for-rossoctl" in result.stderr
    assert len(mutations(sandbox)) == before
    state = sandbox.state()
    state["Deployment/data-governance/opa"]["metadata"]["labels"]["data-governance.io/installation"] = "another-owner"
    sandbox.write(state)
    result = sandbox.run("component", "uninstall")
    assert result.returncode != 0 and "not owned" in result.stderr


def test_build_failure_and_non_kind_registry_path(sandbox):
    result = sandbox.run("component", "install")
    assert result.returncode != 0 and "--push" in result.stderr
    result = sandbox.run("component", "install", "--push", "--image-repo", "registry.example/dg", BUILD_FAILS="1")
    assert result.returncode != 0 and not mutations(sandbox)
    sandbox.install("--image-repo", "registry.example/dg")
    image = sandbox.state()["Deployment/data-governance/data-governance-receiver"]["spec"]["template"]["spec"]["containers"][0]["image"]
    assert image == "registry.example/dg/receiver:latest"


def test_registry_build_push_reinstall_refreshes_application_and_migration_tags(sandbox, tmp_path):
    push_log = tmp_path / "pushes"
    tool = sandbox.tool("podman", r'''
if [[ "$1" == --version ]]; then echo podman; fi
if [[ "$1" == push ]]; then printf '%s\n' "$2" >> "$PUSH_LOG"; fi
exit 0
''')
    options = ("--push", "--image-repo", "registry.example/dg", "--container-tool", tool)
    first = sandbox.run("component", "install", *options, PUSH_LOG=str(push_log))
    assert first.returncode == 0, first.stdout + first.stderr
    initial = sandbox.state()
    repeated = sandbox.run("component", "reinstall", *options, PUSH_LOG=str(push_log))
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    state = sandbox.state()
    for key, obj in state.items():
        if obj["kind"] not in {"Deployment", "StatefulSet"}:
            continue
        pod = obj["spec"]["template"]["spec"]
        old = initial[key]["spec"]["template"]["spec"]
        for field in ("containers", "initContainers"):
            assert [c["image"] for c in pod.get(field, [])] == [c["image"] for c in old.get(field, [])]
            assert all(c["imagePullPolicy"] == "Always" for c in pod.get(field, []))
    assert push_log.read_text().splitlines() == [
        f"registry.example/dg/{role}:latest" for _ in range(2) for role in ("receiver", "ui", "classification")]
    assert state["Secret/data-governance/data-governance-postgres"] == initial["Secret/data-governance/data-governance-postgres"]


def shared_platform(sandbox):
    state = sandbox.state()
    config = {"receivers": {"otlp": {}}, "processors": {"batch": {}},
              "exporters": {"debug": {}},
              "service": {"pipelines": {"traces/default": {
                  "receivers": ["otlp"], "processors": ["batch"], "exporters": ["debug"]}}}}
    state["ConfigMap/rossoctl-system/otel-collector-config"] = {
        "apiVersion": "v1", "kind": "ConfigMap",
        "metadata": {"name": "otel-collector-config", "namespace": "rossoctl-system", "labels": {"owner": "platform"}},
        "data": {"base.yaml": yaml.safe_dump(config)}}
    state["Gateway/rossoctl-system/http"] = {"apiVersion": "gateway.networking.k8s.io/v1",
        "kind": "Gateway", "metadata": {"name": "http", "namespace": "rossoctl-system"}}
    state["Deployment/rossoctl-system/otel-collector"] = {"apiVersion": "apps/v1", "kind": "Deployment",
        "metadata": {"name": "otel-collector", "namespace": "rossoctl-system", "generation": 1},
        "spec": {"replicas": 1}, "status": {"readyReplicas": 1, "observedGeneration": 1}}
    sandbox.write(state)
    return config


def test_standalone_never_touches_platform_even_when_present(sandbox):
    shared_platform(sandbox)
    original = sandbox.state()["ConfigMap/rossoctl-system/otel-collector-config"]
    sandbox.install()
    assert sandbox.state()["ConfigMap/rossoctl-system/otel-collector-config"] == original
    assert sandbox.run("component", "uninstall").returncode == 0
    assert sandbox.state()["ConfigMap/rossoctl-system/otel-collector-config"] == original
    assert "Gateway/rossoctl-system/http" in sandbox.state()


def test_rossoctl_custom_namespace_route_tee_lifecycle_preserves_other_pipelines(sandbox):
    original = shared_platform(sandbox)
    options = ("--for-rossoctl", "--namespace", "dg-platform", "--ui-port", "8081")
    sandbox.install(*options)
    state = sandbox.state()
    assert not any(key.startswith("Deployment/dg-platform/dg-otel") for key in state)
    route = state["HTTPRoute/rossoctl-system/dg-ui-dg-platform"]
    assert route["spec"]["rules"][0]["backendRefs"][0]["namespace"] == "dg-platform"
    collector = yaml.safe_load(state["ConfigMap/rossoctl-system/otel-collector-config"]["data"]["base.yaml"])
    assert collector["service"]["pipelines"]["traces/default"] == original["service"]["pipelines"]["traces/default"]
    assert collector["exporters"]["otlp/data_governance-dg-platform"]["endpoint"] == "data-governance-receiver.dg-platform.svc.cluster.local:4317"
    sandbox.install(*options)
    result = sandbox.run("component", "status", "--for-rossoctl", "--namespace", "dg-platform")
    assert result.returncode == 0 and "tee: wired" in result.stdout
    result = sandbox.run("component", "uninstall", "--for-rossoctl", "--namespace", "dg-platform")
    assert result.returncode == 0, result.stderr
    collector = yaml.safe_load(sandbox.state()["ConfigMap/rossoctl-system/otel-collector-config"]["data"]["base.yaml"])
    assert collector == original
    assert "Gateway/rossoctl-system/http" in sandbox.state()


def test_rossoctl_rerun_checks_unchanged_shared_collector_readiness(sandbox):
    shared_platform(sandbox)
    options = ("--for-rossoctl", "--namespace", "dg-platform", "--ui-port", "8081")
    sandbox.install(*options)
    result = sandbox.run("component", "install", "--no-build", *options, FAIL_ROLLOUT="otel-collector")
    assert result.returncode != 0 and "component install: done." not in result.stdout
    assert record(sandbox, "dg-platform")["state"] == "failed"
    sandbox.install(*options)
    state = sandbox.state()
    state["Deployment/rossoctl-system/otel-collector"]["status"]["readyReplicas"] = 0
    sandbox.write(state)
    result = sandbox.run("component", "status", "--for-rossoctl", "--namespace", "dg-platform")
    assert result.returncode != 0 and "shared collector rossoctl-system/otel-collector: NOT ready" in result.stdout


def test_shared_target_changes_require_detach_before_any_lifecycle_mutation(sandbox):
    shared_platform(sandbox)
    options = ("--for-rossoctl", "--namespace", "dg-platform", "--ui-port", "8081")
    sandbox.install(*options)
    original = sandbox.state()
    before = len(mutations(sandbox))
    for action in ("install", "reinstall", "status", "uninstall"):
        for option in ("--collector-namespace", "--collector-configmap", "--collector-deployment",
                       "--gateway-namespace", "--gateway-name"):
            result = sandbox.run("component", action, *options, option, "new-target")
            assert result.returncode != 0, result.stdout
            assert "--keep-data" in result.stderr and option in result.stderr
            assert len(mutations(sandbox)) == before
            assert sandbox.state() == original


def test_retained_rossoctl_install_can_relocate_without_leaving_old_integration(sandbox):
    original = shared_platform(sandbox)
    options = ("--for-rossoctl", "--namespace", "dg-platform", "--ui-port", "8081")
    sandbox.install(*options)
    pvc = sandbox.state()["PersistentVolumeClaim/dg-platform/data-data-governance-postgres-0"]
    credentials = sandbox.state()["Secret/dg-platform/data-governance-postgres"]
    removed = sandbox.run("component", "uninstall", *options, "--keep-data")
    assert removed.returncode == 0, removed.stderr
    state = sandbox.state()
    for kind, old_name, new_name in (("ConfigMap", "otel-collector-config", "new-config"),
                                    ("Deployment", "otel-collector", "new-collector"),
                                    ("Gateway", "http", "new-gateway")):
        obj = copy.deepcopy(state[f"{kind}/rossoctl-system/{old_name}"])
        obj["metadata"].update(namespace="new-platform", name=new_name)
        state[f"{kind}/new-platform/{new_name}"] = obj
    sandbox.write(state)
    sandbox.install(*options, "--collector-namespace", "new-platform", "--collector-configmap", "new-config",
                    "--collector-deployment", "new-collector", "--gateway-namespace", "new-platform",
                    "--gateway-name", "new-gateway")
    state = sandbox.state()
    assert "HTTPRoute/rossoctl-system/dg-ui-dg-platform" not in state
    assert "HTTPRoute/new-platform/dg-ui-dg-platform" in state
    assert state["PersistentVolumeClaim/dg-platform/data-data-governance-postgres-0"] == pvc
    assert state["Secret/dg-platform/data-governance-postgres"] == credentials
    assert yaml.safe_load(state["ConfigMap/rossoctl-system/otel-collector-config"]["data"]["base.yaml"]) == original
    result = sandbox.run("component", "uninstall", *options)
    assert result.returncode == 0, result.stdout + result.stderr
    state = sandbox.state()
    assert not any(key.startswith("HTTPRoute/") for key in state)
    for namespace, name in (("rossoctl-system", "otel-collector-config"), ("new-platform", "new-config")):
        assert yaml.safe_load(state[f"ConfigMap/{namespace}/{name}"]["data"]["base.yaml"]) == original


def test_retained_pvc_settings_must_match_before_reinstall(sandbox):
    sandbox.install()
    result = sandbox.run("component", "uninstall", "--keep-data")
    assert result.returncode == 0, result.stderr
    original = sandbox.state()
    original["StorageClass//premium"] = {"apiVersion": "storage.k8s.io/v1", "kind": "StorageClass",
                                        "metadata": {"name": "premium"}}
    sandbox.write(original)
    before = len(mutations(sandbox))
    for options in (("--storage-size", "20Gi"), ("--storage-class", "premium"),
                    ("--storage-class", "premium", "--storage-size", "20Gi")):
        result = sandbox.run("component", "install", "--no-build", *options)
        assert result.returncode != 0 and "retained Postgres PVC" in result.stderr
        assert sandbox.state() == original
        assert len(mutations(sandbox)) == before
    sandbox.install()
    assert sandbox.state()["PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"] == original["PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"]


def test_retained_install_uses_an_operator_expanded_pvc_without_claiming_to_expand_it(sandbox):
    sandbox.install()
    assert sandbox.run("component", "uninstall", "--keep-data").returncode == 0
    state = sandbox.state()
    state["PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"]["spec"]["resources"]["requests"]["storage"] = "20Gi"
    sandbox.write(state)
    sandbox.install("--storage-size", "20Gi")
    assert record(sandbox)["settings"]["storage_size"] == "20Gi"


def test_kubernetes_quantity_canonicalization_survives_reinstall_and_retention(sandbox):
    sandbox.install("--storage-size", "10240Mi")
    state = sandbox.state()
    pvc = "PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"
    state[pvc]["spec"]["resources"]["requests"]["storage"] = "10Gi"
    state["StatefulSet/data-governance/data-governance-postgres"]["spec"]["volumeClaimTemplates"][0]["spec"]["resources"]["requests"]["storage"] = "10Gi"
    sandbox.write(state)
    repeated = sandbox.run("component", "reinstall", "--no-build")
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    assert record(sandbox)["settings"]["storage_size"] == "10240Mi"
    assert sandbox.run("component", "uninstall", "--keep-data").returncode == 0
    sandbox.install("--storage-size", "10Gi")
    assert sandbox.state()[pvc] == state[pvc]
    assert sandbox.state()["Secret/data-governance/data-governance-postgres"] == state["Secret/data-governance/data-governance-postgres"]


def test_retained_status_checks_pvc_and_credentials_without_mutation(sandbox):
    sandbox.install()
    assert sandbox.run("component", "uninstall", "--keep-data").returncode == 0
    original = sandbox.state()
    assert sandbox.run("component", "status").returncode == 0
    before = len(mutations(sandbox))
    pvc_key = "PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"
    for missing in (pvc_key, "Secret/data-governance/data-governance-postgres", "Secret/data-governance/dg-verdict-secret"):
        state = copy.deepcopy(original)
        state.pop(missing)
        sandbox.write(state)
        result = sandbox.run("component", "status")
        assert result.returncode != 0 and "PVC and credentials retained" not in result.stdout
        assert len(mutations(sandbox)) == before
        reinstall = sandbox.run("component", "install", "--no-build")
        assert reinstall.returncode != 0 and "restore the missing resources" in reinstall.stderr
        assert sandbox.state() == state
        assert len(mutations(sandbox)) == before
    state = copy.deepcopy(original)
    state[pvc_key]["status"]["phase"] = "Pending"
    sandbox.write(state)
    assert sandbox.run("component", "status").returncode != 0
    state = copy.deepcopy(original)
    state["Secret/data-governance/dg-verdict-secret"]["data"]["secret"] = ""
    sandbox.write(state)
    assert sandbox.run("component", "status").returncode != 0
    assert len(mutations(sandbox)) == before


def test_status_reports_stopped_otlp_forward(sandbox, tmp_path):
    sandbox.install()
    state = json.loads(next((tmp_path / "forwards").glob("*.json")).read_text())
    collector = next(entry for entry in state["forwards"] if "service/dg-otel-collector" in entry["command"])
    os.kill(collector["pid"], signal.SIGTERM)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "local otlp forward is stopped or unavailable" in result.stdout


def fake_kind(sandbox):
    sandbox.tool("kind", r'''
case "$1 $2" in
  "version "*) echo 'kind v0.33.0' ;;
  "get kubeconfig") echo '{"clusters":[{"cluster":{"server":"https://127.0.0.1:65432"}}]}' ;;
  "get nodes") echo 'unit-control-plane' ;;
  "load docker-image") printf '%s\n' "$3" >> "$IMAGE_LOAD_LOG" ;;
esac
''')
    return sandbox.tool("podman", r'''
case "$1 $2" in
  "--version "*) echo podman ;;
  "inspect unit-control-plane") echo '[{"Config":{"Labels":{"io.x-k8s.kind.cluster":"unit"}}}]' ;;
  "image inspect") printf '%064d\n' 0 ;;
  "exec unit-control-plane")
    if [[ "${MISMATCH_IMAGE:-0}" == 1 ]]; then
      echo '{"status":{"id":"sha256:bad"}}'
    else
      printf '{"status":{"id":"sha256:%064d"}}\n' 0
    fi ;;
esac
''')


def test_kind_individual_imports_verify_every_node_identity(sandbox, tmp_path):
    tool = fake_kind(sandbox)
    log = tmp_path / "imports"
    sandbox.install("--context", "kind-unit", "--container-tool", tool, IMAGE_LOAD_LOG=str(log))
    refs = log.read_text().splitlines()
    assert len(refs) == len(set(refs)) == 6
    assert "docker.io/openpolicyagent/opa:1.19.0" in refs
    assert "docker.io/library/postgres:16-alpine" in refs
    for obj in sandbox.state().values():
        if obj["kind"] in {"Deployment", "StatefulSet"}:
            pod = obj["spec"]["template"]["spec"]
            assert all(c["imagePullPolicy"] == "IfNotPresent"
                       for c in pod.get("containers", []) + pod.get("initContainers", []))


@pytest.mark.parametrize("overrides,options", [
    ({"MISMATCH_IMAGE": "1"}, ()),
    ({"KIND_EXPERIMENTAL_PROVIDER": "docker"}, ()),
    ({}, ("--kind-cluster", "another")),
])
def test_kind_target_provider_and_identity_errors_never_apply(sandbox, tmp_path, overrides, options):
    tool = fake_kind(sandbox)
    result = sandbox.run("component", "install", "--no-build", "--context", "kind-unit",
                         "--container-tool", tool, *options, IMAGE_LOAD_LOG=str(tmp_path / "imports"), **overrides)
    assert result.returncode != 0 and not mutations(sandbox)


def test_explicit_incompatible_kind_fails_before_build(sandbox):
    tool = fake_kind(sandbox)
    old = sandbox.tool("old-kind", "echo 'kind v0.27.0'\n")
    result = sandbox.run("component", "install", "--context", "kind-unit", "--container-tool", tool, DG_KIND_BIN=old)
    assert result.returncode != 0 and "v0.33.0" in result.stderr and not mutations(sandbox)


def test_legacy_adoption_retains_unlabelled_credentials_pvc_and_claim_template(sandbox):
    sandbox.install()
    state = sandbox.state()
    state.pop("ConfigMap/data-governance/dg-installation")
    for obj in state.values():
        obj.get("metadata", {}).get("labels", {}).pop("data-governance.io/installation", None)
    pvc = state["PersistentVolumeClaim/data-governance/data-data-governance-postgres-0"]
    pvc["metadata"]["labels"] = {}
    state["Secret/data-governance/dg-verdict-secret"]["metadata"]["labels"] = {}
    state["ConfigMap/data-governance/opa-policy"]["metadata"]["labels"] = {}
    claim = state["StatefulSet/data-governance/data-governance-postgres"]["spec"]["volumeClaimTemplates"]
    claim[0]["metadata"]["labels"] = {}
    claim[0]["spec"].pop("storageClassName")
    credentials = state["Secret/data-governance/data-governance-postgres"]["data"]
    sandbox.write(state)
    sandbox.install("--adopt-existing")
    assert sandbox.state()["Secret/data-governance/data-governance-postgres"]["data"] == credentials
    assert sandbox.state()["StatefulSet/data-governance/data-governance-postgres"]["spec"]["volumeClaimTemplates"] == claim


def test_retained_pvc_without_credentials_fails_before_any_rotation(sandbox):
    sandbox.install()
    state = sandbox.state()
    state.pop("Secret/data-governance/data-governance-postgres")
    sandbox.write(state)
    before = len(mutations(sandbox))
    result = sandbox.run("component", "install", "--no-build")
    assert result.returncode != 0 and "original Secret" in result.stderr
    assert len(mutations(sandbox)) == before


def test_new_required_deployment_is_waited_without_a_hardcoded_list(sandbox, tmp_path):
    manifest_dir = tmp_path / "manifests"
    shutil.copytree(ROOT / "deploy/k8s", manifest_dir)
    extra = next(doc for doc in yaml.safe_load_all((manifest_dir / "95-opa.yaml").read_text()) if doc["kind"] == "Deployment")
    extra["metadata"]["name"] = "required-extra"
    extra["spec"]["selector"]["matchLabels"] = {"app.kubernetes.io/name": "required-extra"}
    extra["spec"]["template"]["metadata"]["labels"] = {"app.kubernetes.io/name": "required-extra"}
    (manifest_dir / "99-extra.yaml").write_text(yaml.safe_dump(extra))
    result = sandbox.run("component", "install", "--no-build", DG_K8S_DIR=str(manifest_dir), FAIL_ROLLOUT="required-extra")
    assert result.returncode != 0 and "component install: done." not in result.stdout
    assert record(sandbox)["state"] == "failed"


def test_policy_helper_refresh_preserves_ownership_and_custom_namespace(sandbox):
    sandbox.install("--namespace", "policy-test")
    state = sandbox.state()
    original = state["ConfigMap/policy-test/opa-policy"]
    original["metadata"]["annotations"] = {"external-owner": "preserve"}
    original["data"]["external-key"] = "preserve"
    sandbox.write(state)
    helper = ROOT / "deploy/create-opa-configmap.sh"
    result = sandbox.run_helper(helper, "--namespace", "policy-test")
    assert result.returncode == 0, result.stdout + result.stderr
    current = sandbox.state()["ConfigMap/policy-test/opa-policy"]
    assert current["metadata"]["labels"] == original["metadata"]["labels"]
    assert current["metadata"]["annotations"] == original["metadata"]["annotations"]
    assert current["data"]["data_governance.rego"].strip() == original["data"]["data_governance.rego"].strip()
    assert current["data"]["rules_source.json"] == original["data"]["rules_source.json"]
    assert current["data"]["external-key"] == "preserve"


def test_policy_helper_compiles_and_publishes_one_read_of_the_catalogue(sandbox, tmp_path):
    """#433 review 2, gap 1: the helper reads the operator's catalogue once. The file is swapped for another valid
    catalogue right after the compile, and the ConfigMap's rules_source.json still compiles to its bundled module."""
    from sentry.data_rules.rego import compile_policy

    shipped = Path(subprocess.run([sys.executable, "-c", "from importlib import resources; "
                                   "print(resources.files('sentry.data') / 'rules_source.json')"],
                                  text=True, capture_output=True, check=True).stdout.strip())
    first, second = tmp_path / "operator.json", tmp_path / "second.json"
    catalogue = json.loads(shipped.read_text())
    catalogue["rules"][0]["rule_decision"]["explanation"] = "The operator's first catalogue."
    first.write_text(json.dumps(catalogue))
    catalogue["rules"][0]["rule_decision"]["explanation"] = "A second catalogue, swapped in after the compile."
    second.write_text(json.dumps(catalogue))
    python = sandbox.tool("swapping-python", f'"{sys.executable}" "$@"; status=$?\n'
                          'if [[ "$*" == *compile_bundle* ]]; then cp "$SWAP_WITH" "$SWAP_TARGET"; fi\nexit $status\n')
    result = sandbox.run_helper(ROOT / "deploy/create-opa-configmap.sh", str(first), PYTHON=python,
                                SWAP_WITH=str(second), SWAP_TARGET=str(first))
    assert result.returncode == 0, result.stdout + result.stderr
    assert first.read_text() == second.read_text()  # the swap happened
    data = sandbox.state()["ConfigMap/data-governance/opa-policy"]["data"]
    assert "first catalogue" in data["rules_source.json"]
    assert compile_policy(json.loads(data["rules_source.json"]), validate=True).strip() == data["data_governance.rego"].strip()


def test_status_rejects_zero_required_replicas_and_policy_catalog_drift(sandbox):
    sandbox.install()
    state = sandbox.state()
    state["Deployment/data-governance/data-governance-classification"]["spec"]["replicas"] = 0
    state["Deployment/data-governance/data-governance-classification"]["status"]["readyReplicas"] = 0
    sandbox.write(state)
    assert sandbox.run("component", "status").returncode != 0
    state["Deployment/data-governance/data-governance-classification"]["spec"]["replicas"] = 1
    state["Deployment/data-governance/data-governance-classification"]["status"]["readyReplicas"] = 1
    state["ConfigMap/data-governance/opa-policy"]["data"]["rules_source.json"] = "{}"
    sandbox.write(state)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "drift or mismatch" in result.stdout
