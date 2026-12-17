"""The component installer's OPA ingress: leg-ready alone, and dg's API beside it only when the
API it renders runs written policies (RISK_WRITTEN_POLICIES=on, issues #394 and #421)."""
from __future__ import annotations

import importlib
import shutil
import types
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def resources(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    return importlib.import_module("component_resources")


def _args(for_rossoctl: bool, k8s_dir: Path | None = None) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        k8s_dir=k8s_dir,
        namespace="data-governance", for_rossoctl=for_rossoctl, image_repo="localhost/dg", image_tag="t",
        gateway_namespace="gw", gateway_name="gw", ui_hostname="dg.example", collector_namespace="rossoctl-system",
        telemetry_namespace=["team1"], storage_size="1Gi", storage_class=None,
    )


def _k8s_dir(tmp_path: Path, written: bool) -> Path:
    target = tmp_path / "k8s"
    shutil.copytree(ROOT / "deploy/k8s", target, ignore=shutil.ignore_patterns("written-policies", "README.md"))
    if written:
        # The operator's switch: dg-risk-settings, which the API reads (#419's review, P2e).
        path = target / "38-risk-settings.yaml"
        settings = yaml.safe_load(path.read_text())
        settings["data"]["RISK_WRITTEN_POLICIES"] = "on"
        path.write_text(yaml.safe_dump(settings))
    return target


def _opa_sources(resources, tmp_path, monkeypatch, *, for_rossoctl: bool, written: bool) -> list[dict]:
    docs, _ = resources.render(ROOT, _args(for_rossoctl, _k8s_dir(tmp_path, written)), "inst", {},
                               registry_delivery=False)
    (policy,) = [d for d in docs if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == "data-governance-opa-ingress"]
    (rule,) = policy["spec"]["ingress"]
    assert rule["ports"] == [{"port": 8181, "protocol": "TCP"}]
    return rule["from"]


def _pods(sources: list[dict]) -> list[str]:
    return [s["podSelector"]["matchLabels"]["app.kubernetes.io/name"] for s in sources]


@pytest.mark.parametrize("for_rossoctl", [True, False], ids=["rossoctl", "standalone"])
def test_without_written_policies_only_leg_ready_reaches_opa(resources, tmp_path, monkeypatch, for_rossoctl):
    sources = _opa_sources(resources, tmp_path, monkeypatch, for_rossoctl=for_rossoctl, written=False)
    assert _pods(sources) == ["data-governance-leg-ready"]


@pytest.mark.parametrize("for_rossoctl", [True, False], ids=["rossoctl", "standalone"])
def test_with_written_policies_the_api_reaches_opa_too(resources, tmp_path, monkeypatch, for_rossoctl):
    sources = _opa_sources(resources, tmp_path, monkeypatch, for_rossoctl=for_rossoctl, written=True)
    assert _pods(sources) == ["data-governance-leg-ready", "data-governance-ui"]
    assert all(set(s) <= {"podSelector", "namespaceSelector"} for s in sources), "no IP-block source"


def test_the_rossoctl_policy_without_written_policies_is_the_manifests(resources, tmp_path, monkeypatch):
    sources = _opa_sources(resources, tmp_path, monkeypatch, for_rossoctl=True, written=False)
    manifest = next(d for d in yaml.safe_load_all((ROOT / "deploy/k8s/50-networkpolicy.yaml").read_text())
                    if d and d["metadata"]["name"] == "data-governance-opa-ingress")
    assert sources == manifest["spec"]["ingress"][0]["from"]


# --- OPA's policy source with written policies on (#420's re-review, 13) ---------------------------------


