#!/usr/bin/env bash
# Deploy the enforcement path of Sentry's dg (data governance) component into a
# local DAM cluster:
# Postgres, the OTLP receiver, interactions (sidecar algorithm), classification,
# leg-ready, OPA, the verdict service and dg's API (data-governance-ui, which
# takes the data rules Sentry writes from each policy's text and the
# destination catalogue's entries of DAM's Connections). Alerts, data-lineage,
# label-lineage and the rossoctl HTTPRoute are left out; RISK_INHERITED_LABELS
# stays off (level A: a verdict judges the request's own payload).
#
# Usage: demos/dam/deploy-dg.sh [DAM checkout, default ~/development/dam]
#
# Prerequisite: the images docker.io/data-governance/{receiver,ui,classification}:latest
# built from this checkout (ui is the receiver's image under a second tag) and
# imported into k3s (see README, "dg").
#
# Changes against deploy/k8s/, all made here and not in the shipped manifests:
# - leg-ready's internal-destination patterns also name k3s's pod and Service
#   ranges (10.42.0.0/16, 10.43.0.0/16) instead of only kind's;
# - the verdict service runs one replica: each holds the classifier in memory;
# - written policies (docs/policy-text-rules.md, section 6): dg's API runs with
#   RISK_WRITTEN_POLICIES=on and is OPA's policy source: it publishes the
#   stored rules (the shipped catalogue until Sentry writes the company
#   policy's) at start and on each write. So OPA loads no policy of its own
#   from /policies, and dg-written-policies.yaml lets the API reach OPA. The
#   opa-policy ConfigMap keeps only rules_source.json, the shipped catalogue
#   the API composes with. OPA keeps a published policy in memory only: after
#   OPA restarts alone, restart the API (this script does it in order).
# The NetworkPolicies that let Sentry's pod reach the receiver, the verdict
# service and the API come with Sentry's chart (deploy/helm/sentry-dam,
# dg.networkPolicy), since they follow Sentry's namespace.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
DAM="${1:-$HOME/development/dam}"
export KUBECONFIG="${KUBECONFIG:-$(cd "$DAM" && mise run -q cluster:kubeconfig 2>/dev/null | tail -1)}"
NS=data-governance
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

for f in 00-namespace 10-postgres-secret 20-postgres 30-receiver 40-ui 45-verdict 50-networkpolicy 70-interactions 80-classification 85-leg-ready 95-opa; do
  kubectl apply -f "$REPO/deploy/k8s/$f.yaml" >/dev/null && echo "applied $f"
done
kubectl apply -f "$HERE/dg-written-policies.yaml" >/dev/null && echo "applied dg-written-policies (API -> OPA)"

# Written policies: dg's API is OPA's policy source, and OPA loads nothing from disk.
kubectl -n $NS set env deploy/data-governance-ui -c ui RISK_WRITTEN_POLICIES=on >/dev/null
kubectl -n $NS patch deploy/opa --type=json -p '[
  {"op": "replace", "path": "/spec/template/spec/containers/0/args",
   "value": ["run", "--server", "--addr=:8181", "--skip-version-check"]},
  {"op": "remove", "path": "/spec/template/spec/containers/0/volumeMounts"},
  {"op": "remove", "path": "/spec/template/spec/volumes"}]' >/dev/null
echo "written policies: RISK_WRITTEN_POLICIES=on on the API; OPA loads no policy from /policies"

# k3s ranges are internal too (kind's are what the shipped manifest names).
current="$(kubectl -n $NS get deploy data-governance-leg-ready -o jsonpath='{.spec.template.spec.containers[0].env[?(@.name=="RISK_INTERNAL_URL_WHITELIST_PATTERNS")].value}')"
case "$current" in
  *10.42.0.0/16*) ;;
  *) kubectl -n $NS set env deploy/data-governance-leg-ready -c leg-ready \
       RISK_INTERNAL_URL_WHITELIST_PATTERNS="$current,10.42.0.0/16,10.43.0.0/16" >/dev/null
     echo "leg-ready: added k3s ranges to the internal patterns" ;;
esac
kubectl -n $NS scale deploy/data-governance-verdict --replicas=1 >/dev/null

# The verdict secret: 64 hex with at least one letter (an all-digit value reads back as a number).
if ! kubectl -n $NS get secret dg-verdict-secret >/dev/null 2>&1; then
  while :; do s="$(openssl rand -hex 32)"; case "$s" in *[a-f]*) break ;; esac; done
  kubectl -n $NS create secret generic dg-verdict-secret --from-literal=secret="$s" >/dev/null
  echo "created dg-verdict-secret"
fi

# The shipped catalog the API composes the policy with (RISK_RULES_SOURCE); OPA no longer reads it.
# It is sentry's package data (s-and-p-team/sentry#13), read through the repo venv.
SHIPPED="$("$REPO/.venv/bin/python" -c 'from importlib import resources; print(resources.files("sentry.data") / "rules_source.json")')"
kubectl create configmap opa-policy -n $NS \
  --from-file="rules_source.json=$SHIPPED" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
echo "applied opa-policy (shipped catalog, for the API)"

kubectl -n $NS rollout restart deploy --selector app.kubernetes.io/part-of=data-governance >/dev/null
for d in data-governance-receiver data-governance-interactions data-governance-classification data-governance-leg-ready opa data-governance-verdict; do
  kubectl -n $NS rollout status deploy/$d --timeout=600s
done
# OPA is up and empty: the API publishes the stored policy to it when it starts.
kubectl -n $NS rollout restart deploy/data-governance-ui >/dev/null
kubectl -n $NS rollout status deploy/data-governance-ui --timeout=600s
for _ in $(seq 1 60); do
  if kubectl -n $NS logs deploy/data-governance-ui -c ui 2>/dev/null | grep -q "published the stored policy to OPA"; then
    echo "dg's API published the stored policy to OPA"; exit 0
  fi
  sleep 2
done
echo "dg's API has not published the policy to OPA yet: kubectl -n $NS logs deploy/data-governance-ui -c ui" >&2
exit 1
