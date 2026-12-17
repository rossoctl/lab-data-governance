"""component status picks its OPA probe from the INSTALLED written-policies mode (the live
``dg-risk-settings`` the API reads), never from the manifests rendered for the status run
(#420 review 3, 7), and from the mode the RUNNING API pod loaded: a ConfigMap edit not yet
restarted into the pod is reported as a pending restart (#420 review 4, 4). Drives the real dg.sh against the process-boundary fake kubectl; binds
127.0.0.1 on free ports, so it runs on macOS too."""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy/dg.sh"
SETTINGS = "ConfigMap/data-governance/dg-risk-settings"


def _free_ports(count: int) -> list[int]:
    socks = [socket.socket() for _ in range(count)]
    try:
        for sock in socks:
            sock.bind(("127.0.0.1", 0))
        return [sock.getsockname()[1] for sock in socks]
    finally:
        for sock in socks:
            sock.close()


def _overlay(tmp_path: Path, mode: str) -> Path:
    """A copy of the shipped manifests with dg-risk-settings' RISK_WRITTEN_POLICIES set to *mode*."""
    target = tmp_path / f"k8s-{mode}"
    shutil.copytree(ROOT / "deploy/k8s", target, ignore=shutil.ignore_patterns("written-policies", "README.md"))
    path = target / "38-risk-settings.yaml"
    settings = yaml.safe_load(path.read_text())
    settings["data"]["RISK_WRITTEN_POLICIES"] = mode
    path.write_text(yaml.safe_dump(settings))
    return target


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
    ui, grpc, http = _free_ports(3)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DG_", "KIND_", "COLLECTOR_", "IMAGE_"))}
    env |= {"PATH": f"{binary}:{os.environ['PATH']}", "KUBE_STATE": str(state_path), "KUBECTL_LOG": str(log),
            "DG_INSTALLER_PYTHON": sys.executable, "DG_STATE_DIR": str(tmp_path / "forwards"),
            "DG_BIND_ADDRESS": "127.0.0.1", "DG_UI_PORT": str(ui),
            "DG_OTLP_GRPC_PORT": str(grpc), "DG_OTLP_HTTP_PORT": str(http)}

    class Fixture:
        # The fake kubectl's call log, one JSON object per call.
        call_log = log

        def run(self, *args, **overrides):
            return subprocess.run(["bash", str(SCRIPT), *args], env=env | overrides,
                                  text=True, capture_output=True, timeout=60)

        def kubectl(self, *args):
            subprocess.run([str(kubectl), *args], env=env, check=True, capture_output=True, timeout=60)

        def state(self):
            return json.loads(state_path.read_text())

        def write(self, state):
            state_path.write_text(json.dumps(state))

        def probes(self):
            calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            # The OPA probes; the read of a running pod's mode (exec pod/...) is not.
            return [c["args"][1] for c in calls if c["args"][0] == "exec" and c["args"][1].startswith("deployment/")]

        def mode_reads(self):
            calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
            return [c["args"][1] for c in calls if c["args"][0] == "exec" and c["args"][1].startswith("pod/")]

    yield Fixture()
    for path in (tmp_path / "forwards").glob("*.json"):
        for entry in json.loads(path.read_text()).get("forwards", []):
            try:
                os.kill(entry["pid"], signal.SIGTERM)
            except ProcessLookupError:
                pass


def _install(sandbox, **env):
    result = sandbox.run("component", "install", "--no-build", **env)
    assert result.returncode == 0, result.stdout + result.stderr
    return result


def test_installed_on_status_with_stock_manifests_uses_the_written_policy_probe(sandbox, tmp_path):
    _install(sandbox, DG_K8S_DIR=str(_overlay(tmp_path, "on")))
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on"
    before = len(sandbox.probes())
    result = sandbox.run("component", "status")  # stock manifests: RISK_WRITTEN_POLICIES "off"
    assert result.returncode == 0, result.stdout + result.stderr
    assert "stored policy" in result.stdout and "drift" not in result.stdout
    assert sandbox.probes()[before:] == ["deployment/data-governance-ui"]


def test_installed_off_status_with_an_overlay_uses_the_shipped_probe(sandbox, tmp_path):
    _install(sandbox)
    before = len(sandbox.probes())
    result = sandbox.run("component", "status", DG_K8S_DIR=str(_overlay(tmp_path, "on")))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "compiled policy and decision endpoint verified" in result.stdout
    assert sandbox.probes()[before:] == ["deployment/data-governance-leg-ready"]