def _opa_deployment(resources, tmp_path, monkeypatch, *, written: bool) -> dict:
    docs, _ = resources.render(ROOT, _args(True, _k8s_dir(tmp_path, written)), "inst", {}, registry_delivery=False)
    (opa,) = [d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"] == "opa"]
    return opa


def test_without_written_policies_opa_loads_the_shipped_policy_from_disk(resources, tmp_path, monkeypatch):
    pod = _opa_deployment(resources, tmp_path, monkeypatch, written=False)["spec"]["template"]["spec"]
    (container,) = pod["containers"]
    assert container["args"][-1] == "/policies"
    assert container["volumeMounts"] == [{"name": "policy", "mountPath": "/policies", "readOnly": True}]
    assert pod["volumes"] == [{"name": "policy", "configMap": {"name": "opa-policy"}}]


def test_with_written_policies_opa_starts_with_no_policy_on_disk(resources, tmp_path, monkeypatch):
    """The API publishes the shipped and written rules together; a disk module beside them is refused by OPA
    (multiple default rules)."""
    pod = _opa_deployment(resources, tmp_path, monkeypatch, written=True)["spec"]["template"]["spec"]
    (container,) = pod["containers"]
    assert "/policies" not in container["args"]
    assert container["args"][:2] == ["run", "--server"]
    assert "volumeMounts" not in container and "volumes" not in pod
    assert container["readinessProbe"]["httpGet"]["path"] == "/health"


class _Kube:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def call(self, argv, capture=True):
        self.calls.append(argv)


@pytest.fixture
def component(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "deploy"))
    return importlib.import_module("component")


def test_the_check_compares_opa_with_the_shipped_hash_without_written_policies(component):
    kube = _Kube()
    component.check_policy(kube, types.SimpleNamespace(namespace="dg"), "abc123")
    (argv,) = kube.calls
    assert argv[:4] == ["-n", "dg", "exec", "deployment/data-governance-leg-ready"]
    assert argv[-1] == "abc123"


def test_the_check_compares_opa_with_the_api_s_stored_policy_with_written_policies(component):
    kube = _Kube()
    component.check_policy(kube, types.SimpleNamespace(namespace="dg"), "abc123", written=True)
    (argv,) = kube.calls
    assert argv[:4] == ["-n", "dg", "exec", "deployment/data-governance-ui"]
    assert argv[-1] == component.WRITTEN_POLICY_CHECK and "abc123" not in argv
    assert "verify_published" in component.WRITTEN_POLICY_CHECK


# --- what counts as a grant of OPA to the API (#433 review 2, 5) ----------------------------------------


def _rendered_opa_ingress(resources, tmp_path, monkeypatch, *, for_rossoctl: bool, written: bool) -> dict:
    docs, _ = resources.render(ROOT, _args(for_rossoctl, _k8s_dir(tmp_path, written)), "inst", {},
                               registry_delivery=False)
    (policy,) = [d for d in docs if d["kind"] == "NetworkPolicy" and d["metadata"]["name"] == "data-governance-opa-ingress"]
    return policy


@pytest.mark.parametrize("for_rossoctl", [True, False], ids=["rossoctl", "standalone"])
def test_the_rendered_opa_ingress_is_a_grant_only_with_written_policies(component, resources, tmp_path, monkeypatch,
                                                                        for_rossoctl):
    on = _rendered_opa_ingress(resources, tmp_path, monkeypatch, for_rossoctl=for_rossoctl, written=True)
    assert component._admits_api(on, "data-governance")
    shutil.rmtree(tmp_path / "k8s")
    off = _rendered_opa_ingress(resources, tmp_path, monkeypatch, for_rossoctl=for_rossoctl, written=False)
    assert not component._admits_api(off, "data-governance")


def _additive() -> dict:
    return yaml.safe_load((ROOT / "deploy/k8s/written-policies/opa-ingress-api.yaml").read_text())


def test_the_additive_manifest_is_a_grant(component):
    assert component._admits_api(_additive(), "data-governance")


def _changed(change) -> dict:
    policy = _additive()
    change(policy["spec"])
    return policy


@pytest.mark.parametrize("change", [
    # Igor's: the API admitted to another workload, on TCP 9000.
    lambda spec: (spec["podSelector"]["matchLabels"].update({"app.kubernetes.io/name": "other"}),
                  spec["ingress"][0]["ports"][0].update({"port": 9000})),
    lambda spec: spec["podSelector"]["matchLabels"].update({"app.kubernetes.io/name": "other"}),
    lambda spec: spec["ingress"][0]["ports"][0].update({"port": 9000}),
    lambda spec: spec["ingress"][0]["ports"][0].update({"protocol": "UDP"}),
    lambda spec: spec["ingress"][0]["from"][0].update(
        {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "elsewhere"}}}),
    lambda spec: spec["ingress"][0]["from"][0]["podSelector"]["matchLabels"].update({"app.kubernetes.io/name": "x"}),
    lambda spec: spec["ingress"][0]["from"].__setitem__(0, {"ipBlock": {"cidr": "10.0.0.0/8"}}),
    lambda spec: spec.update({"policyTypes": ["Egress"]}),
], ids=["other-workload-9000", "other-workload", "other-port", "udp", "other-namespace", "other-peer", "ip-block",
        "egress-only"])
