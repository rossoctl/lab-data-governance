"""Process-boundary Kubernetes fixture for the real component CLI."""
import base64
import hashlib
import http.server
import json
import os
import sys
import threading
from pathlib import Path
import yaml

args = sys.argv[1:]
namespace = None
for option in ("--context", "-n", "--namespace"):
    while option in args:
        index = args.index(option)
        if option != "--context":
            namespace = args[index + 1]
        del args[index:index + 2]
# An apply's log line names what it applied (Kind/name), so a test can tell the order workloads were applied in.
stdin = sys.stdin.read() if args and args[0] == "apply" else None
entry = {"args": args, "namespace": namespace}
if stdin is not None:
    entry["applied"] = [f"{doc['kind']}/{doc['metadata']['name']}" for doc in yaml.safe_load_all(stdin) if doc]
with Path(os.environ["KUBECTL_LOG"]).open("a") as output:
    output.write(json.dumps(entry) + "\n")
path = Path(os.environ["KUBE_STATE"])
state = json.loads(path.read_text())
aliases = {
    "namespace": "Namespace", "namespaces": "Namespace",
    "configmap": "ConfigMap", "configmaps": "ConfigMap", "cm": "ConfigMap",
    "secret": "Secret", "secrets": "Secret", "pvc": "PersistentVolumeClaim",
    "storageclasses": "StorageClass", "storageclass": "StorageClass",
    "deployment": "Deployment", "deployments": "Deployment",
    "statefulset": "StatefulSet", "statefulsets": "StatefulSet", "daemonset": "DaemonSet", "daemonsets": "DaemonSet",
    "service": "Service", "gateway": "Gateway",
    "pod": "Pod", "pods": "Pod", "replicaset": "ReplicaSet", "replicasets": "ReplicaSet", "rs": "ReplicaSet",
    "replicationcontroller": "ReplicationController", "replicationcontrollers": "ReplicationController",
    "job": "Job", "jobs": "Job", "cronjob": "CronJob", "cronjobs": "CronJob",
    "networkpolicy": "NetworkPolicy", "networkpolicies": "NetworkPolicy",
}


def key(kind, name, ns=namespace):
    kind = aliases.get(kind.lower(), kind)
    return "/".join((kind, "" if kind in {"Namespace", "StorageClass"} else ns or "", name))


def save():
    path.write_text(json.dumps(state))


REVISION = "deployment.kubernetes.io/revision"


def start_pod(deployment):
    """A ready pod of *deployment*, its environment resolved from the ConfigMaps NOW, as
    Kubernetes resolves a pod's configMapKeyRef env once, when it creates the pod."""
    ns, name = deployment["metadata"].get("namespace") or namespace, deployment["metadata"]["name"]
    env = {}
    template = (deployment.get("spec") or {}).get("template") or {}
    for container in (template.get("spec") or {}).get("containers", []):
        for var in container.get("env", []):
            if "value" in var:
                env[var["name"]] = var["value"]
            ref = (var.get("valueFrom") or {}).get("configMapKeyRef")
            if ref:
                value = ((state.get(key("ConfigMap", ref["name"], ns)) or {}).get("data") or {}).get(ref["key"])
                if value is not None:
                    env[var["name"]] = value
    # A new revision, as the Deployment controller makes on each rollout: its ReplicaSet, labelled with the
    # template's hash, owned by the Deployment and annotated with the revision, whose pod replaces the last one.
    annotations = deployment["metadata"].setdefault("annotations", {})
    revision = str(int(annotations.get(REVISION, "0")) + 1)
    annotations[REVISION] = revision
    digest = hashlib.sha256((json.dumps(template, sort_keys=True) + revision).encode()).hexdigest()[:10]
    labels = dict((template.get("metadata") or {}).get("labels", {})) | {"pod-template-hash": digest}
    state[key("ReplicaSet", f"{name}-{digest}", ns)] = {
        "apiVersion": "apps/v1", "kind": "ReplicaSet",
        "metadata": {"name": f"{name}-{digest}", "namespace": ns, "labels": labels,
                     "annotations": {REVISION: revision},
                     "ownerReferences": [{"kind": "Deployment", "name": name, "controller": True}]}}
    state[key("Pod", name + "-pod", ns)] = {
        "apiVersion": "v1", "kind": "Pod", "metadata": {
            "name": name + "-pod", "namespace": ns, "labels": labels,
            "ownerReferences": [{"kind": "ReplicaSet", "name": f"{name}-{digest}", "controller": True}]},
        "status": {"phase": "Running", "conditions": [{"type": "Ready", "status": "True"}]}, "fakeEnv": env}


