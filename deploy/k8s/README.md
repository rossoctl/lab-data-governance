# Data-governance Kubernetes manifests (v1)

These manifests stand up the v1 deployment topology pinned by PROJECT.md
§1 / §7:

| File                          | Resources                                                   |
| ----------------------------- | ----------------------------------------------------------- |
| `00-namespace.yaml`           | `Namespace data-governance`                                 |
| `10-postgres-secret.yaml`     | `Secret data-governance-postgres`                           |
| `20-postgres.yaml`            | `Service` + `StatefulSet` for Postgres                      |
| `30-receiver.yaml`            | `Service` + `Deployment` for the OTLP receiver              |
| `40-ui.yaml`                  | `Service` + `Deployment` for the UI backend                 |
| `50-networkpolicy.yaml`       | `NetworkPolicy` for receiver, UI, Postgres, and OPA ingress |
| `60-ui-httproute.yaml`        | `HTTPRoute` + `ReferenceGrant` exposing the UI on the rossoctl shared Gateway |
| `45-verdict.yaml`             | `ServiceAccount` + `Service` + `Deployment` + `NetworkPolicy` for the verdict service |
| `70-interactions.yaml`        | `Deployment` for the P-interactions processor (no Service)  |
| `80-classification.yaml`      | `Deployment` for the P-classification processor (no Service) |
| `85-leg-ready.yaml`           | `Deployment` for the leg-ready consumer + risk engine (no Service) |
| `90-data-lineage.yaml`        | `Deployment` for the P-data-lineage processor (no Service)  |
| `91-risk-trace-trigger.yaml`  | `Deployment` for the trace-risk-trigger processor (no Service) |
| `92-risk-alerts.yaml`         | `Deployment` for the alerts processor (no Service) |
| `93-label-lineage.yaml`       | `Deployment` for the P-label-lineage processor (no Service) |
| `95-opa.yaml`                 | `Service` + `Deployment` for the OPA policy server; its policy ConfigMap comes from `deploy/create-opa-configmap.sh` |

## Primary entry point: `deploy/dg.sh`

The recommended way to drive this deployment is the **`deploy/dg.sh`**
cluster-management script. It folds the whole component lifecycle into three
verbs and adds namespace lineage activation:

```sh
./deploy/dg.sh component install     # build + kind-load + apply + collector tee + rollout
./deploy/dg.sh component install --reuse-classification  # reuse cached model image
./deploy/dg.sh component status      # deployments present/ready + is the tee wired
./deploy/dg.sh component uninstall   # the inverse; --keep-data preserves the Postgres PVC

./deploy/dg.sh namespaces list                              # user namespaces
./deploy/dg.sh namespace <ns> instrument [<entity>]         # activate lineage (vendored kit)
./deploy/dg.sh namespace <ns> status [<entity>]             # read-only: did activation take?
```

`dg.sh component install` **wraps the underlying steps documented in the rest
of this file** — `build-and-load.sh` → `kubectl apply -f deploy/k8s/` →
`patch-rossoctl-collector.sh` (the tee) → `rollout restart` + `rollout status`.
The raw steps remain here so you can drive them individually; `dg.sh` is the
primary path, not a replacement that hides them. `component install` is
idempotent (pass `--no-build` when the images are already loaded), and it
performs the load-bearing `rollout restart` for you.
Pass `--reuse-classification` to build/load the shared image while loading an
already cached classification image into a fresh Kind cluster without rebuilding
or pushing it. The script fails before building if that cached image is absent or
holds no verdict service, which runs from it; rebuild it after changing that code.

The design and its boundary decisions live in
[`../../docs/cli.md`](../../docs/cli.md),
[ADR-0031](../../docs/adr/0031-non-reversible-namespace-lineage-activation.md)
(namespace activation is non-reversible),
[ADR-0032](../../docs/adr/0032-dg-sh-builds-on-cortex-lineage-attach-kit.md)
(the retired sidecar-attachment design), and
[ADR-0033](../../docs/adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md)
(the current existing-proxy contract).

### Namespace lineage activation (`dg.sh namespace instrument`)

