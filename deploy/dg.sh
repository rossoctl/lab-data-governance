#!/usr/bin/env bash
# dg.sh — data-governance cluster management CLI.
#
# Install complete standalone Data Governance by default; --for-rossoctl selects
# shared platform integration, and a way to activate lineage telemetry on the agents and
# tools in a namespace so their traffic surfaces in the data-governance UI.
#
# Authoritative design: docs/cli.md
# Decision records:     docs/adr/0031-non-reversible-namespace-lineage-activation.md
#                       docs/adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md
#
# ---------------------------------------------------------------------------
# `namespace instrument` drives the lineage-attach kit VENDORED into this repo
# at deploy/lineage-attach/ (ADR-0033 decision 1, supersedes ADR-0032). No
# cortex checkout is required for any verb; the extension stands alone.
# ---------------------------------------------------------------------------
#
# Grammar:
#
#   dg.sh                                                 # → component status
#   dg.sh component  [install|reinstall|uninstall|status]
#   dg.sh component  install [--namespace <ns>] [--ui-port <port>] [--for-rossoctl] [--no-build|--reuse-classification]
#   dg.sh namespaces [list]
#   dg.sh namespace  <ns> [instrument|status] [<entity>]
#   dg.sh namespace  <ns> instrument --enforce|--observe [--pass-host <glob>]... [--wait-ms <n>] [--fallback deny|allow] [--allow-open-default] [--written-policy]
#   dg.sh namespace  <ns> fail-mode set <file>|show|validate <file>
#   dg.sh namespace  <ns> gate-report [--since <time>]
#
# Fail-loud posture: every preflight and every unresolved input is a loud,
# non-zero exit — never a silent no-op.

set -euo pipefail

PROG="$(basename -- "${BASH_SOURCE[0]}")"

# Directory holding this script and its sibling deploy/*.sh helpers. The
# component verb reuses build-and-load.sh + patch-rossoctl-collector.sh from
# here rather than reimplementing them. Tests override the two script paths via
# DG_BUILD_AND_LOAD / DG_PATCH_COLLECTOR so they can drive `component` without a
# real image build or a live collector.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BUILD_AND_LOAD="${DG_BUILD_AND_LOAD:-${SCRIPT_DIR}/build-and-load.sh}"
PATCH_COLLECTOR="${DG_PATCH_COLLECTOR:-${SCRIPT_DIR}/patch-rossoctl-collector.sh}"
K8S_DIR="${DG_K8S_DIR:-${SCRIPT_DIR}/k8s}"
# The lineage-attach kit is VENDORED into this repo (deploy/lineage-attach/) so
# `instrument` needs no cortex checkout (ADR-0033 decision 1, supersedes 0032's
# external --cortex-local-path arrangement). dg.sh shells out to its own local
# copies. Tests override the dir via DG_LINEAGE_ATTACH_DIR to point at a fake
# stub kit — the same override pattern as DG_BUILD_AND_LOAD / DG_K8S_DIR above.
KIT_DIR="${DG_LINEAGE_ATTACH_DIR:-${SCRIPT_DIR}/lineage-attach}"

# The data-governance component's own resources.
DG_NAMESPACE="${DG_NAMESPACE:-data-governance}"
DG_FOR_ROSSOCTL=0
DG_COMPONENT_OPTIONS=()
# The verdict service's bearer, read by deploy/k8s/45-verdict.yaml.
DG_VERDICT_SECRET="dg-verdict-secret"
# The UI ingress edge lives partly in rossoctl-system (the HTTPRoute) and partly
# in data-governance (the ReferenceGrant permitting the cross-namespace edge).
DG_HTTPROUTE_NAME="data-governance-ui"
DG_HTTPROUTE_NAMESPACE="rossoctl-system"
DG_REFERENCEGRANT_NAME="allow-rossoctl-system-httproute-to-ui"
# The dedicated collector pipeline the tee adds; its presence in the collector
# ConfigMap is how `status` decides the tee is wired.
DG_TEE_PIPELINE="traces/data_governance"
DG_COLLECTOR_NAMESPACE="${COLLECTOR_NAMESPACE:-rossoctl-system}"
DG_COLLECTOR_CONFIGMAP="${COLLECTOR_CONFIGMAP:-otel-collector-config}"

# Instrumentation selects workloads by the operator-owned type label. Read-only
# status also includes legacy component-labelled workloads for diagnostics.
# Namespace label marking a user (rossoctl-enabled) namespace.
NS_ENABLED_SELECTOR='rossoctl-enabled=true'

# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

err()  { printf '%s\n' "$*" >&2; }
die()  { err "error: $*"; exit 1; }

usage() {
    cat >&2 <<EOF
${PROG} — data-governance cluster management

Usage:
  ${PROG}                                        # component status
  ${PROG} component  [install|reinstall|uninstall|status]
  ${PROG} component  install [--namespace <ns>] [--ui-port <port>] [--for-rossoctl] [--no-build|--reuse-classification]
  ${PROG} namespaces [list]
  ${PROG} namespace  <ns> [instrument|status] [<entity>]
  ${PROG} namespace  <ns> instrument --enforce|--observe [--pass-host <glob>]... [--wait-ms <n>] [--fallback deny|allow] [--allow-open-default] [--written-policy]
  ${PROG} namespace  <ns> fail-mode set <file>|show|validate <file>
  ${PROG} namespace  <ns> gate-report [--since <time>]

Component options (before or after the verb):
  --namespace <ns>       component namespace (default: data-governance)
  --ui-port <port>       UI access port (default: 8080)
  --for-rossoctl         integrate the existing shared collector/Gateway
  --context <context>    selected Kubernetes context; never switches your default
  --bind-address <ip>    local forwarding address (default: 127.0.0.1)
  --otlp-grpc-port <p>   local OTLP gRPC port (default: 4317)
  --otlp-http-port <p>   local OTLP HTTP port (default: 4318)
  --telemetry-namespace <ns>  admit this workload namespace (repeatable)
  --storage-class <name> --storage-size <size> (default: cluster class / 10Gi)
  --image-repo <repo> --image-tag <tag> --config <yaml>
  --kind-cluster <name> --container-tool docker|podman --push
  --ui-access auto|forward|gateway --ui-hostname <name>
  --collector-namespace <ns> --collector-configmap <name> --collector-deployment <name>
  --gateway-namespace <ns> --gateway-name <name> --timeout <seconds>
  --adopt-existing       explicitly take ownership of a legacy DG install
  uninstall --keep-data  retain Postgres PVC and credentials

See docs/cli.md for registry, forwarding and namespace instrumentation contracts.
EOF
}

# usage_error <message>: print the message, the usage block, and exit non-zero.
usage_error() {
    err "error: $*"
    usage
    exit 2
}

# ---------------------------------------------------------------------------
# Preflight primitives (fail loud, never guess)
# ---------------------------------------------------------------------------

# require_kubectl: kubectl must be on PATH and its client runnable. This is a
# purely-local check (`version --client` never contacts the API server), so it
# proves the binary works — NOT that the cluster is reachable. The commands that
# actually hit the API (list_user_namespaces / enumerate_entities) detect a
# failed `kubectl get` themselves and fail loud with kubectl's own diagnostic.
require_kubectl() {
    command -v kubectl >/dev/null 2>&1 \
        || die "'kubectl' is not on PATH; install it and configure Kubernetes access"
    kubectl version --client >/dev/null 2>&1 \
        || die "'kubectl' is present but not runnable (kubectl version --client failed)"
}

# require_pyyaml <verb>: the python3 that reads a namespace's gate configuration
# (gate_config.py read) parses it as YAML, so every form YAML allows is read (an
# inline deny_on list, a block list at any indentation). Without PyYAML that read
# would fail and the gate's settings be lost on a re-run: refuse first.
require_pyyaml() {
    python3 -c 'import yaml' >/dev/null 2>&1 \
        || die "'python3' needs PyYAML to read a namespace's gate configuration (namespace $1); install it (python3 -m pip install PyYAML). Mutating nothing."
}

# detect_container_tool: echo the chosen container tool, matching
# build-and-load.sh conventions (explicit CONTAINER_TOOL wins, then docker,
# then podman). Fails loud if neither is present. Prints only the tool name to
# stdout so callers can capture it.
detect_container_tool() {
    if [[ -n "${CONTAINER_TOOL:-}" ]]; then
        printf '%s\n' "${CONTAINER_TOOL}"
    elif command -v docker >/dev/null 2>&1; then
        printf 'docker\n'
    elif command -v podman >/dev/null 2>&1; then
        printf 'podman\n'
    else
        die "no container tool found; install docker or podman (matching deploy/build-and-load.sh)"
    fi
}

# ---------------------------------------------------------------------------
# Shared cluster helpers
# ---------------------------------------------------------------------------

# list_user_namespaces: print user namespaces one per line — those labelled
# rossoctl-enabled=true, excluding kube-* and *-system. Requires kubectl.
#
# A failed `kubectl get` (unreachable/RBAC-denied API — which `require_kubectl`
# cannot catch) is a LOUD, non-zero exit carrying kubectl's own diagnostic, NOT
# a swallowed empty exit indistinguishable from the legitimate zero-namespace
# case. We capture stdout and stderr separately and check the status explicitly.
list_user_namespaces() {
    require_kubectl

    # Capture stdout; let kubectl's OWN stderr pass through to our stderr (never
    # 2>/dev/null it), and check the status explicitly so a failed get dies with
    # a diagnostic rather than an empty exit.
    local out status
    status=0
    out="$(kubectl get namespaces \
        -l "${NS_ENABLED_SELECTOR}" \
        -o 'jsonpath={range .items[*]}{.metadata.name}{"\n"}{end}')" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        die "failed to list namespaces (kubectl get namespaces failed; see the kubectl error above)"
    fi

    printf '%s\n' "${out}" | while IFS= read -r ns; do
        [[ -n "${ns}" ]] || continue
        case "${ns}" in
            kube-*|*-system) continue ;;
        esac
        printf '%s\n' "${ns}"
    done
}

# enumerate_entities <ns> <instrument|status> [<entity>]: print the agent/tool
# names in <ns> one per line. Instrumentation selects only trusted Rossoctl
# workloads; status also includes legacy component-labelled workloads. With
# <entity>, restrict to that app.kubernetes.io/name and fail loud if it does not
# resolve under the requested mode. Requires kubectl.
enumerate_entities() {
    local ns="$1"
    local mode="$2"
    local entity="${3:-}"
    [[ -n "${ns}" ]] || die "enumerate_entities: namespace is required"
    [[ "${mode}" == "instrument" || "${mode}" == "status" ]] \
        || die "enumerate_entities: invalid selection mode '${mode}'"
    require_kubectl

    local raw status
    status=0
    raw="$(kubectl get deployments -n "${ns}" -o json)" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        die "failed to list agents/tools in namespace '${ns}' (kubectl get deployments failed; see the kubectl error above)"
    fi

    local names
    names="$(printf '%s' "${raw}" | python3 -c '
import json, sys
doc = json.load(sys.stdin)
items = doc.get("items") or []
mode, only = sys.argv[1:]
selected = [item for item in items if (
    item.get("metadata", {}).get("labels", {}).get("rossoctl.io/type") in {"agent", "tool"}
    or (mode == "status" and item.get("metadata", {}).get("labels", {}).get("app.kubernetes.io/component") in {"agent", "mcp-tool"})
)]
priorities = {}
for item in selected:
    labels = item.get("metadata", {}).get("labels", {})
    name = labels.get("app.kubernetes.io/name")
    if not name or (only and name != only):
        continue
    rank = 0 if labels.get("rossoctl.io/type") == "tool" else 1
    priorities[name] = min(priorities.get(name, rank), rank)
# Namespace-wide mutation brings tools up before agents that call them.
# Keep status output alphabetic for stable diagnostics.
if mode == "instrument":
    names = sorted(priorities, key=lambda name: (priorities[name], name))
else:
    names = sorted(priorities)
for name in names:
    print(name)
' "${mode}" "${entity}")"

    if [[ -n "${entity}" && -z "${names}" ]]; then
        if [[ "${mode}" == "instrument" ]]; then
            die "entity '${entity}' is not a trusted Rossoctl agent/tool in namespace '${ns}'. Deploy or import agents/tools through Rossoctl, then retry. Mutating nothing."
        fi
        die "entity '${entity}' is not a Rossoctl agent/tool or legacy component-labelled entity in namespace '${ns}'"
    fi
    printf '%s' "${names}"
    [[ -n "${names}" ]] && printf '\n'
    return 0
}

