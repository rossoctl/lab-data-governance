#!/usr/bin/env python3
"""Complete, explicitly owned DG component lifecycle; dg.sh is the public CLI."""
from __future__ import annotations

import argparse
import copy
import dataclasses
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import uuid
from decimal import Decimal
from pathlib import Path

import yaml

from component_access import Access
from component_resources import (API, CONSUMERS, OWNER, PART_OF, POSTGRES, RECORD, load_config, render,
                                 resource_key, written_policies_on)
from image_delivery import Images, InstallError, image_name, kind_cluster_name, run

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def namespace_name(value: str) -> str:
    if len(value) > 63 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", value):
        raise argparse.ArgumentTypeError("namespace must be a Kubernetes DNS label (1..63 lowercase letters, digits or hyphens)")
    return value


def port(value: str) -> int:
    if not re.fullmatch(r"[0-9]+", value) or not 1 <= int(value) <= 65535:
        raise argparse.ArgumentTypeError("port must be an integer in 1..65535")
    return int(value)


WRITER_TOKENS = "dg-writer-tokens"
# The writers the installer gives a token when it creates WRITER_TOKENS: Sentry's onboarder,
# which writes as "sentry" (docs/policy-text-rules.md section 2). Another writer is another key
# of the Secret (docs/cli.md); a key the operator adds or rotates is never overwritten.
INSTALLED_WRITERS = ("sentry",)


def credential_keys(name: str) -> list[str]:
    """The keys a credential Secret must hold, nonempty. The writer tokens hold one key per
    writer, and none is required: with none, the API refuses every write."""
    if name == WRITER_TOKENS:
        return []
    return ["POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"] if name == POSTGRES else ["secret"]


def storage_bytes(value: str) -> Decimal:
    """Compare Kubernetes quantities independently of their serialized spelling."""
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([EPTGMK]i|[EPTGMk]|[mun]|[eE][+-]?[0-9]+)?", str(value))
    if not match:
        raise InstallError(f"invalid Kubernetes storage quantity {value!r}")
    number, suffix = match.groups()
    if not suffix:
        multiplier = 1
    elif suffix.endswith("i"):
        multiplier = 1024 ** ("KMGTPE".index(suffix[0]) + 1)
    elif suffix in {"n", "u", "m"}:
        multiplier = Decimal(10) ** {"n": -9, "u": -6, "m": -3}[suffix]
    elif suffix not in {"E"} and suffix[0] in {"e", "E"}:
        multiplier = Decimal(10) ** int(suffix[1:])
    else:
        multiplier = 1000 ** ("kMGTPE".index(suffix) + 1)
    return Decimal(number) * multiplier


# --written-policies' values; DG_WRITTEN_POLICIES, its default, is held to them too (#433 review 3).
WRITTEN_POLICY_MODES = ("on", "off", "manifests")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("action", choices=["install", "reinstall", "status", "uninstall"], nargs="?", default="status")
    result.add_argument("--namespace", type=namespace_name, default=os.environ.get("DG_NAMESPACE", "data-governance"))
    result.add_argument("--for-rossoctl", action="store_true", default=os.environ.get("DG_FOR_ROSSOCTL") == "1")
    result.add_argument("--context", default=os.environ.get("DG_KUBE_CONTEXT"))
    result.add_argument("--ui-port", type=port, default=os.environ.get("DG_UI_PORT"))
    result.add_argument("--bind-address", default=os.environ.get("DG_BIND_ADDRESS"))
    result.add_argument("--otlp-grpc-port", type=port, default=os.environ.get("DG_OTLP_GRPC_PORT"))
    result.add_argument("--otlp-http-port", type=port, default=os.environ.get("DG_OTLP_HTTP_PORT"))
    result.add_argument("--ui-access", choices=["auto", "forward", "gateway"])
    result.add_argument("--telemetry-namespace", action="append", type=namespace_name)
    result.add_argument("--storage-class", default=os.environ.get("DG_STORAGE_CLASS"))
    result.add_argument("--storage-size", default=os.environ.get("DG_STORAGE_SIZE"))
    result.add_argument("--image-repo", default=os.environ.get("IMAGE_REPO"))
    result.add_argument("--image-tag", default=os.environ.get("IMAGE_TAG"))
    result.add_argument("--config", help="YAML image/resource/replica/imagePullSecret settings")
    result.add_argument("--kind-cluster", default=os.environ.get("KIND_CLUSTER"))
    result.add_argument("--container-tool", default=os.environ.get("CONTAINER_TOOL"))
    result.add_argument("--push", action="store_true")
    result.add_argument("--no-build", action="store_true")
    result.add_argument("--reuse-classification", action="store_true")
    result.add_argument("--keep-data", action="store_true")
    result.add_argument("--adopt-existing", action="store_true", help="explicitly adopt an older, unrecorded DG installation")
    result.add_argument("--timeout", type=int, default=600, help="per-workload readiness seconds")
    result.add_argument("--collector-namespace", type=namespace_name, default=os.environ.get("COLLECTOR_NAMESPACE"))
    result.add_argument("--collector-configmap", default=os.environ.get("COLLECTOR_CONFIGMAP"))
    result.add_argument("--collector-deployment", default=os.environ.get("COLLECTOR_DEPLOY"))
    result.add_argument("--gateway-namespace", type=namespace_name)
    result.add_argument("--gateway-name")
    result.add_argument("--ui-hostname")
    result.add_argument("--written-policies", choices=WRITTEN_POLICY_MODES,
                        default=os.environ.get("DG_WRITTEN_POLICIES") or None,
                        help="the written-policies mode to install (dg-risk-settings' RISK_WRITTEN_POLICIES); recorded, "
                             "so a reinstall keeps it; 'manifests' follows the rendered manifests' value. Without it, a "
                             "reinstall that would change the installed mode is refused")
    # DG_K8S_DIR is read in settings() alone (overnight r1, 4).
    result.add_argument("--k8s-dir",
                        help="the manifests to render (default DG_K8S_DIR, else the recorded overlay, else deploy/k8s); "
                             "recorded, so a reinstall keeps the overlay; 'stock' restores deploy/k8s")
    result.add_argument("--rules-source", default=os.environ.get("DG_RULES_SOURCE"),
                        help="the operator's rule catalogue (JSON) to compile into opa-policy in place of sentry's "
                             "shipped one; recorded, so a reinstall keeps it; 'shipped' restores sentry's")
    return result


class Kubernetes:
    def __init__(self, context: str | None):
        if not shutil.which("kubectl"):
            raise InstallError("'kubectl' is not on PATH; configure Kubernetes access")
        run(["kubectl", "version", "--client"])
        self.context = context or run(["kubectl", "config", "current-context"]).stdout.strip()
        if not self.context:
            raise InstallError("no Kubernetes context selected; use --context")
        self.argv = ["kubectl", "--context", self.context]
        config = self.call(["config", "view", "--minify", "-o", "json"], json_output=True)
        self.server = config["clusters"][0]["cluster"]["server"]

    def call(self, args: list[str], *, data: str | None = None, json_output=False, capture=True):
        output = run(self.argv + args, data=data, capture=capture).stdout
        return json.loads(output) if json_output else output

    def get(self, kind: str, name: str | None = None, namespace: str | None = None):
        argv = (["-n", namespace] if namespace else []) + ["get", kind]
        if name:
            argv += [name, "--ignore-not-found"]
        output = self.call(argv + ["-o", "json"])
        return json.loads(output) if output.strip() else None

    def apply(self, docs: list[dict]) -> None:
        if docs:
            self.call(["apply", "-f", "-"], data=yaml.safe_dump_all(docs), capture=False)

    def wait(self, kind: str, name: str, namespace: str, seconds: int) -> None:
        self.call(["-n", namespace, "rollout", "status", f"{kind}/{name}", f"--timeout={seconds}s"], capture=False)

    def delete(self, item: dict) -> None:
        self.call((["-n", item["namespace"]] if item.get("namespace") else []) +
                  ["delete", item["kind"], item["name"], "--ignore-not-found", "--wait=true", "--timeout=120s"], capture=False)


DEFAULTS = {
    "ui_port": 8080, "bind_address": "127.0.0.1", "otlp_grpc_port": 4317, "otlp_http_port": 4318,
    "ui_access": "auto", "telemetry_namespace": [], "storage_size": "10Gi",
    "image_repo": "data-governance", "image_tag": "latest",
    "collector_namespace": "rossoctl-system", "collector_configmap": "otel-collector-config",
    "collector_deployment": "otel-collector", "gateway_namespace": "rossoctl-system",
    "gateway_name": "http", "ui_hostname": None, "storage_class": None,
    # The operator's catalogue file (--rules-source), None for sentry's shipped one (#433 review, 10).
    "rules_source": None,
    # The manifest overlay (--k8s-dir, DG_K8S_DIR), None for deploy/k8s, and the written-policies mode given
    # explicitly (--written-policies), None to follow the manifests: a reinstall keeps both (#433 review 2, 8).
    "k8s_dir": None,
    "written_policies": None,
}


