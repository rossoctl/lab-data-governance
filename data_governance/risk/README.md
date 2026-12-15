# Risk

The risk sub-component computes a governance-facing risk verdict for every
**Interaction leg** as it becomes ready, rolls those verdicts up to a
per-**Trace** verdict, and serves both (plus the rule catalog and dashboard
metrics) over a `/risk/*` HTTP surface. See [`CONTEXT.md`](../../CONTEXT.md)
for the full domain vocabulary (**Interaction risk record**, **Trace risk
record**, **Leg readiness**, **Current version**, **Forest**, **Risk
retrieval**); this document covers how the sub-component runs, is configured,
and is tested.

## Architecture

```mermaid
flowchart TB
    legs[("interaction_legs")]
    payloads[("payload_classifications")]

    LEGREADY["leg_ready processor"]

    subgraph engine["risk engine"]
        EVID["evidence gathering"]
        COMP["risk computation"]
        OPAC["OPA client"]
    end

    OPA["OPA server\n(pinned openpolicyagent/opa:1.19.0)"]
    BUNDLE["opa-policy ConfigMap\n(compiled rule catalog)"]

    IPD[("interaction_policy_decisions")]
    IRR[("interaction_risk_records")]

    TRACETRIGGER["risk.trace_trigger processor"]

    TRR[("trace_risk_records")]

    ALERTSP["risk.alerts processor"]

    ALERTS[("alerts")]

    subgraph api["/risk/* API (data_governance.risk.api)"]
        RROUTES["/risk/interactions*\n/risk/traces*"]
        AROUTES["/risk/alerts*"]
        RULES["/risk/rules*"]
        METRICS["/risk/metrics/*"]
    end

    UI["Risk UI\n(ui/src/pages/risk)"]

    legs --> LEGREADY
    payloads --> LEGREADY
    LEGREADY --> EVID --> COMP
    EVID --> legs
    EVID --> payloads
    COMP --> OPAC
    OPAC <-->|HTTP| OPA
    BUNDLE -.->|mounted at /policies| OPA
    COMP --> IPD
    COMP --> IRR
    IRR -->|pg_notify| TRACETRIGGER --> TRR
    TRR -->|pg_notify| ALERTSP --> ALERTS

    IRR --> RROUTES
    TRR --> RROUTES
    ALERTS --> AROUTES
    RULES -.-> BUNDLE
    IRR --> METRICS
    TRR --> METRICS
    RROUTES --> UI
    RULES --> UI
    METRICS --> UI

    classDef component fill:#f9e79f,stroke:#b7950b,color:#000
    classDef enginebox fill:#d7bde2,stroke:#76448a,color:#000
    class LEGREADY,TRACETRIGGER,OPA,BUNDLE,UI component
    class EVID,COMP,OPAC enginebox
```

**Pipeline, in order:**

1. **Leg readiness.** (An interaction a Sentry gate waits on is computed ahead of its
   turn by the same process: `docs/verdict-service.md`.)
   `data_governance/processors/leg_ready/driver.py` drains
   `interaction_legs` in `seq` order using the contiguous-prefix readiness
   cursor: a leg is ready once it has no payload, or its payload has a
   `payload_classifications` row — and, with `RISK_INHERITED_LABELS=on`, once
   label lineage has derived it at its current payload (a `leg_inherited_labels`
   row at the same hash). Each ready leg is handed to the risk
   `Observer` outside any transaction (this is where the OPA round-trip
   happens). With the flag on, the interactions queued in
   `risk_recompute_requests` are re-delivered after the cursor arm.
2. **Evidence gathering.** `risk/engine/evidence.py` reads the interaction's
   legs, its anchor span's wire facts (`lineage.*`, `url.*` — see
   [`docs/sidecar-wire-contract.md`](../../docs/sidecar-wire-contract.md) §4
   for the attribute contract), and any payload classifications.
