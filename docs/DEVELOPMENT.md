# Development

Local development, testing, and internals for data-governance. For what DG is
and how to deploy it, see the [README](../README.md).

## Repo layout

```
data_governance/
  db/                 # Layer 1: generic Postgres wrapper (ADR-0005)
    migrate.py        # `python -m data_governance.db.migrate`
    migrations/       # Alembic migrations (raw SQL, no ORM — ADR-0002)
      env.py
      versions/
  processors/
    otlp_receiver/    # P-otel-receiver (Layer 2 + transport, grown over many issues)
    interactions/     # derives interactions from the spans stream
    classification/   # classifies payloads (content-addressed)
    data_lineage/     # derives data-lineage edges
  risk/               # risk engine, OPA rule catalog, /risk/* API — see
                       # data_governance/risk/README.md
tests/
  db/
    test_db.py        # Layer 1 tests against real Postgres
    test_migrations.py # Baseline migration + migrate CLI tests
docs/                 # PROJECT.md, ADRs, this file
demos/                # scripted demos on a running cluster: runbook + tools per demo
alembic.ini
pyproject.toml
```

## Tooling

- **Python 3.11+** (matches modern psycopg 3 / Alembic; CI runs 3.11).
- **Package manager / runner: `uv`.** `uv sync` installs runtime + dev
  dependencies into `.venv`. `uv run pytest` to test, `uv run python -m
  data_governance.db.migrate` to apply migrations.
- **Postgres driver: psycopg 3 + psycopg_pool** (per ADR-0005). Async is
  available in psycopg 3 but the v1 db module is sync — async is not yet needed
  and adding it speculatively widens the surface.
- **Migrations: Alembic without SQLAlchemy ORM** (per ADR-0002). Raw SQL via
  `op.execute(...)`. The schema is the source of truth, not Python models.
  For deployments created from the main or risk branch, follow the
  [combined-schema upgrade procedure](migrations-main-risk.md).
- **Tests: pytest + testcontainers-python.** Each test session starts a
  throwaway Postgres container; tests get a fresh database per test. No mocking
  of Postgres — that is the whole point of the layered design (Layer 1's job is
  "be a real-Postgres wrapper", and a mocked test of it would only assert the
  mock).

## sentry

dg depends on sentry (`s-and-p-team/sentry`), the platform-free core of Sentry's two
components: payload classification, the rule schema and the entity table, the rule
compiler and the policy-text checker, the destination catalogue, OPA's input and the
OPA client, and the rule and destination stores (s-and-p-team/sentry#13). dg keeps its
platform: the OTLP pipeline, Postgres and its migrations, the processors, the API,
the verdict service and the console, and its `RISK_*` settings, which it passes to
sentry as parameters.

- **Where it comes from.** `pyproject.toml` takes `sentry[postgres]` (and, in the
  `classification` extra, `sentry[classifier]`) from the public repo
  `https://github.com/s-and-p-team/sentry`, pinned to a commit (`rev` in
  `[tool.uv.sources]`); `uv sync` clones it, no token needed. The component installer
  compiles the OPA catalogue with the sentry `deploy/requirements-installer.txt` pins
  (`sentry @ https://github.com/s-and-p-team/sentry/archive/<sha>.tar.gz`), which must be
  the same commit (`tests/deploy/test_image_build.py` checks). To move dg onto a newer
  sentry, change both: `rev` in `pyproject.toml` and the `<sha>` in
  `deploy/requirements-installer.txt`, then `uv sync` (uv.lock is not committed). To work on both at
  once, swap the source locally for `{ path = "../sentry-core", editable = true }`;
  don't commit that.
- **torch** resolves to the CPU build on Linux (PyTorch's CPU index), as sentry's own
  `pyproject.toml` does; uv sources are not part of a wheel, so dg sets it too.
- **Images.** Both Containerfiles' builder stage installs git so `uv sync --frozen`
  clones sentry at the pinned commit; the runtime stage gets the venv only.
- **The old import paths still work.** The modules that moved
  (`processors/classification/{logic,projection,config,verdict,detector,model}`,
  `risk/rules/{rego,compile,combining,policy_text}`, `risk/engine/{utils,opa,labels,trace_aggregate}`,
  `label_lineage/{units,value,summary}`) are re-exports of sentry's; dg's own code
  imports sentry directly. A test patches sentry's module (`sentry.classification.verdict`,
  `sentry.data_rules.opa`, ...), never the re-export: patching a re-export changes
  nothing sentry calls. One keeps dg's default: `risk/rules/compile.compile_bundle()` with
  no path compiles dg's configured catalogue (`RISK_RULES_SOURCE`, as `risk/rules/catalog.py`
  selects it), as it did before the move; sentry's `compile_bundle()` with no path is sentry's
  packaged catalogue. With a path, both compile that file.