def settings(args, saved: dict) -> None:
    # Whether this invocation states the mode itself, not only through the record (#433 review 2, 8).
    args.explicit_written_policies = getattr(args, "written_policies", None) is not None
    previous = saved.get("settings", {})
    # The overlay: --k8s-dir, else DG_K8S_DIR, else the recorded one. The one place the variable is read, so what is
    # recorded is what render() reads (overnight r1, 4): --k8s-dir stock means deploy/k8s, DG_K8S_DIR set or not.
    if getattr(args, "k8s_dir", None) is None:
        args.k8s_dir = os.environ.get("DG_K8S_DIR") or None
    for key, default in DEFAULTS.items():
        if getattr(args, key) is None:
            setattr(args, key, previous.get(key, default))
    if args.for_rossoctl and not args.ui_hostname:
        args.ui_hostname = "dg.localtest.me" if args.namespace == "data-governance" else f"{args.namespace}.localtest.me"
    if saved and args.for_rossoctl and saved.get("state") != "retained":
        targets = ("collector_namespace", "collector_configmap", "collector_deployment", "gateway_namespace", "gateway_name")
        changed = ["--" + key.replace("_", "-") for key in targets
                   if getattr(args, key) != previous.get(key, DEFAULTS[key])]
        if changed:
            raise InstallError("changing recorded shared targets (" + ", ".join(changed) +
                               ") requires component uninstall --for-rossoctl --keep-data before reinstalling with the new target options")
    if args.written_policies == "manifests":
        args.written_policies = None
    if args.k8s_dir == "stock":
        args.k8s_dir = None
    elif args.k8s_dir is not None:
        args.k8s_dir = os.path.abspath(args.k8s_dir)
        if not os.path.isdir(args.k8s_dir):
            if args.action in {"install", "reinstall"}:
                raise InstallError(f"the manifest overlay {args.k8s_dir} (--k8s-dir or DG_K8S_DIR, or the one the "
                                   "installation recorded) is not a directory; pass the overlay, or --k8s-dir stock")
            print(f"note: the recorded manifest overlay {args.k8s_dir} is gone; reading deploy/k8s", file=sys.stderr)
            args.k8s_dir = None
    if args.rules_source == "shipped":
        args.rules_source = None
    elif args.rules_source is not None:
        args.rules_source = os.path.abspath(args.rules_source)
    try:
        ipaddress.ip_address(args.bind_address)
    except ValueError as exc:
        raise InstallError("--bind-address must be an IP address (default 127.0.0.1)") from exc
    if not re.fullmatch(r"[1-9][0-9]*(?:Ei|Pi|Ti|Gi|Mi|Ki|E|P|T|G|M|k)?", args.storage_size):
        raise InstallError("--storage-size must be a positive Kubernetes storage quantity, such as 10Gi")
    if any(char.isspace() for char in args.image_repo + args.image_tag) or not args.image_repo or not args.image_tag:
        raise InstallError("--image-repo and --image-tag must be nonempty image reference parts")
    if args.no_build and args.reuse_classification:
        raise InstallError("--no-build and --reuse-classification cannot be combined")
    if args.timeout < 1:
        raise InstallError("--timeout must be positive")
    if args.action not in {"install", "reinstall"} and (args.no_build or args.reuse_classification or args.push or args.adopt_existing):
        raise InstallError("build/push/adoption flags apply to install/reinstall only")
    if args.keep_data and args.action != "uninstall":
        raise InstallError("--keep-data applies to uninstall only")
    if args.push and not ("." in args.image_repo.split("/")[0] or ":" in args.image_repo.split("/")[0] or args.image_repo.startswith("localhost/")):
        raise InstallError("--push requires a registry-qualified --image-repo")
    if args.ui_hostname and not re.fullmatch(r"[a-z0-9][a-z0-9.-]*", args.ui_hostname):
        raise InstallError("--ui-hostname must be a DNS hostname")


def policy(root: Path, installation: str, namespace: str, source: str | None = None) -> tuple[dict, str]:
    """The ``opa-policy`` ConfigMap and its compiled policy's hash: the catalogue *source* (the
    operator's file, ``--rules-source``), else sentry's shipped one, compiled into
    ``data_governance.rego`` and carried as ``rules_source.json``, the file the API, the engine
    and the alerts read (``RISK_RULES_SOURCE``), so a reinstall publishes the operator's edited
    catalogue, never sentry's in its place (#433 review, 10)."""
    from importlib import resources

    from sentry.data_rules.compile import compile_catalogue
    # The shipped catalogue is sentry's package data (s-and-p-team/sentry#13); *root*
    # is kept for the callers.
    path = Path(source) if source else Path(str(resources.files("sentry.data") / "rules_source.json"))
    if not path.is_file():
        raise InstallError(f"--rules-source {path} is not a readable file (pass the operator's catalogue JSON, "
                           "or 'shipped' for sentry's)")
    # One read (#433 review 2, 4): the module compiled and the rules_source.json published are the same bytes,
    # compiled as sentry's compile_bundle compiles a file (compile_catalogue: the schema, and no rule stating an
    # origin but the operator's; overnight r1, 1), so an edit between the two never splits them.
    try:
        text = path.read_bytes().decode("utf-8")
        catalogue = json.loads(text)
        # A JSON object, before any coercion (#433 review 3): an array of pairs would compile as the object it
        # converts to, and rules_source.json would carry the array the catalogue readers refuse.
        if not isinstance(catalogue, dict):
            raise ValueError("its root is not a JSON object (the catalogue's envelope: policy_id, version, rules, ...)")
        rego = compile_catalogue(catalogue)
    except Exception as exc:
        raise InstallError(f"the rule catalogue {path} does not compile: {exc}") from exc
    digest = hashlib.sha256(rego.strip().encode()).hexdigest()
    return {
        "apiVersion": "v1", "kind": "ConfigMap",
        "metadata": {"name": "opa-policy", "namespace": namespace, "labels": PART_OF | {OWNER: installation}},
        "data": {"data_governance.rego": rego, "rules_source.json": text},
    }, digest


# With written policies on: run in dg's API pod, which stores the policy OPA must serve, and
# which OPA's ingress admits (component_resources.opa_peers). It composes the stored policy and
# compares OPA's with it (data_governance.risk.rules.written.verify_published), waiting for the
# API's start-up publish.
WRITTEN_POLICY_CHECK = (
    "import os; from data_governance import db; db.configure(os.environ['DATABASE_URL'], min_size=0, max_size=1); "
    "from data_governance.risk.rules import written; "
    "digest=written.verify_published(); "
    "print('OPA: stored policy '+digest[:12]+' and decision endpoint verified')"
)


def installed_written_policies(kube: Kubernetes, namespace: str) -> bool:
    """Whether the INSTALLED API runs written policies: ``RISK_WRITTEN_POLICIES`` as the live
    API Deployment gets it, from the live ConfigMap its ``configMapKeyRef`` names
    (``dg-risk-settings``), compared as the API compares it (``== "on"``,
    data_governance/risk/config.py). Status picks its OPA probe from this, never from the
    manifests rendered for that invocation, which may lack the overlay the installation used
    (#420 review 3, 7). A mode that cannot be read fails status rather than guessing a probe."""
    def unreadable(why: str) -> InstallError:
        return InstallError(f"cannot read the installed written-policies mode: {why}")

    deployment = kube.get("deployment", API, namespace)
    if not deployment:
        raise unreadable(f"deployment/{API} is missing in {namespace}")
    for container in deployment["spec"]["template"]["spec"].get("containers", []):
        for env in container.get("env", []):
            if env.get("name") != "RISK_WRITTEN_POLICIES":
                continue
            if "value" in env:
                return env["value"] == "on"
            ref = (env.get("valueFrom") or {}).get("configMapKeyRef")
            if not ref:
                raise unreadable(f"deployment/{API} sets RISK_WRITTEN_POLICIES from a source other than a ConfigMap")
            settings = kube.get("configmap", ref["name"], namespace)
            value = ((settings or {}).get("data") or {}).get(ref["key"])
            if value is None:
                if ref.get("optional"):
                    return False
                raise unreadable(f"ConfigMap {namespace}/{ref['name']} or its key {ref['key']} is missing")
            return value == "on"
    return False  # unset: the API's default, off


# CONSUMERS (component_resources): the three that load the written-policies switch (dg-risk-settings,
# 38-risk-settings.yaml) once, at start: the API, the risk engine and the alerts processor (#420 review 5, 3).
OPA = "opa"
OPA_INGRESS = "data-governance-opa-ingress"
# The additive grant a plain apply uses for written policies (deploy/k8s/written-policies/
# opa-ingress-api.yaml): it admits the API beside OPA_INGRESS, and the installer never removes it.
OPA_INGRESS_WRITTEN = "data-governance-opa-ingress-written-policies"

# Run in a ready pod of a consumer: whether the running process's RISK_WRITTEN_POLICIES, which
# Kubernetes resolved from dg-risk-settings when the pod was created (a later ConfigMap edit
# reaches it only on a restart), turns written policies on, by dg's own check
# (data_governance.risk.config.WRITTEN_POLICIES, evaluated in the pod: no stripping, so a value
# with a trailing newline is off there and here; #420 review 5, 5).
#
# A pod of released dg main (0033) predates the setting: its config module has no WRITTEN_POLICIES, so
# the probe states MODE_ABSENT, which is read as off, the only mode that release has (#433 review 4, 5). Only
# that absence is: any other failure (the module raising, a missing data_governance, an exec that fails)
# leaves the pod's mode unstated, and the read fails.
MODE_ABSENT = "absent"
RUNNING_MODE_CHECK = (
    "try:\n"
    "    import data_governance.risk.config as config\n"
    "except ModuleNotFoundError as exc:\n"
    "    if exc.name != 'data_governance.risk.config':\n"
    "        raise\n"
    "    config = None\n"
    "absent = object()\n"
    "value = absent if config is None else getattr(config, 'WRITTEN_POLICIES', absent)\n"
    f"print('RISK_WRITTEN_POLICIES_ON=' + ({MODE_ABSENT!r} if value is absent else '1' if value is True else '0'))\n"
)