def api_mode():
    """What OPA serves follows the RUNNING API (its pod's env); the live ConfigMap when no pod runs."""
    pod = state.get(key("Pod", "data-governance-ui-pod"))
    if pod is not None:
        return pod["fakeEnv"].get("RISK_WRITTEN_POLICIES") == "on"
    settings = state.get(key("ConfigMap", "dg-risk-settings")) or {}
    return (settings.get("data") or {}).get("RISK_WRITTEN_POLICIES") == "on"


def fail(message):
    print(message, file=sys.stderr)
    sys.exit(1)


if args[0] == "version":
    print("{}")
elif args[:2] == ["config", "current-context"]:
    print(os.environ.get("FAKE_CONTEXT", "test-registry"))
elif args[:2] == ["config", "view"]:
    print(json.dumps({"clusters": [{"cluster": {"server": "https://127.0.0.1:65432"}}]}))
elif args[0] == "get":
    if os.environ.get("GET_FAILS") == "1":
        fail("The connection to the server was refused")
    kinds = [aliases.get(each.lower(), each) for each in args[1].split(",")]
    kind = kinds[0]
    name = args[2] if len(args) > 2 and not args[2].startswith("-") else None
    if name:
        obj = state.get(key(kind, name))
        if obj is not None:
            if any("jsonpath" in arg for arg in args):
                print(obj.get("data", {}).get("base.yaml", ""))
            else:
                print(json.dumps(obj))
    else:
        selector = dict(pair.split("=", 1) for pair in args[args.index("-l") + 1].split(",")) if "-l" in args else {}
        # Several kinds at once (``get deployments,pods``) list as one List, as kubectl's does.
        print(json.dumps({"items": [value for name, value in state.items() if name.split("/", 1)[0] in kinds
                                    and selector.items() <= value.get("metadata", {}).get("labels", {}).items()]}))
elif args[0] == "apply":
    docs = [doc for doc in yaml.safe_load_all(stdin) if doc]
    if os.environ.get("FAIL_APPLY") == "1":
        fail("fixture admission rejected manifest")
    for doc in docs:
        ns = doc["metadata"].get("namespace")
        doc["metadata"]["generation"] = 1
        kind, name = doc["kind"], doc["metadata"]["name"]
        if kind == "Secret":
            doc["data"] = {name: base64.b64encode(value.encode()).decode() for name, value in doc.pop("stringData", {}).items()}
        if kind in {"Deployment", "StatefulSet"}:
            doc["status"] = {"readyReplicas": doc["spec"].get("replicas", 1), "observedGeneration": 1}
        if kind == "StatefulSet":
            claim = doc["spec"]["volumeClaimTemplates"][0]
            pvc = {"apiVersion": "v1", "kind": "PersistentVolumeClaim",
                   "metadata": {"name": "data-" + name + "-0", "namespace": ns, "labels": claim["metadata"].get("labels", {})},
                   "spec": claim["spec"], "status": {"phase": "Pending" if os.environ.get("FAIL_PVC") == "1" else "Bound"}}
            state.setdefault(key(pvc["kind"], pvc["metadata"]["name"], ns), pvc)
        previous = state.get(key(kind, name, ns), {})
        if kind == "Deployment" and REVISION in (previous.get("metadata", {}).get("annotations") or {}):
            # The controller's revision annotation survives an apply that does not state it.
            doc["metadata"].setdefault("annotations", {})[REVISION] = previous["metadata"]["annotations"][REVISION]
        doc["metadata"]["labels"] = previous.get("metadata", {}).get("labels", {}) | doc["metadata"].get("labels", {})
        state[key(kind, name, ns)] = doc
    for doc in docs:
        if doc["kind"] == "Deployment":
            start_pod(doc)
    save()
elif args[:2] == ["rollout", "status"]:
    if os.environ.get("FAIL_ROLLOUT") in {args[2], args[2].split("/")[-1]}:
        fail("fixture rollout timed out (migration or pod startup failed)")
elif args[:2] == ["rollout", "restart"]:
    # Every deployment named, as kubectl restarts each.
    for named in (a for a in args[2:] if a.startswith("deployment/")):
        deployment = state.get(key("Deployment", named.split("/")[-1]))
        if deployment is not None:
            start_pod(deployment)
    save()
elif args[:2] == ["wait", "--for=delete"]:
    # Each named pod goes, as a Terminating pod does at the end of its grace period, but one marked fakeStuck,
    # which outlives the timeout.
    for named in (a for a in args[2:] if a.startswith("pod/")):
        pod = state.get(key("Pod", named.removeprefix("pod/")))
        if pod is not None and pod.get("fakeStuck"):
            fail(f"error: timed out waiting for the condition on pods/{named.removeprefix('pod/')}")
        state.pop(key("Pod", named.removeprefix("pod/")), None)
    save()
