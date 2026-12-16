# Codex/Cortex capture pilot

Use a Podman-backed Kind cluster named `dg` (`kind-dg`). Deploy DG in
`data-governance` and disposable pilot pods in `harnesses`. Each pilot pod
pairs the configured Codex image with a Cortex container and keeps its own
workspace and session state. Existing terminal and browser services stay
available during the isolated preview.

The Codex image supplies the provider configuration and `harness-shell`.
Set the provider hostname and the Kubernetes Secret resource name for your
installation when rendering the pod. Each Cortex startup registers a fresh
producer instance under the stable Source ID before it starts accepting captures.
Pod volumes retain Codex sessions and the Cortex CA across a sidecar container
restart. The containers share the public trust bundle and current producer
identity.

## Build and start

Run from the DG repository root. The DG API, capture worker and migration
images must ship the same Alembic head. Confirm the target DG deployments are
ready before sending a model turn. For a shared DG installation, include its
database-connected workloads when planning a schema upgrade because each
process checks the compiled revision at startup.

Set `CORTEX_BINARY` to the retained capture-capable producer artifact and
`CORTEX_RUNTIME` to the approved local Python 3 runtime image with CA
certificates. The Containerfile checks the original executable's SHA-256. Set `CODEX_IMAGE`
to the configured Codex image, `PROVIDER_HOST` to the provider's DNS name, and
`MODEL_SECRET` to the Secret name in `harnesses`. Set `CODEX_HOME` if your image
requires a specific container home directory. The example names below are
placeholders. Load the configured Codex image into Kind before rendering.

```sh
pilot_dir=deploy/cortex-capture-pilot
pilot_build=$(mktemp -d)
cp "$pilot_dir/Containerfile" "$pilot_dir/launch-cortex.py" "$pilot_build/"
cp "$CORTEX_BINARY" "$pilot_build/cortex"
pilot_image=localhost/cortex:dg-capture-1d789d2072fd-registration
podman build --pull=never --build-arg "CORTEX_RUNTIME=$CORTEX_RUNTIME" \
    -t "$pilot_image" "$pilot_build"
podman save -o "$pilot_build/cortex.tar" "$pilot_image"
KIND_EXPERIMENTAL_PROVIDER=podman kind load image-archive --name dg "$pilot_build/cortex.tar"

python3 "$pilot_dir/render.py" --name codex-cortex-pilot-a \
    --codex-image "$CODEX_IMAGE" --cortex-image "$pilot_image" \
    --provider-host "$PROVIDER_HOST" --model-secret "$MODEL_SECRET" \
    --codex-home "${CODEX_HOME:-/var/lib/codex-pilot}" |
  kubectl --context kind-dg apply -f -
kubectl --context kind-dg -n harnesses wait --for=condition=Ready \
    pod/codex-cortex-pilot-a --timeout=120s
```

Use a Kind version compatible with the existing node. Repeat the render
command with another `--name` to create an independent pair for parallel
testing. A targeted NetworkPolicy admits the pilot pods to the existing DG
API service on TCP 8080, alongside the existing browser route. The direct
producer URL is plain HTTP to the DG service DNS name and the producer uses
HTTP/1.1.

## Register Cortex Sources

Each rendered pod uses its hostname as its Source ID by default. The hostname
is the pod name in this pilot and stays the same across container restarts.
Use `--source-id` when the source must keep its identity across replacements
with different pod names or when it owns existing capture history. Source IDs
use lowercase letters, numbers, and internal hyphens, up to 63 characters.
The ID `events` is reserved. Use `--display-name` to supply a name for the
Sources screen. The launcher uses the pod name when no name is supplied.

The launcher registers with `PUT /api/v1/sources/<source-id>/instances/<instance-id>`
using `{"display_name":"<name>"}`. A successful HTTP 200 or 201 echoes the
source and instance IDs. The Source appears in DG before its first capture.
The human-review plugin sends captures beneath the same URL. The launcher
retries transient startup failures with the same instance ID and exits if
registration is rejected or the startup retries run out. After startup,
`/run/pilot/producer.json` contains the current source and instance IDs.