`dg.sh namespace <ns> instrument [<entity>]` activates lineage for Rossoctl-managed agents and tools. Namespace-wide instrumentation selects only workloads with a trusted `rossoctl.io/type=agent|tool` label; an explicitly named untrusted workload is rejected. Every selected workload must have an admitted `authbridge-proxy` sidecar. Data Governance never injects or replaces a sidecar.

The command validates all selected workloads before mutation: running pods,
proxy environment, plugin catalog, mounted per-workload ConfigMaps, the
namespace `authbridge-runtime-config` and AgentRuntimes, and attested two-shim
images. It then rolls tools before agents, alphabetically within each
group. Bare, legacy component-labelled workloads are skipped in namespace-wide
instrumentation and remain visible in read-only `status`. A selected workload
with an Envoy or otherwise nonconforming proxy fails closed before mutation.

After preflight, it rolls each application onto the shim image with `LINEAGE_PROPAGATE=1`, writes the parser and lineage entries into the namespace `authbridge-runtime-config` (admission renders every sidecar's config from it), then rolls each workload not yet running that pipeline and verifies it.

`dg.sh namespace <ns> status [<entity>]` is read-only and includes trusted and legacy component-labelled agents/tools. It may report `sidecar=none` diagnostically, but that state cannot be instrumented.

See [ADR-0031](../../docs/adr/0031-non-reversible-namespace-lineage-activation.md), [ADR-0033](../../docs/adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md), and [the CLI guide](../../docs/cli.md).

### End-to-end operator scenario

1. Install Rossoctl and the Data Governance component.
2. Deploy/import agents and tools through the Rossoctl UI or CLI.
3. Run `./deploy/dg.sh namespace <ns> instrument`.
4. Run the agents.
5. Verify with `./deploy/dg.sh namespace <ns> status` and the Data Governance UI.

## Topology summary

- **Receiver Deployment.** 2 replicas. Init container runs
  `python -m data_governance.db.migrate` to head; main container runs
  `python -m data_governance.processors.otlp_receiver`. PROJECT.md §3 +
  ADR-0002.
- **Receiver Service.** ClusterIP. Ports: 4317 (OTLP gRPC), 4318
  (OTLP HTTP/protobuf and `/healthz`), 9090 (Prometheus `/metrics`,
  PROJECT.md §5.1; issue #36 wired `MetricsServer` into the receiver
  entry point). The v1 NetworkPolicy does NOT open 9090 — v1 has no
  monitoring peer; adding a scraper ingress rule is a v2 concern.
- **Postgres StatefulSet.** Single replica, 10Gi PVC. Same namespace as
  receiver. Production-grade Postgres operations (backup, replication,
  sizing) are out of scope for v1 (PROJECT.md §1, §5).
- **UI backend Deployment.** Single replica running `python -m
  data_governance.api` on port 8080. Serves both the `/api/` REST
  resource tree and the `/ui/` static UI shell.
- **P-interactions processor Deployment.** **Single replica** running
  `python -m data_governance.processors.interactions` on the receiver
  image (`data-governance/receiver:latest`, `command:` override — no new
  image). Init container runs `python -m data_governance.db.migrate` to
  head like the receiver (ADR-0002). It is a DB consumer with **no
  Service and no container ports**: it polls the `spans` table by `seq`
  and writes the derived interactions tables (migration 0004), advancing
  one shared `processor_state` cursor. Single replica because the driver
  has no inter-pod lock — two pods would share the one cursor and
  double-process; the rollout uses `maxSurge:0`/`maxUnavailable:1` so the
  old pod is gone before the new one starts. It serves a Prometheus
  `/metrics` surface on 9091 in-pod, but — like the receiver's 9090 — v1
  has no monitoring peer, so the port is left undeclared (a v2 concern).
- **P-classification processor Deployment.** **Single replica** running
  `python -m data_governance.processors.classification`. Unlike the other
  three processors it runs its **own** image,
  `data-governance/classification:latest` (issue #79 / ADR-0022) — the "fat"
  image built from `Containerfile.classification` with torch + transformers
  (behind the `classification` extra) and the ~500 MB fine-tuned NER model
  weights + config baked in (git-LFS materialized at build; image tag ↔
  `model_version`, ADR-0023). Both the migrate init container and the processor
  container run this one image, so the pod is self-contained. The model loads
  **in-process** at startup and classifies each **Payload**'s **Classifiable
  text** into **Findings** inline in the drain loop — no separate inference
  service (ADR-0023). Like the interactions processor it is a DB consumer with
  **no Service and no container ports**, single replica against one shared
  `processor_state` cursor (the `classification` row), `maxSurge:0` rollout.
  Higher memory limits (3Gi) than the other processors to hold torch + the
  resident model.
- **P-data-lineage processor Deployment.** **Single replica** running
  `python -m data_governance.processors.data_lineage` on the **shared** receiver
  image (`data-governance/receiver:latest`, `command:` override — no new image;
  ADR-0022's dedicated-image reasoning is specific to classification's torch +
  baked weights and does not apply here). Init container runs `python -m
  data_governance.db.migrate` to head (ADR-0002). A DB consumer with **no
  Service and no container ports** — and, unlike both siblings, no Prometheus
  `/metrics` surface at all (issue #117 ships no counters). It drains
  `interaction_legs` by `seq`, woken by migration 0012's `dg_legs_inserted`
  NOTIFY channel, and writes `lineage_metadata` (migration 0013) plus
  `lineage_trace_status` (migration 0014), advancing its own `processor_state`
  cursor (the `data_lineage` row). Single replica for the same no-inter-pod-lock
  reason, `maxSurge:0` rollout; a brief overlap is safe because each derivation
  is a deterministic function of committed state written entirely inside the
  loop's one transaction (ADR-0007), so concurrent derivations of a trace
  converge — wasted work, not corruption. `SEMANTIC_MATCHER` is pinned to
  `simple`, the trivial always-match matcher (ADR-0028): lineage is complete but
  full of maybes, and setting it explicitly makes that visible. Sized like the
  interactions processor (no model, no inference).
- **P-label-lineage processor Deployment.** **Single replica** running
  `python -m data_governance.processors.label_lineage` on the shared image,
  migrate init container, `maxSurge:0`; no Service, no ports, no metrics. It
  drains `interaction_legs` readiness-gated on `dg_interaction_leg_ready` (a leg
  is delivered once its payload is absent or classified), re-derives each
  delivered trace and writes migration 0024's tables in the transaction that
  advances its `label_lineage` cursor, then notifies the same channel.
  `LABEL_MATCHER=exact` (the only finder; an unknown name exits 2).
  `LABEL_MEMORY_SCOPES` (unset by default) declares an entity's memory scope by
  its natural key; an invalid declaration exits 2 the same way.
  `LABEL_CROSS_CONVERSATION` (default `off`): `on` also writes the tables of
  migrations 0031 and 0032 and draws crossings from persistent entities, whatever the risk flag says
  (it reads no risk configuration); set it to leg-ready's value, which hands
  crossed labels to the policy only with `RISK_INHERITED_LABELS=on` there
  (`docs/label-lineage.md`). A derivation that changes what a persistent
  entity holds queues the other conversations it bears on, in its own
  transaction, whatever the switch says (with it off, that is a derivation
  deleting occurrences written while it was on); the processor holds a session
  lock (`consumer:label_lineage`), so a second replica or an overlapping pod
  waits instead of missing a correction.
  `LABEL_CROSS_HOLDINGS_PER_ENTITY`, `LABEL_CROSS_PAYLOAD_BYTES` and
  `LABEL_CROSS_CANDIDATES_PER_PAYLOAD` are limits, unset = none; a cut leg is
  marked on rows.
- **Leg-ready consumer Deployment (the risk engine).** **Single replica**
  running `python -m data_governance.processors.leg_ready` on the shared
  image, `maxSurge:0`. Delivers each ready interaction leg and, per leg,
  recomputes the interaction's risk record: the OPA call happens outside any
  transaction, and the record write commits with the cursor advance (issue
  #158). When a policy answer the leg needs cannot be had (OPA unreachable or
  answering unusably) and no answer in hand blocks, the stream **holds** (WARNING per
  wake) rather than skipping legs; a block one tier of evidence already
  answered is written although another tier cannot be asked;
  `RISK_ENGINE_OBSERVER=off` runs the bare consumer without OPA.
  `RISK_INTERNAL_URL_WHITELIST_PATTERNS` is load-bearing (see the manifest).
  `RISK_INHERITED_LABELS` (default `off`): `on` hands each flow the labels that
  reached it through label lineage, makes a leg ready only once label lineage
  has derived it (a stopped label-lineage processor holds the stream, with a
  WARNING per wake once one leg has waited 30 s), and drains `risk_recompute_requests`.
  `LABEL_CROSS_CONVERSATION` (default `off`, must equal the label-lineage
  Deployment's): with `RISK_INHERITED_LABELS=on`, `on` also hands each flow the
  labels that reached it by a crossing, as one more item, and states their level
  in the flow's `crossed` field (`docs/label-lineage.md`). A bad value exits 2.
- **Verdict service Deployment.** **Two replicas**, `maxUnavailable:0`, running
  `python -m data_governance.risk.api.verdict_app` from the classification image.
  What a Sentry gate asks before an outbound request leaves
  ([docs/verdict-service.md](../../docs/verdict-service.md)). Needs Secret
  `dg-verdict-secret` (`dg.sh component install` creates it when absent); its
  ingress admits namespaces labelled `rossoctl-enabled=true` to this port.
- **Trace-risk-trigger Deployment.** **Single replica** running
  `python -m data_governance.processors.risk.trace_trigger`, `maxSurge:0`.
  Drains `interaction_risk_records` by `seq` (migration 0019) and recomputes
  the trace's risk rollup once per new record. Pure DB, no OPA call.
- **Alerts Deployment.** **Single replica** running
  `python -m data_governance.processors.risk.alerts`, `maxSurge:0`. Drains
  `trace_risk_records` by `seq` (migration 0023) and opens, counts or
  supersedes the trace's alert per new record (issue #104). No OPA call; it
  mounts the `opa-policy` ConfigMap to name rules in alert titles, and until
  that ConfigMap exists a record that fired a rule stops the processor (it
  restarts and retries). `RISK_ALERT_MIN_RISK_LEVEL` (default `low`) is the
  alert floor.
- **OPA Deployment + Service.** Stock `openpolicyagent/opa`, version-pinned,
  serving `http://opa:8181` inside the namespace. It loads its policy from
  the `opa-policy` ConfigMap, which **is not in these manifests**: run
  `deploy/create-opa-configmap.sh` (it compiles the rule catalog), or the
  OPA pod stays in `ContainerCreating` and the leg-ready stream holds.
- **NetworkPolicy.** Five policies, one per serving workload. Receiver and UI
  ingress is restricted to the upstream platform namespace, matched by
  the default `kubernetes.io/metadata.name` label every namespace gets
  (`rossoctl-system`, with `kagenti-system`/`kagenti` kept for
  portability). Postgres ingress is restricted to the
  `data-governance` namespace. OPA ingress is restricted to the
  leg-ready pod: its REST API is unauthenticated and can replace or delete
  the loaded policy. PROJECT.md §7 frames v1 as
  unauthenticated cluster-internal: the NetworkPolicy IS the v1
  security boundary. The verdict service's policy admits workload
  namespaces (`rossoctl-enabled=true`), so that port alone also checks a bearer.

## Prerequisite: build the image and load it into Kind

The Deployments here reference `data-governance/receiver:latest` and
`data-governance/ui:latest` with `imagePullPolicy: IfNotPresent`. Both tags
are produced from a single repo-root `Containerfile` (see issue #38) — one
image, two tags, two entry points. A fresh Kind cluster has neither tag,
so applying these manifests without first building and loading the image
results in `ErrImagePull` / `CrashLoopBackOff` on the receiver, UI,
interactions-processor, and data-lineage-processor pods.

The `deploy/build-and-load.sh` helper does both steps in one shot:

```sh
./deploy/build-and-load.sh
./deploy/build-and-load.sh --reuse-classification  # cache must contain classification image
```

It builds the image from `Containerfile` (multi-stage `uv sync --frozen`
build), tags it as both `data-governance/receiver:latest` and
`data-governance/ui:latest`, and `kind load docker-image`s both tags into
the cluster named `rossoctl`. It **also** materializes the git-LFS model
weights and builds + loads the separate P-classification image
`data-governance/classification:latest` from `Containerfile.classification`
(issue #79 / ADR-0022 — the fat torch + baked-weights image, distinct from
the slim shared image). Override the cluster name with `KIND_CLUSTER=...` and
the tag with `IMAGE_TAG=...` if needed.
With `--reuse-classification`, it verifies the local cached image, skips the
classification build and git-LFS fetch, and loads that image into the selected
Kind cluster alongside the newly built shared image.

> **git-LFS required.** The classification image bakes a ~500 MB git-LFS model
> artifact; `build-and-load.sh` runs `git lfs pull` before building so the real
> weights are baked in, not the ~134-byte pointer (ADR-0023). Install git-lfs
> (<https://git-lfs.com>) if the script errors that it is missing.

> **sentry from GitHub.** dg depends on sentry (`s-and-p-team/sentry`, its
> platform-free core: classification, the rule schema and compiler, the
> destination catalogue, OPA's input and client, the stores; sentry#13), a git
> dependency on the public repo pinned to a commit (`[tool.uv.sources]` in
> `pyproject.toml`). Both images' builder stage clones it (git is installed there,
> not in the runtime stage), so a build needs github.com reachable and no local
> sentry checkout; a manual `podman build -f Containerfile .` works as is.
> torch is the CPU-only build (PyTorch's CPU index on Linux), so the
> classification image carries no CUDA packages: 1.8 GB on arm64 (2026-12-09),
> against 6.67 GB with the CUDA build.

The script is idempotent: re-running it rebuilds the image (cache permitting)
and re-loads the tags. The image's compiled Alembic head matches what the
init container will migrate the DB to and what the receiver's startup
schema-version check (PROJECT.md §3 / ADR-0002) will validate.

## Apply

After build + load, apply the manifests:

```sh
kubectl apply -f deploy/k8s/
kubectl -n data-governance get secret dg-verdict-secret >/dev/null 2>&1 || \
  kubectl -n data-governance create secret generic dg-verdict-secret --from-literal=secret="$(openssl rand -hex 32)"
./deploy/create-opa-configmap.sh    # the compiled policy OPA loads
```

`dg.sh component install` does not run the ConfigMap step; run the script
after it too. Order matters only for the namespace; everything else is
order-independent and will eventually settle. After a rule-catalog change,
re-run the script and
`kubectl -n data-governance rollout restart deploy/opa`: OPA reads its
policy once at startup.

The receiver replicas crashloop until Postgres is reachable AND
`alembic_version` matches the head revision compiled into the image. The
init container drives both conditions to true.

## Re-deploying after a code change

For an existing cluster where the manifests are already applied and you
just want the receiver / UI / interactions processor to pick up new code
from `main`, the primary path is `dg.sh component install` — it is
idempotent and re-runs the build + apply + tee + rollout for you:

```sh
git pull --ff-only
./deploy/dg.sh component install       # add --no-build if the images are already loaded
```

This supersedes the manual re-deploy dance for everyday use (and matches the
root `CLAUDE.md` redeploy procedure). The equivalent raw sequence — kept here
for when you need to drive the steps individually — is:

```sh
git pull --ff-only
./deploy/build-and-load.sh
kubectl apply -f deploy/k8s/                                        # usually a no-op; safe to skip if no manifest changes
kubectl -n data-governance rollout restart \
  deployment/data-governance-receiver deployment/data-governance-ui \
  deployment/data-governance-interactions deployment/data-governance-classification \
  deployment/data-governance-data-lineage deployment/data-governance-label-lineage \
  deployment/data-governance-leg-ready deployment/data-governance-verdict \
  deployment/data-governance-risk-trace-trigger deployment/data-governance-risk-alerts
kubectl -n data-governance rollout status deployment/data-governance-receiver --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-ui --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-interactions --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-classification --timeout=180s
kubectl -n data-governance rollout status deployment/data-governance-data-lineage --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-label-lineage --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-leg-ready --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-verdict --timeout=300s
kubectl -n data-governance rollout status deployment/data-governance-risk-trace-trigger --timeout=120s
kubectl -n data-governance rollout status deployment/data-governance-risk-alerts --timeout=120s
```

The `rollout restart` is the step that's easy to forget: the manifests
pin `:latest` with `imagePullPolicy: IfNotPresent`, so `kubectl apply`
alone will NOT cycle pods onto the freshly-loaded image — kubelet sees
the same tag it already has and keeps the old running pods. Restarting
the Deployments forces new pods, which then pick up the just-loaded
image from the node's image store.

Postgres (the StatefulSet) does not need restarting — it only holds
data, not code from this repo.

### When the change includes a migration, restart EVERY reader

Not just the component you changed. Every pod runs the migrate init
container to head (ADR-0002), so whichever pod starts first drags the
schema forward under all the others — including pods still running the
previous image.

That is harmless for an additive migration (a new table or column an old
reader never selects). It is **not** harmless for a rename or a drop: the
old code keeps selecting a column that no longer exists and its reads fail
outright. This happened with migration 0015, which renamed
`lineage_metadata.entity_path` to `entities` — applying only
`90-data-lineage.yaml` moved the schema to head while the API pod still
queried `entity_path`, and every lineage read returned
`column m.entity_path does not exist` until the other Deployments were
restarted.

So for a schema change the order above matters: build and load the image
first, then restart every Deployment in the list, and do not apply a
single manifest in isolation expecting only that component to be affected.
If you applied one and reads started failing, restarting the rest is the
fix (see ADR-0028 D10 for why the rename was accepted in this shape).

Migration 0032 renames two columns of `label_occurrences` (`evidence` to
`label_basis`, `entity_id` to `holder_entity_id`). Only the label-lineage
processor uses that table, and an image from before 0032 names those columns
only with `LABEL_CROSS_CONVERSATION=on`. Its own rollout removes the old pod
before the new one starts, but any other Deployment with a migrate init
container can move the schema to head first. With the switch on, the old pod
then fails on the first derivation that reads or writes what a persistent
entity holds (`UndefinedColumn`; the transaction rolls back, nothing is lost)
and no leg is derived until a pod of the new image runs. So with the switch
on, an upgrade across 0032 takes a maintenance window for this one Deployment
(ADR-0002):

```sh
kubectl -n data-governance scale deployment/data-governance-label-lineage --replicas=0
# build, load and restart as above (or dg.sh component install)
kubectl -n data-governance scale deployment/data-governance-label-lineage --replicas=1
```

With the switch off no window is needed. Whatever the switch, the upgrade
queues every stored conversation and label lineage derives each once more
(about 27 ms each on the test fixtures; with the switch off every row comes
out as it was and no risk recompute request is written). While that queue
drains, a new leg waits for the batch of up to 500 re-derivations in
progress, seconds at that rate; with `RISK_INHERITED_LABELS=on` leg-ready
waits for that leg, so a verdict asked meanwhile can answer `pending` at its
`wait_ms` and the gate's `fallback` decides; a request the classifier alone
blocks is still answered at once (the early block, `docs/verdict-service.md`).
That early question is one more policy call for each waited request while the
queue drains; `LEG_READY_EARLY_BLOCK=off` on leg-ready removes it, and the wait
is back.

## Wire the rossoctl collector to our receiver

The data-governance receiver is reachable at
`data-governance-receiver.data-governance.svc.cluster.local:4317` (gRPC),
but the rossoctl otel-collector ships without an exporter pointing here.
That edit lives in the rossoctl repo (issue #42's "Cross-repo
coordination" section). Until that lands upstream, run the helper script
after `kubectl apply -f deploy/k8s/`:

```sh
./deploy/patch-rossoctl-collector.sh
```

It additively patches the live `rossoctl-system/otel-collector-config`
ConfigMap — adding an `otlp/data_governance` exporter and a **dedicated**
`traces/data_governance` pipeline (`otlp → batch → otlp/data_governance`)
that fans the collector's existing OTLP receiver to us — and rolls
`deploy/otel-collector`. data-governance gets its own isolated pipeline;
it does **not** piggyback on any other pipeline (e.g. Phoenix's), so its
span ingestion is independent of the platform's other trace pipelines.
The existing `traces/default` pipeline is left untouched. The script is
idempotent: re-running it after the patch is in place is a no-op. Re-run
it after any cluster recreate or upstream re-apply of the rossoctl
collector ConfigMap.

The agent-examples deploy (travel_advisor) optionally adds a
`filter/a2a_noise` processor into this same `traces/data_governance`
pipeline to drop a2a queue/event-noise spans before we ingest them; this
script tolerates that (`--revert` removes the whole pipeline regardless).

To remove the patch (e.g. before letting upstream own the integration),
pass `--revert` — it removes the `traces/data_governance` pipeline and the
`otlp/data_governance` exporter, restoring the pre-patch collector state:

```sh
./deploy/patch-rossoctl-collector.sh --revert
```

Override the target namespace with `COLLECTOR_NAMESPACE` if your platform
collector lives elsewhere (default `rossoctl-system`).

`--revert` is also idempotent — running it when the exporter is already
absent is a no-op and does not roll the collector.

## UI access via the rossoctl shared Gateway

`60-ui-httproute.yaml` attaches an `HTTPRoute` (in `rossoctl-system`,
where the `shared-gateway-access=true` label lives) to the
`rossoctl-system/http` Gateway, exposing the UI at
**http://dg.localtest.me:8080/**. The route's `backendRefs` target the
`data-governance-ui` Service in `data-governance`; a `ReferenceGrant` in
`data-governance` permits exactly that one cross-namespace edge. This
mirrors how rossoctl-ui, rossoctl-api, keycloak, etc. are exposed on the
same Gateway.

The route is reachable because the Kind cluster maps host port 8080 to
the gateway listener (NodePort 30080 → port 80 inside the cluster). No
TLS, no auth — same v1 unauthenticated-cluster-internal posture as the
NetworkPolicy boundary (PROJECT.md §7). For local dev access, no
`kubectl port-forward` is needed.

## Out of scope for v1 (PROJECT.md §7 / issue #16)

- TLS termination
- Ingress
- External auth / RBAC / mTLS
- Cluster-level monitoring, log aggregation
- Postgres backups, replication, or sizing tuning
- `/metrics` *scraping* — the receiver now exposes Prometheus `/metrics`
  on port 9090 (issue #36), but v1 has no scraper peer in the cluster.
  When a monitoring stack lands, a scraper-namespace ingress rule must
  be added to the receiver NetworkPolicy alongside it.

## Verifying the OTLP path

The "OTLP span lands in spans + surfaces in UI" acceptance criterion is
checked manually against a fresh cluster:

1. `kubectl apply -f deploy/k8s/`, and create Secret `dg-verdict-secret` as above
   (the verdict pods wait for it; the receiver and UI do not).
2. Wait for `data-governance-receiver` and `data-governance-ui` pods to
   reach Ready.
3. From a pod inside the platform namespace, send an OTLP span to
   `data-governance-receiver.data-governance.svc:4317` (gRPC) or
   `:4318` (HTTP/protobuf).
4. Open http://dg.localtest.me:8080/ — the trace's listing root should
   appear in the recent-traces view, with the sent span discoverable
   via the trace-tree drill-in. (As a fallback if the rossoctl shared
   Gateway is not present: `kubectl port-forward
   svc/data-governance-ui 8080:8080 -n data-governance` and open
   `http://localhost:8080/`.)

Schema validity and NetworkPolicy structure are exercised automatically
by `tests/deploy/test_manifests.py`.