def running_written_policies(kube: Kubernetes, namespace: str, deployment_name: str = API, *,
                             missing_ok: bool = False) -> bool | None:
    """Whether the RUNNING *deployment_name* (the API by default) runs written policies: dg's own
    check of ``RISK_WRITTEN_POLICIES`` in each of its ready pods (:data:`RUNNING_MODE_CHECK`). After
    a ConfigMap edit and before the restart this is the old mode; the API's decides what OPA serves
    (#420 review 4, 4). A pod of released dg main, which has no such setting, is off (:data:`MODE_ABSENT`).
    Fails (never guesses) when no pod is ready, a pod cannot be read, or two
    ready pods hold different modes (a rollout under way). With *missing_ok*, no Deployment or no ready pod
    is ``None`` (nothing running holds a mode)."""
    def unreadable(why: str) -> InstallError:
        whose = "the running API's" if deployment_name == API else f"the running {deployment_name}'s"
        return InstallError(f"cannot read {whose} written-policies mode: {why}")

    deployment = kube.get("deployment", deployment_name, namespace)
    if not deployment:
        if missing_ok:
            return None
        raise unreadable(f"deployment/{deployment_name} is missing in {namespace}")
    labels = (deployment["spec"].get("selector") or {}).get("matchLabels") or {}
    if not labels:
        raise unreadable(f"deployment/{deployment_name} has no label selector")
    containers = deployment["spec"]["template"]["spec"].get("containers", [])
    container = next((c["name"] for c in containers
                      if any(e.get("name") == "RISK_WRITTEN_POLICIES" for e in c.get("env", []))),
                     containers[0]["name"] if containers else None)
    selector = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
    pods = kube.call(["-n", namespace, "get", "pods", "-l", selector, "-o", "json"], json_output=True).get("items", [])
    ready = [
        pod for pod in pods
        if not pod["metadata"].get("deletionTimestamp") and pod.get("status", {}).get("phase") == "Running"
        and any(c.get("type") == "Ready" and c.get("status") == "True" for c in pod["status"].get("conditions", []))
    ]
    if not ready:
        if missing_ok:
            return None
        raise unreadable(f"no ready pod of deployment/{deployment_name}")
    modes = {}
    for pod in ready:
        name = pod["metadata"]["name"]
        argv = ["-n", namespace, "exec", f"pod/{name}"] + (["-c", container] if container else [])
        try:
            output = kube.call(argv + ["--", "python", "-c", RUNNING_MODE_CHECK])
        except InstallError as exc:
            raise unreadable(f"pod/{name}: {exc}") from exc
        said = {line.removeprefix("RISK_WRITTEN_POLICIES_ON=") for line in output.splitlines()
                if line.startswith("RISK_WRITTEN_POLICIES_ON=")}
        if len(said) != 1 or not said <= {"0", "1", MODE_ABSENT}:
            raise unreadable(f"pod/{name} did not state it")
        # MODE_ABSENT: a released pod with no such setting, which is off (RUNNING_MODE_CHECK).
        modes[name] = said == {"1"}
    if len(set(modes.values())) > 1:
        on = sorted(name for name, mode in modes.items() if mode)
        raise unreadable(f"the ready pods of deployment/{deployment_name} disagree (on in {', '.join(on)}, off in "
                         "the others): a rollout is under way")
    return next(iter(modes.values()))


# The workloads the installer applies last, once every other has rolled out with no pod of an earlier revision
# left (#433 review 4, 1): the API, the only component that accepts and publishes written policies, and OPA, whose
# written-mode configuration serves them. A released dg main (0033) leg-ready pod, the only caller of the engine's
# compute, writes records with no rule origins, which this release reads as the operator's, so a written rule's
# mask would pass the gate's default deny_on; a released verdict replica answers the raw soft outcome of a correctly
# attributed record. Neither may still run when the first written policy can be accepted.
PUBLISHERS = (API, OPA)
REVISION = "deployment.kubernetes.io/revision"

# Every kind that creates pods, which the installer checks a render against what is installed (#433 review 5, 1):
# a previous release's replica of any of them may decide or answer verdicts. Of these a render may hold only
# Deployments and the Postgres StatefulSet (Installation.check_render_workloads).
WORKLOAD_KINDS = ("Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "ReplicationController", "Job", "CronJob",
                  "Pod")

# The stock workloads known NOT to compute, record or read decisions or their rule origins (#433 review 5, 1;
# re-derived from the code and the manifests by tests/deploy/test_component_omitted_decision_workload.py): the
# receiver (OTLP ingest and the migration), interactions, classification, data lineage and label lineage, none of
# whose modules references data_governance.risk or the decision tables, and Postgres, which stores records but
# answers no gate. Every other workload, whatever it runs (the API, OPA, leg-ready, the verdict service, the alerts
# processor, the trace trigger, and any renamed or unknown one), may decide or answer verdicts, so one that is
# installed but missing from the render is refused (Installation.check_decision_workloads). The shared Rossoctl
# collector lives in its own namespace and is never in the inventory, so it is outside the check altogether.
NON_DECIDING = frozenset({
    ("Deployment", "data-governance-receiver"),
    ("Deployment", "data-governance-interactions"),
    ("Deployment", "data-governance-classification"),
    ("Deployment", "data-governance-data-lineage"),
    ("Deployment", "data-governance-label-lineage"),
    ("StatefulSet", POSTGRES),
})


def _owners(obj: dict) -> set[tuple[str, str]]:
    return {(ref.get("kind"), ref.get("name")) for ref in (obj.get("metadata") or {}).get("ownerReferences") or []}


def _controlled(obj: dict) -> bool:
    """Whether a controller owns *obj* (a Deployment's ReplicaSet, a CronJob's Job, any controller's pod): it is
    part of that workload, not one of its own."""
    return any(ref.get("controller") for ref in (obj.get("metadata") or {}).get("ownerReferences") or [])


def _remains_of(pods: list[dict], jobs: list[dict], kind: str, name: str) -> list[str]:
    """What is left of workload *kind*/*name* once the workload itself is gone (and its selector with it), as
    ``pod/<name>`` and ``job/<name>``: a pod its controller's owner reference ties to it (the workload itself, a
    Deployment's ReplicaSet ``<name>-<pod-template-hash>``, or a CronJob's Job, which is listed too), a pod with
    the stock ``app.kubernetes.io/name`` label, or, for a bare Pod, the pod itself."""
    owners = {(kind, name)}
    found = []
    if kind == "CronJob":
        mine = sorted(job["metadata"]["name"] for job in jobs if (kind, name) in _owners(job))
        owners |= {("Job", job) for job in mine}
        found += [f"job/{job}" for job in mine]
    for pod in pods:
        meta = pod.get("metadata") or {}
        labels = meta.get("labels") or {}
        if (labels.get("app.kubernetes.io/name") == name or (kind == "Pod" and meta["name"] == name)
                or (kind != "Deployment" and owners & _owners(pod))
                or (kind == "Deployment" and "pod-template-hash" in labels
                    and ("ReplicaSet", f"{name}-{labels['pod-template-hash']}") in _owners(pod))):
            found.append(f"pod/{meta['name']}")
    return sorted(found)


def drain(kube: Kubernetes, namespace: str, name: str, seconds: int) -> None:
    """Wait until no pod of deployment *name* but its current ReplicaSet's is left, Terminating ones included:
    ``rollout status`` counts only pods not being deleted, and a Terminating pod still runs through its grace
    period. The current ReplicaSet is the Deployment's that carries its revision; a pod is its by the
    ``pod-template-hash`` label. Run after ``rollout status`` succeeded, when the controller no longer creates
    old pods; fails, naming the pods, when they outlive *seconds*. With no old pod (a fresh install), a no-op."""
    deployment = kube.get("deployment", name, namespace)
    if not deployment:
        raise InstallError(f"deployment/{name} is missing in {namespace}")
    labels = (deployment["spec"].get("selector") or {}).get("matchLabels") or {}
    if not labels:
        raise InstallError(f"deployment/{name} has no label selector: cannot tell its old pods")
    selector = ",".join(f"{k}={v}" for k, v in sorted(labels.items()))
    revision = (deployment["metadata"].get("annotations") or {}).get(REVISION)
    sets = kube.call(["-n", namespace, "get", "replicasets", "-l", selector, "-o", "json"], json_output=True)
    current = [rs for rs in sets.get("items", [])
               if any(ref.get("kind") == "Deployment" and ref.get("name") == name
                      for ref in rs["metadata"].get("ownerReferences") or [])
               and (rs["metadata"].get("annotations") or {}).get(REVISION) == revision]
    hashes = {(rs["metadata"].get("labels") or {}).get("pod-template-hash") for rs in current}
    if revision is None or len(current) != 1 or None in hashes:
        raise InstallError(f"cannot tell deployment/{name}'s current ReplicaSet (revision {revision!r}): its "
                           "previous release's pods may still run")

    def old() -> list[str]:
        pods = kube.call(["-n", namespace, "get", "pods", "-l", selector, "-o", "json"], json_output=True)
        return sorted(pod["metadata"]["name"] for pod in pods.get("items", [])
                      if (pod["metadata"].get("labels") or {}).get("pod-template-hash") not in hashes)

    left = old()
    if left:
        try:
            kube.call(["-n", namespace, "wait", "--for=delete", *(f"pod/{pod}" for pod in left),
                       f"--timeout={seconds}s"])
        except InstallError as exc:
            raise InstallError(f"deployment/{name} rolled out, but pods of its earlier revision are still there "
                               f"({', '.join('pod/' + pod for pod in left)}): {exc}") from exc
        left = old()
        if left:
            raise InstallError(f"deployment/{name} rolled out, but pods of its earlier revision are still there "
                               f"({', '.join('pod/' + pod for pod in left)})")