# ---------------------------------------------------------------------------
# Verb handlers
# ---------------------------------------------------------------------------

# --- component -------------------------------------------------------------

# tee_is_wired: 0 (true) if the collector ConfigMap carries the dedicated
# traces/data_governance pipeline, 1 (false) if it does not, and a LOUD non-zero
# die if the probe itself fails (unreachable/RBAC-denied API — never a swallowed
# empty that masquerades as "not wired"). Prints nothing.
tee_is_wired() {
    local out status
    status=0
    out="$(kubectl -n "${DG_COLLECTOR_NAMESPACE}" get cm "${DG_COLLECTOR_CONFIGMAP}" \
        -o 'jsonpath={.data.base\.yaml}')" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        die "failed to read the collector ConfigMap ${DG_COLLECTOR_NAMESPACE}/${DG_COLLECTOR_CONFIGMAP} (kubectl get failed; see the kubectl error above)"
    fi
    case "${out}" in
        *"${DG_TEE_PIPELINE}"*) return 0 ;;
        *) return 1 ;;
    esac
}

# Component lifecycle lives in a focused helper; namespace operations below
# retain the admitted Rossoctl AuthBridge contract.
cmd_component() {
    local action="${1:-status}"
    shift || true
    case "${action}" in
        install|reinstall|uninstall|status) ;;
        *) usage_error "unknown component action: '${action}'" ;;
    esac
    require_kubectl
    bash "${SCRIPT_DIR}/installer-python.sh" "${SCRIPT_DIR}/component.py" "${action}" \
        "${DG_COMPONENT_OPTIONS[@]+"${DG_COMPONENT_OPTIONS[@]}"}" "$@"
}

# --- namespaces ------------------------------------------------------------

cmd_namespaces() {
    local action="${1:-list}"
    case "${action}" in
        list)
            list_user_namespaces
            ;;
        *)
            usage_error "unknown namespaces action: '${action}'"
            ;;
    esac
}

# --- namespace <ns> status [<entity>] -- sidecar detection (read-only) -----
#
# Detection is dg.sh's OWN read model (issue #183 re-scope: the cortex #852 kit
# offers no status query, so nothing here delegates). Per agent/tool it answers
# three facts, from the Deployment's pod template and the ConfigMap the sidecar
# mounts — never mutating anything:
#
#   * sidecar presence / type — the AuthBridge sidecar CONTAINER NAME decides it:
#       authbridge-proxy → proxy-sidecar,  envoy-proxy → envoy-sidecar,  else none.
#     (These are the exact container names the operator's injection webhook and
#     the cortex attach kits use; distinguishing them is what ADR-0032's
#     proxy-row-vs-kit split hinges on.)
#   * lineage — is `lineage-telemetry` wired into the sidecar's effective
#     pipeline (surfaced as the per-entity `lineage=yes/no` token — ADR-0033
#     decision 5, the no-marker idempotency signal). The effective pipeline is
#     the config the sidecar mounts at
#     /etc/authbridge (both modes mount `config.yaml` there from a ConfigMap):
#     we resolve that container's /etc/authbridge volumeMount → the backing
#     volume → its ConfigMap, read the ConfigMap, and look for a
#     `lineage-telemetry` plugin entry. Reading the *mounted* config (rather
#     than assuming a name) keeps detection mode-agnostic and honest about what
#     the sidecar actually runs.

# get_deployment_json <ns> <entity>: print the Deployment JSON for a single
# entity (by app.kubernetes.io/name). A failed `kubectl get` is a LOUD non-zero
# die carrying kubectl's own diagnostic — never a swallowed empty that would
# masquerade as "no such entity".
get_deployment_json() {
    local ns="$1" entity="$2"
    local out status
    status=0
    out="$(kubectl get deployments -n "${ns}" \
        -l "app.kubernetes.io/name=${entity}" \
        -o json)" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        die "failed to read deployment for entity '${entity}' in namespace '${ns}' (kubectl get failed; see the kubectl error above)"
    fi
    printf '%s' "${out}"
}

# deployment_is_trusted <deployment-json>: true only for operator-labelled
# Rossoctl agents/tools.  The label is read-only input; dg.sh never writes it.
deployment_is_trusted() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
doc = json.load(sys.stdin)
items = doc.get("items")
if items is None:
    items = [doc]
labels = (items[0].get("metadata", {}).get("labels", {}) if items else {})
sys.exit(0 if labels.get("rossoctl.io/type") in {"agent", "tool"} else 1)
'
}

# get_pod_json <ns> <entity>: print the live Pod listing JSON for a single entity
# (by app.kubernetes.io/name, Running only). This carries a WEBHOOK-INJECTED
# sidecar container that the Deployment template does NOT (the injection webhook
# mutates the admitted Pod, not the Deployment), so it is the fallback source for
# sidecar detection + pipeline-CM resolution when the template shows no sidecar.
# A failed `kubectl get` is a LOUD non-zero die (mirrors get_deployment_json) —
# never a swallowed empty. Returns the items list JSON.
select_current_pods() {
    python3 -c '
import json, sys
doc = json.load(sys.stdin)
items = [item for item in (doc.get("items") or []) if not item.get("metadata", {}).get("deletionTimestamp")]
def ready(item):
    return any(c.get("type") == "Ready" and c.get("status") == "True" for c in item.get("status", {}).get("conditions", []))
items.sort(key=lambda item: (ready(item), item.get("metadata", {}).get("creationTimestamp", "")), reverse=True)
doc["items"] = items
json.dump(doc, sys.stdout)
'
}

get_pod_json() {
    local ns="$1" entity="$2"
    local out status
    status=0
    out="$(kubectl get pods -n "${ns}" \
        -l "app.kubernetes.io/name=${entity}" \
        --field-selector=status.phase=Running \
        -o json)" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        die "failed to read live pod for entity '${entity}' in namespace '${ns}' (kubectl get failed; see the kubectl error above)"
    fi
    printf '%s' "${out}" | select_current_pods
}

# get_pod_json_soft <ns> <entity>: like get_pod_json, but a failed `kubectl get`
# is NON-fatal — it prints nothing and returns non-zero (leaving the caller's
# prior verdict standing) instead of dying. This is the READ-ONLY status verb's
# fallback probe: a transient/RBAC failure of the pod read must NOT abort the
# whole best-effort diagnostic. A failed pod probe is inconclusive, not proof.
# The mutating `instrument` verb keeps get_pod_json's loud die — there, a probe
# we cannot trust must halt.
get_pod_json_soft() {
    local ns="$1" entity="$2"
    local out status
    status=0
    out="$(kubectl get pods -n "${ns}" \
        -l "app.kubernetes.io/name=${entity}" \
        --field-selector=status.phase=Running \
        -o json 2>/dev/null)" || status=$?
    if [[ "${status}" -ne 0 ]]; then
        return 1
    fi
    printf '%s' "${out}" | select_current_pods
}

# pod_items_count <pod-listing-json>: print the number of Pods in a `kubectl get
# pods -o json` listing (the length of .items). Used to distinguish a pod read
# that AUTHORITATIVELY shows no sidecar (>=1 Running pod, none of them carrying a
# sidecar) from one that is simply EMPTY (0 Running pods). Takes the JSON as $1.
pod_items_count() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
doc = json.load(sys.stdin)
print(len(doc.get("items") or []))
'
}

# get_configmap_data <ns> <cm>: print the ConfigMap's .data map, or empty on
# NotFound (a dangling volume reference is reported as "plugin absent", not a
# crash). Any OTHER failure (apiserver unreachable/500, RBAC-denied) is a LOUD
# non-zero die carrying kubectl's own diagnostic — never a swallowed empty that
# would masquerade as a legitimate NotFound → false "plugin absent". Mirrors the
# capture-status-and-die shape of enumerate_entities / get_deployment_json /
# tee_is_wired.
get_configmap_data() {
    local ns="$1" cm="$2"
    local out status errfile
    status=0
    # One read: capture stdout into ${out}, stderr into a temp so we can classify
    # the failure. Only the NotFound signature is a legitimate empty; everything
    # else dies loud carrying kubectl's own diagnostic.
    errfile="$(mktemp)"
    out="$(kubectl -n "${ns}" get configmap "${cm}" -o 'jsonpath={.data}' 2>"${errfile}")" \
        || status=$?
    if [[ "${status}" -ne 0 ]]; then
        local msg
        msg="$(cat "${errfile}")"
        rm -f "${errfile}"
        if [[ "${msg}" == *"NotFound"* ]]; then
            # Legitimate absence: no such ConfigMap → no pipeline → plugin absent.
            return 0
        fi
        die "failed to read ConfigMap '${cm}' in namespace '${ns}': ${msg}"
    fi
    rm -f "${errfile}"
    printf '%s' "${out}"
}

# detect_sidecar_type <deployment-or-pod-json>: print proxy | envoy | none by
# inspecting the pod-spec container names. Accepts either a Deployment doc/list
# (containers at .spec.template.spec) or a Pod doc/list (containers at .spec
# directly), so the SAME detection works for a template-embedded sidecar
# (manual-attach / #852 kit) and a WEBHOOK-INJECTED pod-only sidecar (which the
# Deployment template never carries). Takes the JSON as $1.
#
# The #852 kit attaches envoy-proxy as a NATIVE sidecar — an initContainer with
# restartPolicy: Always (k8s >= 1.29), NOT an ordinary `containers` entry — so we
# union `containers` + `initContainers` when looking for the sidecar. Without the
# union an instrumented pod (envoy-proxy in initContainers) reads as sidecar=none.
detect_sidecar_type() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
def podspec(item):
    # A Pod carries its containers/volumes at .spec directly; a Deployment (or
    # any other workload with a pod template) carries them at .spec.template.spec.
    spec = item.get("spec") or {}
    if item.get("kind") == "Pod" or "containers" in spec:
        return spec
    return (spec.get("template") or {}).get("spec") or {}
doc = json.load(sys.stdin)
items = doc.get("items")
if items is None:
    items = [doc] if doc.get("kind") in ("Deployment", "Pod") else []
if not items:
    print("none"); sys.exit(0)
spec = podspec(items[0])
all_containers = (spec.get("containers") or []) + (spec.get("initContainers") or [])
names = {c.get("name") for c in all_containers}
if "authbridge-proxy" in names:
    print("proxy")
elif "envoy-proxy" in names:
    print("envoy")
else:
    print("none")
'
}

# sidecar_config_cm <deployment-or-pod-json>: print the name of the ConfigMap the
# sidecar container mounts at /etc/authbridge (its effective pipeline config), or
# empty if there is no sidecar or no such mount. Resolves container mount →
# volume → configMap.name, so it works for both sidecar shapes AND for a Pod doc
# (webhook-injected sidecar) whose containers/volumes live at .spec directly.
# Like detect_sidecar_type, unions `containers` + `initContainers` so a NATIVE
# sidecar (the #852 kit's envoy-proxy initContainer) is found and its pipeline CM
# resolved — otherwise plugin detection reads a native sidecar as unwired.
sidecar_config_cm() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
def podspec(item):
    spec = item.get("spec") or {}
    if item.get("kind") == "Pod" or "containers" in spec:
        return spec
    return (spec.get("template") or {}).get("spec") or {}
doc = json.load(sys.stdin)
items = doc.get("items")
if items is None:
    items = [doc] if doc.get("kind") in ("Deployment", "Pod") else []
if not items:
    sys.exit(0)
spec = podspec(items[0])
containers = (spec.get("containers") or []) + (spec.get("initContainers") or [])
sidecar = None
for c in containers:
    if c.get("name") in ("authbridge-proxy", "envoy-proxy"):
        sidecar = c
        break
if sidecar is None:
    sys.exit(0)
vol_name = None
for m in sidecar.get("volumeMounts") or []:
    if m.get("mountPath") == "/etc/authbridge":
        vol_name = m.get("name")
        break
if vol_name is None:
    sys.exit(0)
for v in spec.get("volumes") or []:
    if v.get("name") == vol_name:
        cm = (v.get("configMap") or {}).get("name")
        if cm:
            print(cm)
        break
'
}