def test_a_policy_that_is_not_an_opa_grant_is_never_taken_for_one(component, change):
    assert not component._admits_api(_changed(change), "data-governance")


def test_a_policy_in_another_namespace_does_not_admit_this_namespaces_api(component):
    assert not component._admits_api(_additive(), "dg")


def test_a_leftover_policy_unrelated_to_opa_is_never_named_for_deletion(component):
    """In off mode, a policy named like the additive grant that admits the API to another workload on TCP 9000 is
    not a leftover grant: status reports no pending transition for it and never says to delete it."""
    other = _changed(lambda spec: (spec["podSelector"]["matchLabels"].update({"app.kubernetes.io/name": "other"}),
                                   spec["ingress"][0]["ports"][0].update({"port": 9000})))
    base = {"metadata": {"namespace": "data-governance"}, "spec": {
        "podSelector": {"matchLabels": {"app.kubernetes.io/name": "opa"}}, "policyTypes": ["Ingress"],
        "ingress": [{"from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": "data-governance-leg-ready"}}}],
                     "ports": [{"port": 8181, "protocol": "TCP"}]}]}}
    opa = {"spec": {"template": {"spec": {"volumes": [{"name": "policy", "configMap": {"name": "opa-policy"}}]}}}}

    class Kube:
        def get(self, kind, name=None, namespace=None):
            return {("networkpolicy", component.OPA_INGRESS_WRITTEN): other, ("networkpolicy", component.OPA_INGRESS): base,
                    ("deployment", component.OPA): opa}.get((kind, name))

    rendering = component.opa_rendering(Kube(), "data-governance")
    assert rendering.mode is False and rendering.extra_grant is False


class _LiveKube:
    """A cluster whose OPA and API pods carry the installer's ownership label (and *extra* labels), with the
    additive grant *grant* and the base ingress admitting leg-ready alone; OPA loads /policies (off)."""

    def __init__(self, component, grant: dict, *, namespace_readable: bool = True, extra: dict | None = None):
        self.component, self.grant, self.namespace_readable = component, grant, namespace_readable
        self.owned = {component.OWNER: "inst", "app.kubernetes.io/part-of": "data-governance"} | (extra or {})

    def _deployment(self, name):
        return {"spec": {"selector": {"matchLabels": {"app.kubernetes.io/name": name}},
                         "template": {"metadata": {"labels": {"app.kubernetes.io/name": name} | self.owned},
                                      "spec": {"volumes": [{"name": "policy", "configMap": {"name": "opa-policy"}}]}}}}

    def get(self, kind, name=None, namespace=None):
        c = self.component
        if kind == "namespace":
            if not self.namespace_readable:
                raise c.InstallError("namespaces is forbidden")
            return {"metadata": {"name": name, "labels": {"team": "dg"}}}
        base = {"metadata": {"namespace": "data-governance"}, "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": "opa"}}, "policyTypes": ["Ingress"],
            "ingress": [{"from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": "data-governance-leg-ready"}}}],
                         "ports": [{"port": 8181, "protocol": "TCP"}]}]}}
        if kind == "deployment" and name in (c.OPA, c.API):
            return self._deployment(name)
        return {("networkpolicy", c.OPA_INGRESS_WRITTEN): self.grant, ("networkpolicy", c.OPA_INGRESS): base}.get((kind, name))

    def call(self, argv, json_output=False, **_):
        selector = dict(pair.split("=", 1) for pair in argv[argv.index("-l") + 1].split(","))
        name = selector["app.kubernetes.io/name"]
        return {"items": [{"metadata": {"name": name + "-pod", "labels": {"app.kubernetes.io/name": name} | self.owned}}]}


