"""An upgrade whose manifests leave out an installed workload that may decide is refused (#433 review 5, 1).

The staged rollout drains the workloads the new render holds. One it leaves out (an overlay without
45-verdict.yaml, say) keeps its released replicas and Service: ``kubectl apply`` prunes nothing, and the saved
inventory would lose it. A released verdict replica answers a written mask raw, a released leg-ready pod writes
records with no rule origins. So before the API and OPA are applied, and before the inventory is replaced, every
workload installed (in the saved inventory, or labelled as this installation's or a legacy one's) must be in the
render, be gone (it and its pods), or be a stock workload known not to decide (component.NON_DECIDING). Nothing
is recognised by the command it runs. Drives the real dg.sh against the process-boundary fake kubectl."""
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


V = "data-governance-verdict"


def _record(state) -> dict:
    return json.loads(state[RECORD]["data"]["installation.json"])


def _set_record(state, data):
    state[RECORD]["data"]["installation.json"] = json.dumps(data)


def _copy(sandbox, src, new, *, kind="Deployment", mutate=None, inventory=False, unlabel=False):
    """Add a live copy of stock Deployment *src* as *kind*/*new* (an earlier overlay's renamed workload), with
    a ready pod; listed in the saved inventory with *inventory*; with no installer label at all with *unlabel*."""
    state = sandbox.state()
    doc = json.loads(json.dumps(state[f"Deployment/{NS}/{src}"]))
    doc["kind"], doc["metadata"]["name"] = kind, new
    if unlabel:
        for labels in (doc["metadata"]["labels"], doc["spec"]["template"]["metadata"]["labels"]):
            labels.pop(OWNER_LABEL, None)
            labels.pop("app.kubernetes.io/part-of", None)
    if mutate:
        mutate(doc)
    state[f"{kind}/{NS}/{new}"] = doc
    state[f"Pod/{NS}/{new}-0"] = {"apiVersion": "v1", "kind": "Pod", "metadata": {
        "name": f"{new}-0", "namespace": NS, "labels": {"app.kubernetes.io/name": new},
        "ownerReferences": [{"kind": kind, "name": new, "controller": True}]}, "status": {"phase": "Running"}}
    if inventory:
        data = _record(state)
        data["inventory"].append({"apiVersion": "apps/v1", "kind": kind, "name": new, "namespace": NS})
        _set_record(state, data)
    sandbox.write(state)


def _plain_reinstall(sandbox, *extra):
    start = len(_calls(sandbox))
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5", *extra)
    return result, _calls(sandbox)[start:]


def _refused(sandbox, before, result, calls, workload):
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert workload in said and "include it in the manifests" in said, said
    assert not [c for c in calls if c["args"][0] == "apply"], said
    after = sandbox.state()
    assert after[RECORD] == before[RECORD]
    assert after[f"Deployment/{NS}/{API}"] == before[f"Deployment/{NS}/{API}"]
    assert after[f"Deployment/{NS}/{OPA}"] == before[f"Deployment/{NS}/{OPA}"]


OWNER_LABEL = "data-governance.io/installation"


def test_an_owned_renamed_workload_is_refused_whatever_it_runs(sandbox, tmp_path):
    """An owned Deployment under another name (an earlier overlay's), its module hidden behind a shell."""
    _released(sandbox)
    def wrap(doc):
        for container in doc["spec"]["template"]["spec"]["containers"]:
            if container.get("command"):
                container["command"] = ["sh", "-c", "exec " + " ".join(container["command"])]
    _copy(sandbox, V, "team-verdict", mutate=wrap)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "deployment/team-verdict")