# plugin_wired_in_cm_data <cm-data-json>: 0 (true) if the ConfigMap data carries
# a `lineage-telemetry` plugin ENTRY, 1 (false) otherwise. The data is the map of
# ConfigMap keys → file contents (jsonpath {.data}); the pipeline lists it as
# `- name: lineage-telemetry`, so we match the `name:` ENTRY form, NOT the bare
# token — a comment or descriptive string mentioning "lineage-telemetry" must not
# read as wired (code-review #245: substring match caused false idempotency).
plugin_wired_in_cm_data() {
    local data="$1"
    [[ -n "${data}" ]] || return 1
    printf '%s' "${data}" | python3 -c '
import json, re, sys
# The plugin ENTRY: `name: lineage-telemetry` (optionally quoted), as opposed to
# the bare token in a comment / config string. Whitespace-tolerant so it matches
# both real config.yaml and the flattened Go-map {.data} repr some kubectl
# versions print. A leading `#` comment marker on the same segment is excluded.
entry_re = re.compile(r"name:\s*[\x22\x27]?lineage-telemetry[\x22\x27]?")
def has_entry(text):
    for seg in re.split(r"[\r\n]", text):
        code = seg.split("#", 1)[0]  # drop trailing comment
        if entry_re.search(code):
            return True
    return False
raw = sys.stdin.read().strip()
if not raw:
    sys.exit(1)
try:
    data = json.loads(raw)
except Exception:
    # jsonpath {.data} of a plain map may already be a python-ish repr on some
    # kubectl versions; fall back to scanning the raw text for the entry form.
    sys.exit(0 if has_entry(raw) else 1)
if not isinstance(data, dict):
    sys.exit(1)
for v in data.values():
    if isinstance(v, str) and has_entry(v):
        sys.exit(0)
sys.exit(1)
'
}

# namespace_status <ns> [<entity>]: the read-only inspector. Enumerates the
# agents/tools (reusing #181's enumerate_entities — loud error on an unresolved
# named entity), and prints one line per entity: name, sidecar presence + type,
# and whether lineage-telemetry is wired.
namespace_status() {
    local ns="$1"
    local entity="${2:-}"
    [[ -n "${ns}" ]] || die "namespace_status: namespace is required"
    require_kubectl

    command -v python3 >/dev/null 2>&1 \
        || die "'python3' is required for sidecar detection (namespace status); install it"
    require_pyyaml status
    load_component_telemetry_settings

    # Enumerate up front so a bad <entity> fails loud before any per-entity work.
    local names
    names="$(enumerate_entities "${ns}" status "${entity}")"

    if [[ -z "${names}" ]]; then
        # Zero agents/tools is a legitimate empty result, not an error.
        err "namespace ${ns}: no agents/tools found"
        return 0
    fi

    # Read once: every pod admission renders this ConfigMap's pipeline.
    local runtime_json runtime_reason="" bridge_problems
    if ! runtime_json="$(kubectl -n "${ns}" get configmap "${DG_RUNTIME_CONFIGMAP}" -o json 2>/dev/null)"; then
        runtime_reason="namespace ${DG_RUNTIME_CONFIGMAP} could not be read"
    elif ! adopt_namespace_gate "${ns}" "${runtime_json}" status; then
        runtime_reason="namespace ${DG_RUNTIME_CONFIGMAP} carries a Sentry gate, and the verdict Secret ${DG_NAMESPACE}/${DG_VERDICT_SECRET} cannot be read, or the fail-mode document ${ns}/${DG_FAIL_MODE_CONFIGMAP} cannot be read or is not valid (its problems are above; 'dg.sh namespace ${ns} fail-mode show' prints it, 'fail-mode validate <file>' checks a fixed one)"
    elif [[ -n "${DG_GATE_MODE}" ]] && bridge_problems="$(gate_tls_bridge_problems "$(read_namespace_gate "${runtime_json}")")" \
            && [[ -n "${bridge_problems}" ]]; then
        runtime_reason="namespace ${DG_RUNTIME_CONFIGMAP}'s TLS bridge is not the gate's (${bridge_problems}), so HTTPS egress carries no principal; run 'dg.sh namespace ${ns} instrument --${DG_GATE_MODE}'"
    elif ! configmap_is_canonical "${runtime_json}"; then
        runtime_reason="namespace ${DG_RUNTIME_CONFIGMAP} differs from the canonical lineage pipeline; run 'dg.sh namespace ${ns} instrument${DG_GATE_MODE:+ --${DG_GATE_MODE}}'"
    fi

    local name json deployment_json type cm cm_data lineage
    while IFS= read -r name; do
        [[ -n "${name}" ]] || continue
        deployment_json="$(get_deployment_json "${ns}" "${name}")"
        json="${deployment_json}"
        type="$(detect_sidecar_type "${json}")"

        # Fall back to the live Pod when the Deployment TEMPLATE shows no sidecar:
        # a webhook-injected sidecar exists only in the admitted Pod, never in the
        # template. If the Pod carries one, switch to the Pod doc for the rest of
        # this entity's detection + pipeline-CM resolution. The template path is
        # unchanged: a template-embedded sidecar is detected above and never
        # triggers the fallback.
        #
        # status is a read-only, best-effort diagnostic, so the pod probe here is
        # SOFT (get_pod_json_soft): a transient/RBAC failure of the pod read is
        # inconclusive — we keep the template's 'none' verdict and continue,
        # rather than aborting the whole status run. (The mutating `instrument`
        # verb uses the loud-die get_pod_json instead.)
        if [[ "${type}" == "none" ]]; then
            local pod_json pod_type
            if pod_json="$(get_pod_json_soft "${ns}" "${name}")"; then
                pod_type="$(detect_sidecar_type "${pod_json}")"
                if [[ "${pod_type}" != "none" ]]; then
                    json="${pod_json}"
                    type="${pod_type}"
                fi
            fi
        fi

        if [[ "${type}" == "none" ]]; then
            printf '%s\tsidecar=none\ttype=none\tlineage=no (lineage-telemetry not wired)\n' "${name}"
            continue
        fi

        cm="$(sidecar_config_cm "${json}")"
        cm_data=""
        if [[ -n "${cm}" ]]; then
            cm_data="$(get_configmap_data "${ns}" "${cm}")"
        fi
        if plugin_wired_in_cm_data "${cm_data}"; then
            lineage="yes (lineage-telemetry wired)"
        else
            lineage="no (lineage-telemetry not wired)"
        fi
        if deployment_is_trusted "${deployment_json}" && [[ "${type}" == "proxy" ]]; then
            local live="yes" reason="live" pod_json pod_name app_name
            pod_json="$(get_pod_json_soft "${ns}" "${name}" || true)"
            if ! deployment_activation_valid "${deployment_json}"; then
                live="no"; reason="application shim or LINEAGE_PROPAGATE missing"
            elif ! proxy_environment_valid "${pod_json}"; then
                live="no"; reason="admission proxy environment missing"
            elif ! pod_proxy_ready "${pod_json}"; then
                live="no"; reason="pod or authbridge-proxy not ready"
            elif ! app_name="$(app_container_of "${pod_json}")" || [[ -z "${app_name}" ]]; then
                live="no"; reason="application container unresolved"
            elif ! pod_shim_attested "${ns}" "$(pod_name_of "${pod_json}")" "${app_name}"; then
                live="no"; reason="running application failed two-shim attestation"
            elif [[ -z "${cm}" ]]; then
                live="no"; reason="mounted ConfigMap unresolved"
            elif [[ -n "${runtime_reason}" ]]; then
                live="no"; reason="${runtime_reason}"
            else
                pod_name="$(pod_name_of "${pod_json}")"
                if ! live_pipeline_is_canonical "${ns}" "${pod_name}" "${runtime_json}"; then
                    live="no"; reason="live pipeline has not converged"
                fi
            fi
            printf '%s\tsidecar=present\ttype=%s\tlineage=%s\tlive=%s (%s)\n' \
                "${name}" "${type}" "${lineage}" "${live}" "${reason}"
        else
            printf '%s\tsidecar=present\ttype=%s\tlineage=%s\n' "${name}" "${type}" "${lineage}"
        fi
    done <<< "${names}"
}

# --- namespace <ns> instrument [<entity>] -- NON-REVERSIBLE activation (#184) --
#
# Activate lineage for Rossoctl-managed agents/tools in <ns>. Every target must
# already have the trusted Rossoctl identity label and an admitted AuthBridge
# proxy. An explicitly named bare workload is rejected during selection, before
# any image, Deployment, or ConfigMap mutation, with guidance to deploy/import it
# through Rossoctl first. Data Governance never creates or replaces a sidecar.

# The platform collector the component tee carries to the receiver — the kit's
# own OTEL_ENDPOINT default too, so passing it is a no-op belt-and-braces that
# also documents the destination in the kit-invocation log.
DG_OTEL_ENDPOINT="otel-collector.${DG_COLLECTOR_NAMESPACE}.svc.cluster.local:4317"

# Rossoctl admission rebuilds each sidecar's authbridge-config-<name> from this
# namespace ConfigMap on every pod admission (roll, pod delete, scale-up), so the
# lineage pipeline is written here; written into the per-workload ConfigMap it
# would be lost at the next admission (#326).
DG_RUNTIME_CONFIGMAP="authbridge-runtime-config"

# The Kind cluster the shim bake `kind load`s the -otel image into. The kit's
# container-runtime.sh reads KIND_CLUSTER_NAME (default `rossoctl`), but dg.sh
# used to drive build-otel-shim.sh WITHOUT forwarding a cluster name — so on a
# cluster NOT named `rossoctl` the load silently targeted the wrong cluster and
# the operator's cluster never received the image (#241 review → parked on #244).
# Resolve the selected kind context and reject disagreeing legacy overrides.
# Explicit cluster environment settings remain usable for legacy unrecorded
# installations whose context does not carry kind's conventional name.
resolve_kind_cluster_name() {
    local selected="${KIND_CLUSTER_NAME:-${KIND_CLUSTER:-}}" context="${DG_KUBE_CONTEXT:-}"
    [[ -n "${context}" ]] || context="$(kubectl config current-context)" \
        || die "cannot resolve the selected context for shim image delivery"
    if [[ "${context}" == kind-?* ]]; then
        local inferred="${context#kind-}"
        [[ -z "${selected}" || "${selected}" == "${inferred}" ]] \
            || die "shim cluster '${selected}' disagrees with selected context '${context}'; correct KIND_CLUSTER_NAME/KIND_CLUSTER before instrumentation"
        printf '%s' "${inferred}"
    elif [[ -z "${DG_KUBE_CONTEXT:-}" && -n "${selected}" ]]; then
        printf '%s' "${selected}"
    else
        die "shim building/loading requires a kind context; use an already attested published shim on a non-kind cluster"
    fi
}

# Reuse the component's recorded shared collector for workload activation and
# status. A missing record is the supported legacy environment-based path.
load_component_telemetry_settings() {
    local document values
    document="$(kubectl -n "${DG_NAMESPACE}" get configmap dg-installation -o json --ignore-not-found)" \
        || die "failed to read the DG installation record in ${DG_NAMESPACE}; mutating nothing"
    [[ -n "${document}" ]] || return 0
    values="$(printf '%s' "${document}" | python3 -c '
import json, re, sys
namespace, default_namespace, default_configmap = sys.argv[1:]
doc = json.load(sys.stdin)
encoded = (doc.get("data") or {}).get("installation.json")
if not encoded:
    raise SystemExit("DG installation ConfigMap has no installation.json")
record = json.loads(encoded)
owner = (doc.get("metadata", {}).get("labels") or {}).get("data-governance.io/installation")
if record.get("schema_version") != 1 or record.get("namespace") != namespace or not record.get("installation") or owner != record.get("installation"):
    raise SystemExit("DG installation record has inconsistent schema, namespace or ownership")
mode, state = record.get("mode"), record.get("state")
if mode not in ("standalone", "rossoctl") or state not in ("installing", "ready", "failed", "retained"):
    raise SystemExit("DG installation record has an invalid mode or state")
settings = record.get("settings") or {}
collector_namespace = settings.get("collector_namespace", default_namespace)
collector_configmap = settings.get("collector_configmap", default_configmap)
if not isinstance(collector_namespace, str) or len(collector_namespace) > 63 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", collector_namespace):
    raise SystemExit("DG installation record has an invalid collector namespace")
if not isinstance(collector_configmap, str) or len(collector_configmap) > 253 or not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", collector_configmap):
    raise SystemExit("DG installation record has an invalid collector ConfigMap name")
print(mode, state, collector_namespace, collector_configmap)
' "${DG_NAMESPACE}" "${DG_COLLECTOR_NAMESPACE}" "${DG_COLLECTOR_CONFIGMAP}")" \
        || die "cannot use the DG installation record; mutating nothing"
    read -r DG_RECORDED_MODE DG_RECORDED_STATE DG_COLLECTOR_NAMESPACE DG_COLLECTOR_CONFIGMAP <<< "${values}"
    if [[ "${DG_RECORDED_MODE}" == standalone ]]; then
        DG_OTEL_ENDPOINT="dg-otel-collector.${DG_NAMESPACE}.svc.cluster.local:4317"
    else
        DG_OTEL_ENDPOINT="otel-collector.${DG_COLLECTOR_NAMESPACE}.svc.cluster.local:4317"
    fi
}

