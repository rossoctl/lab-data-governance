# Data Governance

Data governance for agents and tools, installed independently or with Rossoctl.
Data-governance (DG) observes how data flows across agents, tools, and
sessions: Cortex lineage capture or AuthBridge sidecars emit facts-only spans for each HTTP hop,
DG ingests and stores them, and derives **interactions**, **payload
classifications**, and **data lineage** from the raw stream. The DG UI renders
the resulting per-request interaction forest so operators can see — and
eventually govern — how information moves through the system.

## Architecture

Lineage capture emits two facts-only spans per HTTP exchange; the
DG receiver persists them, and the Layer-2 processors derive interactions,
classifications, and lineage that the UI renders. The full architecture is in
[`docs/PROJECT.md`](docs/PROJECT.md); the exact producer↔DG wire format is in
[`docs/sidecar-wire-contract.md`](docs/sidecar-wire-contract.md).

```mermaid
flowchart LR
  agents["Agents & tools<br/>(Cortex or AuthBridge lineage)"]
  agents -- "facts-only spans<br/>(OTLP)" --> collector["OTLP collector<br/>(DG standalone or Rossoctl shared)"]
  collector --> receiver["DG receiver<br/>(OTLP → spans table)"]
  receiver --> db[("Postgres<br/>spans")]
  db --> interactions["interactions<br/>processor"]
  db --> classification["classification<br/>processor"]
  db --> lineage["data-lineage<br/>processor"]
  interactions --> derived[("derived tables<br/>interactions · entities · classifications")]
  classification --> derived
  lineage --> derived
  derived --> ui["DG UI<br/>(resource tree)"]
```

## Deploying data-governance

`deploy/dg.sh` installs a complete standalone DG component on Kubernetes by
default: its OTLP collector, compiled OPA policy, Postgres, receiver, UI, processors
and authenticated verdict service. Kind is a supported local target. Rossoctl
integration uses the explicit `--for-rossoctl` flag.

### 1. Install the DG component

```sh
./deploy/dg.sh component install
./deploy/dg.sh component install --namespace dg-experiment --ui-port 8081
./deploy/dg.sh component status
./deploy/dg.sh component uninstall --keep-data

# Existing Rossoctl collector/Gateway integration:
./deploy/dg.sh component install --for-rossoctl
```

Defaults are namespace `data-governance` and local UI access port `8080`.
`--context` selects the target without changing the host's current context.
`--container-tool podman` selects Podman, including hosts whose `docker` is a shim.
Standalone requires no Rossoctl or Gateway installation and no separate collector
or policy commands. Status/reinstall/uninstall use the installation's recorded
settings; `--keep-data` retains its PVC and credentials. Namespaces and unrelated
resources remain available.

Use `--reuse-classification` to rebuild the shared receiver/UI image while
reusing the host's baked model image. `--no-build` uses existing/prebuilt app images
while still provisioning dependencies and checking readiness. Non-kind clusters
use registry images or explicit `--push`; kind imports are checked individually.
The optional `deploy/create-kind.sh` helper creates/reuses a private local target
with compatible, verified tooling. Host/registry/storage prerequisites, resource
configuration, telemetry admission and access examples are in
[`deploy/k8s/README.md`](deploy/k8s/README.md) and [`docs/cli.md`](docs/cli.md).

### 2. Configure standalone workload telemetry

Admit the workload namespace with `component install --telemetry-namespace <ns>`
and export to `dg-otel-collector.data-governance.svc.cluster.local:4317` (gRPC) or
`:4318` (HTTP/protobuf), substituting a custom component namespace. Raw OTLP spans
appear as traces; DG capture/lineage attributes supply derived interactions,
classification, lineage and risk. The golden fixture and the standalone
acceptance check are documented in the deployment playbook.

### 3. Instrument a Rossoctl namespace

After installing DG with `--for-rossoctl`, instrument admitted Rossoctl-managed
agents and tools for lineage:

```sh
./deploy/dg.sh namespaces list                 # namespaces DG can instrument
./deploy/dg.sh namespace <ns> instrument       # instrument trusted agents/tools in <ns>
./deploy/dg.sh namespace <ns> instrument <e>   # one trusted entity, once <ns> is instrumented
./deploy/dg.sh namespace <ns> status           # instrumentation state of <ns>
```

Instrumentation is one-way and mode-preserving. Rossoctl-managed agents/tools
are selected by `rossoctl.io/type`, retain their enforcing sidecars and auth,
and are converged by rolling the application shim, then writing the proxy
pipeline into the namespace `authbridge-runtime-config`. Namespace-wide
activation completes all preflight checks, then rolls tools before agents,
alphabetically within each group. `status` reports
subsequent drift. The reasoning is recorded in
[ADR-0031](docs/adr/0031-non-reversible-namespace-lineage-activation.md) and
[ADR-0033](docs/adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md), and the
CLI design in [`docs/cli.md`](docs/cli.md).

### 4. Worked example: the Rossoctl travel-advisor demo

The `travel_advisor` multi-agent demo (in the sibling `agent-examples` project)
is a convenient namespace to instrument end-to-end:

```sh
# 1. Deploy the demo into its namespace (see agent-examples/README-agent.md
#    for the full app-side playbook), then point DG at it:
./deploy/dg.sh namespace travel-advisor instrument

# 2. Run the demo from its dedicated demo-client pod (an external, un-instrumented caller):
kubectl -n travel-advisor exec deploy/demo-client -- python3 /app/app/demo.py

# 3. View the resulting trace in the DG UI:
#    http://dg.localtest.me:8080   (routed through the shared rossoctl Istio Gateway)
```

The UI landing page ("Recent traces") lists the run; click one to walk the
resource tree. The full demo runbook (deploying the app, the demo-client pod,
and the expected trace shape) lives with the `agent-examples` project. Scripted
demos on a running cluster, with their commands and tools, live under `demos/`
(`demos/README.md`).

## Configuration

- `DATABASE_URL` — Postgres DSN. Required for the `migrate` CLI and any caller
  of `data_governance.db`.
- `DB_POOL_MIN_SIZE` / `DB_POOL_MAX_SIZE` — connection-pool sizing (default 1 / 10).
- `DB_POOL_TIMEOUT` — seconds to wait for a connection from the pool before
  raising `PoolTimeout` (default 30).
- `DG_FF_HIDE_CONNECT_ONLY_TRACES` — when true (the default), omit each
  **Standalone CONNECT trace** from `GET /api/traces`. Its spans remain
  stored and directly accessible. Accepted values are `true/1/yes/on` and
  `false/0/no/off`; any other configured value prevents API startup.

## Where to go next

- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — local dev: tooling, running
  tests, repo layout, the two-span lineage pipeline, and loading traces/fixtures.
- [`deploy/k8s/README.md`](deploy/k8s/README.md) — deployment internals and the
  raw manifest-level procedure.
- [`docs/PROJECT.md`](docs/PROJECT.md) — full architecture.
- [`docs/sidecar-wire-contract.md`](docs/sidecar-wire-contract.md) — the
  producer↔DG wire format.
- [`data_governance/risk/README.md`](data_governance/risk/README.md) — the
  risk sub-component: evidence gathering, OPA policy decisions, the
  `/risk/*` API, and how to run/test it.
- [`CONTEXT.md`](CONTEXT.md) and [`docs/adr/`](docs/adr/) — the domain glossary
  and architecture decision records.