# OPA's port, by number and by its container port's name (deploy/k8s/95-opa.yaml).
OPA_PORTS = (8181, "http")


def _pod_labels(name: str) -> dict:
    """The labels a workload's pods carry as the stock manifests render them, without the installer's ownership
    label: what :func:`_admits_api` assumes when it is given no live labels (a manifest read, a unit test)."""
    return {"app.kubernetes.io/name": name} | PART_OF


@dataclasses.dataclass(frozen=True)
class LiveLabels:
    """The labels a NetworkPolicy's selectors are evaluated against (#433 review 3): each ready (else each) pod's
    of OPA and of the API, as the cluster holds them (the installer's ownership label and an overlay's included),
    and the namespace's. ``None`` for any that could not be read: a selector that needs it cannot be evaluated."""

    opa: tuple[dict, ...] | None
    api: tuple[dict, ...] | None
    namespace: dict | None


def _workload_labels(kube: Kubernetes, namespace: str, name: str) -> tuple[dict, ...] | None:
    """The labels of *name*'s pods (its Deployment's selector), else of its pod template; ``None`` when neither
    can be read."""
    try:
        deployment = kube.get("deployment", name, namespace)
        if not deployment:
            return None
        selector = (deployment["spec"].get("selector") or {}).get("matchLabels") or {}
        pods = []
        if selector:
            argv = ["-n", namespace, "get", "pods", "-l", ",".join(f"{k}={v}" for k, v in sorted(selector.items())),
                    "-o", "json"]
            pods = [pod for pod in kube.call(argv, json_output=True).get("items", [])
                    if not pod["metadata"].get("deletionTimestamp")]
    except (InstallError, KeyError, ValueError):
        return None
    if pods:
        return tuple((pod["metadata"].get("labels") or {}) for pod in pods)
    template = (deployment["spec"].get("template") or {}).get("metadata") or {}
    return (template.get("labels") or {},)


def live_labels(kube: Kubernetes, namespace: str) -> LiveLabels:
    """:class:`LiveLabels` read from the cluster (``kubectl get pods -l ...``, ``get namespace``)."""
    try:
        found = kube.get("namespace", namespace)
        # The API server sets kubernetes.io/metadata.name on every namespace.
        ns = ((found or {}).get("metadata") or {}).get("labels") or {}
        ns = ns | {"kubernetes.io/metadata.name": namespace}
    except (InstallError, ValueError):
        ns = None
    return LiveLabels(_workload_labels(kube, namespace, OPA), _workload_labels(kube, namespace, API), ns)


def _and(*values: bool | None) -> bool | None:
    """Three-valued AND: ``False`` wins, then ``None`` (cannot evaluate)."""
    return False if False in values else None if None in values else True


def _any(values) -> bool | None:
    """Three-valued OR: ``True`` wins, then ``None`` (cannot evaluate)."""
    values = list(values)
    return True if True in values else None if None in values else False


def _every(values) -> bool | None:
    """One answer for several pods: theirs when all agree, else ``None`` (cannot evaluate)."""
    values = set(values)
    return values.pop() if len(values) == 1 else None


def _selects(selector: dict | None, labels: dict | None) -> bool | None:
    """Whether the label selector *selector* (an empty one selects everything) selects *labels*; ``None`` when
    *labels* is unknown (and the selector is not empty) or an expression's operator is not Kubernetes'."""
    selector = selector or {}
    if not selector.get("matchLabels") and not selector.get("matchExpressions"):
        return True
    if labels is None:
        return None
    if not (selector.get("matchLabels") or {}).items() <= labels.items():
        return False
    for expr in selector.get("matchExpressions") or []:
        key, operator, values = expr.get("key"), expr.get("operator"), expr.get("values") or []
        if operator not in ("In", "NotIn", "Exists", "DoesNotExist"):
            return None
        if not ((operator == "In" and labels.get(key) in values)
                or (operator == "NotIn" and labels.get(key) not in values)
                or (operator == "Exists" and key in labels)
                or (operator == "DoesNotExist" and key not in labels)):
            return False
    return True


def _peer_admits(peer: dict, pods: tuple[dict, ...] | None, namespace_labels: dict | None, namespace: str,
                 policy_namespace: str | None) -> bool | None:
    """Whether the ingress peer *peer* of a policy in *policy_namespace* admits the pods labelled *pods* in
    *namespace*, labelled *namespace_labels* (no ``ipBlock``: an address range is never taken for the pod);
    ``None`` when it cannot be evaluated."""
    if "ipBlock" in peer or not ("podSelector" in peer or "namespaceSelector" in peer):
        return False
    if "namespaceSelector" in peer:
        where = _selects(peer["namespaceSelector"], namespace_labels)
    else:
        where = policy_namespace in (None, namespace)
    if "podSelector" not in peer:
        return where
    who = None if pods is None else _every(_selects(peer["podSelector"], pod) for pod in pods)
    return _and(where, who)


def _port_admits(entry: dict) -> bool:
    """Whether the ingress port *entry* admits TCP to OPA's port (:data:`OPA_PORTS`)."""
    if entry.get("protocol", "TCP") != "TCP":
        return False
    port = entry.get("port")
    if port is None or port in OPA_PORTS:
        return True
    return isinstance(port, int) and isinstance(entry.get("endPort"), int) and port <= OPA_PORTS[0] <= entry["endPort"]


def _admits_api(policy: dict | None, namespace: str, labels: LiveLabels | None = None) -> bool | None:
    """Whether the NetworkPolicy *policy* (``None`` when missing) is a grant of OPA to dg's API (#433 review 2,
    5): it selects OPA's pods, takes ingress, and one of its rules admits the API pod of *namespace* on OPA's port.
    A policy that admits the API to another workload, or to OPA on another port, is none. Its selectors are
    evaluated against *labels* (status passes the cluster's, :func:`live_labels`; #433 review 3), else the stock
    manifests' (:func:`_pod_labels`); ``None`` when they cannot be evaluated."""
    if not policy:
        return False
    if labels is None:
        labels = LiveLabels((_pod_labels(OPA),), (_pod_labels(API),), {"kubernetes.io/metadata.name": namespace})
    spec = policy.get("spec") or {}
    if "Ingress" not in (spec.get("policyTypes") or ["Ingress"]):
        return False
    opa = None if labels.opa is None else _every(_selects(spec.get("podSelector"), pod) for pod in labels.opa)
    if opa is False:
        return False
    where = (policy.get("metadata") or {}).get("namespace")
    rules = []
    for rule in spec.get("ingress") or []:
        peers, ports = rule.get("from") or [], rule.get("ports") or []
        admitted = True if not peers else _any(_peer_admits(peer, labels.api, labels.namespace, namespace, where)
                                               for peer in peers)
        rules.append(_and(admitted, not ports or any(_port_admits(entry) for entry in ports)))
    return _and(opa, _any(rules))


@dataclasses.dataclass(frozen=True)
class OpaRendering:
    """How the live OPA is configured for the written-policies mode (component_resources.render)."""

    #: The mode OPA is rendered for, counting either supported grant to the API: ``True`` when OPA
    #: loads no policy from ``/policies`` (no ``opa-policy`` volume) and :data:`OPA_INGRESS` or the
    #: additive :data:`OPA_INGRESS_WRITTEN` admits the API, ``False`` when it loads ``/policies`` and
    #: neither admits the API, ``None`` for anything else (half of each, or OPA missing).
    mode: bool | None
    #: Whether :data:`OPA_INGRESS_WRITTEN` admits the API: the installer never removes it, so
    #: switching off takes deleting it (#433 review, 9).
    extra_grant: bool = False
    #: :attr:`mode` were :data:`OPA_INGRESS_WRITTEN` deleted.
    without_extra: bool | None = None
    #: The NetworkPolicies whose selectors could not be evaluated against the live labels (#433 review 3):
    #: then the mode is unknown, and status never recommends deleting a policy.
    unevaluable: tuple[str, ...] = ()


def _mode(loads_disk: bool, admits_api: bool | None) -> bool | None:
    if admits_api is None:
        return None
    return (not loads_disk) if loads_disk != admits_api else None


def opa_rendering(kube: Kubernetes, namespace: str, labels: LiveLabels | None = None) -> OpaRendering:
    """The live OPA's :class:`OpaRendering`. It reads only OPA's Deployment, its two NetworkPolicies and the
    pod and namespace labels they select by (:func:`live_labels`), never OPA itself, so it holds when OPA
    cannot be reached (#433 review, 4)."""
    labels = live_labels(kube, namespace) if labels is None else labels
    extra = _admits_api(kube.get("networkpolicy", OPA_INGRESS_WRITTEN, namespace), namespace, labels)
    opa = kube.get("deployment", OPA, namespace)
    base = (_admits_api(kube.get("networkpolicy", OPA_INGRESS, namespace), namespace, labels) if opa else False)
    unevaluable = tuple(name for name, admits in ((OPA_INGRESS, base), (OPA_INGRESS_WRITTEN, extra)) if admits is None)
    if not opa:
        return OpaRendering(None, extra is True, None, unevaluable)
    volumes = opa["spec"]["template"]["spec"].get("volumes", []) or []
    loads_disk = any((v.get("configMap") or {}).get("name") == "opa-policy" for v in volumes)
    return OpaRendering(_mode(loads_disk, _any([base, extra])), extra is True, _mode(loads_disk, base), unevaluable)