@pytest.mark.parametrize("damage", ["configmap", "key"])
def test_unreadable_installed_mode_fails_status_clearly(sandbox, damage):
    _install(sandbox)
    state = sandbox.state()
    if damage == "configmap":
        # Only the probe's read loses it: keep the inventory check passing by
        # pointing the live API at a ConfigMap that does not exist.
        api = state["Deployment/data-governance/data-governance-ui"]
        for container in api["spec"]["template"]["spec"]["containers"]:
            for env in container.get("env", []):
                if env["name"] == "RISK_WRITTEN_POLICIES":
                    env["valueFrom"]["configMapKeyRef"]["name"] = "gone"
    else:
        del state[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"]
    sandbox.write(state)
    before = len(sandbox.probes())
    result = sandbox.run("component", "status")
    assert result.returncode != 0
    assert "cannot read the installed written-policies mode" in result.stdout
    assert sandbox.probes()[before:] == [], "no probe is guessed"


def _edit_settings(sandbox, mode):
    """``kubectl edit`` of dg-risk-settings: the ConfigMap changes, the running pods keep what they loaded."""
    state = sandbox.state()
    state[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] = mode
    sandbox.write(state)


CONSUMERS = ("data-governance-ui", "data-governance-leg-ready", "data-governance-risk-alerts")


def _restart(sandbox, *names):
    sandbox.kubectl("-n", "data-governance", "rollout", "restart", *(f"deployment/{n}" for n in names))


def _printed_steps(stdout: str) -> list[str]:
    return [line.strip() for line in stdout.splitlines() if line.startswith("      ")]


@pytest.mark.parametrize("installed, edited, probe", [
    ("off", "on", "deployment/data-governance-leg-ready"),
    ("on", "off", "deployment/data-governance-ui"),
])
def test_a_configmap_edit_is_pending_until_all_three_consumers_and_opa_follow(sandbox, tmp_path, installed, edited,
                                                                              probe):
    """#420 review 4, 4: Kubernetes snapshots a pod's environment when it creates it. After the ConfigMap edit and
    before the restart, status probes OPA by the mode the running API loaded, and says the restart is pending.
    #420 review 5, 3: the engine and the alerts processor load the switch too, so restarting the API alone leaves
    it pending, naming the two. #420 review 5, 10: OPA is still rendered for the old mode, so the steps printed are
    the installer re-run for the edited mode, in the selected namespace; following them completes the switch."""
    _install(sandbox, **({"DG_K8S_DIR": str(_overlay(tmp_path, "on"))} if installed == "on" else {}))
    _edit_settings(sandbox, edited)
    before = len(sandbox.probes())
    result = sandbox.run("component", "status")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "restart pending" in result.stdout, result.stdout
    assert f"data-governance-ui loaded {installed}" in result.stdout
    assert f"OPA is rendered for {installed}" in result.stdout
    assert "verified" in result.stdout, "the probe follows the running API, so it passes"
    assert sandbox.probes()[before:] == [probe]
    assert {p.removeprefix("pod/") for p in sandbox.mode_reads()} == {f"{n}-pod" for n in CONSUMERS}
    steps = _printed_steps(result.stdout)
    assert steps == [f"./deploy/dg.sh component reinstall --namespace data-governance --context test-registry "
                     f"--no-build --written-policies {edited}"], steps
    if edited == "on":
        assert "stop loading /policies" in result.stdout and "admit the API" in result.stdout
    else:
        assert "load /policies again" in result.stdout and "in memory" in result.stdout

    # Restarting the API alone: the engine and the alerts processor still run the old mode.
    _restart(sandbox, "data-governance-ui")
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "restart pending" in result.stdout, result.stdout
    assert f"data-governance-ui loaded {edited}" in result.stdout
    assert f"data-governance-leg-ready loaded {installed}" in result.stdout
    assert f"data-governance-risk-alerts loaded {installed}" in result.stdout

    # The printed step: the installer runs again for the edited mode (#433 review 2, 8).
    done = sandbox.run("component", "reinstall", "--no-build", "--written-policies", edited)
    assert done.returncode == 0, done.stdout + done.stderr
    result = sandbox.run("component", "status")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "restart pending" not in result.stdout and f"written policies: {edited}" in result.stdout
    assert sandbox.probes()[-1] == ("deployment/data-governance-ui" if edited == "on"
                                    else "deployment/data-governance-leg-ready")


@pytest.mark.parametrize("mode", ["on", "off"])
def test_a_consumer_left_on_the_old_mode_is_named_with_its_restart(sandbox, tmp_path, mode):
    """#420 review 5, 3 and 10: OPA rendered for the ConfigMap's mode, the API restarted into it, the engine not:
    status names the engine's restart, in the selected namespace (and OPA's when switching off, which keeps the
    pushed written policy in memory). Running it completes the switch."""
    _install(sandbox, **({"DG_K8S_DIR": str(_overlay(tmp_path, "on"))} if mode == "on" else {}))
    state = sandbox.state()
    state["Pod/data-governance/data-governance-leg-ready-pod"]["fakeEnv"]["RISK_WRITTEN_POLICIES"] = (
        "off" if mode == "on" else "on")
    sandbox.write(state)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "restart pending" in result.stdout, result.stdout
    restart = "deployment/data-governance-leg-ready" + ("" if mode == "on" else " deployment/opa")
    # #433 review 2, 9: in the context status read, as the catalogue's publication is.
    assert _printed_steps(result.stdout) == [
        f"kubectl --context test-registry -n data-governance rollout restart {restart}"], result.stdout
    _restart(sandbox, "data-governance-leg-ready")
    result = sandbox.run("component", "status")
    assert result.returncode == 0 and f"written policies: {mode}" in result.stdout, result.stdout + result.stderr


def test_a_switch_value_with_a_trailing_newline_is_read_as_the_api_reads_it(sandbox, tmp_path):
    """#420 review 5, 5: a YAML block scalar can leave "on\\n". The API's check is exact (``== "on"``), so the API
    runs written policies off; status reads the pods by the same check, so it agrees with them, and with the
    ConfigMap read the same way: off, probed as off, nothing pending."""
    overlay = _overlay(tmp_path, "on")
    path = overlay / "38-risk-settings.yaml"
    settings = yaml.safe_load(path.read_text())
    settings["data"]["RISK_WRITTEN_POLICIES"] = "on\n"
    path.write_text(yaml.safe_dump(settings))
    _install(sandbox, DG_K8S_DIR=str(overlay))
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on\n"
    result = sandbox.run("component", "status", DG_K8S_DIR=str(overlay))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "written policies: off" in result.stdout and "restart pending" not in result.stdout
    assert sandbox.probes()[-1] == "deployment/data-governance-leg-ready"


def test_a_rollout_with_ready_pods_of_two_modes_fails_status_clearly(sandbox):
    _install(sandbox)
    state = sandbox.state()
    pod = json.loads(json.dumps(state["Pod/data-governance/data-governance-ui-pod"]))
    pod["metadata"]["name"] = "data-governance-ui-new"
    pod["fakeEnv"]["RISK_WRITTEN_POLICIES"] = "on"
    state["Pod/data-governance/data-governance-ui-new"] = pod
    sandbox.write(state)
    before = len(sandbox.probes())
    result = sandbox.run("component", "status")
    assert result.returncode != 0
    assert "the ready pods of deployment/data-governance-ui disagree" in result.stdout, result.stdout
    assert sandbox.probes()[before:] == [], "no probe is guessed"


def test_no_ready_api_pod_fails_status_clearly(sandbox):
    _install(sandbox)
    state = sandbox.state()
    state["Pod/data-governance/data-governance-ui-pod"]["status"]["conditions"] = [{"type": "Ready", "status": "False"}]
    sandbox.write(state)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "no ready pod of deployment/data-governance-ui" in result.stdout, result.stdout


def test_the_mode_steps_are_printed_when_the_opa_probe_fails(sandbox, tmp_path):
    """#433 review, 4: the API restarted into written mode before OPA's ingress was updated, so its probe cannot
    reach OPA. Status still reports the mismatch OPA's configuration shows, and prints the installer steps, and
    fails."""
    _install(sandbox)
    _edit_settings(sandbox, "on")
    _restart(sandbox, *CONSUMERS)
    result = sandbox.run("component", "status", FAIL_POLICY="1")
    assert result.returncode != 0, result.stdout + result.stderr
    assert "OPA has no compiled policy or decision" in result.stdout + result.stderr, "the probe failed"
    assert "restart pending" in result.stdout and "OPA is rendered for off" in result.stdout, result.stdout
    steps = _printed_steps(result.stdout)
    assert steps == ["./deploy/dg.sh component reinstall --namespace data-governance --context test-registry "
                     "--no-build --written-policies on"], steps


EXTRA = "NetworkPolicy/data-governance/data-governance-opa-ingress-written-policies"
BASE = "NetworkPolicy/data-governance/data-governance-opa-ingress"


def _add_the_additive_grant(sandbox):
    """kubectl apply -f deploy/k8s/written-policies/opa-ingress-api.yaml."""
    (doc,) = [d for d in yaml.safe_load_all((ROOT / "deploy/k8s/written-policies/opa-ingress-api.yaml").read_text())
              if d]
    state = sandbox.state()
    state[EXTRA] = doc
    sandbox.write(state)


def _api_peers(policy):
    return [p for rule in policy["spec"].get("ingress", []) for p in rule.get("from", [])
            if (p.get("podSelector") or {}).get("matchLabels", {}).get("app.kubernetes.io/name") == "data-governance-ui"]


def test_an_on_mode_installation_admitting_the_api_by_the_additive_grant_is_in_force(sandbox, tmp_path):
    """#433 review, 9: the API is admitted to OPA by either supported configuration: the installer's
    data-governance-opa-ingress, or the additive data-governance-opa-ingress-written-policies. With the second only,
    status reports written policies on, nothing pending."""
    _install(sandbox, DG_K8S_DIR=str(_overlay(tmp_path, "on")))
    state = sandbox.state()
    assert _api_peers(state[BASE])
    for rule in state[BASE]["spec"]["ingress"]:
        rule["from"] = [p for p in rule.get("from", []) if p not in _api_peers(state[BASE])]
    assert not _api_peers(state[BASE])
    sandbox.write(state)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "OPA is rendered for neither mode" in result.stdout, "no grant: not in force"
    _add_the_additive_grant(sandbox)
    result = sandbox.run("component", "status")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "written policies: on" in result.stdout and "restart pending" not in result.stdout


def test_switching_off_names_the_additive_grant_left_behind(sandbox, tmp_path):
    """#433 review, 9: with written policies off and the additive grant left behind, the API is still admitted to
    OPA: status is not in force, and its steps delete that NetworkPolicy, which the installer never removes.
    Following them completes the switch."""
    _install(sandbox)
    _add_the_additive_grant(sandbox)
    result = sandbox.run("component", "status")
    assert result.returncode != 0 and "restart pending" in result.stdout, result.stdout
    assert "data-governance-opa-ingress-written-policies still admits the API" in result.stdout
    steps = _printed_steps(result.stdout)
    assert ("kubectl --context test-registry -n data-governance delete networkpolicy "
            "data-governance-opa-ingress-written-policies" in steps), steps
    sandbox.kubectl("-n", "data-governance", "delete", "networkpolicy", "data-governance-opa-ingress-written-policies")
    result = sandbox.run("component", "status")
    assert result.returncode == 0 and "written policies: off" in result.stdout, result.stdout + result.stderr


# --- a reinstall keeps the installed mode (#433 review 2, 8) ---------------------------------------------


def _opa_loads_disk(sandbox) -> bool:
    opa = sandbox.state()["Deployment/data-governance/opa"]
    return any((v.get("configMap") or {}).get("name") == "opa-policy"
               for v in opa["spec"]["template"]["spec"].get("volumes", []))


def test_the_documented_catalogue_only_reinstall_keeps_written_policies_on(sandbox, tmp_path):
    """Written policies on through a manifest overlay (DG_K8S_DIR): the guide's catalogue-only command, which names
    neither the overlay nor the mode, keeps them on: the installer reuses the overlay it recorded."""
    _install(sandbox, DG_K8S_DIR=str(_overlay(tmp_path, "on")))
    catalogue = tmp_path / "catalogue.json"
    from importlib import resources
    catalogue.write_text((resources.files("sentry.data") / "rules_source.json").read_text())
    result = sandbox.run("component", "reinstall", "--namespace", "data-governance", "--no-build",
                         "--rules-source", str(catalogue))
    assert result.returncode == 0, result.stdout + result.stderr
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on"
    assert not _opa_loads_disk(sandbox)
    status = sandbox.run("component", "status")
    assert status.returncode == 0 and "written policies: on" in status.stdout, status.stdout + status.stderr


def test_a_reinstall_that_would_change_the_mode_is_refused_without_the_flag(sandbox):
    """Written policies switched on in the live dg-risk-settings, the manifests stock (off): a reinstall without
    --written-policies is refused before any change, naming both modes and the flag; with the flag it switches,
    and records it, so a later plain reinstall keeps it."""
    _install(sandbox)
    _edit_settings(sandbox, "on")
    _restart(sandbox, *CONSUMERS)
    before = sandbox.state()
    result = sandbox.run("component", "reinstall", "--no-build")
    assert result.returncode != 0
    said = result.stdout + result.stderr
    assert "this reinstall would turn written policies off: the installation runs them on" in said, said
    assert "--written-policies on to keep the installed mode" in said, said
    assert sandbox.state() == before, "refused before any change"
    assert sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on").returncode == 0
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on" and not _opa_loads_disk(sandbox)
    again = sandbox.run("component", "reinstall", "--no-build")
    assert again.returncode == 0, again.stdout + again.stderr
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on" and not _opa_loads_disk(sandbox)


def test_a_catalogue_only_reinstall_during_a_pending_transition_is_refused(sandbox):
    """#433 review 3, P1 2: the consumers run on, dg-risk-settings was edited to off and not yet restarted, and the
    stock manifests render off. The ConfigMap and the manifests agree, but the reinstall would restart the running
    consumers into off: it is refused before any change, naming the transition; an explicit mode proceeds."""
    _install(sandbox)
    _edit_settings(sandbox, "on")
    _restart(sandbox, *CONSUMERS)
    _edit_settings(sandbox, "off")
    before = sandbox.state()
    result = sandbox.run("component", "reinstall", "--no-build")
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert "a written-policies transition is in progress: dg-risk-settings says RISK_WRITTEN_POLICIES=off" in said
    assert "data-governance-ui loaded on" in said and "--written-policies on|off" in said, said
    assert sandbox.state() == before, "refused before any change"
    explicit = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "off")
    assert explicit.returncode == 0, explicit.stdout + explicit.stderr