# require_vendored_kit: die loud if the VENDORED lineage-attach kit under
# ${KIT_DIR} is missing or incomplete. This is a repo-integrity check, not a
# user-facing "pass a path" preflight — the kit ships in this repo
# (deploy/lineage-attach/), so an absent file means a broken checkout, not a
# missing --cortex-local-path (ADR-0033: the kit is vendored, retired the flag).
# Mutates nothing.
#
# Check the complete shim-build and existing-proxy reconciliation surface before
# doing any cluster mutation.
require_vendored_kit() {
    [[ -d "${KIT_DIR}" ]] \
        || die "the vendored lineage-attach kit is missing (expected ${KIT_DIR}); this is a broken checkout — the kit ships in deploy/lineage-attach/. Mutating nothing."
    [[ -x "${KIT_DIR}/build-otel-shim.sh" ]] \
        || die "the vendored lineage-attach kit is incomplete: ${KIT_DIR}/build-otel-shim.sh is missing or not executable. Mutating nothing."
    # Sourced / build-input files the shim bake needs: must be present (they are
    # read, not exec'd, so an executable bit is not required). Both shims are
    # build inputs — Dockerfile.otel-shim COPYs the propagate hook AND the
    # turn-span shim (rossoctl_turnspan.py + its .pth) into the image; a checkout
    # missing either would die mid-bake, so refuse before cluster mutation.
    local f
    for f in container-runtime.sh Dockerfile.otel-shim otel-instrumentors.txt \
             lineage-propagate-hook.py \
             rossoctl_turnspan.py rossoctl_turnspan.pth \
             attest-otel-shim.py \
             reconcile-existing-proxy.py; do
        [[ -e "${KIT_DIR}/${f}" ]] \
            || die "the vendored lineage-attach kit is incomplete: ${KIT_DIR}/${f} is missing (the shim bake needs it). Mutating nothing."
    done
}

# component_installed: 0 (true) if the data-governance namespace is present,
# 1 (false) if it is a genuine NotFound; a LOUD die on any other API failure
# (never a swallowed empty that masquerades as "not installed"). This is a
# dg.sh-side preflight the kit does not make — the kit points anywhere it is told.
component_installed() {
    local out status
    status=0
    out="$(kubectl get namespace "${DG_NAMESPACE}" 2>&1)" || status=$?
    if [[ "${status}" -eq 0 ]]; then
        return 0
    fi
    case "${out}" in
        *NotFound*) return 1 ;;
        *) die "failed to probe the data-governance component (kubectl get namespace failed): ${out}" ;;
    esac
}

# instrument_preflight: the dg.sh-side checks the kit does not make — component
# installed + collector tee wired. Both fail loud, mutating nothing.
instrument_preflight() {
    component_installed \
        || die "the data-governance component is not installed (namespace ${DG_NAMESPACE} absent) — run 'dg.sh component install' first; mutating nothing"
    load_component_telemetry_settings
    if [[ "${DG_RECORDED_MODE:-rossoctl}" != rossoctl ]]; then
        die "namespace instrument requires the Rossoctl integration; standalone workloads must export to dg-otel-collector.${DG_NAMESPACE}.svc.cluster.local:4317 directly. Mutating nothing."
    fi
    [[ "${DG_RECORDED_STATE:-ready}" == ready ]] \
        || die "DG installation is not ready; restore the component before instrumenting workloads. Mutating nothing."
    if ! tee_is_wired; then
        die "the collector tee is not wired (pipeline ${DG_TEE_PIPELINE} absent in ${DG_COLLECTOR_NAMESPACE}/${DG_COLLECTOR_CONFIGMAP}) — spans would not reach the receiver; run 'dg.sh component install'; mutating nothing"
    fi
}


# app_container_query <deployment-or-pod-json> <query> [<container-name>]:
# normalize either a Deployment, Pod, or list document to one PodSpec and query
# its application container. Keeping that normalization here prevents the name
# and image accessors from drifting apart.
app_container_query() {
    local json="$1" query="$2" cname="${3:-}"
    printf '%s' "${json}" | python3 -c '
import json, sys
query, cname = sys.argv[1:]
def podspec(item):
    spec = item.get("spec") or {}
    if item.get("kind") == "Pod" or "containers" in spec:
        return spec
    return (spec.get("template") or {}).get("spec") or {}
doc = json.load(sys.stdin)
items = doc.get("items")
if items is None:
    items = [doc] if doc.get("kind") in ("Deployment", "Pod") else []
if not items:
    sys.exit(0)
spec = podspec(items[0])
containers = spec.get("containers") or []
if query == "sole-app-name":
    sidecars = {"authbridge-proxy", "envoy-proxy"}
    apps = [c for c in containers if c.get("name") not in sidecars]
    if len(apps) == 1:
        print(apps[0].get("name") or "")
elif query == "image-by-name":
    for container in containers:
        if container.get("name") == cname:
            print(container.get("image") or "")
            break
else:
    raise SystemExit(f"unknown app-container query: {query}")
' "${query}" "${cname}"
}

# app_container_of <deployment-or-pod-json>: print the app container's name — the
# sole non-sidecar container in the pod spec (excludes authbridge-proxy /
# envoy-proxy). Accepts a Pod doc as well as a Deployment. Empty if it cannot be
# determined unambiguously.
app_container_of() {
    app_container_query "$1" "sole-app-name"
}

# app_image_of <deployment-or-pod-json> <container-name>: print that container's
# image. Accepts a Pod doc as well as a Deployment.
app_image_of() {
    app_container_query "$1" "image-by-name" "$2"
}

pod_name_of() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
doc = json.load(sys.stdin)
items = doc.get("items") or []
if items:
    print(items[0].get("metadata", {}).get("name", ""))
'
}

# Print the admission-owned listener contract as three tab-separated values:
# forward proxy address, reverse proxy address, and reverse backend. Rossoctl
# assigns different ports to agents and tools, so derive them from the admitted
# pod instead of assuming the agent defaults.
proxy_listener_contract() {
    local json="$1" app
    app="$(app_container_of "${json}")"
    [[ -n "${app}" ]] || return 1
    printf '%s' "${json}" | python3 -c '
import json, sys
from urllib.parse import urlsplit
doc = json.load(sys.stdin); items = doc.get("items") or []
if not items: sys.exit(1)
spec = items[0].get("spec") or {}
app = next((c for c in spec.get("containers", []) if c.get("name") == sys.argv[1]), None)
if app is None: sys.exit(1)
env = {e.get("name"): e.get("value") for e in app.get("env", [])}
http_proxy = env.get("HTTP_PROXY") or ""
if http_proxy != env.get("HTTPS_PROXY"): sys.exit(1)
try:
    parsed = urlsplit(http_proxy)
    forward_port = parsed.port
except ValueError:
    sys.exit(1)
if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or not forward_port:
    sys.exit(1)
no_proxy = {part.strip() for part in (env.get("NO_PROXY") or "").split(",")}
if not {"127.0.0.1", "localhost"} <= no_proxy: sys.exit(1)
proxy = next((c for c in spec.get("containers", []) if c.get("name") == "authbridge-proxy"), None)
if proxy is None: sys.exit(1)
proxy_ports = {p.get("name"): p.get("containerPort") for p in proxy.get("ports", [])}
if proxy_ports.get("forward-proxy") != forward_port: sys.exit(1)
reverse_port = proxy_ports.get("reverse-proxy")
app_ports = {p.get("name"): p.get("containerPort") for p in app.get("ports", [])}
app_port = app_ports.get("http")
if not reverse_port or not app_port: sys.exit(1)
print(f":{forward_port}\t:{reverse_port}\thttp://127.0.0.1:{app_port}")
' "${app}"
}

proxy_environment_valid() {
    proxy_listener_contract "$1" >/dev/null
}

render_runtime_config() {
    local cm_json="$1"
    if [[ -n "${DG_GATE_MODE}" ]]; then
        render_gated_runtime_config "${cm_json}"
        return
    fi
    printf '%s' "${cm_json}" | python3 "${KIT_DIR}/reconcile-existing-proxy.py" render \
        --otel-endpoint "${OTEL_ENDPOINT:-${DG_OTEL_ENDPOINT}}"
}

deployment_activation_valid() {
    local json="$1" app
    app="$(app_container_of "${json}")"
    [[ -n "${app}" ]] || return 1
    printf '%s' "${json}" | python3 -c '
import json, sys
doc = json.load(sys.stdin); items = doc.get("items")
if items is None: items = [doc]
if not items: sys.exit(1)
spec = ((items[0].get("spec") or {}).get("template") or {}).get("spec") or {}
app = next((c for c in spec.get("containers", []) if c.get("name") == sys.argv[1]), None)
if app is None: sys.exit(1)
env = {e.get("name"): e.get("value") for e in app.get("env", [])}
image = app.get("image") or ""
sys.exit(0 if image and env.get("LINEAGE_PROPAGATE") == "1" else 1)
' "${app}"
}

shim_image_attested() {
    local image="$1"
    "${KIT_DIR}/build-otel-shim.sh" --attest-existing "${image}" >/dev/null 2>&1
}

pod_shim_attested() {
    local ns="$1" pod="$2" app="$3" interpreter
    [[ -n "${pod}" && -n "${app}" ]] || return 1
    for interpreter in /app/.venv/bin/python /opt/venv/bin/python python3; do
        if kubectl -n "${ns}" exec -i "${pod}" -c "${app}" -- \
            "${interpreter}" - propagates \
            < "${KIT_DIR}/attest-otel-shim.py" >/dev/null 2>&1; then
            return 0
        fi
    done
    return 1
}

pod_proxy_ready() {
    local json="$1"
    printf '%s' "${json}" | python3 -c '
import json, sys
items = json.load(sys.stdin).get("items") or []
if not items: sys.exit(1)
pod = items[0]
ready = any(c.get("type") == "Ready" and c.get("status") == "True" for c in (pod.get("status", {}).get("conditions") or []))
containers = {c.get("name"): c.get("ready") for c in (pod.get("status", {}).get("containerStatuses") or [])}
sys.exit(0 if ready and containers.get("authbridge-proxy") is True else 1)
'
}

configmap_is_canonical() {
    local cm_json="$1" rendered
    rendered="$(render_runtime_config "${cm_json}" 2>/dev/null)" \
        || return 1
    # Both documents on stdin, never on a command line: a gated one carries the secret.
    { printf '%s\n' "${cm_json}"; printf '%s' "${rendered}"; } | python3 -c '
import json, sys
text, decoder = sys.stdin.read(), json.JSONDecoder()
current, end = decoder.raw_decode(text)
rendered, _ = decoder.raw_decode(text[end:].lstrip())
sys.exit(0 if current.get("data", {}).get("config.yaml") == rendered.get("data", {}).get("config.yaml") else 1)
'
}

proxy_catalog_has_lineage() {
    local ns="$1" pod="$2" catalog status
    status=0
    catalog="$(kubectl -n "${ns}" exec "${pod}" -c authbridge-proxy -- \
        wget -qO- http://127.0.0.1:9094/v1/plugins 2>/dev/null)" || status=$?
    [[ "${status}" -eq 0 && -n "${catalog}" ]] || return 1
    printf '%s' "${catalog}" | python3 "${KIT_DIR}/reconcile-existing-proxy.py" catalog-valid
}