3. **Decision reuse-or-refresh.** `risk/engine/compute.py` fingerprints the
   evidence with SHA-256 over canonical JSON; if it matches the latest cached `interaction_policy_decisions`
   row, that decision is reused. Otherwise `risk/engine/utils.py` builds the
   OPA input and `risk/engine/opa.py` POSTs it to
   `RISK_OPA_BASE_URL + RISK_OPA_DECISION_PATH`, and the new decision is
   cached. With `RISK_INHERITED_LABELS=on` the policy is also asked per tier
   of evidence (`docs/verdict-service.md`): only the full evidence's decision
   is cached, so a lower tier whose input differs from it is asked again on
   every computation, a cache hit included. With OPA unreachable a cached full block still stands;
   a cached full decision is written from the cache when no lower tier needs asking (nothing
   inherited, or every lower tier's input equal to the full one); any other is deferred (the
   stream holds), since a lower tier it could not ask could be stricter. A block a lower tier
   gave before another could not be asked stands too, at the first tier that blocked.
   The digest covers payload identity, classification details, raw anchor
   facts and the full OPA input, including detected and inherited entities.
   Whitelist changes that alter derived categories, trust levels or event
   types invalidate it even when the raw anchor is unchanged; different
   patterns producing the same input leave it stable. Matched text reaches
   OPA but is not retained verbatim in the cache key.
   Migration 0029 hashes all historical fingerprint values and normalizes
   legacy writes during rollout. Already hashed keys stay unchanged. A legacy
   writer repeats OPA evaluations until upgraded because it still compares
   JSON with the stored digest; digest writers reuse backfilled full-input
   keys immediately, while old summary-only keys refresh once.
4. **Risk record write.** The compiled policy's fallback decision reports the
   sentinel rule id `"0000"` (`FALLBACK_RULE_ID`) meaning "no catalog rule
   fired"; `compute.py` strips it before storing `triggered_rule_ids`, so it
   never counts as a fired rule on a stored record. A new
   `interaction_risk_records` version is written only if the record differs
   from the latest stored version, atomically with advancing the leg-ready
   cursor.
5. **Trace-risk trigger.** Every `interaction_risk_records` insert fires a
   `pg_notify(dg_interaction_risk_written, ...)`. The
   `risk.trace_trigger` processor drains that stream by record `seq` and
   recomputes the owning trace's risk.
6. **Trace-risk compute.** `risk/engine/trace_compute.py` re-reads the
   trace's current interaction risk records, aggregates them
   (`trace_aggregate.py`), and writes a new `trace_risk_records` version —
   again, only if it differs from the latest.
   Both the rollup and forest queries first restrict candidate interaction
   IDs using live trace membership, then choose the latest risk version
   across all stored traces for each ID, and finally filter that record's
   trace. This bounds work to the requested trace while preventing an
   A→B→A correction from reviving an old A record superseded in B.