@pytest.mark.parametrize("form", ["sh", "args", "uvicorn"])
def test_a_renamed_verdict_the_inventory_lists_is_refused_in_any_command_form(sandbox, form):
    """A 0033 overlay named the verdict team-verdict (the saved inventory lists it in place of the stock one)
    and starts it in another form than ``python -m <module>``; the stock upgrade leaves it out."""
    _released(sandbox)
    def command(doc):
        for container in doc["spec"]["template"]["spec"]["containers"]:
            if container.get("command"):
                if form == "sh":
                    container["command"] = ["sh", "-c", "exec python -m data_governance.risk.api.verdict_app"]
                elif form == "args":
                    container["command"] = ["python"]
                    container["args"] = ["-m", "data_governance.risk.api.verdict_app:main"]
                else:
                    container["command"] = ["uvicorn", "data_governance.risk.api.verdict_app:app"]
    _copy(sandbox, V, "team-verdict", mutate=command)
    state = sandbox.state()
    for key in [k for k in state if k == f"Deployment/{NS}/{V}" or k.startswith((f"ReplicaSet/{NS}/{V}-",
                                                                                   f"Pod/{NS}/{V}-"))]:
        state.pop(key)
    data = _record(state)
    for item in data["inventory"]:
        if item["kind"] == "Deployment" and item["name"] == V:
            item["name"] = "team-verdict"
    _set_record(state, data)
    sandbox.write(state)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "deployment/team-verdict")
    assert "team-verdict" in [i["name"] for i in _record(sandbox.state())["inventory"]]


def test_a_renamed_opa_the_inventory_lists_is_refused(sandbox):
    """OPA runs no dg module at all: only the inventory (here, with no installer label) tells it is ours."""
    _released(sandbox)
    _copy(sandbox, OPA, "team-opa", inventory=True, unlabel=True)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "deployment/team-opa")


def test_an_unlabelled_renamed_copy_the_inventory_lists_is_refused(sandbox):
    """An --adopt-existing legacy install's renamed verdict, with no installer label, that the inventory lists."""
    _released(sandbox)
    _copy(sandbox, V, "team-verdict", inventory=True, unlabel=True)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "deployment/team-verdict")


def test_a_legacy_unowned_workload_is_refused(sandbox):
    """A legacy (part-of data-governance, no ownership label) renamed verdict the inventory does not list: what
    --adopt-existing would adopt, so it counts as this installation's."""
    _released(sandbox)
    _copy(sandbox, V, "team-verdict", mutate=lambda doc: doc["metadata"]["labels"].pop(OWNER_LABEL))
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox, "--adopt-existing")
    _refused(sandbox, before, result, calls, "deployment/team-verdict")


def test_a_statefulset_running_the_verdict_is_refused(sandbox):
    _released(sandbox)
    _copy(sandbox, V, "team-verdict-sts", kind="StatefulSet")
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "statefulset/team-verdict-sts")


def test_the_pods_of_a_deleted_statefulset_are_found_by_their_owner(sandbox):
    """Its pods carry no stock name label: the controller's owner reference still ties them to it."""
    _released(sandbox)
    _copy(sandbox, V, "team-verdict-sts", kind="StatefulSet", inventory=True)
    state = sandbox.state()
    state.pop(f"StatefulSet/{NS}/team-verdict-sts")
    state[f"Pod/{NS}/team-verdict-sts-0"]["metadata"]["labels"] = {"app": "team"}
    state[f"Pod/{NS}/team-verdict-sts-0"]["metadata"]["deletionTimestamp"] = "2026-12-20T00:00:00Z"
    sandbox.write(state)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, "pod/team-verdict-sts-0")


def test_a_render_with_a_statefulset_running_the_verdict_is_refused(sandbox, tmp_path):
    """The staged rollout drains Deployments only: a render that runs the verdict as a StatefulSet is refused."""
    _released(sandbox)
    target = _overlay(tmp_path, "45-verdict.yaml")
    docs = list(yaml.safe_load_all((ROOT / "deploy/k8s/45-verdict.yaml").read_text()))
    for doc in docs:
        if doc and doc["kind"] == "Deployment":
            doc["kind"] = "StatefulSet"
            doc["spec"]["serviceName"] = V
            doc["spec"].pop("strategy", None)
    (target / "45-verdict.yaml").write_text(yaml.safe_dump_all([d for d in docs if d]))
    before = sandbox.state()
    start = len(_calls(sandbox))
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5",
                         "--k8s-dir", str(target))
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert f"StatefulSet/{V}" in said and "only Deployments" in said, said
    assert not [c for c in _calls(sandbox)[start:] if c["args"][0] == "apply"], said
    assert sandbox.state()[RECORD] == before[RECORD]