live_pipeline_is_canonical() {
    local ns="$1" pod="$2" cm_json="$3" body expected status
    status=0
    body="$(kubectl -n "${ns}" exec "${pod}" -c authbridge-proxy -- \
        wget -qO- http://127.0.0.1:9094/v1/pipeline 2>/dev/null)" || status=$?
    [[ "${status}" -eq 0 && -n "${body}" ]] || return 1
    expected="$(printf '%s' "${cm_json}" | python3 "${KIT_DIR}/reconcile-existing-proxy.py" pipeline-contract 2>/dev/null)" \
        || return 1
    if [[ -n "${DG_GATE_MODE}" ]]; then
        gated_pipeline_valid "${body}" "${expected}" "${cm_json}"
        return
    fi
    printf '%s' "${body}" | python3 "${KIT_DIR}/reconcile-existing-proxy.py" pipeline-valid \
        --otel-endpoint "${OTEL_ENDPOINT:-${DG_OTEL_ENDPOINT}}" \
        --expected "${expected}"
}

# resolve_admitted_proxy <ns> <entity> <preflight|post-rollout> <snapshot-var>:
# validate the selected Running pod's admitted proxy and mounted ConfigMap,
# then fill the caller's associative array with pod_name.
# Both phases need the same platform-owned contract; the phase only changes the
# diagnostic and whether we can promise that no workload was mutated.
resolve_admitted_proxy() {
    local ns="$1" entity="$2" phase="$3"
    local -n snapshot="$4"
    local note="" pod type pod_name cm
    case "${phase}" in
        preflight) note=" Mutating nothing." ;;
        post-rollout) ;;
        *) die "resolve_admitted_proxy: invalid phase '${phase}'" ;;
    esac

    pod="$(get_pod_json "${ns}" "${entity}")"
    [[ "$(pod_items_count "${pod}")" -gt 0 ]] \
        || die "instrument: '${entity}' has no Running pod during ${phase}; cannot verify its admitted platform proxy.${note}"
    type="$(detect_sidecar_type "${pod}")"
    [[ "${type}" == "proxy" ]] \
        || die "instrument: '${entity}' requires an admitted AuthBridge proxy sidecar during ${phase} (found '${type}'). Redeploy it through Rossoctl with proxy mode enabled, then retry.${note}"
    proxy_environment_valid "${pod}" \
        || die "instrument: '${entity}' does not have the platform HTTP_PROXY/HTTPS_PROXY/NO_PROXY contract during ${phase}.${note}"
    pod_name="$(pod_name_of "${pod}")"
    [[ -n "${pod_name}" ]] \
        || die "instrument: could not resolve the live pod for '${entity}' during ${phase}.${note}"
    cm="$(sidecar_config_cm "${pod}")"
    [[ -n "${cm}" ]] \
        || die "instrument: '${entity}' has no mounted AuthBridge ConfigMap during ${phase}.${note}"

    snapshot[pod_name]="${pod_name}"
}

# agentruntimes_allow_lineage <ns> <names> <write yes|no>: refuse, mutating
# nothing, when a selected workload's AgentRuntime sets pluginPreset (admission
# then renders a fixed plugin list without lineage-telemetry), or when a run that
# writes the namespace ConfigMap would also reach an AgentRuntime target it does
# not preflight (a StatefulSet, a Sandbox, an unselected Deployment).
agentruntimes_allow_lineage() {
    local ns="$1" names="$2" write="$3" runtimes refusal
    runtimes="$(kubectl -n "${ns}" get agentruntimes -o json)" \
        || die "instrument: failed to read AgentRuntimes in namespace '${ns}' (kubectl get failed; see the kubectl error above). Mutating nothing."
    refusal="$(printf '%s' "${runtimes}" | python3 -c '
import json, sys
names, write = set(sys.argv[1].split()), sys.argv[2] == "yes"
for item in json.load(sys.stdin).get("items") or []:
    spec = item.get("spec") or {}
    target = spec.get("targetRef") or {}
    kind, name = target.get("kind") or "Deployment", target.get("name")
    if name in names and spec.get("pluginPreset"):
        print("%s sets pluginPreset %r, which renders a fixed plugin list without lineage-telemetry" % (name, spec["pluginPreset"]))
        break
    if write and (kind != "Deployment" or name not in names):
        print("%s/%s has an AgentRuntime this run does not preflight, so a pod admitted for it would run the namespace lineage pipeline unchecked" % (kind, name))
        break
' "${names}" "${write}")"
    [[ -z "${refusal}" ]] || die "instrument: ${refusal}. Mutating nothing."
}

preflight_trusted_proxies() {
    local ns="$1" names="$2" plan_file="$3"
    : > "${plan_file}"
    local cache_file
    cache_file="$(mktemp)"
    local entity dep app base cached shim bake_out bake_status kind_cluster
    local -A proxy=()
    while IFS= read -r entity; do
        [[ -n "${entity}" ]] || continue
        proxy=()
        dep="$(get_deployment_json "${ns}" "${entity}")"
        deployment_is_trusted "${dep}" \
            || die "instrument: '${entity}' is not a Rossoctl-managed workload. Deploy or import agents/tools through Rossoctl so admission supplies the trusted identity label and AuthBridge sidecar, then retry. Mutating nothing."
        resolve_admitted_proxy "${ns}" "${entity}" preflight proxy
        proxy_catalog_has_lineage "${ns}" "${proxy[pod_name]}" \
            || die "instrument: '${entity}'s AuthBridge image does not advertise the a2a-parser, mcp-parser, inference-parser, and lineage-telemetry plugins. Deploy a lineage-capable Cortex proxy image first; mutating nothing."
        [[ -z "${DG_GATE_MODE}" ]] || proxy_catalog_has_gate "${ns}" "${proxy[pod_name]}" \
            || die "instrument --${DG_GATE_MODE}: '${entity}'s AuthBridge image has no sentry-gate that takes ${DG_GATE_KEYS// /, }. Deploy a Cortex proxy image with it first; mutating nothing."

        app="$(app_container_of "${dep}")"
        [[ -n "${app}" ]] || die "instrument: '${entity}' must have exactly one application container. Mutating nothing."
        base="$(app_image_of "${dep}" "${app}")"
        [[ -n "${base}" ]] || die "instrument: '${entity}' application image could not be resolved. Mutating nothing."
        cached="$(awk -F '\t' -v image="${base}" '$1 == image {print $2; exit}' "${cache_file}")"
        if [[ -n "${cached}" ]]; then
            shim="${cached}"
        elif shim_image_attested "${base}"; then
            shim="${base}"
            printf '%s\t%s\n' "${base}" "${shim}" >> "${cache_file}"
        else
            err ">> instrument: preflight baking + attesting '${base}' for trusted proxy workloads"
            kind_cluster="$(resolve_kind_cluster_name)" \
                || die "instrument: cannot resolve shim image delivery; mutating no workloads"
            bake_status=0
            bake_out="$(KIND_CLUSTER_NAME="${kind_cluster}" \
                "${KIT_DIR}/build-otel-shim.sh" "${base}" 2>&1)" || bake_status=$?
            printf '%s\n' "${bake_out}" >&2
            [[ "${bake_status}" -eq 0 ]] \
                || die "instrument: required shim for '${base}' failed preflight (exit ${bake_status}); trusted existing proxies cannot downgrade to capture-only. Mutating no workloads."
            shim="$(printf '%s\n' "${bake_out}" | sed -nE \
                's/.*loaded ([^ ]+) into.*/\1/p; s/.*built \+ attested ([^ ]+) .*/\1/p' | head -n1)"
            [[ -n "${shim}" ]] \
                || die "instrument: shim bake for '${base}' succeeded without a parseable image reference. Mutating no workloads."
            printf '%s\t%s\n' "${base}" "${shim}" >> "${cache_file}"
        fi
        printf '%s\t%s\t%s\n' "${entity}" "${app}" "${shim}" >> "${plan_file}"
    done <<< "${names}"
    rm -f "${cache_file}"
}

roll_onto_shim() {
    local ns="$1" entity="$2" app="$3" shim="$4"
    local patch
    patch="$(python3 -c '
import json, sys
name, image = sys.argv[1:]
print(json.dumps({"spec":{"template":{"spec":{"containers":[{"name":name,"image":image,"imagePullPolicy":"IfNotPresent","env":[{"name":"LINEAGE_PROPAGATE","value":"1"}]}]}}}}))
' "${app}" "${shim}")"
    err ">> instrument: rolling '${entity}' onto the attested application shim; platform sidecar/auth remain admission-owned"
    kubectl -n "${ns}" patch "deployment/${entity}" --type strategic -p "${patch}" \
        || die "instrument: failed to patch the application container for '${entity}'"
    kubectl -n "${ns}" rollout status "deployment/${entity}" --timeout=180s \
        || die "instrument: rollout of '${entity}' did not become ready"
}

# roll_onto_namespace_lineage <ns> <entity> <runtime-cm-json>: roll the workload
# unless its pod already runs the namespace pipeline, then verify the newly
# admitted pod's live pipeline against it.
roll_onto_namespace_lineage() {
    local ns="$1" entity="$2" runtime_json="$3"
    local -A proxy=()
    # Rossoctl may roll the workload to stamp the namespace ConfigMap's new
    # hash, before or after our own roll: wait out a rollout in flight here, and
    # read the current pod on each verify attempt below.
    kubectl -n "${ns}" rollout status "deployment/${entity}" --timeout=180s \
        || die "instrument: rollout of '${entity}' did not become ready"
    resolve_admitted_proxy "${ns}" "${entity}" post-rollout proxy
    if live_pipeline_is_canonical "${ns}" "${proxy[pod_name]}" "${runtime_json}"; then
        err ">> instrument: '${entity}' already runs the namespace lineage pipeline (no rollout)."
        return 0
    fi
    err ">> instrument: rolling '${entity}' so admission renders the ${ns}/${DG_RUNTIME_CONFIGMAP} lineage pipeline"
    kubectl -n "${ns}" rollout restart "deployment/${entity}" \
        || die "instrument: failed to roll '${entity}'"
    kubectl -n "${ns}" rollout status "deployment/${entity}" --timeout=180s \
        || die "instrument: rollout of '${entity}' did not become ready"

    local attempt max_attempts="${DG_PIPELINE_VERIFY_ATTEMPTS:-90}" pod_json
    for ((attempt=1; attempt<=max_attempts; attempt++)); do
        pod_json="$(get_pod_json "${ns}" "${entity}")"
        if live_pipeline_is_canonical "${ns}" "$(pod_name_of "${pod_json}")" "${runtime_json}"; then
            err ">> instrument: '${entity}' admitted with the namespace lineage pipeline and is live."
            return 0
        fi
        sleep 2
    done
    die "instrument: '${entity}' rolled, but /v1/pipeline does not report the ${ns}/${DG_RUNTIME_CONFIGMAP} lineage pipeline. Re-run 'dg.sh namespace ${ns} instrument${DG_GATE_MODE:+ --${DG_GATE_MODE}}' to continue; 'status' shows which workloads are live."
}


