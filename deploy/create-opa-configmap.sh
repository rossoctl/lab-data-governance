#!/usr/bin/env bash
# Create/refresh the `opa-policy` ConfigMap from the canonical in-repo policy
# source (issues #162/#173). The served Rego is COMPILED from the shipped rule
# catalog (sentry's package data, sentry/data/rules_source.json) by sentry's
# compiler (sentry.data_rules.compile.compile_bundle, s-and-p-team/sentry#13) — the
# JSON catalog is the single source of truth. This helper and the component
# installer use the same compiler to keep the policy and catalog together.
#
# Usage: deploy/create-opa-configmap.sh [--namespace <ns>] [--context <name>] [catalog.json]
#   With no argument the shipped catalog is compiled and shipped (production).
#   With a path, THAT catalog is compiled — validated against the same schema,
#   by the same compiler — and shipped in its place, and the ConfigMap's
#   `rules_source.json` key carries that file, so the deployed policy and the
#   deployed catalog copy always come from one document. This is how a
#   staging or test catalog (tests/live/catalog_e2e.json) reaches OPA: the
#   production route, not a side door. Re-run with no argument to restore.
# Uses the installer Python environment (which installs sentry), or a PYTHON=...
# override able to import sentry. Idempotent; refresh patches data and preserves object ownership.
# After a catalog change, re-run this script with the operator's file, then
# restart what reads it (docs/policy-text-rules.md, "Publishing an edited
# operator catalogue"): with written policies off, OPA (it loads /policies once
# at startup) and the API and alerts (they read rules_source.json); with
# them on, the API and alerts only (the API publishes OPA's policy at start). Or use `dg.sh component reinstall --rules-source <file>`,
# which does both and records the file for later reinstalls; without that
# option a reinstall publishes the shipped catalog in place of this one.
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
namespace="${DG_NAMESPACE:-data-governance}"
context="${DG_KUBE_CONTEXT:-}"
rules=""
while [[ $# -gt 0 ]]; do
    case "$1" in
        --namespace) namespace="$2"; shift 2 ;;
        --context) context="$2"; shift 2 ;;
        --*) echo "error: unknown policy option: $1" >&2; exit 2 ;;
        *) rules="$1"; shift ;;
    esac
done
[[ ${#namespace} -le 63 && "$namespace" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?$ ]] \
    || { echo 'error: invalid component namespace' >&2; exit 2; }
if [[ -n "${PYTHON:-}" ]]; then
    python_cmd=("$PYTHON")
else
    python_cmd=(bash "$repo_root/deploy/installer-python.sh")
fi
# The shipped catalog is sentry's package data, wherever sentry is installed.
shipped="$("${python_cmd[@]}" -c 'from importlib import resources; print(resources.files("sentry.data") / "rules_source.json")')"
rules="${rules:-$shipped}"
case "$rules" in /*) ;; *) rules="$PWD/$rules" ;; esac
kubectl_cmd=(kubectl)
[[ -z "$context" ]] || kubectl_cmd+=(--context "$context")

[ -f "$rules" ] || { echo "missing $rules" >&2; exit 1; }

compiled="$(mktemp)"
generated="$(mktemp)"
snapshot="$(mktemp)"
trap 'rm -f "$compiled" "$generated" "$snapshot"' EXIT
# One read (#433 review 2, gap 1), as component.py's policy() does: the catalogue is copied once, and that copy is
# both compiled and published, so an edit to the file between the two never splits the module from its JSON.
cp -- "$rules" "$snapshot"
(cd "$repo_root" && "${python_cmd[@]}" -c \
  "import sys; from sentry.data_rules import compile; print(compile.compile_bundle(sys.argv[1]))" \
  "$snapshot" > "$compiled")

"${kubectl_cmd[@]}" create configmap opa-policy \
  --namespace "$namespace" \
  --from-file="data_governance.rego=$compiled" \
  --from-file="rules_source.json=$snapshot" \
  --dry-run=client -o json > "$generated"

existing="$("${kubectl_cmd[@]}" --namespace "$namespace" get configmap opa-policy --ignore-not-found -o name)"
if [[ -n "$existing" ]]; then
    # Preserve installer ownership, metadata and unrelated keys on refresh.
    "${python_cmd[@]}" -c 'import json,sys; print(json.dumps({"data":json.load(open(sys.argv[1]))["data"]}))' "$generated" \
        | "${kubectl_cmd[@]}" --namespace "$namespace" patch configmap opa-policy --type=merge --patch-file=/dev/stdin
else
    "${python_cmd[@]}" -c 'import json,sys; obj=json.load(open(sys.argv[1])); obj["metadata"].setdefault("labels",{})["app.kubernetes.io/part-of"]="data-governance"; print(json.dumps(obj))' "$generated" \
        | "${kubectl_cmd[@]}" apply -f -
fi

if [ "$rules" = "$shipped" ]; then which="shipped catalog"; else which="CATALOG OVERRIDE"; fi
echo "opa-policy ConfigMap applied ($which):"
echo "  data_governance.rego <- compile_bundle($rules)"
echo "  rules_source.json    <- $rules"