6a. **Alerts.** Every `trace_risk_records` insert fires
   `pg_notify(dg_trace_risk_written, ...)` (migration 0023). The
   `risk.alerts` processor drains that stream by `seq` and, per record
   (`risk/alerts/generate.py`), opens the trace's alert, counts a duplicate
   on it, or supersedes it with a higher-level one (issue #104).
7. **Serving.** `risk/api/risk_routes.py`, `alert_routes.py`, `rules_routes.py`,
   and `metrics_routes.py` expose the records, the alerts, the rule catalog, and
   dashboard aggregates; the Risk UI (`ui/src/pages/risk/`) consumes all but
   the alerts (its Alerts card still reads `/risk/traces`). A version's tier
   and `late` (`interaction_risk_tiers`) are not on these routes: the verdict
   route alone serves the tier, and no API serves `late`, which leg-ready
   counts in `late_findings_total` (`docs/verdict-service.md`).

For a worked end-to-end reproduction against a live cluster and a real
upstream app, see
[`docs/RISK-E2E-REPRODUCE.md`](../../docs/RISK-E2E-REPRODUCE.md).

## Rule catalog and OPA

Rules are authored as JSON against the rule schema `policy.schema.json` and
the catalog ships as `rules_source.json`, both package data of sentry
(`sentry/data/`, s-and-p-team/sentry#13) — this repo only *serves* that file
(`risk/rules/catalog.py`, sentry's reader on `RISK_RULES_SOURCE`), it does not
author it. sentry's compiler (`sentry.data_rules.rego`, re-exported at
`risk/rules/rego.py`) compiles the catalog into a Rego module (one `triggered_rules contains
"<rule_id>"` block per rule, plus a `policy_decision` rule implementing the
catalog's combining semantics — `first_fires` or `most_restrictive`).

Compilation rejects predicates that the current risk engine cannot supply,
even when the wider policy schema permits them: destination trust categories
and source/destination types, the five intent fields, item-level `text`,
entity `confidence` and `data_state`, agent trust fields, `data_count`,
`data_lineage`, `scope`, and nonempty `accessing_user.user_roles`. The adapter
has no role facts and emits the schema-required roles key as `[]`; an empty
role constraint is permitted. Errors identify the rule and predicate before
a bundle can be published. These capabilities need truthful runtime sources
before policies may constrain them; missing facts in an individual supported
predicate still remain unknown.

To ship a catalog change to a running cluster:

```sh
# edit sentry's src/sentry/data/rules_source.json (or pass a catalog file), then:
./deploy/create-opa-configmap.sh
kubectl -n data-governance rollout restart deployment/opa
```

The API pod mounts the same ConfigMap and serves its `rules_source.json`
(`RISK_RULES_SOURCE`, see `deploy/k8s/40-ui.yaml`), so `GET /risk/rules`
lists the deployed catalog without an image rebuild: the API picks the new
file up within the kubelet sync period (about a minute), OPA after the
restart above. The list response's `catalog_version` is the served file's
`version`. Before the ConfigMap exists, `/risk/rules*` answers 503. With the
variable unset (tests, the CLI) sentry's shipped copy is served.

This compiles the catalog, creates/updates the `opa-policy` ConfigMap (the
compiled Rego plus the raw catalog JSON), and OPA reloads it from its mounted
`/policies` volume. OPA itself runs a pinned stock image
(`docker.io/openpolicyagent/opa:1.19.0`, see
[`deploy/k8s/95-opa.yaml`](../../deploy/k8s/95-opa.yaml)) — no custom image,
no rules baked into the container.

## Running the processors

The three processors are plain Python entry points; in-cluster they run as the
`data-governance/receiver:latest` image with a `command:` override (no
dedicated image), one replica each (no inter-pod lock over the shared
cursor):

```sh
# leg-ready: gates and computes interaction-level risk
export DATABASE_URL='postgresql://user:pass@host:5432/data_governance'
python -m data_governance.processors.leg_ready

# risk.trace_trigger: recomputes trace-level risk on every new interaction record
python -m data_governance.processors.risk.trace_trigger

# risk.alerts: opens / counts / supersedes alerts on every new trace record
python -m data_governance.processors.risk.alerts
```

See [`deploy/k8s/85-leg-ready.yaml`](../../deploy/k8s/85-leg-ready.yaml),
[`deploy/k8s/91-risk-trace-trigger.yaml`](../../deploy/k8s/91-risk-trace-trigger.yaml) and
[`deploy/k8s/92-risk-alerts.yaml`](../../deploy/k8s/92-risk-alerts.yaml)
for the k8s manifests, and
[`deploy/k8s/README.md`](../../deploy/k8s/README.md) for the full
build/load/apply/restart procedure shared by every component in this repo.

Set `RISK_ENGINE_OBSERVER=off` to run `leg_ready` without the risk engine
wired in (readiness draining only, no OPA calls, no risk records written).

## Configuration

All risk config is env-backed module-level constants in
[`risk/config.py`](config.py) — no pydantic, no config files. The full set,
grouped by concern (defaults in parentheses):

**OPA client** (`risk/engine/opa.py`)
- `RISK_OPA_BASE_URL` (`http://opa:8181`)
- `RISK_OPA_DECISION_PATH` (`/v1/data/data_governance/policy_decision`)
- `RISK_OPA_TIMEOUT_SECONDS` (`5`)
- `RISK_OPA_MAX_RETRIES` (`2`) — the retries after the first attempt, made only
  for a transient failure (a timeout, a connection error, a 5xx, 408 or 429), each
  after a short wait (0.1 s, doubled, at most 1 s, or OPA's `Retry-After`). The
  whole call is bounded by every attempt's timeout plus those waits (17 s for the
  defaults: `create_opa_client`'s `deadline_seconds`), never less than sentry's 4 s.
- `RISK_WRITTEN_POLICY_CHECK_SECONDS` (`30`) — with `RISK_WRITTEN_POLICIES=on`, how
  often the API checks that OPA still has the published policy and, when OPA answers
  404 (OPA restarted on its own), publishes the stored rules again; `0` turns it off

**Engine wiring** (`processors/leg_ready/__main__.py`)
- `RISK_ENGINE_OBSERVER` (`on`; set `off`/`0`/`false` to disable)
- `RISK_INHERITED_LABELS` (`off`) — `on` hands each flow the labels that reached
  its payload through label lineage (`docs/label-lineage.md`) and gates readiness
  on label lineage's row; `all` and any other value stop leg-ready at startup.
  Parsed on first use, not at import.
- `RISK_INTERNAL_URL_WHITELIST_PATTERNS` (empty) — comma-separated entries
  naming internal destinations when the engine builds anchor facts. An entry
  that parses as an address or network (`::1`, `10.96.0.0/16`) matches
  IP-literal hosts by membership; any other entry is a hostname glob
  (`*.svc`) and matches DNS names only, so an IP-shaped glob such as `10.0.*`
  never matches an address — list the range instead. A single Service-name
  label (`opa`) is internal without an entry.

**Trace-risk trigger** (`processors/risk/trace_trigger/`)
- `RISK_TRACE_TRIGGER_CHANNEL_NAME` (`dg_interaction_risk_written`)
- `RISK_TRACE_TRIGGER_POLL_FALLBACK_INTERVAL_SECONDS` (`10`)
- `RISK_FANOUT_BATCH_SIZE` (`100`)
- `RISK_TRACE_AGGREGATION_RISK_LEVEL_MODE` (`severity_max`)
- `RISK_TRACE_AGGREGATION_ENFORCEMENT_TYPE_MODE` (`severity_max`)

**Alerts** (`processors/risk/alerts/`, `risk/alerts/`)
- `RISK_ALERT_MIN_RISK_LEVEL` (`low`) — the floor; an unknown value stops the processor (exit 5)
- `RISK_ALERTS_TRIGGER_CHANNEL_NAME` (`dg_trace_risk_written`) — migration 0023's
  trigger names the channel itself, so an override must change both
- `RISK_ALERTS_POLL_FALLBACK_INTERVAL_SECONDS` (`10`)
- `RISK_RULES_SOURCE` — the catalog alert titles name rules from (the
  `opa-policy` ConfigMap in-cluster, as for `/risk/rules`)
- Not consumed yet (dedup strategies and volume limits, issue #105):
  `RISK_ALERT_DEDUP_STRATEGY` (`time_window,risk_threshold`),
  `RISK_ALERT_DEDUP_TIME_WINDOW_MINUTES` (`5`), `RISK_ALERT_MAX_DAILY_ALERTS` (`1000`),
  `RISK_ALERT_VOLUME_WARNING_PCT` (`90`)

**Storage** (not consumed yet)
- `RISK_STORAGE_RETENTION_DAYS` (`365`)

**API pagination limits** (`risk/api/*_routes.py`) — each has a `_DEFAULT_LIMIT` /
`_MAX_LIMIT` pair: `RISK_API_RISK_RULES_*` (50/200),
`RISK_API_RISK_INTERACTIONS_*` (50/500), `RISK_API_RISK_INTERACTIONS_HISTORY_*`
(50/500), `RISK_API_RISK_TRACES_*` (50/200),
`RISK_API_RISK_TRACES_HISTORY_*` (50/200), `RISK_API_RISK_ALERTS_*` (50/200),
`RISK_API_METRICS_TOP_RULES_*` (10/50), `RISK_API_METRICS_TOP_TRACES_*` (10/50)

**Metrics refresh**
- `RISK_METRICS_REFRESH_INTERVAL_SECONDS` (`300`)

**Shared with every processor in this repo**
- `DATABASE_URL` (required), `LOG_LEVEL` (`INFO`),
  `LEG_READY_METRICS_PORT` (`9094`),
  `RISK_TRACE_TRIGGER_METRICS_PORT` (`9095`),
  `RISK_ALERTS_METRICS_PORT` (`9096`)

`tests/risk/test_config.py` asserts the `risk/config.py` defaults and, for most of them, an env override.

## Testing

```sh
# unit + integration tests, OPA-dependent tests excluded (the default)
uv run pytest

# include the OPA-dependent tests (needs a running podman/docker daemon —
# spins up a real openpolicyagent/opa container via testcontainers)
uv run pytest -m opa
```

OPA-dependent tests are marked `@pytest.mark.opa` (for example
`tests/risk/rules/test_policy_text_scenarios.py`; the compiler's own OPA tests are
sentry's, `tests/data_rules/test_rego_opa.py` in s-and-p-team/sentry) and are **deselected by default** via
`pyproject.toml`'s `addopts = "-ra -m 'not opa'"`. Run them explicitly with
`-m opa` when changing anything under `risk/rules/` (the JSON→Rego compiler,
the combining semantics, or the catalog itself) — these tests bridge the
compiler's output against a live OPA evaluating the real, shipped catalog,
which the mocked/pure-Python tests cannot verify.

Relevant test locations:
- `tests/risk/test_config.py` — config defaults and overrides
- `tests/risk/rules/test_policy_text_scenarios.py` — the 46 scenarios through dg's write path and a live OPA (`-m opa`)
- `tests/risk/engine/test_anchor_facts.py` — anchor-fact extraction, evidence
  gathering (no OPA needed)
- `tests/risk/engine/test_compute.py`, `test_trace_compute.py`
  — engine unit tests
- `tests/risk/alerts/` — alert generation, supersession, title/description,
  and the two concurrency guards
- `tests/processors/risk/trace_trigger/test_driver.py`,
  `tests/processors/risk/alerts/test_driver.py`,
  `tests/processors/leg_ready/` (via `tests/processors/leg_ready/test_risk_observer.py`)
  — processor-level driver tests
- `tests/deploy/test_risk_manifests.py`, `test_opa_manifest.py` — k8s manifest
  validation

## Database tables

| Table | Written by | Purpose |
| --- | --- | --- |
| `interaction_policy_decisions` | `risk/engine/compute.py` | Cached OPA decisions, keyed by evidence fingerprint |
| `interaction_risk_records` | `risk/engine/compute.py` | Versioned per-interaction risk verdicts |
| `interaction_risk_tiers` | `risk/engine/compute.py` | The tier that decided each record version, and whether it is a late finding; one row per version |
| `trace_risk_records` | `risk/engine/trace_compute.py` | Versioned per-trace aggregated risk verdicts |
| `alerts` | `risk/alerts/generate.py` | Alert records: one open alert per trace, superseded when its level rises |
| `risk_recompute_requests` | `processors/label_lineage` | Interactions whose inherited labels changed; drained (and deleted) by leg-ready with `RISK_INHERITED_LABELS=on` |

The risk records are append-only/versioned (`alerts` changes only
`duplicate_count` and `superseded_by` on an existing row), all FK-free by convention (mirrors the derived
`interactions`/`entities` tables — see `CONTEXT.md`'s **Interaction risk
record** entry). The one exception is `interaction_risk_tiers`: each row references the record
version it describes and is deleted with it, so the two tables are truncated together (migration 0033
says why the convention's reason does not apply). `processor_state` rows for `leg_ready`,
`risk_trace_trigger` and `risk_alerts` are created on first cursor advance,
not seeded by migration.

## HTTP API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/risk/interactions` | List current-version interaction risk records |
| `GET` | `/risk/interactions/{interaction_id}` | Current-version record for one interaction |
| `GET` | `/risk/interactions/{interaction_id}/history` | Every version, oldest-first |
| `GET` | `/risk/traces` | List current-version trace risk records |
| `GET` | `/risk/traces/{trace_id}` | The **Forest**: trace risk + nested interactions + legs |
| `GET` | `/risk/traces/{trace_id}/history` | Every trace-risk version, oldest-first |
| `GET` | `/risk/alerts` | List alerts, newest first; superseded ones only with `include_superseded=true` |
| `GET` | `/risk/alerts/by-status/{status}` | `/risk/alerts` with `status` taken from the path |
| `GET` | `/risk/alerts/by-risk-level/{risk_level}` | `/risk/alerts` with `risk_level` taken from the path |
| `GET` | `/risk/alerts/by-enforcement-type/{enforcement_type}` | `/risk/alerts` with `enforcement_type` taken from the path |
| `GET` | `/risk/alerts/{alert_id}` | One alert, superseded or not |
| `GET` | `/risk/rules` | List the rule catalog |
| `GET` | `/risk/rules/categories` | Rule category counts |
| `GET` | `/risk/rules/{rule_id}` | One rule's detail |
| `GET` | `/risk/metrics/summary` | Dashboard summary |
| `GET` | `/risk/metrics/risk-distribution` | Records by risk level |
| `GET` | `/risk/metrics/enforcement-distribution` | Records by enforcement type |
| `GET` | `/risk/metrics/top-rules` | Rules fired, most severe first, then by traces |
| `GET` | `/risk/metrics/top-traces` | Highest-risk traces |
| `GET` | `/risk/metrics/risk-by-category` | Records by rule category |

All routes are registered on the same Starlette app as `/api/*`
(`data_governance.api.build_app()`), but the import direction is one-way —
`data_governance.api` may import from `data_governance.risk.api`, never the
reverse — so the risk surface stays usable by non-UI consumers.