def test_a_recorded_mode_that_overrides_the_overlay_is_warned_of(sandbox, tmp_path):
    """#433 review 2, gap 4: a reinstall applying the recorded --written-policies on over an overlay that says off
    warns, naming both values, which applies and how to follow the overlay; the behaviour is unchanged. An explicit
    flag, or a recorded mode equal to the overlay's, prints no such warning."""
    warning = "differs from the manifest overlay's RISK_WRITTEN_POLICIES"
    installed = sandbox.run("component", "install", "--no-build", "--written-policies", "on")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert warning not in installed.stdout + installed.stderr
    result = sandbox.run("component", "reinstall", "--no-build")
    assert result.returncode == 0, result.stdout + result.stderr
    said = result.stdout + result.stderr
    assert ("the installation's recorded --written-policies on differs from the manifest overlay's "
            "RISK_WRITTEN_POLICIES off") in said, said
    assert "the recorded on applies, so this reinstall installs written policies on" in said, said
    assert "To follow the overlay instead, pass --written-policies manifests" in said, said
    assert sandbox.state()[SETTINGS]["data"]["RISK_WRITTEN_POLICIES"] == "on"
    explicit = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on")
    assert explicit.returncode == 0 and warning not in explicit.stdout + explicit.stderr
    matching = sandbox.run("component", "reinstall", "--no-build", "--k8s-dir", str(_overlay(tmp_path, "on")))
    assert matching.returncode == 0, matching.stdout + matching.stderr
    assert warning not in matching.stdout + matching.stderr