def opa_rendered_for(kube: Kubernetes, namespace: str) -> bool | None:
    """:attr:`OpaRendering.mode` of the live OPA."""
    return opa_rendering(kube, namespace).mode


def mode_transition_steps(args, configured: bool, running: dict[str, bool], opa: bool | None, *,
                          extra_grant: bool = False, without_extra: bool | None = None) -> list[str]:
    """What the operator runs to finish a switch of written policies to *configured* (#420 review 5,
    3 and 10), every command naming the namespace: when OPA is not rendered for that mode, the
    installer re-run for the mode (it renders OPA's ``/policies`` and ingress for it and restarts the
    consumers and OPA); otherwise the restart of each consumer still on the old mode, and of OPA when
    switching off (OPA keeps the written policy the API pushed in memory). Switching off with
    *extra_grant* (:data:`OPA_INGRESS_WRITTEN` still admits the API) starts with deleting it, and
    the rest follows from *without_extra*, OPA's mode once it is gone (#433 review, 9)."""
    target = "on" if configured else "off"
    namespace = args.namespace
    # Every command is rendered from its arguments, quoted for the shell (#433 review 3): a context may hold a space.
    context = ["--context", args.context] if getattr(args, "context", None) else []

    def kubectl(*argv: str) -> str:
        return "  " + shlex.join(["kubectl", *context, "-n", namespace, *argv])

    first = []
    if not configured and extra_grant:
        first = [
            f"to finish turning written policies off: delete the NetworkPolicy {OPA_INGRESS_WRITTEN}, which still "
            "admits the API to OPA (the installer never removes it):",
            kubectl("delete", "networkpolicy", OPA_INGRESS_WRITTEN),
        ]
        opa = without_extra
    if opa is not configured:
        if configured:
            what = ("OPA must stop loading /policies (the opa-policy ConfigMap) and its NetworkPolicy "
                    f"({OPA_INGRESS}, or the additive {OPA_INGRESS_WRITTEN}) must admit the API")
        else:
            what = ("OPA must load /policies again and drop the written policy it keeps in memory, and its "
                    f"NetworkPolicy ({OPA_INGRESS}) admits leg-ready alone")
        flags = ["--for-rossoctl"] if getattr(args, "for_rossoctl", False) else []
        return first + [
            f"to finish turning written policies {target}: {what}. Re-run the installer for that mode, which applies it "
            "to dg-risk-settings, renders OPA and its ingress for it, records it for later reinstalls, and restarts "
            "the API, the engine, the alerts processor and OPA:",
            "  " + shlex.join(["./deploy/dg.sh", "component", "reinstall", "--namespace", namespace, *flags, *context,
                               "--no-build", "--written-policies", target]),
        ]
    # One list names the deployments both in the prose and in the command (#433 review 2, 7): each consumer still
    # on the old mode, and OPA only when switching off.
    restart = [name for name in CONSUMERS if running.get(name) is not configured] + ([] if configured else [OPA])
    if not restart:
        return first
    who = ", ".join("OPA" if name == OPA else name for name in restart)
    return first + [
        f"to finish turning written policies {target}: restart {who}"
        + (", which keeps the written policy the API pushed in memory" if OPA in restart else "") + ":",
        kubectl("rollout", "restart", *(f"deployment/{name}" for name in restart)),
    ]


def check_policy(kube: Kubernetes, args, expected: str, *, written: bool = False) -> None:
    """OPA serves the policy it should, and its decision endpoint answers. With written policies
    off, the compiled shipped catalogue (*expected*, its hash), from the leg-ready pod. With them
    on, OPA loads no policy from disk and serves the one dg's API stores and publishes (the
    shipped and written rules composed): compared with the API's stored policy, from the API's
    pod (:data:`WRITTEN_POLICY_CHECK`), never with the shipped hash."""
    if written:
        kube.call(["-n", args.namespace, "exec", f"deployment/{API}", "--", "python", "-c", WRITTEN_POLICY_CHECK],
                  capture=False)
        return
    # Use a legitimate OPA caller. OPA's writable REST ingress admits the leg-ready
    # consumer, and dg's API only when it runs written policies (it publishes them,
    # component_resources.opa_peers); never broaden it for an installer probe: exec
    # makes the request from the leg-ready pod, which is admitted either way.
    code = (
        "import hashlib,json,sys,urllib.request; "
        "modules=json.load(urllib.request.urlopen('http://opa:8181/v1/policies',timeout=10))['result']; "
        "assert any(hashlib.sha256(m.get('raw','').strip().encode()).hexdigest()==sys.argv[1] for m in modules), 'OPA loaded policy differs from compiled catalog'; "
        "request=urllib.request.Request('http://opa:8181/v1/data/data_governance/policy_decision',"
        "data=b'{\"input\":{}}',headers={'Content-Type':'application/json'}); "
        "body=json.load(urllib.request.urlopen(request,timeout=10)); "
        "decision=body.get('result'); "
        "assert isinstance(decision,dict) and decision.get('risk_level') and isinstance(decision.get('triggered_rules'),list), 'OPA decision endpoint has no valid policy result'; "
        "print('OPA: compiled policy and decision endpoint verified')"
    )
    kube.call(["-n", args.namespace, "exec", "deployment/data-governance-leg-ready", "--",
               "python", "-c", code, expected], capture=False)


def collector_tee(kube: Kubernetes, args, *, revert: bool = False) -> None:
    helper = os.environ.get("DG_PATCH_COLLECTOR", str(ROOT / "deploy/patch-rossoctl-collector.sh"))
    env = os.environ | {
        "DG_NAMESPACE": args.namespace, "DG_KUBE_CONTEXT": kube.context,
        "COLLECTOR_NAMESPACE": args.collector_namespace, "COLLECTOR_CONFIGMAP": args.collector_configmap,
        "COLLECTOR_DEPLOY": args.collector_deployment,
        "RECEIVER_ENDPOINT": f"data-governance-receiver.{args.namespace}.svc.cluster.local:4317",
        "PYTHON": sys.executable,
    }
    run([helper] + (["--revert"] if revert else []), capture=False, env=env)


def collector_ready(kube: Kubernetes, args) -> bool:
    obj = kube.get("deployment", args.collector_deployment, args.collector_namespace)
    desired = obj.get("spec", {}).get("replicas", 1) if obj else 0
    count = obj.get("status", {}).get("readyReplicas", 0) if obj else 0
    okay = bool(obj and desired > 0 and count == desired and
                obj.get("status", {}).get("observedGeneration", 0) >= obj["metadata"].get("generation", 1))
    print(f"  shared collector {args.collector_namespace}/{args.collector_deployment}: {'ready' if okay else 'NOT ready'} ({count}/{desired})")
    return okay


