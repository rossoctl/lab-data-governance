"""An upgrade whose manifests leave out an installed decision workload is refused (#433 review 5, 1).

The staged rollout drains the workloads the new render holds. One it leaves out (an overlay without
45-verdict.yaml, say) keeps its released replicas and Service: ``kubectl apply`` prunes nothing, and the saved
inventory would lose it. A released verdict replica answers a written mask raw, a released leg-ready pod writes
records with no rule origins. So before the API and OPA are applied, and before the inventory is replaced, every
decision writer or reader installed (live, or in the saved inventory) must be in the render or be gone, its
Deployment and pods. Drives the real dg.sh against the process-boundary fake kubectl."""
from __future__ import annotations

import importlib
import json
import re
import shutil
from pathlib import Path

import pytest
import yaml

from tests.deploy.test_component_status_policy_mode import sandbox  # noqa: F401 (the fixture)
from tests.deploy.test_component_upgrade_from_main import _as_released_main

ROOT = Path(__file__).resolve().parents[2]
NS = "data-governance"
API, OPA = "data-governance-ui", "opa"
RECORD = f"ConfigMap/{NS}/dg-installation"
MANIFEST = {"data-governance-verdict": "45-verdict.yaml", "data-governance-leg-ready": "85-leg-ready.yaml"}


def _overlay(tmp_path: Path, without: str) -> Path:
    target = tmp_path / "k8s-without"
    shutil.copytree(ROOT / "deploy/k8s", target, ignore=shutil.ignore_patterns("written-policies", "README.md"))
    (target / without).unlink()
    return target


def _calls(sandbox) -> list[dict]:
    return [json.loads(line) for line in sandbox.call_log.read_text().splitlines()]


def _released(sandbox):
    install = sandbox.run("component", "install", "--no-build")
    assert install.returncode == 0, install.stdout + install.stderr
    _as_released_main(sandbox)


def _reinstall(sandbox, tmp_path, name):
    start = len(_calls(sandbox))
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5",
                         "--k8s-dir", str(_overlay(tmp_path, MANIFEST[name])))
    return result, _calls(sandbox)[start:]


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_an_installed_decision_workload_left_out_of_the_render_is_refused(sandbox, tmp_path, name):
    _released(sandbox)
    before = sandbox.state()
    result, calls = _reinstall(sandbox, tmp_path, name)
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert f"deployment/{name}" in said and "include it in the manifests" in said and "kubectl" in said, said
    # Nothing applied: not the API or OPA, and not the inventory either, which still lists the workload.
    assert not [c for c in calls if c["args"][0] == "apply"], said
    after = sandbox.state()
    assert after[RECORD] == before[RECORD]
    inventory = json.loads(after[RECORD]["data"]["installation.json"])["inventory"]
    assert {"kind": "Deployment", "name": name} in [{"kind": i["kind"], "name": i["name"]} for i in inventory]
    assert after[f"Deployment/{NS}/{API}"] == before[f"Deployment/{NS}/{API}"]
    assert after[f"Deployment/{NS}/{OPA}"] == before[f"Deployment/{NS}/{OPA}"]


def _remove(sandbox, name, *, keep_pod=False):
    state = sandbox.state()
    for key in [k for k in state if k.startswith(f"ReplicaSet/{NS}/{name}-")] + [f"Deployment/{NS}/{name}"]:
        state.pop(key)
    if keep_pod:
        state[f"Pod/{NS}/{name}-pod"]["metadata"]["deletionTimestamp"] = "2026-12-20T00:00:00Z"
    else:
        state.pop(f"Pod/{NS}/{name}-pod")
    sandbox.write(state)


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_a_workload_gone_from_the_cluster_too_is_removed_and_the_upgrade_proceeds(sandbox, tmp_path, name):
    _released(sandbox)
    _remove(sandbox, name)
    result, _ = _reinstall(sandbox, tmp_path, name)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "stored policy" in result.stdout
    inventory = json.loads(sandbox.state()[RECORD]["data"]["installation.json"])["inventory"]
    assert name not in [item["name"] for item in inventory]


def test_a_pod_left_by_a_deleted_deployment_is_not_yet_removed(sandbox, tmp_path):
    name = "data-governance-verdict"
    _released(sandbox)
    _remove(sandbox, name, keep_pod=True)
    before = sandbox.state()[RECORD]
    result, calls = _reinstall(sandbox, tmp_path, name)
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert f"pod/{name}-pod" in said, said
    assert not [c for c in calls if c["args"][0] == "apply"], said
    assert sandbox.state()[RECORD] == before


def test_a_renamed_decision_workload_is_found_by_what_it_runs(sandbox, tmp_path):
    """An owned Deployment under another name (an earlier overlay's) that runs the verdict service counts too."""
    _released(sandbox)
    state = sandbox.state()
    renamed = json.loads(json.dumps(state[f"Deployment/{NS}/data-governance-verdict"]))
    renamed["metadata"]["name"] = "team-verdict"
    state[f"Deployment/{NS}/team-verdict"] = renamed
    sandbox.write(state)
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5")
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert "deployment/team-verdict" in said, said


def test_the_decision_workloads_are_the_stock_deployments_whose_process_reads_risk(monkeypatch):
    """Derived from the code: a stock Deployment counts when the module it runs references data_governance.risk
    (the engine, its rules or its verdict API), and OPA, which answers decisions itself."""
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    component = importlib.import_module("component")
    expected = {OPA}
    for path in sorted((ROOT / "deploy/k8s").glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if not doc or doc.get("kind") != "Deployment":
                continue
            for container in doc["spec"]["template"]["spec"]["containers"]:
                command = container.get("command") or []
                if command[:2] != ["python", "-m"]:
                    continue
                module = ROOT / command[2].replace(".", "/")
                files = list(module.rglob("*.py")) if module.is_dir() else [module.with_suffix(".py")]
                if any(re.search(r"data_governance\.risk\b", f.read_text()) for f in files):
                    expected.add(doc["metadata"]["name"])
    assert set(component.DECISION_WORKLOADS) == expected
    assert {"data-governance-leg-ready", "data-governance-verdict", "data-governance-risk-alerts",
            "data-governance-risk-trace-trigger", API} <= expected
