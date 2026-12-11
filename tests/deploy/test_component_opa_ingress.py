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


def _args(for_rossoctl: bool) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        namespace="data-governance", for_rossoctl=for_rossoctl, image_repo="localhost/dg", image_tag="t",
        gateway_namespace="gw", gateway_name="gw", ui_hostname="dg.example", collector_namespace="rossoctl-system",
        telemetry_namespace=["team1"], storage_size="1Gi", storage_class=None,
    )


def _k8s_dir(tmp_path: Path, written: bool) -> Path:
    target = tmp_path / "k8s"
    shutil.copytree(ROOT / "deploy/k8s", target, ignore=shutil.ignore_patterns("written-policies", "README.md"))
    if written:
        path = target / "40-ui.yaml"
        docs = list(yaml.safe_load_all(path.read_text()))
        for doc in docs:
            if doc and doc.get("kind") == "Deployment":
                doc["spec"]["template"]["spec"]["containers"][0]["env"].append(
                    {"name": "RISK_WRITTEN_POLICIES", "value": "on"})
        path.write_text(yaml.safe_dump_all(docs))
    return target


def _opa_sources(resources, tmp_path, monkeypatch, *, for_rossoctl: bool, written: bool) -> list[dict]:
    monkeypatch.setenv("DG_K8S_DIR", str(_k8s_dir(tmp_path, written)))
    docs, _ = resources.render(ROOT, _args(for_rossoctl), "inst", {}, registry_delivery=False)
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