def _grant_by(component, peer: dict) -> dict:
    policy = _additive()
    policy["spec"]["ingress"][0]["from"] = [peer]
    return policy


def test_status_reads_the_live_labels_an_ownership_selector_names(component):
    """#433 review 3, P2: a leftover grant whose peer selects the API by the installer's ownership label admits it in
    Kubernetes, and status says so (the stock labels lack that label); one that excludes the owned pods admits
    nothing, so status never names it for deletion."""
    owned = _grant_by(component, {"podSelector": {"matchLabels": {component.OWNER: "inst"}}})
    rendering = component.opa_rendering(_LiveKube(component, owned), "data-governance")
    assert rendering.extra_grant is True and rendering.mode is None and not rendering.unevaluable
    assert not component._admits_api(owned, "data-governance"), "the stock labels alone miss it"

    unowned = _grant_by(component, {"podSelector": {"matchExpressions": [
        {"key": component.OWNER, "operator": "DoesNotExist"}]}})
    assert component._admits_api(unowned, "data-governance"), "the stock labels alone take it for a grant"
    rendering = component.opa_rendering(_LiveKube(component, unowned), "data-governance")
    assert rendering.extra_grant is False and rendering.mode is False
    steps = component.mode_transition_steps(types.SimpleNamespace(namespace="data-governance"), False,
                                            dict.fromkeys(component.CONSUMERS, False), rendering.mode,
                                            extra_grant=rendering.extra_grant, without_extra=rendering.without_extra)
    assert not any("delete networkpolicy" in line for line in steps), steps


def test_a_selector_status_cannot_evaluate_is_reported_and_never_deleted(component):
    """#433 review 3, P2: a namespace selector with the namespace's labels unreadable, or an operator status does not
    know, cannot be evaluated: the mode is unknown, the policy is named as such, and it is never a leftover grant."""
    by_namespace = _grant_by(component, {"namespaceSelector": {"matchLabels": {"team": "dg"}},
                                         "podSelector": {"matchLabels": {"app.kubernetes.io/name": "data-governance-ui"}}})
    assert component.opa_rendering(_LiveKube(component, by_namespace), "data-governance").extra_grant is True
    rendering = component.opa_rendering(_LiveKube(component, by_namespace, namespace_readable=False), "data-governance")
    assert rendering.mode is None and rendering.extra_grant is False
    assert rendering.unevaluable == (component.OPA_INGRESS_WRITTEN,)
    odd = _grant_by(component, {"podSelector": {"matchExpressions": [{"key": "x", "operator": "Gt", "values": ["1"]}]}})
    rendering = component.opa_rendering(_LiveKube(component, odd), "data-governance")
    assert rendering.unevaluable == (component.OPA_INGRESS_WRITTEN,) and rendering.extra_grant is False


@pytest.mark.parametrize("configured, stale", [
    (True, ["data-governance-risk-alerts"]),
    (True, ["data-governance-leg-ready", "data-governance-risk-alerts"]),
    (False, ["data-governance-risk-alerts"]),
    (False, []),
])
def test_the_restart_prose_names_exactly_what_the_command_restarts(component, configured, stale):
    """#433 review 2, 7: switching on with only the alerts stale, the prose names the alerts alone, as the command
    restarts them alone; OPA is named, and restarted, only when switching off."""
    running = {name: (configured if name not in stale else not configured) for name in component.CONSUMERS}
    args = types.SimpleNamespace(namespace="dg", context="ctx")
    prose, command = component.mode_transition_steps(args, configured, running, configured)
    restarted = command.split(" rollout restart ")[1].split()
    assert command.startswith("  kubectl --context ctx -n dg rollout restart ")
    expected = stale + ([] if configured else ["opa"])
    assert restarted == [f"deployment/{name}" for name in expected]
    named = prose.removeprefix(f"to finish turning written policies {'on' if configured else 'off'}: restart ")
    named = named.split(", which keeps")[0].rstrip(":")
    assert named.split(", ") == ["OPA" if n == "opa" else n for n in expected], prose