def test_an_omitted_non_deciding_stock_workload_still_proceeds(sandbox, tmp_path):
    """Label lineage decides nothing: leaving it out proceeds as before (it keeps running, unmanaged, and the
    new inventory no longer lists it)."""
    name = "data-governance-label-lineage"
    _released(sandbox)
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5",
                         "--k8s-dir", str(_overlay(tmp_path, "93-label-lineage.yaml")))
    assert result.returncode == 0, result.stdout + result.stderr
    assert name not in [item["name"] for item in _record(sandbox.state())["inventory"]]


def test_the_non_deciding_workloads_are_the_stock_ones_whose_process_reads_no_decision(monkeypatch):
    """Derived from the code and the manifests: a stock workload running ``python -m <module>`` decides when the
    module references data_governance.risk (the engine, its rules or its verdict API) or the decision table;
    OPA answers decisions itself; Postgres stores records and answers nothing. The rest are NON_DECIDING."""
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    component = importlib.import_module("component")
    stock, deciding = set(), {("Deployment", OPA)}
    for path in sorted((ROOT / "deploy/k8s").glob("*.yaml")):
        for doc in yaml.safe_load_all(path.read_text()):
            if not doc or doc.get("kind") not in component.WORKLOAD_KINDS:
                continue
            workload = (doc["kind"], doc["metadata"]["name"])
            stock.add(workload)
            for container in doc["spec"]["template"]["spec"]["containers"]:
                command = container.get("command") or []
                if command[:2] != ["python", "-m"]:
                    assert workload in {("Deployment", OPA), ("StatefulSet", "data-governance-postgres")}, workload
                    continue
                module = ROOT / command[2].replace(".", "/")
                files = list(module.rglob("*.py")) if module.is_dir() else [module.with_suffix(".py")]
                if any(re.search(r"data_governance\.risk\b|policy_decisions", f.read_text()) for f in files):
                    deciding.add(workload)
    assert component.NON_DECIDING == stock - deciding
    assert {name for _, name in component.NON_DECIDING} == {
        "data-governance-receiver", "data-governance-interactions", "data-governance-classification",
        "data-governance-data-lineage", "data-governance-label-lineage", "data-governance-postgres"}
    assert {("Deployment", n) for n in ("data-governance-leg-ready", V, "data-governance-risk-alerts",
                                        "data-governance-risk-trace-trigger", API, OPA)} <= deciding


def _other_kind(sandbox, kind, name):
    """A 0033 overlay's verdict copy run as a bare *kind* (ReplicaSet or Pod): released main applied any kind,
    with the ownership label, and listed it in the inventory. A ReplicaSet's pod is owned by it; a bare Pod is
    its own. Each carries its own name label (its own Service), as an overlay's second verdict would."""
    state = sandbox.state()
    dep = json.loads(json.dumps(state[f"Deployment/{NS}/{V}"]))
    for labels in (dep["metadata"]["labels"], dep["spec"]["template"]["metadata"]["labels"]):
        labels["app.kubernetes.io/name"] = name
    selector = {"matchLabels": {"app.kubernetes.io/name": name}}
    meta = {"name": name, "namespace": NS, "labels": dep["metadata"]["labels"]}
    pod_labels = dict(dep["spec"]["template"]["metadata"]["labels"])
    if kind == "ReplicaSet":
        doc = {"apiVersion": "apps/v1", "kind": kind, "metadata": meta,
               "spec": {"replicas": 1, "selector": selector, "template": dep["spec"]["template"]}}
        state[f"Pod/{NS}/{name}-x1"] = {"apiVersion": "v1", "kind": "Pod", "metadata": {
            "name": f"{name}-x1", "namespace": NS, "labels": pod_labels,
            "ownerReferences": [{"kind": kind, "name": name, "controller": True}]}, "status": {"phase": "Running"}}
    else:
        doc = {"apiVersion": "v1", "kind": kind, "metadata": dict(meta, labels=pod_labels),
               "spec": dep["spec"]["template"]["spec"], "status": {"phase": "Running"}}
    state[f"{kind}/{NS}/{name}"] = doc
    data = _record(state)
    data["inventory"].append({"apiVersion": doc["apiVersion"], "kind": kind, "name": name, "namespace": NS})
    _set_record(state, data)
    sandbox.write(state)
    return doc


