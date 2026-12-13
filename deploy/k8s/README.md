# Deploy Data Governance

`deploy/dg.sh` installs complete standalone DG by default on a selected Kubernetes
context. It handles the collector, compiled OPA policy/catalog, credentials,
storage, receiver, UI, all processors and the authenticated verdict service.
Rossoctl is optional and selected with `--for-rossoctl`.

## Install on an existing cluster

```sh
./deploy/dg.sh component install
./deploy/dg.sh component install --namespace dg-experiment --ui-port 8081
./deploy/dg.sh component status --namespace dg-experiment
./deploy/dg.sh component reinstall --namespace dg-experiment --no-build
./deploy/dg.sh component uninstall --namespace dg-experiment --keep-data
```

The defaults are namespace `data-governance` and local UI access port `8080`.
`--namespace`, `--ui-port`, `--context` and `--for-rossoctl` work before or after
the command; lifecycle build/data flags follow the action. No standalone flag is
needed. See [CLI reference](../../docs/cli.md) for all options and flag placement.

Host prerequisites: Kubernetes access with `kubectl`; `uv` for the isolated
Python 3.11 installer; a usable container runtime for builds/kind loading; registry
and Git LFS credentials/access where required; and a usable storage provisioner.
The installer reports missing or failed prerequisites and required components
with a nonzero exit. It never treats a partial deployment as installed.

On reinstall, the installer waits for the existing interactions pods to stop
before starting the receiver's migration. It applies the desired interactions
Deployment after the receiver is ready. If migration fails, rerun the install
to finish the migration and restore interactions processing. The receiver can
continue to retain telemetry for the worker to process on restart.

For a manual or raw-manifest upgrade through `0045_native_stream_reseed`, stop
all interactions workers that supply explicit native sequences and wait for
their processes to exit before running any new migration init container or the
migration CLI. Start the replacement workers after migration succeeds. The
reseed keeps future allocations above stored rows and persisted processor
cursors. If an earlier overlapping rollout already skipped records, replay the
affected consumer from a known cursor before the overlap. A replay can deliver
records the consumer already saw.

An existing Python >=3.11 with `deploy/requirements-installer.txt` can be selected
using `DG_INSTALLER_PYTHON`. Application builds need `uv`, Git LFS model weights
and access to image registries and the tokenizer source. The installer uses the
canonical compiler with its own dependencies and does not repair a shared venv.

On rootless Podman, Linux user key quota must accommodate all the host's
containers. An exhausted quota produces `unable to join session keyring: ...
disk quota exceeded` during pod sandbox creation. Inspect `/proc/key-users` and
the host's `kernel/keys/maxkeys` / `maxbytes` settings; quota sizing is a host
administrator prerequisite. The installer fails required rollouts and includes
their events in its diagnostics.

## Optional private kind target

```sh
./deploy/create-kind.sh --name dg --kubeconfig .dg/kubeconfig --container-tool podman
KUBECONFIG="$PWD/.dg/kubeconfig" ./deploy/dg.sh component install --context kind-dg --container-tool podman
```

The helper creates or reuses the named cluster with a private kubeconfig.
The default node is `kindest/node:v1.35.8`, tested with kind v0.33.0. Too-old
system kind is replaced only for this workflow by a checksum-verified user-cache
binary; the system binary remains unchanged. `DG_KIND_BIN` and `DG_TOOL_CACHE`
select explicit tooling/cache locations. `--node-image` and `--config` configure
cluster creation. Component installation never creates a cluster implicitly.

The selected kind context, API server, named cluster and Docker/Podman provider
must agree before builds begin. Docker compatibility shims are recognized.
Support/application images are loaded individually and host config IDs are checked
against every node's CRI IDs. With Podman 5.8.2, `podman save --format docker-archive`
with multiple references writes one image with all the supplied tags unless
`--multi-image-archive` is selected. Kind v0.33.0's combined `load docker-image`
reproduced this behavior: both tags referred to PostgreSQL despite a successful
exit. An explicit multi-image archive imported correctly, as did individual
imports. The installer uses individual imports and verifies each identity.

## Non-kind registry and resource configuration