# namespace_instrument <ns> [<entity>]: the non-reversible activation verb. Runs
# the dg.sh-side preflights (vendored kit intact, component installed, tee
# wired), enumerates the targeted entities (loud on a bad <entity>), validates
# the complete Rossoctl/AuthBridge transaction, and only then mutates workloads.
namespace_instrument() {
    local ns="$1"
    local entity="${2:-}"
    [[ -n "${ns}" ]] || die "namespace_instrument: namespace is required"
    require_kubectl
    command -v python3 >/dev/null 2>&1 \
        || die "'python3' is required for sidecar detection (namespace instrument); install it"
    require_pyyaml instrument

    # Preflight 1: the vendored kit must be intact (refuse, mutate nothing).
    require_vendored_kit

    # Preflight 2: the consumer side must be up (component installed + tee wired).
    instrument_preflight

    # Enumerate up front so a bad <entity> fails loud before any mutation.
    local names
    names="$(enumerate_entities "${ns}" instrument "${entity}")"
    if [[ -z "${names}" ]]; then
        err "namespace ${ns}: no trusted Rossoctl agents/tools found — nothing to instrument"
        return 0
    fi

    # With a gate, the secret and the pass list are read first: an empty secret
    # refuses the run before anything is written.
    if [[ -n "${DG_GATE_MODE}" ]]; then
        [[ -z "${entity}" ]] || die "instrument --${DG_GATE_MODE}: the gate is a namespace setting; run it without <entity>. Mutating nothing."
        keep_namespace_gate_settings "${ns}"
        load_fail_mode_rows "${ns}" \
            || die "instrument --${DG_GATE_MODE}: ${ns}/${DG_FAIL_MODE_CONFIGMAP} is not a valid fail-mode document (above); check a fixed one with 'dg.sh namespace ${ns} fail-mode validate <file>', then 'fail-mode set <file>'. Mutating nothing."
        if fail_mode_rows_allow "${DG_GATE_FAIL_MODE}" && [[ "${DG_GATE_ALLOW_OPEN_DEFAULT}" != "1" ]]; then
            die "instrument --${DG_GATE_MODE}: ${ns}/${DG_FAIL_MODE_CONFIGMAP} has a row with fallback allow, which lets every request it covers leave unjudged while the verdict service is slow or down; pass --allow-open-default to accept that. Mutating nothing."
        fi
        err ">> instrument --${DG_GATE_MODE}: fail_mode rows from ${ns}/${DG_FAIL_MODE_CONFIGMAP}: $(fail_mode_count "${DG_GATE_FAIL_MODE}" fail_mode), sources: $(fail_mode_count "${DG_GATE_FAIL_MODE}" sources), revision: ${DG_GATE_FAIL_MODE_REVISION:-none}"
        build_gate_spec
    fi

    # The namespace ConfigMap reaches every sidecar in <ns> at its next pod
    # admission, so only a namespace-wide run, which preflights every trusted
    # agent/tool, may change it.
    local runtime_json rendered write="yes"
    runtime_json="$(kubectl -n "${ns}" get configmap "${DG_RUNTIME_CONFIGMAP}" -o json)" \
        || die "instrument: could not read ${ns}/${DG_RUNTIME_CONFIGMAP}, which Rossoctl renders every sidecar config from. Mutating nothing."
    adopt_namespace_gate "${ns}" "${runtime_json}" instrument
    rendered="$(render_runtime_config "${runtime_json}")" \
        || die "instrument: ${ns}/${DG_RUNTIME_CONFIGMAP} is outside the safe reconciliation envelope. Mutating nothing."
    configmap_is_canonical "${runtime_json}" && write="no"
    if [[ -n "${entity}" && "${write}" == "yes" ]]; then
        die "instrument: ${ns}/${DG_RUNTIME_CONFIGMAP} differs from the canonical lineage pipeline, and writing it reaches every agent/tool in '${ns}'. Run 'dg.sh namespace ${ns} instrument' first. Mutating nothing."
    fi
    # The API server refuses a ConfigMap past 1 MiB of data. A gate's fail-mode slices carry a row per
    # source and destination, so a large document can render past it: refused here, before any roll.
    if [[ "${write}" == "yes" ]]; then
        local size
        size="$(configmap_data_bytes "${rendered}")"
        (( size <= DG_CONFIGMAP_MAX_BYTES )) \
            || die "instrument: the rendered ${ns}/${DG_RUNTIME_CONFIGMAP} holds ${size} bytes of data, past the ${DG_CONFIGMAP_MAX_BYTES} a ConfigMap takes${DG_GATE_FAIL_MODE:+ (the fail-mode document renders a row per source and destination; fewer rows fit)}. Mutating nothing."
    fi
    agentruntimes_allow_lineage "${ns}" "${names}" "${write}"

    # All checks and shim builds finish before the first workload mutation.
    # The trusted-label check here remains defense in depth.
    local plan_file name app shim
    plan_file="$(mktemp)"
    preflight_trusted_proxies "${ns}" "${names}" "${plan_file}"

    # TODO(tls-bridge-ca): the gate turns the sidecar's TLS bridge on (gate_config.py
    # TLS_BRIDGE_BLOCK), and a pod admitted with it blocks at start until Secret
    # <workload>-tls-bridge-ca (tls.crt, tls.key, ca.crt) exists in <ns>: the webhook mounts
    # it into the sidecar at /etc/authbridge/tls-bridge-ca and its ca.crt into the agent
    # containers (SSL_CERT_FILE, REQUESTS_CA_BUNDLE...). How dg.sh provides it is undecided:
    #   (a) set spec.tlsBridgeMode: enabled on each workload's AgentRuntime, which the
    #       operator reconciles into the Secret through cert-manager; or
    #   (b) create the Secret here.
    # Either belongs here, under [[ -n "${DG_GATE_MODE}" ]], for each name in
    # ${plan_file}: after every preflight (its own check, that the Secret or the
    # AgentRuntime can be written, goes in preflight_trusted_proxies), before the first
    # roll below and before the ConfigMap write, so no pod is admitted with the bridge
    # and no CA. Until then the Secret must exist beforehand.

    # Rossoctl may roll every workload in <ns> when the namespace ConfigMap
    # changes, so every application propagates trace context before it does.
    while IFS=$'\t' read -r name app shim; do
        [[ -n "${name}" ]] || continue
        roll_onto_shim "${ns}" "${name}" "${app}" "${shim}"
    done < "${plan_file}"
    # replace carries the read's resourceVersion: a write by anyone else since
    # then fails it instead of being reverted.
    if [[ "${write}" == "yes" ]]; then
        err ">> instrument: writing the lineage pipeline into ${ns}/${DG_RUNTIME_CONFIGMAP}"
        printf '%s' "${rendered}" | kubectl replace -f - \
            || die "instrument: failed to write ${ns}/${DG_RUNTIME_CONFIGMAP} (changed since it was read? re-run); applications are on the shim, no workload was rolled onto lineage"
    fi
    while IFS=$'\t' read -r name app shim; do
        [[ -n "${name}" ]] || continue
        roll_onto_namespace_lineage "${ns}" "${name}" "${rendered}"
    done < "${plan_file}"
    rm -f "${plan_file}"

    err ">> instrument: done for trusted proxy namespace '${ns}'."
}

# ---------------------------------------------------------------------------
# The Sentry gate: instrument --enforce|--observe (#342). instrument renders the
# verdict URL, the shared secret, the pass list, the wait and the fallback (when given) and the
# rows and per-source slices of the namespace's fail-mode document (dg-fail-mode, when
# present) into the gate's entry of authbridge-runtime-config, after lineage-telemetry,
# beside lineage's capture_io on and export_delay_ms 10.
# ---------------------------------------------------------------------------

DG_VERDICT_URL_OVERRIDE="${DG_VERDICT_URL:-}"
DG_VERDICT_URL="${DG_VERDICT_URL:-http://data-governance-verdict.${DG_NAMESPACE}.svc:8080/enforce/v1}"
GATE_CONFIG_TOOL="${SCRIPT_DIR}/gate_config.py"
FAIL_MODE_TOOL="${SCRIPT_DIR}/fail_mode.py"
# The fail-mode document, a human's, in the app namespace: key `table`, kept verbatim.
DG_FAIL_MODE_CONFIGMAP="dg-fail-mode"
# The config keys instrument writes into the gate's entry; an image whose gate
# lacks one would refuse the whole config.
DG_GATE_KEYS="verdict_url verdict_secret pass_hosts fallback fail_mode sources fail_mode_revision"
# enforce | observe while instrument runs with a gate; empty otherwise.
DG_GATE_MODE=""
DG_GATE_SPEC_FILE=""
DG_GATE_PASS_HOSTS=()
# deny | allow when --fallback is given or the namespace's gate carries one;
# empty: no fallback key is written and the gate's own default (deny) holds.
DG_GATE_FALLBACK=""
DG_GATE_ALLOW_OPEN_DEFAULT=0
# The verdicts the gate refuses, space-separated, when --written-policy is given or the
# namespace's gate carries a deny_on; empty: no deny_on key and the gate's default [block].
DG_GATE_DENY_ON=""
DG_WRITTEN_POLICY_DENY_ON="block mask redact require_approval escalate"
# 1..3000 when --wait-ms is given or the namespace's gate carries one; empty: no
# wait_ms key is written and the gate's own default (2000) holds.
DG_GATE_WAIT_MS=""
# The gate's fail_mode rows and sources slices as JSON ({"fail_mode": [...], "sources"?: {...}}),
# rendered from dg-fail-mode; empty when it does not exist.
DG_GATE_FAIL_MODE=""
# The revision of the dg-fail-mode document (fail_mode.py revision: the sha256 of its bytes),
# rendered as the gate's fail_mode_revision; empty when there is no document.
DG_GATE_FAIL_MODE_REVISION=""

# verdict_secret_value: the verdict service's bearer from its Secret; a loud die
# when it cannot be read. Never printed by dg.sh.
verdict_secret_value() {
    local out
    out="$(kubectl -n "${DG_NAMESPACE}" get secret "${DG_VERDICT_SECRET}" -o 'jsonpath={.data.secret}')" \
        || die "could not read Secret ${DG_NAMESPACE}/${DG_VERDICT_SECRET}, the verdict service's bearer (dg.sh component install creates it)"
    # Stripped as the verdict service strips it: a hand-made Secret's trailing newline would
    # otherwise reach the gate, which refuses a secret with whitespace.
    printf '%s' "${out}" | python3 -c 'import base64, sys; sys.stdout.write(base64.b64decode(sys.stdin.read().strip()).decode().strip())'
}

# build_gate_spec: read the secret and write the gate's spec (verdict URL,
# secret, wait and fallback when set, fail_mode rows and sources slices when any, the document's
# revision when there is a document, pass list) to DG_GATE_SPEC_FILE. Refuses an empty
# secret before anything is written.
build_gate_spec() {
    local secret
    secret="$(verdict_secret_value)"
    [[ -n "${secret}" ]] || die "instrument --${DG_GATE_MODE}: ${DG_NAMESPACE}/${DG_VERDICT_SECRET} is empty. Mutating nothing."
    DG_GATE_SPEC_FILE="$(mktemp)"
    # The spec holds the secret: removed however the run ends.
    trap 'rm -f "${DG_GATE_SPEC_FILE:-}"' EXIT
    # The secret goes on stdin, the rendering as a file: a large one is past the argument limit.
    printf '%s' "${secret}" | DG_GATE_DENY_ON="${DG_GATE_DENY_ON}" python3 -c '
import json, os, sys
url, path, wait_ms, fallback, revision = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[6]
rendered = json.loads(open(sys.argv[5]).read() or "{}")
spec = {"verdict_url": url, "verdict_secret": sys.stdin.read(), "pass_hosts": sys.argv[7:]}
if wait_ms:
    spec["wait_ms"] = int(wait_ms)
if fallback:
    spec["fallback"] = fallback
deny_on = os.environ.get("DG_GATE_DENY_ON", "").split()
if deny_on:
    spec["deny_on"] = deny_on
for key in ("fail_mode", "sources"):
    if rendered.get(key):
        spec[key] = rendered[key]
if revision:
    spec["fail_mode_revision"] = revision
open(path, "w").write(json.dumps(spec))
' "${DG_VERDICT_URL}" "${DG_GATE_SPEC_FILE}" "${DG_GATE_WAIT_MS}" "${DG_GATE_FALLBACK}" <(printf '%s' "${DG_GATE_FAIL_MODE}") "${DG_GATE_FAIL_MODE_REVISION}" "${DG_GATE_PASS_HOSTS[@]+"${DG_GATE_PASS_HOSTS[@]}"}"
    err ">> instrument --${DG_GATE_MODE}: verdict_url ${DG_VERDICT_URL}"
}

render_gated_runtime_config() {
    local cm_json="$1"
    printf '%s' "${cm_json}" \
        | python3 "${KIT_DIR}/reconcile-existing-proxy.py" render --otel-endpoint "${OTEL_ENDPOINT:-${DG_OTEL_ENDPOINT}}" \
        | python3 "${GATE_CONFIG_TOOL}" apply --kit-dir "${KIT_DIR}" --spec "${DG_GATE_SPEC_FILE}" \
            --mode "${DG_GATE_MODE}" --otel-endpoint "${OTEL_ENDPOINT:-${DG_OTEL_ENDPOINT}}"
}

# gated_pipeline_valid <pipeline-body> <expected> <runtime-cm-json>: the live /v1/pipeline is
# the gated one, and the runtime ConfigMap's tls_bridge is the gate's (/v1/pipeline does not
# show the bridge). The ConfigMap carries the secret, so it goes as a file, not an argument.
gated_pipeline_valid() {
    local body="$1" expected="$2" cm_json="$3"
    printf '%s' "${body}" | python3 "${GATE_CONFIG_TOOL}" pipeline-valid --kit-dir "${KIT_DIR}" \
        --spec "${DG_GATE_SPEC_FILE}" --mode "${DG_GATE_MODE}" \
        --otel-endpoint "${OTEL_ENDPOINT:-${DG_OTEL_ENDPOINT}}" --expected "${expected}" \
        --runtime-config <(printf '%s' "${cm_json}") 2>/dev/null
}