elif args[0] == "label":
    label, value = args[3].split("=", 1)
    state[key(args[1], args[2])]["metadata"].setdefault("labels", {})[label] = value
    save()
elif args[:2] == ["create", "configmap"]:
    data = {}
    for argument in args:
        if argument.startswith("--from-file="):
            name, filename = argument.removeprefix("--from-file=").split("=", 1)
            data[name] = Path(filename).read_text()
    print(json.dumps({"apiVersion": "v1", "kind": "ConfigMap",
                      "metadata": {"name": args[2], "namespace": namespace}, "data": data}))
elif args[0] == "patch":
    patch = json.loads(sys.stdin.read())
    state[key(args[1], args[2])].setdefault("data", {}).update(patch.get("data", {}))
    save()
elif args[0] == "delete":
    # Garbage collection, as Kubernetes' (background propagation): what the deleted object owns goes too, and
    # what that owns (a Deployment's ReplicaSets and their pods, a CronJob's Jobs and theirs).
    gone = [key(args[1], args[2])]
    while gone:
        deleted = gone.pop()
        if state.pop(deleted, None) is None:
            continue
        kind, ns, name = deleted.split("/", 2)
        gone += [held for held, obj in state.items() if held.split("/", 2)[1] == ns
                 and any((ref.get("kind"), ref.get("name")) == (kind, name)
                         for ref in (obj.get("metadata") or {}).get("ownerReferences") or [])]
    save()
elif args[0] == "exec" and "RISK_WRITTEN_POLICIES_ON=" in args[-1]:
    # dg's own check, run in the pod: data_governance.risk.config.WRITTEN_POLICIES, the value exactly
    # (unset or empty is "off"), never stripped.
    pod = state.get(key("Pod", args[1].removeprefix("pod/")))
    if pod is None:
        fail("pod not found: " + args[1])
    if os.environ.get("FAIL_MODE_EXEC") == "1":
        fail("error: unable to upgrade connection: container not found")
    if "fakeConfig" in pod:
        # A pod of another release (released dg main's, 0033): the probe the installer sent runs for real, in
        # a python whose data_governance.risk.config is that release's module (the pod's fakeConfig source;
        # None for no such module), so what it prints, or how it fails, is what that pod's would.
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as image:
            package = Path(image) / "data_governance" / "risk"
            package.mkdir(parents=True)
            (package.parent / "__init__.py").write_text("")
            (package / "__init__.py").write_text("")
            if pod["fakeConfig"] is not None:
                (package / "config.py").write_text(pod["fakeConfig"])
            done = subprocess.run([sys.executable, "-S", "-c", args[-1]], cwd=image, text=True, capture_output=True,
                                  env={"PYTHONPATH": image, "PYTHONDONTWRITEBYTECODE": "1"})
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        sys.exit(done.returncode)
    print("RISK_WRITTEN_POLICIES_ON=" + ("1" if (pod["fakeEnv"].get("RISK_WRITTEN_POLICIES") or "off") == "on" else "0"))
elif args[0] == "exec":
    if os.environ.get("FAIL_POLICY") == "1":
        fail("OPA has no compiled policy or decision")
    # OPA serves what the RUNNING API mode gives it: with written policies on (the API pod's
    # environment, resolved from dg-risk-settings when the pod started) the API's composed
    # policy, so only the API-pod probe passes; with them off the shipped catalogue, so only
    # the shipped-hash probe passes.
    written = api_mode()
    if "verify_published" in args[-1]:
        if args[1] != "deployment/data-governance-ui":
            fail("written-policy probe must run in the API pod")
        if not written:
            fail("written policies are off: the API publishes no policy")
        print("OPA: stored policy 0123456789ab and decision endpoint verified")
        sys.exit(0)
    if written:
        fail("OPA loaded policy differs from compiled catalog")
    cm = state[key("ConfigMap", "opa-policy")]
    expected = hashlib.sha256(cm["data"]["data_governance.rego"].strip().encode()).hexdigest()
    if args[-1] != expected:
        fail("OPA compiled policy identity mismatch")
    print("OPA: compiled policy and decision endpoint verified")
elif args[0] == "port-forward":
    address = args[args.index("--address") + 1]
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *args):
            pass
    for pair in (arg for arg in args if ":" in arg and arg.split(":")[0].isdigit()):
        local, remote = map(int, pair.split(":"))
        server = http.server.ThreadingHTTPServer((address, local), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"Forwarding from {address}:{local} -> {remote}", flush=True)
    threading.Event().wait()
else:
    fail("unhandled fixture kubectl command: " + repr(args))
