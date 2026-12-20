"""Render the shipped component for a selected namespace and explicit topology."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import yaml

from image_delivery import InstallError, image_name

OWNER = "data-governance.io/installation"
PART_OF = {"app.kubernetes.io/part-of": "data-governance"}
POSTGRES = "data-governance-postgres"
RECORD = "dg-installation"
RISK_SETTINGS = "dg-risk-settings"


def namespace_peer(namespace: str, pod: str | None = None) -> dict:
    result = {"namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": namespace}}}
    if pod:
        result["podSelector"] = {"matchLabels": {"app.kubernetes.io/name": pod}}
    return result


API = "data-governance-ui"
LEG_READY = "data-governance-leg-ready"


def env_value(docs: list[dict], env: dict) -> str | None:
    """An env entry's value as the pod gets it: its ``value``, or the rendered ConfigMap
    key its ``valueFrom.configMapKeyRef`` names (``dg-risk-settings``, 38-risk-settings.yaml)."""
    if "value" in env:
        return env["value"]
    ref = (env.get("valueFrom") or {}).get("configMapKeyRef") or {}
    for doc in docs:
        if doc.get("kind") == "ConfigMap" and doc["metadata"]["name"] == ref.get("name"):
            return (doc.get("data") or {}).get(ref.get("key"))
    return None


def written_policies_on(docs: list[dict]) -> bool:
    """Whether the rendered API Deployment runs written policies (``RISK_WRITTEN_POLICIES=on``,
    issue #394, from ``dg-risk-settings``): then it publishes OPA's policy and must reach OPA."""
    for doc in docs:
        if doc.get("kind") == "Deployment" and doc["metadata"]["name"] == API:
            for container in doc["spec"]["template"]["spec"].get("containers", []):
                for env in container.get("env", []):
                    if env.get("name") == "RISK_WRITTEN_POLICIES" and env_value(docs, env) == "on":
                        return True
    return False


# The consumers of the written-policies switch (dg-risk-settings), which deploy/component.py restarts.
CONSUMERS = (API, LEG_READY, "data-governance-risk-alerts")


def check_rendered_mode(docs: list[dict]) -> None:
    """Every consumer the render holds resolves ``RISK_WRITTEN_POLICIES`` to the mode the render installs (the
    rendered ``dg-risk-settings``'s, the requested one when ``--written-policies`` is given), and OPA's policy source
    is shaped for it (``/policies`` loaded only when off), else an :class:`InstallError` before anything is applied
    (#433 review 3): an overlay may set a consumer's switch literally, leaving it in the other mode."""
    settings = [doc for doc in docs if doc.get("kind") == "ConfigMap" and doc["metadata"]["name"] == RISK_SETTINGS]
    if not settings:
        return
    wanted = (settings[0].get("data") or {}).get("RISK_WRITTEN_POLICIES") == "on"
    word = {True: "on", False: "off"}
    wrong = []
    for doc in docs:
        if doc.get("kind") != "Deployment":
            continue
        name = doc["metadata"]["name"]
        pod = doc["spec"]["template"]["spec"]
        if name in CONSUMERS:
            values = [env_value(docs, env) for container in pod.get("containers", [])
                      for env in container.get("env", []) if env.get("name") == "RISK_WRITTEN_POLICIES"]
            got = {value == "on" for value in values} or {False}  # unset is off
            if got != {wanted}:
                wrong.append(f"{name} resolves RISK_WRITTEN_POLICIES to {', '.join(repr(v) for v in values) or 'unset'}")
        elif name == "opa":
            loads_disk = any((v.get("configMap") or {}).get("name") == "opa-policy" for v in pod.get("volumes", []))
            if loads_disk is wanted:
                wrong.append(f"opa {'loads' if loads_disk else 'does not load'} /policies (the opa-policy ConfigMap)")
    if wrong:
        raise InstallError(f"the rendered manifests disagree on the written-policies mode: {RISK_SETTINGS} installs "
                           f"{word[wanted]}, but " + "; ".join(wrong) + ". Remove the overlay's literal setting, so "
                           f"every consumer reads {RISK_SETTINGS}, or set it to {word[wanted]}")


def opa_without_disk_policy(doc: dict) -> dict:
    """The OPA Deployment *doc* with no policy loaded from disk: with written policies on, dg's
    API is OPA's one policy source (it publishes the shipped and written rules together, at
    start and on every write, through OPA's REST API), and the shipped Rego loaded from
    ``/policies`` beside it is refused by OPA (``multiple default rules``). The ``opa-policy``
    ConfigMap stays: the API and the other readers take ``rules_source.json`` from it. Until
    the API's first publish OPA has no policy, and the engine's decisions are deferred (an
    error, never an allow)."""
    pod = doc["spec"]["template"]["spec"]
    mounted = {v["name"] for v in pod.get("volumes", []) if v.get("configMap", {}).get("name") == "opa-policy"}
    for container in pod.get("containers", []):
        mounts = [m for m in container.get("volumeMounts", []) if m["name"] in mounted]
        paths = {m["mountPath"] for m in mounts}
        container["args"] = [a for a in container.get("args", []) if a not in paths]
        container["volumeMounts"] = [m for m in container.get("volumeMounts", []) if m["name"] not in mounted]
        if not container["volumeMounts"]:
            del container["volumeMounts"]
    pod["volumes"] = [v for v in pod.get("volumes", []) if v["name"] not in mounted]
    if not pod["volumes"]:
        del pod["volumes"]
    return doc


def opa_peers(namespace: str, written: bool) -> list[dict]:
    """OPA's ingress peers: the leg-ready consumer, and the API only with written policies on
    (deploy/k8s/written-policies/opa-ingress-api.yaml is the same rule for a plain apply)."""
    return [namespace_peer(namespace, LEG_READY)] + ([namespace_peer(namespace, API)] if written else [])


def network_policy(name: str, pod: str, namespace: str, peers: list[dict], ports: list[int]) -> dict:
    return {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": name, "namespace": namespace},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": pod}},
            "policyTypes": ["Ingress"],
            "ingress": [{"from": peers, "ports": [{"port": p, "protocol": "TCP"} for p in ports]}] if peers else [],
        },
    }