# gate_tls_bridge_problems <gate-json>: how the namespace source's tls_bridge differs from the
# gate's (gate_config.py read), joined by "; "; empty when it is the gate's.
gate_tls_bridge_problems() {
    python3 -c 'import json, sys; print("; ".join((json.loads(sys.argv[1]).get("tls_bridge") or {"problems": ["tls_bridge unread"]})["problems"]))' "$1"
}

# proxy_catalog_has_gate <ns> <pod>: the sidecar's catalog has a sentry-gate
# whose config takes every key instrument writes (DG_GATE_KEYS).
proxy_catalog_has_gate() {
    local ns="$1" pod="$2" catalog
    catalog="$(kubectl -n "${ns}" exec "${pod}" -c authbridge-proxy -- \
        wget -qO- http://127.0.0.1:9094/v1/plugins 2>/dev/null)" || return 1
    printf '%s' "${catalog}" | python3 -c '
import json, sys
gate = next((p for p in json.load(sys.stdin).get("plugins") or [] if p.get("name") == "sentry-gate"), None)
fields = {f.get("name") for f in (gate or {}).get("fields") or []}
sys.exit(0 if set(sys.argv[1].split()) <= fields else 1)' "${DG_GATE_KEYS}${DG_GATE_DENY_ON:+ deny_on}"
}

# read_namespace_gate <runtime-json>: the gate entry of the namespace source as
# {"mode", "pass_hosts", "wait_ms", "fallback", "fail_mode_rows", "sources", "fail_mode_revision"}
# (wait_ms, fallback and fail_mode_revision null when absent), {} when it carries none.
read_namespace_gate() {
    printf '%s' "$1" | python3 "${GATE_CONFIG_TOOL}" read --kit-dir "${KIT_DIR}" 2>/dev/null || printf '{}'
}

# gate_pass_hosts <gate-json>: its pass list, one host per line.
gate_pass_hosts() {
    python3 -c 'import json, sys; print("\n".join(json.loads(sys.argv[1])["pass_hosts"]))' "$1" | sed '/^$/d'
}

# gate_wait_ms <gate-json>: its wait_ms, empty when the entry has none.
gate_wait_ms() {
    python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get("wait_ms") or "")' "$1"
}

# gate_deny_on <gate-json>: its deny_on, space-separated, empty when the entry has none.
gate_deny_on() {
    python3 -c 'import json, sys; print(" ".join(json.loads(sys.argv[1]).get("deny_on") or []))' "$1"
}

# gate_fallback <gate-json>: its fallback, empty when the entry has none.
gate_fallback() {
    python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get("fallback") or "")' "$1"
}

# fail_mode_configmap_json <ns>: the dg-fail-mode ConfigMap as JSON, {} when it does
# not exist, a loud die on any other read failure.
fail_mode_configmap_json() {
    local ns="$1" out status=0 errfile msg
    errfile="$(mktemp)"
    out="$(kubectl -n "${ns}" get configmap "${DG_FAIL_MODE_CONFIGMAP}" -o json 2>"${errfile}")" || status=$?
    msg="$(cat "${errfile}")"
    rm -f "${errfile}"
    if [[ "${status}" -eq 0 ]]; then
        printf '%s' "${out}"
    elif [[ "${msg}" == *NotFound* ]]; then
        printf '{}'
    else
        die "could not read ${ns}/${DG_FAIL_MODE_CONFIGMAP}: ${msg}"
    fi
}

# fail_mode_table <configmap-json>: the document (key `table`) on stdout, verbatim, as
# the UTF-8 bytes `set` read from the file; exit 1 when the ConfigMap has no such key.
fail_mode_table() {
    printf '%s' "$1" | python3 -c '
import json, sys
table = (json.load(sys.stdin).get("data") or {}).get("table")
if table is None:
    sys.exit(sys.argv[1] + ": no table key")
sys.stdout.buffer.write(table.encode("utf-8"))' "${DG_FAIL_MODE_CONFIGMAP}"
}

# load_fail_mode_rows <ns>: DG_GATE_FAIL_MODE = the gate's rows and slices rendered from
# dg-fail-mode and DG_GATE_FAIL_MODE_REVISION = its revision, both empty when it does not
# exist. Returns 1, the problems on stderr, when the document is not valid.
load_fail_mode_rows() {
    local ns="$1" cm
    DG_GATE_FAIL_MODE=""
    DG_GATE_FAIL_MODE_REVISION=""
    cm="$(fail_mode_configmap_json "${ns}")" || exit 1
    [[ "${cm}" != "{}" ]] || return 0
    DG_GATE_FAIL_MODE="$(fail_mode_table "${cm}" | python3 "${FAIL_MODE_TOOL}" render)" || return 1
    DG_GATE_FAIL_MODE_REVISION="$(fail_mode_table "${cm}" | python3 "${FAIL_MODE_TOOL}" revision -)" || return 1
}

# The most data a ConfigMap holds; the API server refuses more.
DG_CONFIGMAP_MAX_BYTES=1048576

# configmap_data_bytes <configmap-json>: the bytes of its data values, the sum the API server caps.
configmap_data_bytes() {
    printf '%s' "$1" | python3 -c 'import json, sys; print(sum(len(v.encode()) for v in (json.load(sys.stdin).get("data") or {}).values()))'
}

# fail_mode_count <rendered-json> fail_mode|sources: how many fail_mode rows, or sources slices.
# The rendering goes on stdin: a large one is past the argument limit.
fail_mode_count() {
    printf '%s' "$1" | python3 -c 'import json, sys; print(len(json.loads(sys.stdin.read() or "{}").get(sys.argv[1]) or ()))' "$2"
}

# fail_mode_rows_allow <rendered-json>: whether any fallback the document sets is allow: a
# fail_mode row's, a slice's default or a slice row's. The document goes on stdin (a large
# one is past the argument limit), and a check that cannot run dies: it must never read as
# "no allow row".
fail_mode_rows_allow() {
    local status=0
    printf '%s' "$1" | python3 -c '
import json, sys
rendered = json.loads(sys.stdin.read() or "{}")
settings = list(rendered.get("fail_mode") or [])
for slice_ in (rendered.get("sources") or {}).values():
    settings += [slice_, *(slice_.get("fail_mode") or [])]
sys.exit(0 if any(s.get("fallback") == "allow" for s in settings) else 1)' || status=$?
    [[ "${status}" -le 1 ]] || die "instrument --${DG_GATE_MODE}: could not check the fail-mode document for allow rows (exit ${status}). Mutating nothing."
    return "${status}"
}

# adopt_namespace_gate <ns> <runtime-json> <instrument|status>: a run without
# --enforce|--observe on a namespace whose source carries the gate. instrument refuses:
# the lineage reconciler appends lineage after every entry it does not manage, so a
# plain run would put the gate before lineage, with capture off. status reads the
# gate's mode, pass list, wait, fallback, fail_mode row count, sources count and revision (its first 12
# characters), prints them, and checks the
# source against the gated render in that mode with that pass list, wait and fallback, and the
# rows of the namespace's dg-fail-mode (so a document set but not yet instrumented shows
# as a drifted source).
adopt_namespace_gate() {
    local ns="$1" runtime_json="$2" verb="$3" gate mode
    [[ -z "${DG_GATE_MODE}" ]] || return 0
    gate="$(read_namespace_gate "${runtime_json}")"
    [[ "${gate}" != "{}" ]] || return 0
    mode="$(python3 -c 'import json, sys; print(json.loads(sys.argv[1])["mode"])' "${gate}")"
    if [[ "${verb}" == "instrument" ]]; then
        die "instrument: ${ns}/${DG_RUNTIME_CONFIGMAP} carries the Sentry gate (${mode}); run 'dg.sh namespace ${ns} instrument --${mode}', which keeps lineage before the gate and the gate's pass list. Mutating nothing."
    fi
    DG_GATE_MODE="${mode}"
    mapfile -t DG_GATE_PASS_HOSTS < <(gate_pass_hosts "${gate}")
    DG_GATE_WAIT_MS="$(gate_wait_ms "${gate}")"
    DG_GATE_FALLBACK="$(gate_fallback "${gate}")"
    DG_GATE_DENY_ON="$(gate_deny_on "${gate}")"
    printf 'namespace %s: sentry-gate mode=%s pass_hosts=%s wait_ms=%s fallback=%s fail_mode_rows=%s sources=%s revision=%s\n' "${ns}" "${mode}" \
        "$(IFS=,; printf '%s' "${DG_GATE_PASS_HOSTS[*]:-(none)}")" "${DG_GATE_WAIT_MS:-2000}" "${DG_GATE_FALLBACK:-deny}" \
        "$(python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get("fail_mode_rows", 0))' "${gate}")" \
        "$(python3 -c 'import json, sys; print(json.loads(sys.argv[1]).get("sources", 0))' "${gate}")" \
        "$(python3 -c 'import json, sys; print((json.loads(sys.argv[1]).get("fail_mode_revision") or "none")[:12])' "${gate}")"
    load_fail_mode_rows "${ns}" || return 1
    ( build_gate_spec ) >/dev/null 2>&1 || { err "status: the verdict Secret ${DG_NAMESPACE}/${DG_VERDICT_SECRET} cannot be read"; return 1; }
    build_gate_spec 2>/dev/null
}