def test_every_printed_command_quotes_a_context_with_a_space(component):
    """#433 review 3, P3: each command is rendered from its arguments, quoted for the shell, so a context name holding
    a space stays one argument when the operator copies it."""
    import shlex

    args = types.SimpleNamespace(namespace="dg", context="my ctx", for_rossoctl=True)
    stale = dict.fromkeys(component.CONSUMERS, True)
    commands = [line for case in (
        component.mode_transition_steps(args, False, stale, False),              # restarts
        component.mode_transition_steps(args, True, stale, False),               # the installer re-run
        component.mode_transition_steps(args, False, stale, False, extra_grant=True, without_extra=False),  # delete
    ) for line in case if line.startswith("  ")]
    assert len(commands) == 4, commands
    for command in commands:
        argv = shlex.split(command)
        assert argv[argv.index("--context") + 1] == "my ctx", command
    assert "--for-rossoctl" in shlex.split(commands[1])


def test_nothing_to_restart_when_every_consumer_is_on_the_mode_switching_on(component):
    running = dict.fromkeys(component.CONSUMERS, True)
    assert component.mode_transition_steps(types.SimpleNamespace(namespace="dg"), True, running, True) == []


# --- --k8s-dir stock with DG_K8S_DIR set (overnight r1, 4) ----------------------------------------------


@pytest.mark.parametrize("given, recorded", [(["--k8s-dir", "stock"], None), ([], "stock-recorded")])
def test_stock_renders_deploy_k8s_whatever_dg_k8s_dir_says(resources, tmp_path, monkeypatch, given, recorded):
    """--k8s-dir stock restores deploy/k8s with DG_K8S_DIR set to an overlay: what settings() records is what
    render() reads, never the variable behind it. Without the flag, DG_K8S_DIR still wins over a recorded overlay."""
    component = importlib.import_module("component")
    overlay = _k8s_dir(tmp_path, written=True)
    monkeypatch.setenv("DG_K8S_DIR", str(overlay))
    args = component.parser().parse_args(["reinstall", *given])
    saved = {"settings": {"k8s_dir": str(tmp_path)}} if recorded else {}
    component.settings(args, saved)
    docs, _ = resources.render(ROOT, args, "inst", {}, registry_delivery=False)
    if given:
        assert args.k8s_dir is None and not resources.written_policies_on(docs)
    else:
        assert args.k8s_dir == str(overlay) and resources.written_policies_on(docs)


# --- the requested mode against every rendered consumer (#433 review 3) -------------------------------------


def _literal_api_switch(tmp_path: Path, value: str) -> Path:
    """An overlay whose API Deployment sets RISK_WRITTEN_POLICIES literally, not from dg-risk-settings."""
    target = _k8s_dir(tmp_path, written=False)
    path = target / "40-ui.yaml"
    docs = list(yaml.safe_load_all(path.read_text()))
    for doc in docs:
        if doc and doc["kind"] == "Deployment":
            for container in doc["spec"]["template"]["spec"]["containers"]:
                for env in container.get("env", []):
                    if env["name"] == "RISK_WRITTEN_POLICIES":
                        env.pop("valueFrom", None)
                        env["value"] = value
    path.write_text(yaml.safe_dump_all(docs))
    return target


@pytest.mark.parametrize("for_rossoctl", [True, False], ids=["rossoctl", "standalone"])
def test_a_render_whose_consumer_resolves_another_mode_is_refused(resources, for_rossoctl, tmp_path):
    """An overlay sets the API's switch literally off; --written-policies on would update dg-risk-settings and leave
    the API (and OPA, rendered for the API) off while the engine and the alerts read on: refused before any apply,
    naming each consumer that disagrees. With the requested mode matching it renders."""
    args = _args(for_rossoctl, _literal_api_switch(tmp_path, "off"))
    args.written_policies, args.explicit_written_policies = "on", True
    with pytest.raises(resources.InstallError) as refused:
        resources.render(ROOT, args, "inst", {}, registry_delivery=False)
    said = str(refused.value)
    assert "disagree on the written-policies mode: dg-risk-settings installs on" in said
    assert "data-governance-ui resolves RISK_WRITTEN_POLICIES to 'off'" in said
    assert "opa loads /policies" in said
    args.written_policies = "off"
    docs, _ = resources.render(ROOT, args, "inst", {}, registry_delivery=False)
    assert not resources.written_policies_on(docs)