@pytest.mark.parametrize("kind", ["ReplicaSet", "Pod"])
def test_an_installed_replicaset_or_pod_left_out_of_the_render_is_refused(sandbox, kind):
    """Every pod-creating kind counts, not only Deployments, StatefulSets and DaemonSets: the stock render
    leaves out the 0033 overlay's verdict run as a ReplicaSet or a bare Pod."""
    name = "team-verdict-" + kind.lower()
    _released(sandbox)
    _other_kind(sandbox, kind, name)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, f"{kind.lower()}/{name}")
    assert f"{kind}/{NS}/{name}" in sandbox.state()


def test_a_render_with_a_replicaset_running_the_verdict_is_refused(sandbox, tmp_path):
    """The same overlay kept on head: the ReplicaSet would be applied in the first batch and never restarted or
    drained, so its 0033 pod would keep answering. Only Deployments (and Postgres) may be rendered."""
    name = "team-verdict-rs"
    _released(sandbox)
    rs = _other_kind(sandbox, "ReplicaSet", name)
    target = tmp_path / "k8s"
    shutil.copytree(ROOT / "deploy/k8s", target, ignore=shutil.ignore_patterns("written-policies", "README.md"))
    (target / "46-team-verdict-rs.yaml").write_text(yaml.safe_dump(
        {"apiVersion": "apps/v1", "kind": "ReplicaSet", "metadata": {"name": name}, "spec": rs["spec"]}))
    before = sandbox.state()
    start = len(_calls(sandbox))
    result = sandbox.run("component", "reinstall", "--no-build", "--written-policies", "on", "--timeout", "5",
                         "--k8s-dir", str(target))
    said = result.stdout + result.stderr
    assert result.returncode != 0, said
    assert f"ReplicaSet/{name}" in said and "only Deployments" in said and "Run it as a Deployment" in said, said
    assert not [c for c in _calls(sandbox)[start:] if c["args"][0] == "apply"], said
    after = sandbox.state()
    assert after[RECORD] == before[RECORD] and f"Pod/{NS}/{name}-x1" in after


def test_a_deleted_cronjob_whose_job_pod_remains_is_not_yet_removed(sandbox):
    """A CronJob's pods are its Jobs': once the CronJob is deleted, its Job and that Job's pod still block."""
    name = "team-verdict-cron"
    _released(sandbox)
    state = sandbox.state()
    state[f"Job/{NS}/{name}-1"] = {"apiVersion": "batch/v1", "kind": "Job", "metadata": {
        "name": f"{name}-1", "namespace": NS, "ownerReferences": [{"kind": "CronJob", "name": name, "controller": True}]}}
    state[f"Pod/{NS}/{name}-1-abc"] = {"apiVersion": "v1", "kind": "Pod", "metadata": {
        "name": f"{name}-1-abc", "namespace": NS, "labels": {"job-name": f"{name}-1"},
        "ownerReferences": [{"kind": "Job", "name": f"{name}-1", "controller": True}]}, "status": {"phase": "Running"}}
    data = _record(state)
    data["inventory"].append({"apiVersion": "batch/v1", "kind": "CronJob", "name": name, "namespace": NS})
    _set_record(state, data)
    sandbox.write(state)
    before = sandbox.state()
    result, calls = _plain_reinstall(sandbox)
    _refused(sandbox, before, result, calls, f"job/{name}-1, pod/{name}-1-abc")