Deploy the registration-capable DG API before switching producer images. For
an existing bare pod that owns the legacy `cortex` history, retain `cortex` as
its explicit Source ID. For future manifests pass `--source-id cortex` to
`render.py`. To upgrade a running bare pod by changing only its Cortex image,
derive a variant from the same launcher image with `ENV DG_CAPTURE_SOURCE_ID=cortex`.
Load that variant into Kind and set the `cortex` container image on the existing
pod to preserve its `emptyDir` volumes. Use the stock launcher image for pods
that should register under their own names. The launcher accepts
`DG_CAPTURE_SOURCE_ID` and `DG_CAPTURE_SOURCE_DISPLAY_NAME` as image or
container environment defaults. Explicit launcher arguments take precedence.

An explicit `DG_CORTEX_SOURCE_NAMES` map entry on the API overrides a sender's
display name. The map also supports older direct clients that do not register.
New senders can register any valid, unused Source ID without adding a map entry.

The pilot’s agreed navigation and capture-panel behavior are described in the
[source and session UI design](source-session-ui.md).

## Isolated preview

This path uses the repository's API, PostgreSQL and capture worker manifests
with separate `dg399-preview` resource names and a private 1 GiB PVC. Create
the preview Secret once. For later preview-only updates reuse that Secret and
the PVC, rebuild and import the matching API image, and rerender the manifests.

```sh
python3 -c 'import secrets; print("POSTGRES_DB=data_governance\nPOSTGRES_USER=data_governance\nPOSTGRES_PASSWORD=" + secrets.token_hex(24))' |
  kubectl --context kind-dg -n data-governance create secret generic dg399-preview-postgres \
    --from-env-file=/dev/stdin
python deploy/cortex-capture-pilot/render-preview.py --image "$DG_IMAGE" |
  kubectl --context kind-dg -n data-governance apply -f -
kubectl --context kind-dg -n data-governance rollout status \
  statefulset/dg399-preview-postgres deployment/dg399-preview-api deployment/dg399-preview-worker
kubectl --context kind-dg -n data-governance port-forward --address 127.0.0.1 \
  service/dg399-preview-api 18080:8080
```

Use the DG project's Python environment for the preview renderer. Render
the Codex/Cortex pod with `--dg-service dg399-preview-api` and an unused pilot
pod name. Use `--origin http://127.0.0.1:18080` with `smoke.py` and open
`http://127.0.0.1:18080/ui/` where the port-forward is running. Restart the
preview port-forward after replacing the preview API pod.
For a preview with legacy clients, export `DG_CORTEX_SOURCE_NAMES` before
running the renderer to carry the optional API map into the preview deployment.

For browser and classifier acceptance, build the API image with the matching
Source UI and build the classifier image with the offline model. Use the same
DG source and Alembic revision for both. First apply the API/worker preview as
above and wait for its rollout. Then add the production analysis processors
and an isolated OPA deployment from the shipped policy catalog.

```sh
python deploy/cortex-capture-pilot/render-preview.py --image "$DG_IMAGE" \
  --classification-image "$CLASSIFICATION_IMAGE" |
  kubectl --context kind-dg -n data-governance apply -f -
python deploy/cortex-capture-pilot/verify-analysis.py --origin "$DG_ORIGIN"
```

The [corrected Kind acceptance](verification-416-corrected.md) records the reviewed runtime, configured producer, browser and real analysis runs. The [original acceptance](verification-416.md) preserves the earlier matched build and measurements.

The analysis verifier uses the public capture API to submit both phases of
a public and a sensitive text exchange. It checks current Source-scoped
analysis, native payload hashes, Raw fidelity, classification coverage and
readiness, lineage, policy, and independent Cortex permissions. The classifier
must run with its baked model enabled. See [the synthetic analysis run](verification-411.md).

## Reprocessing failed work

Source diagnostics report whether a parse is queued, running, failed, complete or
unavailable. For a failed parse, POST to its `links.reprocess` with the
`processing.last_failure.attempt_id` as `attempt_id` and the displayed
`input_revision`.

For a failed native classification, POST to the leg's `links.reprocess` with
`failure.attempt_id` as `attempt_id` and the analysis read's
`publication_revision` and `publication_token`. Both operations return HTTP 202
when queued and HTTP
409 when another attempt or a different input is current. A retry retains the
previous failure. Cortex permission remains the one recorded during capture.

Policy rules can match `classification_failure_reason` with
`model_load_failed`, `inference_failed` or `worker_lost`. Unhandled
classification failures use
`runtime_enforcement_mode.classification_failure_enforcement_type`, which
defaults to `block`.

## Smoke and restart

