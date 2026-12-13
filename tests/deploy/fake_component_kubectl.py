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
with Path(os.environ["KUBECTL_LOG"]).open("a") as output:
    output.write(json.dumps({"args": args, "namespace": namespace}) + "\n")
path = Path(os.environ["KUBE_STATE"])
state = json.loads(path.read_text())
aliases = {
    "namespace": "Namespace", "namespaces": "Namespace",
    "configmap": "ConfigMap", "configmaps": "ConfigMap", "cm": "ConfigMap",
    "secret": "Secret", "secrets": "Secret", "pvc": "PersistentVolumeClaim",
    "storageclasses": "StorageClass", "storageclass": "StorageClass",
    "deployment": "Deployment", "deployments": "Deployment",
    "statefulset": "StatefulSet", "service": "Service", "gateway": "Gateway",
}


def key(kind, name, ns=namespace):
    kind = aliases.get(kind.lower(), kind)
    return "/".join((kind, "" if kind in {"Namespace", "StorageClass"} else ns or "", name))


def save():
    path.write_text(json.dumps(state))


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
    kind = aliases.get(args[1].lower(), args[1])
    name = args[2] if len(args) > 2 and not args[2].startswith("-") else None
    if name:
        obj = state.get(key(kind, name))
        if obj is not None:
            if any("jsonpath" in arg for arg in args):
                print(obj.get("data", {}).get("base.yaml", ""))
            else:
                print(json.dumps(obj))
    else:
        print(json.dumps({"items": [value for name, value in state.items() if name.startswith(kind + "/")]}))
elif args[0] == "apply":
    docs = [doc for doc in yaml.safe_load_all(sys.stdin.read()) if doc]
    if os.environ.get("FAIL_APPLY") == "1":
        fail("fixture admission rejected manifest")
    for doc in docs:
        ns = doc["metadata"].get("namespace")
        doc["metadata"]["generation"] = 1
        kind, name = doc["kind"], doc["metadata"]["name"]
        if kind == "Deployment" and name == "data-governance-receiver" and os.environ.get("EXPECT_QUIESCED_FOR_MIGRATION"):
            interactions = state[key("Deployment", "data-governance-interactions", ns)]
            if interactions["spec"]["replicas"] != 0 or interactions["status"]["readyReplicas"] != 0:
                fail("migration started while the prior interactions worker was active")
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
        doc["metadata"]["labels"] = previous.get("metadata", {}).get("labels", {}) | doc["metadata"].get("labels", {})
        state[key(kind, name, ns)] = doc
    save()
elif args[:2] == ["rollout", "status"]:
    if set(os.environ.get("FAIL_ROLLOUT", "").split(",")) & {args[2], args[2].split("/")[-1]}:
        fail(f"fixture rollout timed out for {args[2]} (migration or pod startup failed)")
elif args[:2] == ["rollout", "restart"]:
    pass
elif args[0] == "scale":
    kind, name = args[1].split("/")
    workload = state[key(kind, name)]
    workload["spec"]["replicas"] = int(args[2].split("=")[1])
    save()
elif args[:2] == ["wait", "--for=delete"]:
    workload = state[key("Deployment", "data-governance-interactions")]
    if workload["spec"]["replicas"] != 0:
        fail("interactions pods cannot terminate until the Deployment is scaled to zero")
    workload["status"]["readyReplicas"] = 0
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
    state.pop(key(args[1], args[2]), None)
    save()
elif args[0] == "exec":
    if os.environ.get("FAIL_POLICY") == "1":
        fail("OPA has no compiled policy or decision")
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
