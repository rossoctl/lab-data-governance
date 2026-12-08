"""Sentry's chart beside DAM (``deploy/helm/sentry-dam``, s-and-p-team/dam#22), rendered.

Renders the chart with ``helm template``, with its default values and the demo's
(``demos/dam/sentry-values.yaml``), and asserts what DAM, aiac's DAM integration and dg rely on:

- the onboarder runs ``python -u -m aiac.integrations.dam`` with ``/readyz`` and ``/healthz`` on
  its health port, every setting by its env name, and the token files mounted where those name;
- the onboarder writes to dg's API and reads dg's rule vocabulary there, with the destination
  types of DAM's Connections; it talks to the data check no more;
- the data check runs ``server.py`` on 9191 with its token, dg's settings and the written
  policies' ``deny_on``, behind Service ``mcp-policy`` (DAM's ``dataCheck.url``);
- the tokens DAM reads exist in both namespaces with one value each, and the retired data rules
  token is gone;
- the Keycloak client is made by a post-install/upgrade hook Job, whose RBAC reads one Secret;
- the NetworkPolicies in dg's namespace admit this pod to dg's receiver, verdict service and API;
- the chart's copies of the data check's files are the demo's own.

Skipped when ``helm`` is not on ``PATH``. No cluster is needed: ``lookup`` renders empty, so every
token is new.
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
CHART = REPO / "deploy" / "helm" / "sentry-dam"
DEMO_VALUES = REPO / "demos" / "dam" / "sentry-values.yaml"
NS = "sentry-dam"

pytestmark = pytest.mark.skipif(shutil.which("helm") is None, reason="helm is not on PATH")

ONBOARDER_ENV = {
    "AIAC_DAM_API_URL", "AIAC_DAM_TOKEN_FILE", "DG_API_URL", "DG_RULE_SCHEMA", "DG_ENTITY_TYPES",
    "AIAC_DAM_DESTINATION_TYPES", "AIAC_DAM_AGENT_NAMESPACE",
    "AIAC_DAM_STATE_NAMESPACE", "AIAC_DAM_STATE_CONFIGMAP", "AIAC_DAM_POLL_SECONDS",
    "AIAC_DAM_RETRY_SECONDS", "AIAC_DAM_HEALTH_PORT", "KEYCLOAK_URL", "KEYCLOAK_REALM",
    "KEYCLOAK_CLIENT_ID", "KEYCLOAK_CLIENT_SECRET_FILE", "LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY",
}
# Settings the integration no longer reads; none may come back.
RETIRED_ENV = {"AIAC_POLICY_FILE", "DG_RULES_FILE", "SENTRY_SERVICE_TOKEN", "DAM_API_URL",
               "DATA_NAMESPACE", "DATA_CONFIGMAP", "AGENT_NAMESPACE", "KEYCLOAK_CLIENT_SECRET",
               "AIAC_DAM_DATA_CHECK_URL", "AIAC_DAM_DATA_CHECK_TOKEN_FILE", "AIAC_DAM_DATA_CHECK_TOKEN"}


def render(*args: str) -> list[dict]:
    out = subprocess.run(
        ["helm", "template", "sentry", str(CHART), "-n", NS, *args],
        check=True, capture_output=True, text=True,
    ).stdout
    return [d for d in yaml.safe_load_all(out) if d]


def find(docs: list[dict], kind: str, name: str, namespace: str | None = None) -> dict:
    hits = [d for d in docs if d["kind"] == kind and d["metadata"]["name"] == name
            and (namespace is None or d["metadata"].get("namespace") == namespace)]
    assert len(hits) == 1, f"{kind} {name} in {namespace}: {len(hits)} found"
    return hits[0]


def container(docs: list[dict], name: str) -> dict:
    pod = find(docs, "Deployment", "mcp-policy", NS)["spec"]["template"]["spec"]
    return next(c for c in pod["containers"] if c["name"] == name)


def env_of(c: dict) -> dict[str, dict]:
    return {e["name"]: e for e in c.get("env", [])}


@pytest.fixture(scope="module", params=["default", "demo"])
def docs(request) -> list[dict]:
    return render() if request.param == "default" else render("-f", str(DEMO_VALUES))


def test_onboarder_runs_the_integration_with_its_probes(docs):
    c = container(docs, "onboarder")
    assert c["command"] == ["python", "-u", "-m", "aiac.integrations.dam"]
    ports = {p["name"]: p["containerPort"] for p in c["ports"]}
    assert ports == {"health": 8080}
    assert c["readinessProbe"]["httpGet"] == {"path": "/readyz", "port": "health"}
    assert c["livenessProbe"]["httpGet"] == {"path": "/healthz", "port": "health"}


def test_onboarder_has_every_setting_and_no_retired_one(docs):
    c = container(docs, "onboarder")
    env = env_of(c)
    assert ONBOARDER_ENV <= env.keys()
    assert not RETIRED_ENV & env.keys()
    assert env["AIAC_DAM_API_URL"]["value"] == "http://platform-apiserver.default.svc.cluster.local:4003"
    assert env["DG_API_URL"]["value"] == "http://data-governance-ui.data-governance:8080"
    assert env["DG_RULE_SCHEMA"]["value"] == "http://data-governance-ui.data-governance:8080/risk/rules/schema"
    assert env["DG_ENTITY_TYPES"]["value"] == "http://data-governance-ui.data-governance:8080/risk/rules/entity-types"
    types = json.loads(env["AIAC_DAM_DESTINATION_TYPES"]["value"])
    assert types["hosts"]["githubcopilot.com"] == "github" and types["templates"]["github-app"] == "github"
    assert env["AIAC_DAM_AGENT_NAMESPACE"]["value"] == "platform-agents"
    assert env["AIAC_DAM_STATE_NAMESPACE"]["value"] == NS
    assert env["AIAC_DAM_STATE_CONFIGMAP"]["value"] == "mcp-policy-data"
    assert env["KEYCLOAK_URL"]["value"] == "http://platform-keycloak.default.svc.cluster.local:8080"
    assert env["KEYCLOAK_REALM"]["value"] == "platform"
    assert env["KEYCLOAK_CLIENT_ID"]["value"] == "sentry-policy"
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY"):
        assert env[key]["valueFrom"]["secretKeyRef"] == {"name": "aiac-dam-llm", "key": key}
    # No /dam or /dg mounts any more; each *_FILE points into a mounted Secret.
    mounts = {m["mountPath"]: m["name"] for m in c["volumeMounts"]}
    assert not {"/dam", "/dg"} & mounts.keys()
    volumes = {v["name"]: v for v in find(docs, "Deployment", "mcp-policy", NS)["spec"]["template"]["spec"]["volumes"]}
    expected = {
        "AIAC_DAM_TOKEN_FILE": ("sentry-service-token", "token"),
        "KEYCLOAK_CLIENT_SECRET_FILE": ("sentry-policy-keycloak", "secret"),
    }
    for var, (secret, key) in expected.items():
        path = Path(env[var]["value"])
        assert path.name == key
        volume = volumes[mounts[str(path.parent)]]
        assert volume["secret"]["secretName"] == secret


def test_demo_values_never_pull_the_local_aiac_image():
    c = container(render("-f", str(DEMO_VALUES)), "onboarder")
    assert c["image"] == "localhost/aiac-agent:local"
    assert c["imagePullPolicy"] == "Never"


def test_data_check_serves_on_9191_with_its_tokens(docs):
    c = container(docs, "server")
    assert c["command"] == ["python", "-u", "/app/server.py"]
    assert c["image"] == "mirror.gcr.io/library/python:3.12-slim"
    assert c["ports"] == [{"name": "http", "containerPort": 9191}]
    assert c["readinessProbe"]["httpGet"]["path"] == "/healthz"
    env = env_of(c)
    assert env["PORT"]["value"] == "9191"
    assert env["DATA_CHECK_TOKEN"]["valueFrom"]["secretKeyRef"] == {"name": "sentry-data-check-token", "key": "token"}
    assert "DATA_RULES_TOKEN" not in env
    assert env["DG_DENY_ON"]["value"] == "block,mask,redact,require_approval,escalate"
    assert env["DG_VERDICT_SECRET"]["valueFrom"]["secretKeyRef"] == {"name": "dg-verdict-secret", "key": "secret"}
    assert env["DG_RECEIVER_URL"]["value"].startswith("http://data-governance-receiver.data-governance.svc:4318")
    assert env["DG_VERDICT_URL"]["value"].startswith("http://data-governance-verdict.data-governance.svc:8080")
    service = find(docs, "Service", "mcp-policy", NS)
    assert service["spec"]["ports"][0]["port"] == 9191
    pod_labels = find(docs, "Deployment", "mcp-policy", NS)["spec"]["template"]["metadata"]["labels"]
    assert service["spec"]["selector"].items() <= pod_labels.items()


def test_data_check_code_is_the_demos_own(docs):
    cm = find(docs, "ConfigMap", "mcp-policy-server", NS)
    for name in ("server.py", "dg_check.py"):
        source = (REPO / "demos" / "dam" / "policy-service" / name).read_text()
        assert cm["data"][name].strip() == source.strip()


def test_tokens_in_both_namespaces_with_one_value(docs):
    for name in ("sentry-service-token", "sentry-data-check-token"):
        ours = find(docs, "Secret", name, NS)["data"]["token"]
        dams = find(docs, "Secret", name, "default")["data"]["token"]
        assert ours == dams
        assert len(base64.b64decode(ours)) >= 32
    assert not [d for d in docs if d["kind"] == "Secret" and d["metadata"]["name"] == "sentry-data-rules-token"]
    find(docs, "Secret", "sentry-policy-keycloak", NS)
    tokens = {find(docs, "Secret", n, NS)["data"]["token"] for n in ("sentry-service-token", "sentry-data-check-token")}
    assert len(tokens) == 2


def test_no_dam_copies_without_create_secrets():
    docs = render("--set", "dam.createSecrets=false")
    assert not [d for d in docs if d["kind"] == "Secret" and d["metadata"]["namespace"] == "default"]


def test_state_configmap_is_kept_and_writable(docs):
    cm = find(docs, "ConfigMap", "mcp-policy-data", NS)
    assert cm["metadata"]["annotations"]["helm.sh/resource-policy"] == "keep"
    role = find(docs, "Role", "aiac-dam-decisions", NS)
    assert role["rules"] == [{"apiGroups": [""], "resources": ["configmaps"],
                              "resourceNames": ["mcp-policy-data"], "verbs": ["get", "patch"]}]
    reader = find(docs, "Role", "aiac-dam-agent-reader", "platform-agents")
    assert reader["rules"][0]["resources"] == ["agents"]
    assert {"get", "list"} <= set(reader["rules"][0]["verbs"])
    binding = find(docs, "RoleBinding", "aiac-dam-agent-reader", "platform-agents")
    assert binding["subjects"] == [{"kind": "ServiceAccount", "name": "aiac-dam-onboarder", "namespace": NS}]


def test_keycloak_client_hook_job(docs):
    job = find(docs, "Job", "mcp-policy-keycloak-client", NS)
    assert job["metadata"]["annotations"]["helm.sh/hook"] == "post-install,post-upgrade"
    c = job["spec"]["template"]["spec"]["containers"][0]
    assert c["command"] == ["python", "-u", "/job/keycloak_client.py"]
    env = {e["name"]: e.get("value") for e in c["env"]}
    assert env["ADMIN_SECRET_NAMESPACE"] == "default"
    assert env["ADMIN_SECRET_NAME"] == "platform-keycloak-secrets"
    # The admin password is never in the pod spec: the Job reads it through the API.
    assert not any("valueFrom" in e for e in c["env"])
    role = find(docs, "Role", "sentry-dam-mcp-policy-keycloak-client", "default")
    assert role["rules"] == [{"apiGroups": [""], "resources": ["secrets"],
                              "resourceNames": ["platform-keycloak-secrets"], "verbs": ["get"]}]


def test_keycloak_job_off_with_an_existing_client_secret():
    docs = render("--set", "keycloak.client.manage=false", "--set", "keycloak.client.existingSecret=kc")
    assert not [d for d in docs if d["kind"] == "Job"]
    assert not [d for d in docs if d["kind"] == "Secret" and d["metadata"]["name"] == "sentry-policy-keycloak"]
    volumes = find(docs, "Deployment", "mcp-policy", NS)["spec"]["template"]["spec"]["volumes"]
    assert {"name": "keycloak-client", "secret": {"secretName": "kc"}} in volumes


def test_network_policies_admit_this_pod_to_dg(docs):
    pod_labels = find(docs, "Deployment", "mcp-policy", NS)["spec"]["selector"]["matchLabels"]
    targets = {
        "sentry-dam-to-receiver": ("data-governance-receiver", 4318),
        "sentry-dam-to-verdict": ("data-governance-verdict", 8080),
        "sentry-dam-to-api": ("data-governance-ui", 8080),
    }
    for name, (app, port) in targets.items():
        np = find(docs, "NetworkPolicy", name, "data-governance")
        assert np["spec"]["podSelector"]["matchLabels"] == {"app.kubernetes.io/name": app}
        peer = np["spec"]["ingress"][0]["from"][0]
        assert peer["namespaceSelector"]["matchLabels"] == {"kubernetes.io/metadata.name": NS}
        assert peer["podSelector"]["matchLabels"] == pod_labels
        assert np["spec"]["ingress"][0]["ports"] == [{"protocol": "TCP", "port": port}]


def test_org_policy_text_is_mounted_as_a_file():
    docs = render("--set", "orgPolicy.text=Never delete a repository.")
    env = env_of(container(docs, "onboarder"))
    assert env["AIAC_ORG_POLICY_FILE"]["value"] == "/etc/sentry/org-policy/policy.md"
    assert find(docs, "ConfigMap", "mcp-policy-org-policy", NS)["data"]["policy.md"] == "Never delete a repository."