# keep_namespace_gate_settings <ns>: --enforce|--observe without --pass-host keeps the pass
# list the namespace's gate already carries, without --wait-ms its wait and without
# --fallback its fallback, so re-running the command status advises changes none of them;
# --pass-host, --wait-ms or --fallback given replaces it.
keep_namespace_gate_settings() {
    local ns="$1" runtime gate
    [[ ${#DG_GATE_PASS_HOSTS[@]} -eq 0 || -z "${DG_GATE_WAIT_MS}" || -z "${DG_GATE_FALLBACK}" || -z "${DG_GATE_DENY_ON}" ]] || return 0
    runtime="$(kubectl -n "${ns}" get configmap "${DG_RUNTIME_CONFIGMAP}" -o json 2>/dev/null)" || return 0
    gate="$(read_namespace_gate "${runtime}")"
    [[ "${gate}" != "{}" ]] || return 0
    if [[ ${#DG_GATE_PASS_HOSTS[@]} -eq 0 ]]; then
        mapfile -t DG_GATE_PASS_HOSTS < <(gate_pass_hosts "${gate}")
        err ">> instrument --${DG_GATE_MODE}: pass list kept from the namespace's gate: ${DG_GATE_PASS_HOSTS[*]:-(none)} (--pass-host replaces it)"
    fi
    if [[ -z "${DG_GATE_WAIT_MS}" ]]; then
        DG_GATE_WAIT_MS="$(gate_wait_ms "${gate}")"
        [[ -z "${DG_GATE_WAIT_MS}" ]] \
            || err ">> instrument --${DG_GATE_MODE}: wait_ms kept from the namespace's gate: ${DG_GATE_WAIT_MS} (--wait-ms replaces it)"
    fi
    if [[ -z "${DG_GATE_DENY_ON}" ]]; then
        DG_GATE_DENY_ON="$(gate_deny_on "${gate}")"
        [[ -z "${DG_GATE_DENY_ON}" ]] \
            || err ">> instrument --${DG_GATE_MODE}: deny_on kept from the namespace's gate: ${DG_GATE_DENY_ON}"
    fi
    if [[ -z "${DG_GATE_FALLBACK}" ]]; then
        DG_GATE_FALLBACK="$(gate_fallback "${gate}")"
        [[ -z "${DG_GATE_FALLBACK}" ]] \
            || err ">> instrument --${DG_GATE_MODE}: fallback kept from the namespace's gate: ${DG_GATE_FALLBACK} (--fallback replaces it)"
    fi
}

# namespace_fail_mode <ns> set <file>|show|validate <file>: the namespace's
# fail-mode document. validate reads only the file; set validates it and
# writes it verbatim as key `table` of ConfigMap dg-fail-mode; show prints that document.
# set and show print its revision (fail_mode.py revision) on stderr, the one instrument
# gives the gates.
namespace_fail_mode() {
    local ns="$1" action="${2:-}" file="${3:-}"
    [[ $# -le 3 ]] || usage_error "fail-mode: unknown argument '$4'"
    command -v python3 >/dev/null 2>&1 || die "'python3' is required for fail-mode; install it"
    case "${action}" in
        validate)
            [[ -n "${file}" ]] || usage_error "fail-mode validate: a <file> is required"
            python3 "${FAIL_MODE_TOOL}" validate "${file}" \
                || die "fail-mode validate: '${file}' is not a valid fail-mode document (above)"
            ;;
        set)
            [[ -n "${file}" ]] || usage_error "fail-mode set: a <file> is required"
            python3 "${FAIL_MODE_TOOL}" validate "${file}" >/dev/null \
                || die "fail-mode set: '${file}' is not a valid fail-mode document (above); ${ns}/${DG_FAIL_MODE_CONFIGMAP} is unchanged"
            require_kubectl
            python3 -c '
import json, sys
ns, name, path = sys.argv[1:4]
table = open(path, encoding="utf-8", newline="").read()
print(json.dumps({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": name, "namespace": ns},
                  "data": {"table": table}}))' "${ns}" "${DG_FAIL_MODE_CONFIGMAP}" "${file}" \
                | kubectl apply -f - >/dev/null \
                || die "fail-mode set: failed to write ${ns}/${DG_FAIL_MODE_CONFIGMAP}"
            err ">> fail-mode set: ${ns}/${DG_FAIL_MODE_CONFIGMAP} written, revision $(python3 "${FAIL_MODE_TOOL}" revision "${file}"); the gates take it at the next 'dg.sh namespace ${ns} instrument' with the namespace's own --enforce or --observe, which rolls the pods"
            ;;
        show)
            [[ -z "${file}" ]] || usage_error "fail-mode show: takes no argument"
            require_kubectl
            local cm
            cm="$(fail_mode_configmap_json "${ns}")" || exit 1
            if [[ "${cm}" == "{}" ]]; then
                err "fail-mode show: ${ns} has no ${DG_FAIL_MODE_CONFIGMAP}; the gate's wait and fallback hold for every destination"
                return 0
            fi
            fail_mode_table "${cm}" || die "fail-mode show: ${ns}/${DG_FAIL_MODE_CONFIGMAP} holds no document"
            err "fail-mode show: revision $(fail_mode_table "${cm}" | python3 "${FAIL_MODE_TOOL}" revision -)"
            ;;
        *)
            usage_error "fail-mode: give set <file>, show or validate <file>"
            ;;
    esac
}

# --- namespace <ns> gate-report [--since <time>] ---------------------------

GATE_REPORT_TOOL="${SCRIPT_DIR}/gate_report.py"

# namespace_gate_report <ns> [<since>]: what the namespace's gates did with the requests
# that got no verdict, per source workload and destination, read from each sidecar's
# session API (gate_report.py). Read-only. A sidecar keeps its records in its process,
# so a roll empties them: read a window before the roll that ends it.
namespace_gate_report() {
    local ns="$1" since="${2:-}"
    require_kubectl
    command -v python3 >/dev/null 2>&1 || die "'python3' is required for gate-report; install it"
    require_pyyaml gate-report
    local names runtime_json gate targets name pod_json pods pod status=0
    names="$(enumerate_entities "${ns}" status)"
    runtime_json="$(kubectl -n "${ns}" get configmap "${DG_RUNTIME_CONFIGMAP}" -o json)" \
        || die "gate-report: could not read ${ns}/${DG_RUNTIME_CONFIGMAP}"
    gate="$(read_namespace_gate "${runtime_json}")"
    [[ "${gate}" != "{}" ]] \
        || die "gate-report: '${ns}' runs no Sentry gate; 'dg.sh namespace ${ns} instrument --observe' (or --enforce) puts it in"
    targets="$(mktemp)"
    # Every Running pod of a workload, not one: each replica's sidecar keeps its own records.
    while IFS= read -r name; do
        [[ -n "${name}" ]] || continue
        pods=""
        if pod_json="$(get_pod_json_soft "${ns}" "${name}")"; then
            pods="$(printf '%s' "${pod_json}" | python3 -c '
import json, sys
for item in json.load(sys.stdin).get("items") or []:
    print(item.get("metadata", {}).get("name", ""))
')"
        fi
        if [[ -z "${pods}" ]]; then
            printf '%s\t\n' "${name}" >> "${targets}"
            continue
        fi
        while IFS= read -r pod; do
            if [[ -n "${pod}" ]]; then printf '%s\t%s\n' "${name}" "${pod}" >> "${targets}"; fi
        done <<< "${pods}"
    done <<< "${names}"
    python3 "${GATE_REPORT_TOOL}" --namespace "${ns}" --targets "${targets}" --gate "${gate}" \
        ${since:+--since "${since}"} || status=$?
    rm -f "${targets}"
    [[ "${status}" -eq 0 ]] || die "gate-report: failed (above)"
}

# --- namespace <ns> [instrument|status] [<entity>] -------------------------

cmd_namespace() {
    local ns="${1:-}"
    [[ -n "${ns}" ]] || usage_error "namespace: a <ns> argument is required"
    local action="${2:-status}"
    local entity="${3:-}"

    case "${action}" in
        instrument)
            shift 2
            entity=""
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --enforce|--observe)
                        [[ -z "${DG_GATE_MODE}" ]] || usage_error "instrument: give one of --enforce, --observe"
                        DG_GATE_MODE="${1#--}" ;;
                    --pass-host)
                        [[ $# -ge 2 && -n "$2" ]] || usage_error "instrument: --pass-host needs a host glob"
                        # A glob the gate refuses would make every sidecar refuse its config.
                        local pass_problem
                        pass_problem="$(python3 "${GATE_CONFIG_TOOL}" pass-host-problem -- "$2")" \
                            || usage_error "instrument: --pass-host '$2' is a glob the gate refuses: ${pass_problem}"
                        DG_GATE_PASS_HOSTS+=("$2"); shift ;;
                    --wait-ms)
                        [[ $# -ge 2 && "$2" =~ ^[1-9][0-9]{0,3}$ && "$2" -le 3000 ]] \
                            || usage_error "instrument: --wait-ms takes a whole number of milliseconds, 1..3000"
                        DG_GATE_WAIT_MS="$2"; shift ;;
                    --fallback)
                        [[ $# -ge 2 && ( "$2" == "deny" || "$2" == "allow" ) ]] \
                            || usage_error "instrument: --fallback takes deny or allow"
                        DG_GATE_FALLBACK="$2"; shift ;;
                    --allow-open-default) DG_GATE_ALLOW_OPEN_DEFAULT=1 ;;
                    --written-policy) DG_GATE_DENY_ON="${DG_WRITTEN_POLICY_DENY_ON}" ;;
                    --*) usage_error "instrument: unknown option '$1'" ;;
                    *) [[ -z "${entity}" ]] || usage_error "instrument: one <entity> at most"; entity="$1" ;;
                esac
                shift
            done
            if [[ -z "${DG_GATE_MODE}" && ( ${#DG_GATE_PASS_HOSTS[@]} -gt 0 || -n "${DG_GATE_WAIT_MS}" \
                    || -n "${DG_GATE_FALLBACK}" || "${DG_GATE_ALLOW_OPEN_DEFAULT}" == "1" || -n "${DG_GATE_DENY_ON}" ) ]]; then
                usage_error "instrument: --pass-host, --wait-ms, --fallback, --allow-open-default and --written-policy apply to --enforce and --observe only"
            fi
            if [[ "${DG_GATE_FALLBACK}" == "allow" && "${DG_GATE_ALLOW_OPEN_DEFAULT}" != "1" ]]; then
                die "instrument --${DG_GATE_MODE}: --fallback allow lets every request the pass list does not name leave unjudged while the verdict service is slow or down; pass --allow-open-default to accept that. Mutating nothing."
            fi
            namespace_instrument "${ns}" "${entity}"
            ;;
        fail-mode)
            namespace_fail_mode "${ns}" "${@:3}"
            ;;
        gate-report)
            shift 2
            local since=""
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --since)
                        [[ $# -ge 2 && -n "$2" ]] \
                            || usage_error "gate-report: --since takes a time (RFC 3339 UTC, or 90m, 1h, 30s back from now)"
                        since="$2"; shift ;;
                    *) usage_error "gate-report: unknown argument '$1'" ;;
                esac
                shift
            done
            namespace_gate_report "${ns}" "${since}"
            ;;
        status)
            namespace_status "${ns}" "${entity}"
            ;;
        *)
            usage_error "unknown namespace action: '${action}'"
            ;;
    esac
}

# ---------------------------------------------------------------------------
# Global-option + command dispatch
# ---------------------------------------------------------------------------

main() {
    local -a positional=()

    # Component selection flags work before or after the verb. Workload
    # namespace remains the positional argument to `namespace <ns>`.
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -h|--help) usage; exit 0 ;;
            --namespace)
                [[ $# -ge 2 ]] || usage_error "--namespace needs a namespace"
                DG_NAMESPACE="$2"; shift 2 ;;
            --ui-port)
                [[ $# -ge 2 ]] || usage_error "--ui-port needs a port"
                [[ "$2" =~ ^[0-9]{1,5}$ && $((10#$2)) -ge 1 && $((10#$2)) -le 65535 ]] \
                    || usage_error "--ui-port must be an integer in 1..65535"
                DG_UI_PORT="$2"; export DG_UI_PORT; shift 2 ;;
            --for-rossoctl) DG_FOR_ROSSOCTL=1; shift ;;
            --context)
                [[ $# -ge 2 && -n "$2" ]] || usage_error "--context needs a Kubernetes context"
                DG_KUBE_CONTEXT="$2"; export DG_KUBE_CONTEXT; shift 2 ;;
            --bind-address|--otlp-grpc-port|--otlp-http-port|--ui-access|--telemetry-namespace|--storage-class|--storage-size|--image-repo|--image-tag|--config|--kind-cluster|--container-tool|--timeout|--collector-namespace|--collector-configmap|--collector-deployment|--gateway-namespace|--gateway-name|--ui-hostname)
                [[ $# -ge 2 ]] || usage_error "$1 needs a value"
                DG_COMPONENT_OPTIONS+=("$1" "$2"); shift 2 ;;
            --push|--adopt-existing)
                DG_COMPONENT_OPTIONS+=("$1"); shift ;;
            --*)
                [[ ${#positional[@]} -gt 0 ]] || usage_error "unknown option: '$1'"
                positional+=("$1"); shift ;;
            *) positional+=("$1"); shift ;;
        esac
    done
    [[ ${#DG_NAMESPACE} -le 63 && "$DG_NAMESPACE" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?$ ]] \
        || usage_error "--namespace must be a Kubernetes DNS label (1..63 lowercase letters, digits or hyphens)"
    export DG_NAMESPACE DG_FOR_ROSSOCTL
    if [[ -n "${DG_KUBE_CONTEXT:-}" ]]; then
        kubectl() { command kubectl --context "${DG_KUBE_CONTEXT}" "$@"; }
    fi
    if [[ "${DG_NAMESPACE}" != data-governance ]]; then
        DG_TEE_PIPELINE="traces/data_governance-${DG_NAMESPACE}"
    fi
    DG_OTEL_ENDPOINT="otel-collector.${DG_COLLECTOR_NAMESPACE}.svc.cluster.local:4317"
    DG_VERDICT_URL="${DG_VERDICT_URL_OVERRIDE:-http://data-governance-verdict.${DG_NAMESPACE}.svc:8080/enforce/v1}"

    # No verb → component status.
    if [[ ${#positional[@]} -eq 0 ]]; then
        cmd_component status
        return
    fi

    local verb="${positional[0]}"
    if [[ "${verb}" != component && ${#DG_COMPONENT_OPTIONS[@]} -gt 0 ]]; then
        usage_error "image/access/storage options apply to component lifecycle only"
    fi
    local -a rest=("${positional[@]:1}")

    case "${verb}" in
        component)
            cmd_component "${rest[@]+"${rest[@]}"}"
            ;;
        namespaces)
            cmd_namespaces "${rest[@]+"${rest[@]}"}"
            ;;
        namespace)
            cmd_namespace "${rest[@]+"${rest[@]}"}"
            ;;
        *)
            usage_error "unknown command: '${verb}'"
            ;;
    esac
}

main "$@"
