"""Live standalone acceptance against an explicitly selected, isolated cluster.

Run with the repository .venv (dev dependencies), not the installer environment.
Replays the shipped golden fixture; --trace-id checks retained data without replay.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import uuid
import urllib.request
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "deploy")]
from component import Kubernetes
from tools.load_trace import _reid_rows, _send_grpc, _send_http, rows_to_request, shift_rows_to_now

PROCESSING = '''
import json,os,sys,time,psycopg
from data_governance.db.schema_version import compiled_head
queries={
 "spans":"SELECT count(*) FROM spans WHERE trace_id=%s",
 "entities":"SELECT count(DISTINCT entity_id) FROM entity_spans WHERE trace_id=%s",
 "interactions":"SELECT count(*) FROM interactions WHERE trace_id=%s",
 "legs":"SELECT count(*) FROM interaction_legs l JOIN interactions i ON i.id=l.interaction_id WHERE i.trace_id=%s",
 "classified_payloads":"SELECT count(DISTINCT p.content_hash) FROM payload_classifications p JOIN interaction_legs l ON l.payload_hash=p.content_hash JOIN interactions i ON i.id=l.interaction_id WHERE i.trace_id=%s",
 "lineage_legs":"SELECT count(*) FROM lineage_metadata l JOIN interactions i ON i.id=l.interaction_id WHERE i.trace_id=%s",
 "risks":"SELECT count(DISTINCT interaction_id) FROM interaction_risk_records WHERE trace_id=%s",
 "policy_decisions":"SELECT count(DISTINCT p.interaction_id) FROM interaction_policy_decisions p JOIN interactions i ON i.id=p.interaction_id WHERE i.trace_id=%s",
 "trace_risk_versions":"SELECT count(*) FROM trace_risk_records WHERE trace_id=%s"
}
deadline=time.monotonic()+180
while True:
 with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
  conn.execute("SET TRANSACTION READ ONLY")
  head=conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
  results={tid:{name:conn.execute(sql,(tid,)).fetchone()[0] for name,sql in queries.items()} for tid in sys.argv[1:]}
  for tid,result in results.items():
   row=conn.execute("SELECT status FROM lineage_trace_status WHERE trace_id=%s",(tid,)).fetchone()
   result["lineage_status"]=row[0] if row else None
 if all(r["spans"]==10 and r["entities"]>=3 and r["interactions"]==4 and r["legs"]==8 and r["classified_payloads"]==7 and r["lineage_legs"]==8 and r["lineage_status"]=="complete" and r["risks"]==4 and r["policy_decisions"]==4 and r["trace_risk_versions"]>=1 for r in results.values()):
  assert head==compiled_head()
  print(json.dumps({"schema_head":head,"traces":results}))
  break
 if time.monotonic()>deadline:
  print(json.dumps(results),flush=True)
  raise SystemExit("golden fixture processing did not finish")
 time.sleep(2)
'''

VERDICTS = '''
import json,os,sys,httpx,psycopg
results=[]
with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
 conn.execute("SET TRANSACTION READ ONLY")
 for tid in sys.argv[1:]:
  exchange=conn.execute("SELECT span_id FROM spans WHERE trace_id=%s AND attributes->>'lineage.role'='request' AND attributes->>'lineage.direction'='outbound' ORDER BY seq LIMIT 1",(tid,)).fetchone()[0]
  url=f"http://127.0.0.1:8080/enforce/v1/verdicts/{tid}/{exchange}?wait_ms=0"
  denied=httpx.get(url,timeout=10)
  assert denied.status_code==401
  response=httpx.get(url,headers={"Authorization":"Bearer "+os.environ["VERDICT_SECRET"]},timeout=10)
  response.raise_for_status()
  body=response.json()
  assert body["state"]=="decided"
  results.append({"trace_id":tid,"exchange_id":exchange,"unauthorized_status":denied.status_code,"state":body["state"],"verdict":body.get("verdict"),"tier":body.get("tier")})
print(json.dumps(results))
'''

CPU_MODEL = '''
import json,os,pathlib,torch
from data_governance.processors.classification.detector import ModelDetector
assert torch.version.cuda is None and not torch.cuda.is_available()
assert os.environ["HF_HUB_OFFLINE"]=="1"
weights=pathlib.Path(os.environ["CLASSIFICATION_MODEL_DIR"])/"model.safetensors"
assert weights.stat().st_size>1000000
detector=ModelDetector()
findings=detector.detect("Contact Alice Smith at alice@example.com.")
assert findings
print(json.dumps({"torch":torch.__version__,"device":str(detector._device),"weights_bytes":weights.stat().st_size,"offline_tokenizer":True,"findings":[{"start":f[0],"end":f[1],"tag":f[2]} for f in findings]}))
'''


def exec_json(kube, namespace, deployment, code, trace_ids=()):
    output = kube.call(["-n", namespace, "exec", "deployment/" + deployment, "--",
                        "python", "-c", code, *trace_ids])
    return json.loads(output.splitlines()[-1])


def network_checks(kube, namespace, image, workload_namespace):
    suffix = uuid.uuid4().hex[:8]
    denied_namespace = "dg-accept-denied-" + suffix
    kube.apply([{"apiVersion": "v1", "kind": "Namespace",
                 "metadata": {"name": denied_namespace, "labels": {"dg-acceptance": suffix}}}])
    pods = []
    results = []
    def probe(ns, label, targets):
        name = "dg-net-" + uuid.uuid4().hex[:8]
        specs = [(f"{service}.{namespace}.svc.cluster.local", port, allowed) for service, port, allowed in targets]
        code = ("import json,socket,sys; results=[]\n"
                "for host,port,expected in json.loads(sys.argv[1]):\n"
                " try:\n  connection=socket.create_connection((host,port),timeout=2); connection.close(); allowed=True\n"
                " except OSError: allowed=False\n"
                " results.append({'host':host,'port':port,'allowed':allowed,'expected':expected})\n"
                " assert allowed==expected, results\n"
                "print(json.dumps(results))")
        kube.apply([{"apiVersion": "v1", "kind": "Pod",
                     "metadata": {"name": name, "namespace": ns, "labels": {"app.kubernetes.io/name": label, "dg-acceptance": suffix}},
                     "spec": {"restartPolicy": "Never", "automountServiceAccountToken": False,
                              "containers": [{"name": "probe", "image": image, "imagePullPolicy": "IfNotPresent",
                                              "command": ["python", "-c", code, json.dumps(specs)]}]}}])
        pods.append((ns, name))
        try:
            kube.call(["-n", ns, "wait", "--for=jsonpath={.status.phase}=Succeeded", "pod/" + name, "--timeout=120s"], capture=False)
        except Exception:
            print(kube.call(["-n", ns, "logs", name]), file=sys.stderr)
            raise
        output = kube.call(["-n", ns, "logs", name])
        results.append({"namespace": ns, "label": label, "checks": json.loads(output)})
    try:
        probe(workload_namespace or namespace, "dg-accept-workload", [
            ("dg-otel-collector", 4317, True), ("dg-otel-collector", 4318, True),
            ("data-governance-verdict", 8080, True),
            ("data-governance-receiver", 4317, False), ("data-governance-ui", 8080, False), ("opa", 8181, False)])
        probe(namespace, "dg-otel-collector", [
            ("data-governance-receiver", 4317, True), ("data-governance-receiver", 4318, True),
            ("data-governance-postgres", 5432, True), ("opa", 8181, False)])
        probe(denied_namespace, "dg-accept-unapproved", [
            ("dg-otel-collector", 4317, False), ("dg-otel-collector", 4318, False),
            ("data-governance-ui", 8080, False), ("data-governance-postgres", 5432, False),
            ("data-governance-verdict", 8080, False), ("opa", 8181, False)])
    finally:
        for ns, name in pods:
            kube.delete({"kind": "Pod", "name": name, "namespace": ns})
        kube.delete({"kind": "Namespace", "name": denied_namespace})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", required=True)
    parser.add_argument("--namespace", default="data-governance")
    parser.add_argument("--grpc-endpoint", default="127.0.0.1:4317")
    parser.add_argument("--http-endpoint", default="http://127.0.0.1:4318")
    parser.add_argument("--ui-url", default="http://127.0.0.1:8080")
    parser.add_argument("--trace-id", action="append")
    parser.add_argument("--network-policies", action="store_true")
    parser.add_argument("--workload-namespace")
    parser.add_argument("--skip-model", action="store_true", help="retained-data verification after the first real CPU inference")
    parser.add_argument("--output")
    args = parser.parse_args()
    kube = Kubernetes(args.context)
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    trace_ids = args.trace_id or []
    if not trace_ids:
        original = json.loads((ROOT / "tests/fixtures/golden_two_span.json").read_text())
        for transport, endpoint in [("grpc", args.grpc_endpoint), ("http", args.http_endpoint)]:
            rows, tid = _reid_rows(original)
            rows, _ = shift_rows_to_now(rows, dt.datetime.now(dt.timezone.utc))
            request = rows_to_request(rows)
            response = (_send_grpc if transport == "grpc" else _send_http)(request, endpoint)
            assert response.partial_success.rejected_spans == 0
            trace_ids.append(tid)
            print(f"{transport}: accepted 10 fixture spans in {tid}", flush=True)
    report = {"context": args.context, "namespace": args.namespace, "trace_ids": trace_ids,
              "processing": exec_json(kube, args.namespace, "data-governance-receiver", PROCESSING, trace_ids),
              "verdicts": exec_json(kube, args.namespace, "data-governance-verdict", VERDICTS, trace_ids)}
    with httpx.Client(trust_env=False, base_url=args.ui_url, timeout=15) as client:
        paths = ["/healthz", "/ui/", "/risk/rules"]
        paths += [f"/api/traces/{tid}/{resource}" for tid in trace_ids for resource in ("spans", "interactions", "entities", "data-lineage")]
        report["ui"] = {}
        for path in paths:
            response = client.get(path, follow_redirects=True)
            response.raise_for_status()
            report["ui"][path] = response.status_code
    if not args.skip_model:
        report["cpu_model"] = exec_json(kube, args.namespace, "data-governance-classification", CPU_MODEL)
    if args.network_policies:
        record = kube.get("configmap", "dg-installation", args.namespace)
        settings = json.loads(record["data"]["installation.json"])
        report["network_policies"] = network_checks(kube, args.namespace, settings["images"]["receiver"], args.workload_namespace)
    if args.output:
        Path(args.output).write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print("PASS: golden fixtures, classification, lineage, OPA/risk, verdict authentication and UI")


if __name__ == "__main__":
    main()
