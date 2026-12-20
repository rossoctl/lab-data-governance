"""The risk settings the API, the engine and the alerts share, and the writers' tokens (#419's review, P2d, P2e, S1).

``dg-risk-settings`` (38-risk-settings.yaml) holds the written-policies switch and the internal whitelist; the API
(40-ui.yaml), the risk engine (85-leg-ready.yaml) and the alerts (92-risk-alerts.yaml) read them from it, so the
API's resolver matches the engine and the engine follows the API's switch. The API mounts Secret
``dg-writer-tokens`` at ``RISK_WRITER_TOKENS_DIR``.
"""

from __future__ import annotations

from pathlib import Path

import yaml

K8S = Path(__file__).resolve().parents[2] / "deploy" / "k8s"


def _docs(name: str) -> list[dict]:
    return [d for d in yaml.safe_load_all((K8S / name).read_text()) if d]


def _container(name: str, deployment: str) -> tuple[dict, dict]:
    (dep,) = [d for d in _docs(name) if d["kind"] == "Deployment" and d["metadata"]["name"] == deployment]
    pod = dep["spec"]["template"]["spec"]
    (container,) = pod["containers"]
    return pod, container


def _refs(container: dict) -> dict:
    return {e["name"]: e["valueFrom"]["configMapKeyRef"] for e in container["env"]
            if "configMapKeyRef" in (e.get("valueFrom") or {})}


def test_the_settings_are_one_configmap_with_written_policies_off() -> None:
    (cm,) = _docs("38-risk-settings.yaml")
    assert cm["kind"] == "ConfigMap" and cm["metadata"]["name"] == "dg-risk-settings"
    assert cm["data"]["RISK_WRITTEN_POLICIES"] == "off"
    assert "*.svc.cluster.local" in cm["data"]["RISK_INTERNAL_URL_WHITELIST_PATTERNS"].split(",")


def test_the_api_and_the_engine_read_the_same_whitelist_and_switch() -> None:
    _, ui = _container("40-ui.yaml", "data-governance-ui")
    _, engine = _container("85-leg-ready.yaml", "data-governance-leg-ready")
    _, alerts = _container("92-risk-alerts.yaml", "data-governance-risk-alerts")
    for key in ("RISK_INTERNAL_URL_WHITELIST_PATTERNS", "RISK_WRITTEN_POLICIES"):
        want = {"name": "dg-risk-settings", "key": key}
        assert _refs(ui)[key] == want and _refs(engine)[key] == want
    assert _refs(alerts)["RISK_WRITTEN_POLICIES"] == {"name": "dg-risk-settings", "key": "RISK_WRITTEN_POLICIES"}
    for container in (ui, engine, alerts):
        assert not any(e["name"] in ("RISK_INTERNAL_URL_WHITELIST_PATTERNS", "RISK_WRITTEN_POLICIES") and "value" in e
                       for e in container["env"]), "a literal value would let the two drift apart"


def test_the_api_mounts_the_writer_tokens() -> None:
    pod, ui = _container("40-ui.yaml", "data-governance-ui")
    env = {e["name"]: e.get("value") for e in ui["env"]}
    (mount,) = [m for m in ui["volumeMounts"] if m["name"] == "writer-tokens"]
    assert mount["mountPath"] == env["RISK_WRITER_TOKENS_DIR"] and mount["readOnly"] is True
    assert "subPath" not in mount, "a subPath mount never sees an added writer or a rotated token"
    (volume,) = [v for v in pod["volumes"] if v["name"] == "writer-tokens"]
    assert volume["secret"] == {"secretName": "dg-writer-tokens", "optional": True}


def test_the_switch_s_comment_changes_the_mode_with_an_explicit_written_policies() -> None:
    """#433 review 3, P3: a plain reinstall keeps the installed mode (or is refused), so the comment beside the switch
    gives the reinstall with an explicit --written-policies, and names `manifests` for an overlay's edit."""
    header = "".join(line.removeprefix("# ").removeprefix("#") + " " for line in
                     (K8S / "38-risk-settings.yaml").read_text().splitlines() if line.startswith("#"))
    assert "component reinstall --namespace <ns> --no-build --written-policies on" in header
    assert "--written-policies manifests" in header