```sh
./deploy/dg.sh component install --context staging --no-build --image-repo registry.example/team/dg --image-tag v1
./deploy/dg.sh component install --context staging --push --image-repo registry.example/team/dg
```

Non-kind contexts use Kubernetes registry pulls, require no kind binary and run
no kind imports. Registry credentials on the build host and Kubernetes image pull
Secrets remain operator responsibilities. `--config` accepts a YAML document:

```yaml
images:
  receiver: registry.example/team/dg/receiver:v1
  ui: registry.example/team/dg/ui:v1
  classification: registry.example/team/dg/classification:v1
  postgres: docker.io/library/postgres:16-alpine
  opa: docker.io/openpolicyagent/opa:1.19.0
  collector: ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector:0.123.0
imagePullSecrets: [registry-credentials]
resources:
  data-governance-classification:
    requests: {cpu: 400m, memory: 1Gi}
    limits: {cpu: 2, memory: 3Gi}
replicas:
  data-governance-receiver: 2
  data-governance-verdict: 2
```

Each resources entry replaces the main container's requests/limits. Singleton
cursor processors must retain one replica. Use `--storage-class` and
`--storage-size` (default: cluster's single default class, `10Gi`) for a new
Postgres claim. Empty storage class selects preprovisioned storage. Existing claim
templates are immutable; PVC expansion, backups and production sizing are
operator storage operations.
After `--keep-data`, reinstall must match the retained PVC's actual class and
size. Operator-managed expansion or migration must complete before requesting
the changed storage configuration.
Kubernetes-equivalent quantities, such as `10240Mi` and `10Gi`, are accepted
without changing the claim's capacity.

The default standalone manifests request 2.3 CPU cores and 5760 MiB memory across
15 pods, plus a 10Gi Postgres PVC. Leave additional capacity for Kubernetes,
rollout overlap, image builds and runtime memory above the requests. These totals
are scheduling requests, not a measured peak or production sizing recommendation;
adjust the resource configuration for the target host and workload.

## Installed topology and readiness

The shipped manifests are rendered into the selected namespace with installation
ownership labels. The static Gateway resources are included only for Rossoctl.
Postgres and verdict Secrets are generated once and preserved on reinstall.
OPA's ConfigMap is compiled from
`data_governance/risk/rules/_policy_data/rules_source.json`, with Rego and catalog
from the same source document. Postgres/PVC readiness precedes the receiver's
migration init gate (ADR-0002); every Deployment, including collector and OPA,
must become ready. The installer verifies the exact loaded policy, a decision
endpoint response and the real UI access URL before success.

The shared receiver/UI image stays torch-free. The classifier/verdict image has
CPU torch selected through the explicit repository index, real Git LFS weights,
tokenizer cache and classification config baked together (ADR-0022/0023).
`build-and-load.sh` is the image-only helper; normal deployment uses `dg.sh`,
which also performs prerequisites, policy/configuration and readiness. Direct
`kubectl apply -f deploy/k8s/` applies the legacy platform templates and bypasses
those lifecycle checks; use the installer for the supported deployment flow.

The `dg-installation` ConfigMap records mode, namespace, endpoints, resources and
storage settings. Reruns converge without rotating credentials or duplicating
collector pipelines. Status is read-only and fails for incomplete readiness,
missing required resources/policy, or unavailable UI access. An unrecorded legacy
install needs explicit `--adopt-existing`; choose its intended topology, and
preserve the original credentials when adopting its PVC.

Uninstall stops only owned local forwards and deletes inventory-owned resources.
It preserves the namespace, unrelated objects and shared platform services.
`--keep-data` retains the PVC, Postgres/verdict credentials and a retained-data
record; the next install restores consumers against the same database. A selected
mode that disagrees with the record fails before changing or deleting resources.
[ADR-0036](../../docs/adr/0036-standalone-component-ownership.md) records the ownership decision.
Retained status and reinstall verify that the PVC and credentials still exist
and are usable. To relocate shared collector/Gateway integration, detach it with
`component uninstall --for-rossoctl --keep-data` using the original targets,
then reinstall with the new target options.

## UI, telemetry and access policies

Standalone starts owned local forwards and reports:

- UI: `http://127.0.0.1:8080/`.
- Collector gRPC: `127.0.0.1:4317`.
- Collector HTTP: `http://127.0.0.1:4318/v1/traces`.
- In-cluster collector: `dg-otel-collector.<namespace>.svc.cluster.local:4317` or `:4318`.

`--ui-port` selects the actual access port, while the Service/application remain
on 8080. `--bind-address`, `--otlp-grpc-port` and `--otlp-http-port` configure
local access. Active listener collisions fail before mutation. Forward logs and
process ownership are in `DG_STATE_DIR` (default `~/.local/state/data-governance`).
After a host reboot or stopped forward, rerun install to restore local access.
SSH tunnels/reverse proxies are optional host arrangements; kind host mappings
are unnecessary for this access method.

Workloads in the component namespace are admitted to the collector and bearer
authenticated verdict endpoint. Add external workload namespaces with repeatable
`--telemetry-namespace <ns>`. Receiver ingress admits the DG collector by
namespace and pod selector. Postgres admits the component namespace, OPA admits
only leg-ready, and UI/API access uses local forwarding. Use a NetworkPolicy
enforcing CNI; tested kindnet enforces the rules without an extra CNI.

Ordinary OTLP spans give raw trace visibility. The
[wire contract](../../docs/sidecar-wire-contract.md) describes the capture/lineage
attributes needed for interactions, payload classification, lineage and risk.
A SDK/exporter or local Cortex capture sends those attributes; DG installation
does not install the workload or enable its capture plugin.

## Explicit Rossoctl compatibility

```sh
./deploy/dg.sh component install --for-rossoctl
./deploy/dg.sh component install --for-rossoctl --namespace dg-platform --ui-port 8081
./deploy/dg.sh component status --for-rossoctl --namespace dg-platform
./deploy/dg.sh component uninstall --for-rossoctl --namespace dg-platform
```

This installs DG into an existing Rossoctl environment and preserves its shared
OTLP collector, Gateway, trusted workload identity and admitted AuthBridge
integration. The shared collector gets one namespace-specific dedicated DG tee;
the route/ReferenceGrant target the selected backend namespace. Default UI access
is `http://dg.localtest.me:8080/` (custom namespace: `<namespace>.localtest.me`).
Alternate ports use local forwarding and do not alter shared Gateway listeners.
Existing Gateway CRDs/controller, collector and host mapping are prerequisites.

Automatic `namespace <ns> instrument` remains exclusive to Rossoctl-managed
agents/tools carrying trusted labels and admitted `authbridge-proxy` sidecars.
It never injects or replaces a sidecar, preserves auth and fails closed on invalid
admission/configuration. See
[ADR-0031](../../docs/adr/0031-non-reversible-namespace-lineage-activation.md),
[ADR-0033](../../docs/adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md)
and [CLI reference](../../docs/cli.md).
Activation/status reuse recorded shared collector overrides. Selected kind
contexts determine shim delivery, with conflicting cluster environment settings
rejected before mutation. Standalone workloads use their SDK/exporter or local
Cortex capture configuration directly.

## Live standalone acceptance

Prepare the repository test venv with `uv sync --python 3.11 --group dev`.
After installing in an isolated cluster, run:

```sh
KUBECONFIG="$PWD/.dg/kubeconfig" .venv/bin/python tests/standalone/verify.py --context kind-dg --network-policies --output .dg/acceptance.json
```

The check replays `tests/fixtures/golden_two_span.json` through both collector
transports. Each replay must yield 10 spans, entities, 4 interactions, 8 legs,
7 classified payload hashes, complete lineage, policy decisions and risk records.
It checks authenticated verdicts and rejection without a bearer, the UI/API,
real CPU model inference with offline baked weights/tokenizer, and permitted and
denied NetworkPolicy paths using temporary probe pods. It inserts synthetic test
traces, so run it on a test target. Ports/namespace/endpoints are configurable;
`--trace-id <id>` verifies retained data without replay.

For a simple manual transport check:

```sh
.venv/bin/python tools/load_trace.py tests/fixtures/golden_two_span.json --reid --now --endpoint localhost:4317
.venv/bin/python tools/load_trace.py tests/fixtures/golden_two_span.json --reid --now --transport http --endpoint http://localhost:4318
```