```sh
python3 deploy/cortex-capture-pilot/smoke.py codex-cortex-pilot-a --origin "$DG_ORIGIN"
kubectl --context kind-dg -n harnesses exec -it codex-cortex-pilot-a -c codex -- \
    /usr/local/bin/harness-shell
```

Set `DG_ORIGIN` to your DG read origin, such as `http://127.0.0.1:18080`
for the preview or `http://127.0.0.1:8080` for a locally available DG service.
The smoke check sends one synthetic marker prompt through the configured
provider, compares Codex's reply, and verifies the automatic permissions,
paired diagnostic IDs, response EOF, and Raw lengths and hashes. It reads the
current source and instance IDs from the pod. Use `--source-id` to check an
expected source or supply the ID for a legacy launcher with a custom source.
Its output contains only synthetic evidence and public read links.

Record the pilot's instance and thread from the smoke result. For the
isolated preview, restart its API and worker, wait for both rollouts, and
reopen the port-forward. Run the smoke again. The producer instance should
match. Confirm the previous diagnostic and Raw links are still readable.

```sh
kubectl --context kind-dg -n data-governance rollout restart \
  deployment/dg399-preview-api deployment/dg399-preview-worker
kubectl --context kind-dg -n data-governance rollout status \
  deployment/dg399-preview-api deployment/dg399-preview-worker
```

To restart just Cortex, run
`kubectl --context kind-dg -n harnesses exec codex-cortex-pilot-a -c cortex -- sh -c 'kill -TERM 1'`.
Wait until the Cortex restart count increases, the pod is Ready, and
`/run/pilot/instance` contains a different ID. Then run
`python3 deploy/cortex-capture-pilot/smoke.py codex-cortex-pilot-a --origin "$DG_ORIGIN" --resume <thread-id>`.
The same Codex thread should report the new producer instance under the same
Source ID. Run another pilot pod for a second independent thread. Use each
synthetic pod's source and instance IDs to filter DG API access logs when
checking HTTP/1.1 and control statuses.

When finished, delete the disposable pilot pods by their explicit names and
their rendered NetworkPolicy from `data-governance`. The preview policy is
`dg399-preview-api-cortex-pilot-ingress`. See the [recorded Kind pilot](verification-399.md).

## Retract or rebuild native Source publications

Use the matching DG capture-worker environment with `DATABASE_URL` pointing
to the intended database. Copy a capture UUID from the Cortex Source
diagnostics. Either phase's UUID selects the whole exchange. Supply its
stable Source ID in place of `cortex` for a named producer.

```sh
python -m data_governance.processors.capture retract cortex <capture-uuid>
python -m data_governance.processors.capture rebuild cortex
```

Retraction atomically withdraws the exchange and its owned native
contributions. The command returns the producer/exchange IDs and the native
interaction IDs it withdrew. Surviving reports and participants can still
support an interaction, and references reflect the remaining evidence.
Source diagnostics, Raw, permissions, and analysis history remain readable.
Later capture phases are interpreted while the exchange stays withdrawn.

Rebuild queues retained phases across the Cortex Source, including withdrawn
exchanges and previously failed phases whose bodies are kept. The capture
worker republishes each exchange as work completes, then the downstream
processors refresh analysis. Check current interactions and analysis through
the Source detail links.

## Remove retained capture content

Use the capture worker's database and response-window configuration. Set
`RISK_INHERITED_LABELS` to the mode used by the risk worker, so cleanup checks
the same correction work. Copy the exact phase UUID from Cortex Source
diagnostics and use that Source's stable ID.

```sh
python -m data_governance.processors.capture cleanup cortex <capture-uuid>
python -m data_governance.processors.capture cleanup cortex <capture-uuid> --metadata
```

The first command removes the selected phase's original bytes and parsed
values. Retained capture metadata and replay decisions remain readable.
Existing Raw, item and value links return HTTP 410 `content_removed`.
Previously published native payloads retain their own availability. The
command reports a count of zero if the selected phase's bodies were already
removed.

The `--metadata` command releases both phases of the selected exchange when
the control windows have ended and no native publication, analysis history,
or retained reference depends on them. It removes the diagnostics and
replay bindings. New submissions can then reuse those external IDs with new
capture UUIDs. A Raw prefix token from the prior capture cannot read their
bytes.

Both commands refuse when the exchange is open, its response is still
expected, or related processing has outstanding work. Refusals return
a nonzero exit status and identify the blocker as `capture_active`,
`processing_pending`, or `capture_referenced`.