def resource_key(doc: dict) -> dict:
    return {key: doc[key] for key in ("apiVersion", "kind")} | {
        key: doc["metadata"].get(key) for key in ("namespace", "name")
    }


def replace_dns(value, namespace: str):
    if isinstance(value, str):
        return value.replace(".data-governance.svc", f".{namespace}.svc")
    if isinstance(value, list):
        return [replace_dns(item, namespace) for item in value]
    if isinstance(value, dict):
        return {key: replace_dns(item, namespace) for key, item in value.items()}
    return value


def load_config(path: str | None) -> dict:
    if not path:
        return {}
    with Path(path).open() as source:
        config = yaml.safe_load(source)
    if not isinstance(config, dict) or set(config) - {"images", "resources", "replicas", "imagePullSecrets"}:
        raise InstallError("--config accepts images, resources, replicas and imagePullSecrets mappings only")
    for field in ("images", "resources", "replicas"):
        if not isinstance(config.get(field, {}), dict):
            raise InstallError(f"--config {field} must be a mapping")
    if set(config.get("images", {})) - {"receiver", "ui", "classification", "postgres", "opa", "collector"}:
        raise InstallError("--config contains an unknown image role")
    for ref in config.get("images", {}).values():
        if not isinstance(ref, str) or not ref or any(char.isspace() for char in ref):
            raise InstallError("--config image references must be nonempty strings without whitespace")
    pulls = config.get("imagePullSecrets", [])
    if not isinstance(pulls, list) or any(not isinstance(n, str) or not n for n in pulls):
        raise InstallError("imagePullSecrets must be a list of existing Secret names")
    return config


