"""Manifest tests for the leg-ready consumer Deployment (issues #123/#158)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

MANIFEST = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "85-leg-ready.yaml"
SETTINGS = Path(__file__).resolve().parents[2] / "deploy" / "k8s" / "38-risk-settings.yaml"


def _resolved_env(container: dict) -> dict:
    """The container's env as the pod gets it: a value, or the dg-risk-settings key it names."""
    settings = yaml.safe_load(SETTINGS.read_text())
    env = {}
    for e in container["env"]:
        ref = (e.get("valueFrom") or {}).get("configMapKeyRef")
        if ref is not None:
            assert ref["name"] == settings["metadata"]["name"]
            env[e["name"]] = settings["data"][ref["key"]]
        else:
            env[e["name"]] = e.get("value")
    return env


@pytest.fixture(scope="module")
def deployment() -> dict:
    with MANIFEST.open() as fh:
        docs = [doc for doc in yaml.safe_load_all(fh) if doc is not None]
    (dep,) = [d for d in docs if d["kind"] == "Deployment"]
    return dep


def test_single_replica_no_surge(deployment: dict) -> None:
    spec = deployment["spec"]
    assert spec["replicas"] == 1
    assert spec["strategy"]["rollingUpdate"] == {"maxSurge": 0, "maxUnavailable": 1}


def test_runs_leg_ready_on_receiver_image(deployment: dict) -> None:
    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    assert container["image"] == "data-governance/receiver:latest"
    assert container["command"] == [
        "python",
        "-m",
        "data_governance.processors.leg_ready",
    ]


def test_has_migrate_init_container(deployment: dict) -> None:
    (init,) = deployment["spec"]["template"]["spec"]["initContainers"]
    assert init["command"] == ["python", "-m", "data_governance.db.migrate"]


def test_opa_base_url_points_at_the_opa_service(deployment: dict) -> None:
    """#158: the engine observer needs OPA; the manifest states the base URL
    explicitly (equal to the code default, resolving the 95-opa.yaml
    Service)."""
    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    env = {e["name"]: e.get("value") for e in container["env"]}
    assert env["RISK_OPA_BASE_URL"] == "http://opa:8181"


def test_internal_whitelist_is_set_in_the_manifest(deployment: dict) -> None:
    """#163/#178: unlike RISK_OPA_BASE_URL this does NOT equal the code
    default — #178 ships an empty whitelist so that absent configuration
    means "everything is external". Without this env the engine would call
    every dotted in-cluster hostname external and fire the external-sharing
    rules on ordinary internal traffic, so the manifest must carry it.
    """
    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    env = _resolved_env(container)
    patterns = env["RISK_INTERNAL_URL_WHITELIST_PATTERNS"].split(",")
    assert "*.svc" in patterns and "*.svc.cluster.local" in patterns, (
        "in-cluster service DNS must be whitelisted"
    )
    assert "*.localtest.me" in patterns, "the kind cluster's ingress hosts"


def test_address_shaped_whitelist_entries_parse(deployment: dict) -> None:
    """An entry made of digits, dots, colons and a slash is meant as an
    address or a range. If it does not parse as one the engine treats it as
    a glob, which never matches an IP, so a typo would silently whitelist
    nothing."""
    import ipaddress
    import re

    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    env = _resolved_env(container)
    for entry in env["RISK_INTERNAL_URL_WHITELIST_PATTERNS"].split(","):
        if re.fullmatch(r"[0-9a-fA-F.:/]+", entry) and not re.fullmatch(r"[a-fA-F]+", entry):
            ipaddress.ip_network(entry, strict=False)  # raises on a typo


def test_no_ports_declared(deployment: dict) -> None:
    (container,) = deployment["spec"]["template"]["spec"]["containers"]
    assert "ports" not in container