def test_an_invalid_dg_written_policies_is_refused(sandbox):
    """#433 review 3, spec P2: DG_WRITTEN_POLICIES is held to --written-policies' values; a typo is refused before
    any change, never taken as an explicit mode (which the runtime would read as off)."""
    _install(sandbox)
    before = sandbox.state()
    result = sandbox.run("component", "reinstall", "--no-build", DG_WRITTEN_POLICIES="onn")
    assert result.returncode != 0
    assert "DG_WRITTEN_POLICIES='onn' is not a written-policies mode: use on, off, manifests" in result.stderr
    assert sandbox.state() == before


def test_status_reports_the_ui_check_even_when_the_opa_probe_fails(sandbox, tmp_path):
    """#433 review 3, P3: status's remaining checks report independently: the OPA probe failing (a transition, say)
    never hides the UI check's own failure."""
    _install(sandbox)
    for path in (tmp_path / "forwards").glob("*.json"):
        for entry in json.loads(path.read_text()).get("forwards", []):
            try:
                os.kill(entry["pid"], signal.SIGTERM)
            except ProcessLookupError:
                pass
    result = sandbox.run("component", "status", FAIL_POLICY="1")
    said = result.stdout + result.stderr
    assert result.returncode != 0
    assert "OPA has no compiled policy or decision" in said, said
    assert "forward is stopped or unavailable" in said, said