def render(root: Path, args, installation: str, config: dict, *, registry_delivery: bool) -> tuple[list[dict], dict]:
    namespace = args.namespace
    # The overlay settings() resolved (--k8s-dir, else DG_K8S_DIR, else the one recorded; #433 review 2, 8), else the
    # stock manifests: never DG_K8S_DIR again here, so --k8s-dir stock renders deploy/k8s, as it records (overnight r1, 4).
    source = Path(getattr(args, "k8s_dir", None) or root / "deploy/k8s")
    docs = []
    for path in sorted(source.iterdir()):
        if path.suffix in {".yaml", ".yml", ".json"}:
            docs.extend(doc for doc in yaml.safe_load_all(path.read_text()) if doc)
    # Namespace and credential creation are lifecycle operations, never a
    # blanket apply that rotates a live DB's password to a placeholder.
    docs = [doc for doc in docs if doc["kind"] not in {"Namespace", "Secret"}]
    mode = getattr(args, "written_policies", None)
    if mode is not None:
        # The mode given (--written-policies) or recorded, in place of the manifests' (#433 review 2, 8).
        settings = [doc for doc in docs if doc["kind"] == "ConfigMap" and doc["metadata"]["name"] == RISK_SETTINGS]
        if len(settings) != 1:
            raise InstallError(f"--written-policies needs the manifests' ConfigMap {RISK_SETTINGS} (38-risk-settings.yaml)")
        data = settings[0].setdefault("data", {})
        overlay = "on" if data.get("RISK_WRITTEN_POLICIES") == "on" else "off"
        if (not getattr(args, "explicit_written_policies", True) and getattr(args, "action", None) in
                {"install", "reinstall"} and mode != overlay):
            # The recorded mode applies, as before, but never silently (#433 review 2, gap 4).
            print(f"WARNING: written policies: the installation's recorded --written-policies {mode} differs from "
                  f"the manifest overlay's RISK_WRITTEN_POLICIES {overlay} ({RISK_SETTINGS} in {source}); the recorded "
                  f"{mode} applies, so this reinstall installs written policies {mode}. To follow the overlay "
                  f"instead, pass --written-policies manifests", file=sys.stderr)
        data["RISK_WRITTEN_POLICIES"] = mode
    if not args.for_rossoctl:
        docs = [doc for doc in docs if doc["kind"] not in {"HTTPRoute", "ReferenceGrant", "NetworkPolicy"}]
        docs.extend(yaml.safe_load_all((root / "deploy/standalone/collector.yaml").read_text()))
    images = {
        role: image_name(f"{args.image_repo}/{role}:{args.image_tag}")
        for role in ("receiver", "ui", "classification")
    } | {
        "postgres": "docker.io/library/postgres:16-alpine",
        "opa": "docker.io/openpolicyagent/opa:1.19.0",
        "collector": "ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector:0.123.0",
    }
    images.update({key: image_name(ref) for key, ref in config.get("images", {}).items()})
    defaults = {
        "data-governance/receiver:latest": "receiver", "data-governance/ui:latest": "ui",
        "data-governance/classification:latest": "classification", "postgres:16-alpine": "postgres",
        "docker.io/openpolicyagent/opa:1.19.0": "opa",
        "ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector:0.123.0": "collector",
    }
    for index, original in enumerate(docs):
        doc = docs[index] = replace_dns(copy.deepcopy(original), namespace)
        meta = doc["metadata"]
        meta["namespace"] = namespace
        if doc["kind"] == "HTTPRoute":
            meta["namespace"] = args.gateway_namespace
            meta["name"] = "data-governance-ui" if namespace == "data-governance" else f"dg-ui-{namespace}"
            doc["spec"]["hostnames"] = [args.ui_hostname]
            for ref in doc["spec"]["parentRefs"]:
                ref["namespace"], ref["name"] = args.gateway_namespace, args.gateway_name
            for rule in doc["spec"]["rules"]:
                for ref in rule.get("backendRefs", []):
                    ref["namespace"] = namespace
        if doc["kind"] == "ReferenceGrant":
            for ref in doc["spec"]["from"]:
                ref["namespace"] = args.gateway_namespace
        if doc["kind"] == "NetworkPolicy":
            name = meta["name"]
            if name == "data-governance-postgres-ingress":
                doc["spec"]["ingress"][0]["from"] = [namespace_peer(namespace)]
            elif name == "data-governance-receiver-ingress":
                doc["spec"]["ingress"][0]["from"] = [namespace_peer(args.collector_namespace)]
            elif name == "data-governance-ui-ingress":
                doc["spec"]["ingress"][0]["from"] = [namespace_peer(args.gateway_namespace)]
        if doc["kind"] in {"Deployment", "StatefulSet"}:
            template = doc["spec"]["template"]
            template.setdefault("metadata", {}).setdefault("labels", {}).update(PART_OF | {OWNER: installation})
            pod = template["spec"]
            if config.get("imagePullSecrets"):
                pod["imagePullSecrets"] = [{"name": name} for name in config["imagePullSecrets"]]
            for container in pod.get("initContainers", []) + pod.get("containers", []):
                if container["image"] in defaults:
                    container["image"] = images[defaults[container["image"]]]
                # Registry tags must refresh on reinstall, including migrations.
                # Kind uses the verified imports even for configurable latest tags.
                container["imagePullPolicy"] = "Always" if registry_delivery else "IfNotPresent"
                # UI must not falsely report ready while its catalog is absent.
                for volume in pod.get("volumes", []):
                    if volume.get("configMap", {}).get("name") == "opa-policy":
                        volume["configMap"].pop("optional", None)
            for container in pod.get("containers", []):
                overrides = config.get("resources", {}).get(meta["name"], {})
                if overrides:
                    if set(overrides) - {"requests", "limits"}:
                        raise InstallError(f"resources for {meta['name']} accepts requests/limits only")
                    container["resources"] = overrides
            if meta["name"] in config.get("replicas", {}):
                replicas = config["replicas"][meta["name"]]
                multi = {"data-governance-receiver", "data-governance-ui", "data-governance-verdict"}
                if type(replicas) is not int or replicas < 1 or (meta["name"] not in multi and replicas != 1):
                    raise InstallError(f"unsupported replica count for {meta['name']} (singleton processors must stay at 1)")
                doc["spec"]["replicas"] = replicas
            # Postgres's claim; an install refuses any other StatefulSet (component.check_render_workloads).
            if doc["kind"] == "StatefulSet" and doc["spec"].get("volumeClaimTemplates"):
                claim = doc["spec"]["volumeClaimTemplates"][0]
                claim["metadata"].setdefault("labels", {}).update(PART_OF | {OWNER: installation})
                claim["spec"]["resources"]["requests"]["storage"] = args.storage_size
                if args.storage_class is not None:
                    claim["spec"]["storageClassName"] = args.storage_class
        meta.setdefault("labels", {}).update(PART_OF | {OWNER: installation})
    written = written_policies_on(docs)
    if written:
        # The manifest's OPA ingress admits leg-ready alone; the API publishes written
        # policies, so it is admitted beside it (written-policies/opa-ingress-api.yaml).
        for doc in docs:
            if doc["kind"] == "NetworkPolicy" and doc["metadata"]["name"] == "data-governance-opa-ingress":
                doc["spec"]["ingress"][0]["from"].append({"podSelector": {"matchLabels": {"app.kubernetes.io/name": API}}})
            if doc["kind"] == "Deployment" and doc["metadata"]["name"] == "opa":
                opa_without_disk_policy(doc)
    known = {doc["metadata"]["name"] for doc in docs if doc["kind"] in {"Deployment", "StatefulSet"}}
    if (set(config.get("resources", {})) | set(config.get("replicas", {}))) - known:
        raise InstallError("--config names an unknown workload")
    if not args.for_rossoctl:
        workloads = list(dict.fromkeys([namespace] + args.telemetry_namespace))
        docs.extend([
            network_policy("dg-otel-collector-ingress", "dg-otel-collector", namespace,
                           [namespace_peer(ns) for ns in workloads], [4317, 4318]),
            network_policy("data-governance-receiver-ingress", "data-governance-receiver", namespace,
                           [namespace_peer(namespace, "dg-otel-collector")], [4317, 4318]),
            network_policy("data-governance-ui-ingress", "data-governance-ui", namespace, [], [8080]),
            network_policy("data-governance-verdict-ingress", "data-governance-verdict", namespace,
                           [namespace_peer(ns) for ns in workloads], [8080]),
            network_policy("data-governance-postgres-ingress", POSTGRES, namespace,
                           [namespace_peer(namespace)], [5432]),
            network_policy("data-governance-opa-ingress", "opa", namespace, opa_peers(namespace, written), [8181]),
        ])
    for doc in docs:
        doc["metadata"].setdefault("labels", {}).update(PART_OF | {OWNER: installation})
    check_rendered_mode(docs)
    return docs, images