- **What dg keeps beside sentry's halves:** `risk/rules/catalog.py` (which catalogue:
  `RISK_RULES_SOURCE`), `risk/rules/written.py` (sentry's Postgres rule store on dg's
  pool, publishing on dg's OPA settings, the start-up publish and how the verdict
  service quotes the sentences stored with a decision), `risk/destinations.py` (the operator's file and patterns from
  `RISK_DESTINATIONS_SOURCE` and `RISK_INTERNAL_URL_WHITELIST_PATTERNS`, sentry's
  destination store on dg's pool, the live catalogue's cache) and
  `risk/engine/opa.py`'s `create_opa_client` on `RISK_OPA_*`.

## Running locally

```bash
# install
uv sync

# apply migrations (assumes DATABASE_URL is set)
export DATABASE_URL='postgresql://user:pass@host:5432/data_governance'
uv run python -m data_governance.db.migrate

# tests (requires Docker / Podman socket for testcontainers)
uv run pytest
```

## Two-span lineage

The sidecar-based lineage pipeline: the AuthBridge lineage sidecar captures each
agent turn as two facts-only spans per HTTP exchange, the interactions processor
derives them with `INTERACTIONS_ALGORITHM=sidecar`, and the DG UI renders the
per-request interaction forest. The AuthBridge sidecar plugin (the producer)
lives in the sibling `cortex` repo, while the **lineage-attach kit** that wires
it onto a workload (originally cortex PR #852) is **vendored into this repo** at
[`../deploy/lineage-attach/`](../deploy/lineage-attach/) — see
[ADR-0033](adr/0033-dg-sh-vendors-lineage-attach-proxy-default-one-trace.md).
The wire between producer and consumer is
[`sidecar-wire-contract.md`](sidecar-wire-contract.md).

## Loading a trace or a fixture

`tools/load_trace.py` replays a captured span fixture (a snapshot of `spans`
rows, e.g. `travel_agent_II.json`) through the live OTLP receiver over gRPC or
HTTP, exercising the full ingest path. (It rebuilds the OTLP protobuf by hand —
inverting `otlp_receiver/translate.py` — so fields the SDK exporter would drop
(`kind`, `Status`, `events`, `links`, `scope`, the `otlp` envelope) survive.
Unlike `load_fixture.py`, it talks only OTLP and never touches the database.)

Send it to the `data-governance-receiver` pod. In the Kind deployment its OTLP
ports aren't on the host, so port-forward first:

```sh
kubectl -n data-governance port-forward svc/data-governance-receiver 4317:4317 4318:4318 &
python tools/load_trace.py travel_agent_II                 # gRPC :4317 (default)
python tools/load_trace.py travel_agent_II --transport http  # HTTP :4318
python tools/load_trace.py travel_agent_II --dry-run         # build + count only
python tools/load_trace.py travel_agent_II --now             # shift times to now
python tools/load_trace.py travel_agent_II --reid --now      # fresh trace_id, shows in last-hour view
```

`--now` shifts all timestamps by one offset so the trace ends now (durations
preserved), making it read as just-arrived in the UI.

`--reid` rewrites the trace onto a fresh random `trace_id` + `span_id`s before
sending (printing the new id), so re-loading a fixture you have already ingested
reads as genuinely new data — a plain re-replay is a no-op because span upserts
are finalization-only and the interactions cursor has already passed those seqs.
Ids a span names inside itself (`lineage.exchange.id`, links, event attributes,
a `tracestate` member such as `lineage-parent` on an application's own spans)
follow the rewrite, so the copy is a trace the producers could have emitted.

Takes a full path, `*.json` path, or bare stem. Override the target with
`--endpoint` (gRPC wants a bare `host:port`, HTTP wants a full URL):

```sh
python tools/load_trace.py travel_agent_II --endpoint otel-collector:4317
python tools/load_trace.py travel_agent_II --transport http --endpoint http://otel-collector:4318
```

On a transport or receiver error (e.g. gRPC `UNAVAILABLE`, or HTTP 503 when the
receiver's DB is down — ADR-0003) the tool exits non-zero with a `retryable, no
spans persisted` message rather than a raw traceback.

A fixture is a JSON array of span objects, one per span, mirroring the `spans`
columns. Required per span: `trace_id` (32-hex), `span_id` (16-hex), `name`,
`started_at` (ISO-8601). Optional: `parent_id` (16-hex; omit/`null` for a root),
`kind` (`INTERNAL`/`SERVER`/`CLIENT`/`PRODUCER`/`CONSUMER`), `ended_at`,
`error` (`true`/`false`/`null`), `status_message`, `service_name`,
`attributes` (object), `events`/`links` (arrays), `scope` (`{name, version,
attributes}`), `resource_attributes` (object), `otlp` (envelope: `flags`,
`trace_state`, `dropped_*_count`). DB-assigned columns (`seq`, `arrival_seq`,
`observed_at`) may be present but are ignored on replay.