class Installation:
    def __init__(self, args):
        self.args = args
        self.kube = Kubernetes(args.context)
        # Every command status prints names the context it read, so a step never runs in another cluster
        # than the one reported (#433 review 2, 9).
        args.context = self.kube.context
        existing = self.kube.get("configmap", RECORD, args.namespace)
        self.saved = json.loads(existing["data"]["installation.json"]) if existing else {}
        if self.saved and (self.saved.get("schema_version") != 1 or self.saved.get("namespace") != args.namespace):
            raise InstallError("installation record schema/namespace is inconsistent; refusing lifecycle operations")
        self.mode = "rossoctl" if args.for_rossoctl else "standalone"
        if self.saved and self.saved.get("mode") != self.mode:
            raise InstallError(f"installation in {args.namespace} uses {self.saved.get('mode')} mode; select the matching --for-rossoctl flag before changing/status/teardown")
        self.id = self.saved.get("installation", uuid.uuid4().hex)
        if existing and existing["metadata"].get("labels", {}).get(OWNER) != self.id:
            raise InstallError("installation record has inconsistent ownership; refusing lifecycle operations")
        settings(args, self.saved)
        self.config = load_config(args.config) if args.config else self.saved.get("config", {})
        self.docs, self.images = render(ROOT, args, self.id, self.config,
                                       registry_delivery=kind_cluster_name(self.kube.context) is None)
        # The catalogue file is read only by an install: status and uninstall never need it.
        source = args.rules_source if args.action in {"install", "reinstall"} else None
        self.policy, self.policy_hash = policy(ROOT, self.id, args.namespace, source)
        self.docs.insert(0, self.policy)
        self.access = Access(self.kube, args)
        self.record = self.saved.copy()
        self.legacy_storage = False

    def save(self, state: str, inventory: list[dict]) -> None:
        self.record = {
            "schema_version": 1, "installation": self.id, "mode": self.mode, "state": state,
            "context": self.kube.context, "namespace": self.args.namespace,
            "settings": {key: getattr(self.args, key) for key in DEFAULTS},
            "config": self.config, "images": self.images, "policy_sha256": self.policy_hash,
            "inventory": inventory,
        }
        self.kube.apply([{"apiVersion": "v1", "kind": "ConfigMap",
                          "metadata": {"name": RECORD, "namespace": self.args.namespace, "labels": PART_OF | {OWNER: self.id}},
                          "data": {"installation.json": json.dumps(self.record)}}])

    def secret(self, name: str, values: dict) -> dict:
        return {"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                "metadata": {"name": name, "namespace": self.args.namespace, "labels": PART_OF | {OWNER: self.id}},
                "stringData": values}

    def preflight(self) -> set[str]:
        args, kube = self.args, self.kube
        if self.saved.get("state") == "retained" and not self.retained_ready():
            raise InstallError("retained data/credentials are incomplete; restore the missing resources before reinstalling")
        self.access.preflight()
        storage = kube.get("storageclasses")["items"]
        if args.storage_class is None:
            defaults = [item["metadata"]["name"] for item in storage
                        if item["metadata"].get("annotations", {}).get("storageclass.kubernetes.io/is-default-class") == "true"]
            if len(defaults) != 1:
                raise InstallError("cluster needs one default StorageClass or explicit --storage-class (use an empty string for preprovisioned storage)")
            args.storage_class = defaults[0]
        if args.storage_class and args.storage_class not in {item["metadata"]["name"] for item in storage}:
            raise InstallError(f"StorageClass {args.storage_class} not found; configure storage before installing")
        for name in self.config.get("imagePullSecrets", []):
            if not kube.get("secret", name, args.namespace):
                raise InstallError(f"registry Secret {args.namespace}/{name} not found; provide registry credentials before installing")
        if args.for_rossoctl:
            if not kube.get("gateway", args.gateway_name, args.gateway_namespace):
                raise InstallError("Rossoctl mode requires its shared Gateway")
            collector = kube.get("configmap", args.collector_configmap, args.collector_namespace)
            if not collector or "base.yaml" not in collector.get("data", {}):
                raise InstallError("Rossoctl mode requires its shared OTLP collector ConfigMap with base.yaml")
            config = yaml.safe_load(collector["data"]["base.yaml"])
            if "otlp" not in config.get("receivers", {}) or "batch" not in config.get("processors", {}):
                raise InstallError("shared collector must provide otlp receiver and batch processor")
            deployment = kube.get("deployment", args.collector_deployment, args.collector_namespace)
            if not deployment or deployment.get("spec", {}).get("replicas", 1) < 1:
                raise InstallError("Rossoctl mode requires an existing shared collector Deployment with at least one desired replica")
        existing_workloads = set()
        legacy_postgres = kube.get("statefulset", POSTGRES, args.namespace)
        self.legacy_storage = bool(args.adopt_existing and legacy_postgres and
                                   legacy_postgres["metadata"].get("labels", {}).get("app.kubernetes.io/part-of") == "data-governance")
        for doc in self.docs:
            item = resource_key(doc)
            existing = kube.get(item["kind"], item["name"], item["namespace"])
            if not existing:
                continue
            self.check_owner(existing, adopt=args.adopt_existing)
            if doc["kind"] in {"Deployment", "StatefulSet"}:
                existing_workloads.add(doc["metadata"]["name"])
            if doc["kind"] == "StatefulSet":
                claim = existing["spec"]["volumeClaimTemplates"][0]["spec"]
                bound_claim = kube.get("pvc", "data-" + POSTGRES + "-0", args.namespace)
                actual_class = claim.get("storageClassName")
                if actual_class is None and bound_claim:
                    actual_class = bound_claim["spec"].get("storageClassName")
                if actual_class != args.storage_class or storage_bytes(claim["resources"]["requests"]["storage"]) != storage_bytes(args.storage_size):
                    raise InstallError("Postgres volumeClaimTemplate is immutable; reuse its recorded --storage-class/--storage-size (PVC expansion is an operator storage operation)")
                # Kubernetes forbids editing the claim template, including
                # adding labels/class to an older template. Label the PVC itself.
                doc["spec"]["volumeClaimTemplates"] = copy.deepcopy(existing["spec"]["volumeClaimTemplates"])
        pvc = kube.get("pvc", "data-" + POSTGRES + "-0", args.namespace)
        if pvc:
            self.check_owner(pvc, adopt=args.adopt_existing)
            if not legacy_postgres:
                spec = pvc["spec"]
                actual_class = spec.get("storageClassName") or ""
                actual_size = spec.get("resources", {}).get("requests", {}).get("storage")
                if actual_class != args.storage_class or storage_bytes(actual_size) != storage_bytes(args.storage_size):
                    raise InstallError(f"retained Postgres PVC uses storage class {actual_class!r} and size {actual_size!r}; "
                                       "reuse its --storage-class/--storage-size (PVC expansion or migration is an operator storage operation)")
            if not kube.get("secret", POSTGRES, args.namespace):
                raise InstallError("existing Postgres PVC has no credential Secret; restore the original Secret before reinstalling")
        for name in (POSTGRES, "dg-verdict-secret", WRITER_TOKENS):
            existing = kube.get("secret", name, args.namespace)
            if existing:
                self.check_owner(existing, adopt=args.adopt_existing)
                required = credential_keys(name)
                if any(not existing.get("data", {}).get(key) for key in required):
                    raise InstallError(f"Secret {args.namespace}/{name} lacks required nonempty values")
        return existing_workloads

    def check_owner(self, doc: dict, *, adopt=False) -> None:
        labels = doc.get("metadata", {}).get("labels", {})
        if labels.get(OWNER) == self.id:
            return
        if adopt and not labels.get(OWNER) and labels.get("app.kubernetes.io/part-of") == "data-governance":
            return
        known_data = (doc["kind"] == "Secret" and doc["metadata"]["name"] in {POSTGRES, "dg-verdict-secret", WRITER_TOKENS}) or (
            doc["kind"] == "PersistentVolumeClaim" and doc["metadata"]["name"] == "data-" + POSTGRES + "-0") or (
            doc["kind"] == "ConfigMap" and doc["metadata"]["name"] == "opa-policy")
        if adopt and self.legacy_storage and known_data and not labels.get(OWNER):
            return
        raise InstallError(f"{doc['kind']}/{doc['metadata']['name']} is not owned by this installation; preserve it or explicitly --adopt-existing for legacy DG resources")

    def check_mode(self) -> None:
        """A reinstall never changes the installed written-policies mode unless this invocation says so
        (``--written-policies``; #433 review 2, 8): a catalogue-only reinstall keeps the mode it found. The
        installed mode is the live API's (:func:`installed_written_policies`); with no API Deployment (a fresh or
        retained installation) there is none to keep.

        The consumers' ready pods are read too (:func:`running_written_policies`, #433 review 3): a ConfigMap
        edit not yet restarted into them is a transition in progress, and a reinstall restarts them, so one
        whose mode is not the one they run is refused, naming the transition, unless the mode is explicit."""
        args = self.args
        if args.explicit_written_policies or not self.kube.get("deployment", API, args.namespace):
            return
        word = {True: "on", False: "off"}
        try:
            installed = installed_written_policies(self.kube, args.namespace)
            running = {name: running_written_policies(self.kube, args.namespace, name, missing_ok=True)
                       for name in CONSUMERS}
        except InstallError as exc:
            raise InstallError(f"{exc}; pass --written-policies on|off to state the mode to install") from exc
        if any(mode is not None and mode is not installed for mode in running.values()):
            loaded = "; ".join(f"{name} loaded {word[mode]}" for name, mode in running.items() if mode is not None)
            raise InstallError(
                f"a written-policies transition is in progress: dg-risk-settings says RISK_WRITTEN_POLICIES="
                f"{word[installed]}, but the running {loaded}. A reinstall restarts them into the mode it renders; "
                "pass --written-policies on|off to state the mode to install")
        rendered = written_policies_on(self.docs)
        if installed != rendered:
            source = (f"the recorded --written-policies {args.written_policies}" if args.written_policies
                      else f"the manifests it renders ({args.k8s_dir or 'deploy/k8s'})")
            raise InstallError(
                f"this reinstall would turn written policies {word[rendered]}: the installation runs them "
                f"{word[installed]} (dg-risk-settings), and {source} say {word[rendered]}. Pass --written-policies "
                f"{word[installed]} to keep the installed mode, or --written-policies {word[rendered]} to change it")

    def check_render_workloads(self) -> None:
        """Refuse, before anything is read or applied, a render holding any pod-creating kind
        (:data:`WORKLOAD_KINDS`) but Deployments and the Postgres StatefulSet (#433 review 5, 1): a Pod,
        ReplicaSet, ReplicationController, Job, CronJob, DaemonSet or other StatefulSet. The staged rollout rolls
        out and drains, before the API and OPA, only Deployments, so one running a decision module would keep a
        previous release's pods deciding beside them, and the installer does not tell by its command which ones
        do."""
        unstaged = sorted(f"{doc['kind']}/{doc['metadata']['name']}" for doc in self.docs
                          if doc["kind"] in WORKLOAD_KINDS and doc["kind"] != "Deployment"
                          and (doc["kind"], doc["metadata"]["name"]) != ("StatefulSet", POSTGRES))
        if unstaged:
            raise InstallError(
                f"the manifests to install hold {', '.join(unstaged)}: the installer rolls out and drains, before "
                "the API and OPA, only Deployments (and the Postgres StatefulSet), so a previous release of it "
                "could keep deciding or answering verdicts. Nothing was applied and the installation record is "
                "unchanged. Run it as a Deployment in the manifests (--k8s-dir)")

    def check_decision_workloads(self) -> None:
        """Refuse, before anything is applied or the inventory replaced, an install whose render leaves out a
        workload that is installed and may decide (#433 review 5, 1). The staged rollout upgrades and drains only
        what the render holds; ``kubectl apply`` prunes nothing, so a left-out one would keep its previous
        release's replicas (and Service) beside the new API and OPA, and the new inventory would no longer list it.

        No workload is recognised by what it runs (a shell wrapper, ``args`` or another server hides a module).
        Installed means an object of any pod-creating kind (:data:`WORKLOAD_KINDS`: a Deployment, StatefulSet,
        DaemonSet, ReplicaSet, ReplicationController, Job, CronJob or bare Pod) in the namespace that the saved
        inventory lists, or that carries this installation's ownership label, or a legacy one labelled
        ``app.kubernetes.io/part-of: data-governance`` with no ownership label (what ``--adopt-existing`` adopts),
        and that no controller owns (a Deployment's ReplicaSets, a CronJob's Jobs and every controller's pods
        carry its labels but are part of it). Each the render leaves out is refused unless it is one of
        :data:`NON_DECIDING`, by kind and name. A workload with none of those labels that the inventory does not
        list either cannot be told from someone else's, and is not seen. One is removed only when the workload
        and everything it ran (:func:`_remains_of`: its pods, Terminating ones included, and a CronJob's Jobs) are
        gone. Refusing, not deleting: an overlay that drops a workload may be a mistake, and deleting a gate's
        verdict service is an outage the operator should choose. (A render's own kinds other than Deployments:
        :meth:`check_render_workloads`.)"""
        args, kube = self.args, self.kube
        rendered = {(doc["kind"], doc["metadata"]["name"]) for doc in self.docs if doc["kind"] in WORKLOAD_KINDS}
        candidates = {(item["kind"], item["name"]) for item in self.saved.get("inventory", [])
                      if item.get("kind") in WORKLOAD_KINDS and item.get("namespace", args.namespace) == args.namespace}
        kinds = ",".join(kind.lower() + "s" for kind in WORKLOAD_KINDS)
        for selector in (f"{OWNER}={self.id}", "app.kubernetes.io/part-of=data-governance"):
            live = kube.call(["-n", args.namespace, "get", kinds, "-l", selector, "-o", "json"], json_output=True)
            candidates |= {(item["kind"], item["metadata"]["name"]) for item in live.get("items", [])
                           if item.get("kind") in WORKLOAD_KINDS and not _controlled(item)
                           and (item["metadata"].get("labels") or {}).get(OWNER) in {self.id, None}}
        left_out = sorted(candidates - rendered - NON_DECIDING)
        if not left_out:
            return
        ran = kube.call(["-n", args.namespace, "get", "pods,jobs", "-o", "json"], json_output=True).get("items", [])
        pods = [item for item in ran if item.get("kind") == "Pod"]
        jobs = [item for item in ran if item.get("kind") == "Job"]
        problems, names = [], []
        for kind, name in left_out:
            workload = f"{kind.lower()}/{name}"
            if kube.get(kind.lower(), name, args.namespace):
                problems.append(f"{workload} is installed")
                names.append(workload)
                continue
            remaining = _remains_of(pods, jobs, kind, name)
            if remaining:
                problems.append(f"{workload} is deleted but what it ran remains ({', '.join(remaining)})")
                names.append(workload)
        if problems:
            services = " ".join(f"service/{name.split('/', 1)[1]}" for name in names)
            raise InstallError(
                "the manifests to install leave out a workload that is still in the cluster and may decide or "
                "answer verdicts: " + "; ".join(problems) + ". Its previous release would keep running beside "
                "the new API and OPA, which an upgrade neither replaces nor drains. Nothing was applied and the "
                "installation record is unchanged. Either include it in the manifests (--k8s-dir), or remove it "
                f"explicitly (kubectl -n {args.namespace} --context {kube.context} delete --ignore-not-found "
                f"{' '.join(names)} {services}, then wait until no pod of it is left) and re-run")

    def install(self) -> None:
        args, kube = self.args, self.kube
        self.check_render_workloads()
        self.check_mode()
        existing = self.preflight()
        self.check_decision_workloads()
        images = Images(kube, kind_cluster=args.kind_cluster, tool=args.container_tool,
                        no_build=args.no_build, push=args.push)
        if not args.no_build:
            print(">> component install: building application images", flush=True)
            images.build(ROOT, self.images, reuse=args.reuse_classification)
        else:
            print(">> component install: --no-build; still provisioning and verifying images/policy/collector", flush=True)
        refs = [container["image"] for doc in self.docs if doc["kind"] in {"Deployment", "StatefulSet"}
                for container in doc["spec"]["template"]["spec"].get("containers", []) + doc["spec"]["template"]["spec"].get("initContainers", [])]
        images.deliver(refs, {self.images[key] for key in ("receiver", "ui", "classification")})
        namespace = kube.get("namespace", args.namespace)
        if not namespace:
            kube.apply([{"apiVersion": "v1", "kind": "Namespace",
                         "metadata": {"name": args.namespace, "labels": PART_OF | {OWNER: self.id}}}])
        secrets_docs = [
            self.secret(POSTGRES, {"POSTGRES_DB": "data_governance", "POSTGRES_USER": "data_governance", "POSTGRES_PASSWORD": secrets.token_hex(32)}),
            self.secret("dg-verdict-secret", {"secret": secrets.token_hex(32)}),
            # Each policy writer's bearer token (data_governance/risk/api/writers.py).
            self.secret(WRITER_TOKENS, {writer: secrets.token_hex(32) for writer in INSTALLED_WRITERS}),
        ]
        pvc_key = {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "name": "data-" + POSTGRES + "-0", "namespace": args.namespace}
        inventory = [resource_key(doc) for doc in self.docs + secrets_docs] + [pvc_key]
        self.save("installing", inventory)
        try:
            for doc in secrets_docs:
                old = kube.get("secret", doc["metadata"]["name"], args.namespace)
                if not old:
                    kube.apply([doc])
                elif old["metadata"].get("labels", {}).get(OWNER) != self.id:
                    kube.call(["-n", args.namespace, "label", "secret", doc["metadata"]["name"], f"{OWNER}={self.id}", "--overwrite"])
            kube.apply([doc for doc in self.docs if doc["kind"] not in {"Deployment", "StatefulSet"}])
            postgres = [doc for doc in self.docs if doc["kind"] == "StatefulSet"]
            # Apply the selected storage class after preflight resolved it.
            for doc in postgres:
                if doc["metadata"]["name"] not in existing:
                    doc["spec"]["volumeClaimTemplates"][0]["spec"]["storageClassName"] = args.storage_class
            kube.apply(postgres)
            kube.wait("statefulset", POSTGRES, args.namespace, args.timeout)
            pvc = kube.get("pvc", pvc_key["name"], args.namespace)
            if not pvc or pvc.get("status", {}).get("phase") != "Bound":
                raise InstallError("Postgres PVC is not Bound; inspect storage provisioning/events")
            if pvc["metadata"].get("labels", {}).get(OWNER) != self.id:
                kube.call(["-n", args.namespace, "label", "pvc", pvc_key["name"], f"{OWNER}={self.id}", "--overwrite"])
            deployments = [doc for doc in self.docs if doc["kind"] == "Deployment"]
            receiver = [doc for doc in deployments if doc["metadata"]["name"] == "data-governance-receiver"]
            kube.apply(receiver)
            if "data-governance-receiver" in existing:
                kube.call(["-n", args.namespace, "rollout", "restart", "deployment/data-governance-receiver"], capture=False)
            kube.wait("deployment", "data-governance-receiver", args.namespace, args.timeout)
            # Staged (#433 review 4, 1): every other workload first, the API and OPA (PUBLISHERS) last.
            rest = [doc for doc in deployments if doc not in receiver]
            consumers = [doc for doc in rest if doc["metadata"]["name"] not in PUBLISHERS]
            try:
                self.roll_out(consumers, existing)
            except InstallError as exc:
                raise InstallError(f"{exc}. The API and OPA were not applied, so no written policy is published or "
                                   "accepted while a pod of the previous release may still decide or answer "
                                   "verdicts; re-run the install once it rolls out") from exc
            self.roll_out([doc for doc in rest if doc not in consumers], existing)
            check_policy(kube, args, self.policy_hash, written=written_policies_on(self.docs))
            if args.for_rossoctl:
                collector_tee(kube, args)
                # A no-op tee refresh still needs a live collector. A scaled-to-
                # zero Deployment can satisfy rollout status without ingesting.
                kube.wait("deployment", args.collector_deployment, args.collector_namespace, args.timeout)
                if not collector_ready(kube, args):
                    raise InstallError("shared collector is not ready; inspect its deployment and events")
            self.access.start()
            self.save("ready", inventory)
        except Exception:
            try:
                self.save("failed", inventory)
                self.diagnostics()
            except Exception as exc:
                print(f"installation diagnostics unavailable: {exc}", file=sys.stderr)
            raise
        print(f"component install: done. mode={self.mode}; namespace={args.namespace}; context={kube.context}")
        self.access.report()

    def roll_out(self, deployments: list[dict], existing: set[str]) -> None:
        """Apply *deployments*, restart those that existed, and wait until each has rolled out and no pod of an
        earlier revision is left (:func:`drain`)."""
        args, kube = self.args, self.kube
        kube.apply(deployments)
        for doc in deployments:
            if doc["metadata"]["name"] in existing:
                kube.call(["-n", args.namespace, "rollout", "restart", "deployment/" + doc["metadata"]["name"]],
                          capture=False)
        for doc in deployments:
            name = doc["metadata"]["name"]
            try:
                kube.wait("deployment", name, args.namespace, args.timeout)
            except InstallError as exc:
                raise InstallError(f"deployment/{name} did not finish rolling out within {args.timeout}s "
                                   f"({exc})") from exc
            drain(kube, args.namespace, name, args.timeout)

    def diagnostics(self) -> None:
        self.kube.call(["-n", self.args.namespace, "get", "pods,pvc"], capture=False)
        self.kube.call(["-n", self.args.namespace, "get", "events", "--sort-by=.lastTimestamp"], capture=False)

    def retained_ready(self) -> bool:
        intact = True
        for item in self.saved["inventory"]:
            obj = self.kube.get(item["kind"], item["name"], item["namespace"])
            okay = bool(obj)
            if obj:
                self.check_owner(obj)
                if item["kind"] == "PersistentVolumeClaim":
                    okay = obj.get("status", {}).get("phase") == "Bound"
                elif item["kind"] == "Secret":
                    okay = all(obj.get("data", {}).get(key) for key in credential_keys(item["name"]))
            print(f"  retained {item['kind']}/{item['name']}: {'available' if okay else 'MISSING or unavailable'}")
            intact &= okay
        return intact

    def status(self) -> int:
        if not self.saved:
            print(f"component: NOT installed (no installation record in {self.args.namespace}); collector is unmanaged")
            return 0
        print(f"component: mode={self.mode}; namespace={self.args.namespace}; context={self.kube.context}; state={self.saved['state']}")
        if self.saved["state"] == "retained":
            intact = self.retained_ready()
            if intact:
                print("Postgres PVC and credentials retained; run component install to restore workloads")
            else:
                print("retained data/credentials are incomplete; restore the missing resources before reinstalling")
            return 0 if intact else 1
        ready = self.saved["state"] == "ready"
        for doc in self.docs:
            if doc["kind"] not in {"Deployment", "StatefulSet"}:
                continue
            obj = self.kube.get(doc["kind"], doc["metadata"]["name"], self.args.namespace)
            desired = doc["spec"].get("replicas", 1)
            if obj:
                count = obj.get("status", {}).get("readyReplicas", 0)
                okay = obj["spec"].get("replicas", 1) == desired and count == desired and obj.get("status", {}).get("observedGeneration", 0) >= obj["metadata"].get("generation", 1)
            else:
                count, okay = 0, False
            print(f"  {doc['kind'].lower()}/{doc['metadata']['name']}: {'ready' if okay else 'NOT ready'} ({count}/{desired})")
            ready &= okay
        pvc = self.kube.get("pvc", "data-" + POSTGRES + "-0", self.args.namespace)
        bound = bool(pvc and pvc.get("status", {}).get("phase") == "Bound")
        print(f"  Postgres PVC: {'Bound' if bound else 'NOT Bound'}")
        ready &= bound
        for item in self.saved["inventory"]:
            if item["kind"] not in {"Deployment", "StatefulSet", "PersistentVolumeClaim"}:
                exists = self.kube.get(item["kind"], item["name"], item["namespace"])
                if not exists:
                    print(f"  {item['kind']}/{item['name']}: MISSING")
                    ready = False
                elif item["kind"] == "Secret":
                    keys = credential_keys(item["name"])
                    if any(not exists.get("data", {}).get(key) for key in keys):
                        print(f"  Secret/{item['name']}: required credentials MISSING")
                        ready = False
                elif item["kind"] == "ConfigMap" and item["name"] == "opa-policy":
                    from sentry.data_rules.compile import compile_catalogue
                    data = exists.get("data", {})
                    rego_hash = hashlib.sha256(data.get("data_governance.rego", "").strip().encode()).hexdigest()
                    try:
                        catalog_hash = hashlib.sha256(compile_catalogue(json.loads(data["rules_source.json"])).strip().encode()).hexdigest()
                    except Exception:
                        catalog_hash = None
                    if rego_hash != self.saved["policy_sha256"] or catalog_hash != rego_hash:
                        print("  OPA policy/catalog: drift or mismatch; rerun install to refresh")
                        ready = False
        if ready:
            try:
                # The probe follows the mode the running API loaded, which decides what OPA
                # serves; a ConfigMap edit not yet restarted into the pods is reported as such
                # (#420 review 4, 4), never probed as if it were in force.
                configured = installed_written_policies(self.kube, self.args.namespace)
                running = {name: running_written_policies(self.kube, self.args.namespace, name) for name in CONSUMERS}
                # OPA's configuration is read from its Deployment and NetworkPolicies, and reported
                # before the probe, which cannot reach OPA while its ingress is not yet updated for
                # the mode the API restarted into: the steps are printed when they are needed most
                # (#433 review, 4).
                opa = opa_rendering(self.kube, self.args.namespace)
            except InstallError as exc:
                print(str(exc))
                ready = False
            else:
                # The mode is in force only when the API, the engine and the alerts processor all
                # loaded the ConfigMap's value and OPA is rendered for it (#420 review 5, 3 and 10),
                # with no grant left behind that admits the API to OPA when it is off (#433 review, 9).
                leftover = not configured and opa.extra_grant
                if any(mode is not configured for mode in running.values()) or opa.mode is not configured or leftover:
                    loaded = "; ".join(f"{name} loaded {'on' if mode else 'off'}" for name, mode in running.items())
                    rendered = {True: "on", False: "off", None: "neither mode"}[opa.mode]
                    print(f"  written policies: restart pending: dg-risk-settings says RISK_WRITTEN_POLICIES="
                          f"{'on' if configured else 'off'}; the running {loaded}; OPA is rendered for {rendered}"
                          + (f" ({OPA_INGRESS_WRITTEN} still admits the API)" if leftover else ""))
                    if opa.mode is None and opa.unevaluable:
                        # Never a step (a deletion least of all) from a selector status could not evaluate.
                        print("    OPA's ingress: cannot evaluate NetworkPolicy " + ", ".join(opa.unevaluable)
                              + " against the live pod and namespace labels (a label that could not be read, or a "
                              "selector operator status does not know): check by hand which policy admits the API "
                              "to OPA")
                    else:
                        for line in mode_transition_steps(self.args, configured, running, opa.mode,
                                                          extra_grant=opa.extra_grant,
                                                          without_extra=opa.without_extra):
                            print("    " + line)
                    ready = False
                else:
                    print(f"  written policies: {'on' if configured else 'off'} (the running API, engine and alerts "
                          "processor's, and OPA's)")
                # Each check reports on its own (#433 review 3): an OPA probe failing during a transition never
                # hides the UI's.
                for check in (lambda: check_policy(self.kube, self.args, self.saved["policy_sha256"],
                                                   written=running[API]),
                              self.access.verify_ui):
                    try:
                        check()
                    except InstallError as exc:
                        print(str(exc))
                        ready = False
        if self.args.for_rossoctl:
            obj = self.kube.get("configmap", self.args.collector_configmap, self.args.collector_namespace)
            config = yaml.safe_load(obj.get("data", {}).get("base.yaml", "")) if obj else {}
            suffix = "" if self.args.namespace == "data-governance" else "-" + self.args.namespace
            exporter = "otlp/data_governance" + suffix
            pipeline = (config or {}).get("service", {}).get("pipelines", {}).get("traces/data_governance" + suffix, {})
            endpoint = f"data-governance-receiver.{self.args.namespace}.svc.cluster.local:4317"
            wired = pipeline.get("exporters") == [exporter] and (config or {}).get("exporters", {}).get(exporter, {}).get("endpoint") == endpoint
            print(f"collector tee: {'wired' if wired else 'NOT wired'}")
            ready &= wired and collector_ready(self.kube, self.args)
        self.access.report()
        return 0 if ready else 1

    def uninstall(self) -> None:
        if not self.saved:
            print(f"component: NOT installed in {self.args.namespace}; no owned resources to remove")
            return
        inventory = self.saved["inventory"]
        # Validate all ownership before removing any resource or shared tee.
        for item in inventory:
            old = self.kube.get(item["kind"], item["name"], item["namespace"])
            if old:
                self.check_owner(old)
        self.access.stop()
        if self.args.for_rossoctl and self.saved["state"] != "retained":
            collector_tee(self.kube, self.args, revert=True)
        retained = []
        for item in inventory:
            if self.args.keep_data and (item["kind"] == "PersistentVolumeClaim" or item["kind"] == "Secret"):
                retained.append(item)
                continue
            self.kube.delete(item)
        if self.args.keep_data:
            self.save("retained", retained)
        else:
            self.kube.delete({"kind": "ConfigMap", "name": RECORD, "namespace": self.args.namespace})
        # Keep the namespace: it can contain CRDs or other users' resources that
        # are absent from our inventory. Namespace deletion is not DG teardown.
        print(f"component uninstall: done. namespace={self.args.namespace}; {'PVC and credentials retained' if self.args.keep_data else 'DG-owned data and resources removed'}; namespace preserved")


def main() -> int:
    args = parser().parse_args()
    # Cheap validation precedes cluster access and any mutation.
    namespace_name(args.namespace)
    # argparse checks a default against no choices: a typo in DG_WRITTEN_POLICIES would count as an explicit mode.
    if args.written_policies is not None and args.written_policies not in WRITTEN_POLICY_MODES:
        raise InstallError(f"DG_WRITTEN_POLICIES={args.written_policies!r} is not a written-policies mode: use "
                           + ", ".join(WRITTEN_POLICY_MODES))
    if args.no_build and args.reuse_classification:
        raise InstallError("--no-build and --reuse-classification cannot be combined")
    installation = Installation(args)
    if args.action in {"install", "reinstall"}:
        installation.install()
        return 0
    if args.action == "uninstall":
        installation.uninstall()
        return 0
    return installation.status()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (InstallError, OSError, ValueError, KeyError) as exc:
        print(f"error: component installation: {exc}", file=sys.stderr)
        sys.exit(1)
