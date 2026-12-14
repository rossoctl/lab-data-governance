# Final Cortex capture pilot on Kind

The [corrected-runtime rerun](verification-416-corrected.md) is the current acceptance record. This report preserves the original `23fed77` experiment.

The final runtime used DG `23fed77c42bdc9f09cc1e1b2f6682e499a298f0a` and one Alembic head, `0044_source_live`. The `dg399-preview-*` workloads ran in `data-governance` on the existing `kind-dg` cluster with their own PostgreSQL 16.16 database and PVC. Only preview workloads were scaled down for their database migration. Three disposable pairs ran in `harnesses`. The existing port-8080 DG route on `127.0.0.1` continued returning `200 ok` and the existing terminal service remained active.

## Build and routing

| Component | Build and live identity |
| --- | --- |
| API/UI, migration, capture, readiness, data lineage, label lineage and trace risk | `localhost/data-governance/receiver:capture-416-23fed77` · configuration `sha256:b29be5f8acf9d7d52e830e1435cceba0e132860bbcafa95b53a728a2da63dcfb` · deployment manifest `sha256:fefb904fe02c29c4c57e5c18b4037d07e50ee94f0dcba2ecc1cef96f604071fe` |
| Classifier and its migration | `localhost/data-governance/classification:capture-416-23fed77` · configuration `sha256:faf47e6f9898343b0668f251e6610c526f72b2e862a78cc6a7780bed2fdd30fc` · deployment manifest `sha256:570592530afc5773c2eca97ede5e4662ab991d531586347832916e7e55e16aa7` |
| Private policy | OPA `1.19.0` · deployment manifest `sha256:e0c6e67aea0e65aa86d8d3b546e2ba455ac8242b224a048ea3a9c15450960043` · rendered Rego SHA-256 `6a1eb84d6a60fdac834d40f2b205302dd723e482e21918fefe8b23e9eb8a7e94` · rules SHA-256 `eafe26db42aa30f0228c9a593d5b30fbd1261f1541f74267dcf41c7e91aa7cf7` |
| Codex | `0.172.0` · configured image `localhost/codex-cortex:base-cve-20261210-combined` · deployment manifest `sha256:03fed06c3f7a62620dfd4810d2aa513e43205865e07aa5deaad6785e53b25c96` |
| Cortex | `localhost/cortex:dg-capture-1d789d2072fd` · deployment manifest `sha256:8564d6ba3d633038946139eb4dfc9d1d31443917be4f690637ef029a12f547be` · executable SHA-256 `1d789d2072fd2c6922095ae11661893f7e83051a0212727cd95abdea8ac65bdc` |

Both DG images replaced `/app/data_governance` and `alembic.ini` with files from the same exact Git archive. The API image also replaced the bundled UI with the snapshot's TypeScript/Vite build, using Node 24.24.0, npm 11.21.3 and `npm ci --offline` from that archive's `ui/package-lock.json`. The UI build used the full revision as `APP_VERSION` and served `index-CQFdwq6B.js` from `/ui/` with SHA-256 `d3e89c17ff88b9ff6c9c8d1109af0b9b3a816c3573ea4efee4aeb8506643f916`, matching the built file. The retained hardened Python runtime and dependency environments came from the `base-cve-20261210` receiver and classifier images, configurations `sha256:6440e445642ee9954484dd47b3af7eb832fa52ce31deadd1e0a54c04bd80efe2` and `sha256:08c67e2cd9eba690e7dee3a9a48d222ecb61903d32886b331b3a8ee040e94262`. The host's stale `uv.lock` could not validate the current dependency declarations offline. The pilot reused the installed dependencies in those bases, including `jsonschema 4.26.0`, `alembic 1.18.4`, CPU `torch 2.13.0+cpu` and `transformers 4.57.6` where applicable.

`ModelDetector` loaded `RobertaForTokenClassification` and `RobertaTokenizerFast` and ran a public prose inference with the container network disabled. The baked model weight was 496,727,036 bytes with SHA-256 `cbe2bfe2e71012e65bc9178a2e92d456473c3dbe0c360e96f2a9e5a997f7f489`, byte-matching the materialized repository weight. The deployed worker logged `classification NER model loaded (model_version=2)`. The preview enabled inherited labels for readiness and API reads.

The direct Cortex URL used HTTP/1.1 to the preview Service. The launch configuration used a process-scoped instance prefix, 4 capture admissions per Cortex, fail-closed errors, 32 MiB request and 10 MiB response bounds, 10-second write timeout, 2-second detached Cancel and 5-minute decision deadline. The DG envelope limit was 64 KiB and its independent interpretation limit was 256 KiB per phase. The Codex baseline used the configured LiteLLM Responses model `azure/gpt-6.1-sol` with effective wire reasoning `low` and `context: all_turns`. All live turns used the unchanged provider, credentials, workspace tools and effective collaboration flags. `codex features list` showed `multi_agent=true` and `multi_agent_v2=false`, while the baseline wire advertised `collaboration.send_message`, `spawn_agent`, `followup_task` and `wait_agent`. No flag override was needed.

## Live configured turns

The standalone conversation returned the exact synthetic marker. After terminating the Cortex process for pair B, its restart count increased to 1 while Codex stayed at 0. The next exact reply used `codex exec ... resume` with the same reported thread `01a260e4-ba98-7720-abec-7a8d80d6419b`. The native caller `9020e69a956b5ca284c52d4b287e5c49`, model `1f8d1a3bb4315383be496fa5988530b0` and Source thread URL stayed the same. Each exchange had distinct Raw bytes and native IDs. All four phases reported Cortex Allow and both responses reported Ready/EOF. [Conversation in the Source UI](http://127.0.0.2:8080/ui/sources/cortex/sessions/5e32d233445b5de7bc33b466c5b99220/threads/000ebac79b4c518e9deeb8c84f4d5a96/exchanges/4fe434757a365519af667fdb0f4dd9dd) · [Resumed exchange](http://127.0.0.2:8080/ui/sources/cortex/sessions/5e32d233445b5de7bc33b466c5b99220/threads/000ebac79b4c518e9deeb8c84f4d5a96/exchanges/c6c8fef3ce8f5288b64c31098dc0f5cb)

| Turn | Producer instance | Request and response Raw bytes | Native Source interaction |
| --- | --- | --- | --- |
| Original, 9.874 seconds | `95ae8626f3da4fa8907299b03d39bced` | 56,680 / 85,174 | [`341abdee90265450bb00be97bc4c5657`](http://127.0.0.2:8080/api/sources/cortex/interactions/341abdee90265450bb00be97bc4c5657) |
| Resume, 9.144 seconds | `2a0e8918f50f4690a3c831914a963565` | 57,131 / 85,430 | [`3442a91ffd5952bb8791e725d3168426`](http://127.0.0.2:8080/api/sources/cortex/interactions/3442a91ffd5952bb8791e725d3168426) |

In the peer test, `/root/sender` and `/root/recipient` had different reported threads, `01a260e2-783a-7910-9f59-f60d5bb6ef53` and `01a260e2-5799-79c2-b7fe-d365a15dbb1e`. Both reported session `01a260e2-4573-7801-a815-851052fccf27` on instance `5c87e9daee674f248e23066487ec8b5d`. The recipient first replied PARKED. The sender then generated a synthetic token inside the configured JavaScript tool. The full token was absent from the recipient's entire initial Raw request, including inherited history. The recipient's later assistant reply matched the generated output byte for byte. The root's followup instruction contained no token. [Recipient exchange in the Source UI](http://127.0.0.2:8080/ui/sources/cortex/sessions/9d60c123dc7a56f5b286744dae013c97/threads/da6791f352ff57edb84c35b29eb3d10d/exchanges/a16074e13b6c5723bbb8bc71745da9a2)

| Peer evidence | Captured bytes | Public diagnostic |
| --- | ---: | --- |
| Recipient initial request | 63,518 | [`1be97ccff0fc43a888e0373598e7931b`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/1be97ccff0fc43a888e0373598e7931b) |
| Sender token-generation proposal | 84,346 | [`c79a417509544227af59ff0ed98e8b56`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/c79a417509544227af59ff0ed98e8b56) |
| Later requested output for that proposal | 57,100 | [`13d74056b21548a9844c2bc9592a0eab`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/13d74056b21548a9844c2bc9592a0eab) |
| Sender's later request with coordination call and empty reported output | 57,661 | [`60a515eeb11e41399178daadddfb6dc3`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/60a515eeb11e41399178daadddfb6dc3) |
| Recipient request with native wire `agent_message` | 64,757 | [`d7cf2e73f1ee4d71a993e3e9ad4d43d8`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/d7cf2e73f1ee4d71a993e3e9ad4d43d8) |
| Recipient assistant response with exact token | 85,961 | [`a676cc2eb1f34a5c81533d5a982ad4b5`](http://127.0.0.2:8080/api/sources/cortex/diagnostics/a676cc2eb1f34a5c81533d5a982ad4b5) |

The token-generation proposal and subsequent `custom_tool_call_output` share exact `call_U5kJleopzDMpqMCtXvsh1TOC`. The Source tool interaction has a response-origin proposal mapped to its native request leg, and a later request-origin reported output mapped to its native response leg. Its typed source value equals the full wire output. Caller and reporter were the sender agent `2225da591c005e1e9da31e8af44b653c`. [Tool interaction](http://127.0.0.2:8080/api/sources/cortex/interactions/879c491fc5c05610a39974bca7f5c016)

The coordination tool call `call_mK5sQNUI0w6CJAZDnWHt2GK6` has an empty `function_call_output` in the sender's next request. The separate recipient request's wire item `amsg_01a260e2-b2cf-7dd2-9822-361c73f62fdf` explicitly reports the sender and recipient. It has ordered `input_text` and `encrypted_content` parts. The encrypted part matches the sender's serialized coordination argument byte for byte, SHA-256 `b16b0e18916bbed981fc81e71247ba2a85a589734d278e12fd460f6ac2f7d217`. DG published two forward request legs with the same native payload SHA-256 `c8034ce1061deeb42806018b64966d147fe62e5bb734884da6e870876f45b455`. The routes connect sender `2225da591c005e1e9da31e8af44b653c` → `agent_message` tool `4d79aa7394565944a57a5755a23772e1` → recipient `185f1f0631be5cb188328b48459a13a8`. They link the same captured item and report execution and delivery as unknown. The assistant's actual token reply supplies separate receipt evidence. [Sender to tool](http://127.0.0.2:8080/api/sources/cortex/interactions/1c2b787ead4956048687aa5197118ee0) · [Tool to recipient](http://127.0.0.2:8080/api/sources/cortex/interactions/a685a433bdc95bc9ba29761d9408a176)

The first collaboration attempt inherited a marker from its root prompt. A second attempt tried to generate an independent token through the shell and received a `bwrap` user-namespace permission error. The successful third attempt used the existing JavaScript tool with no nested shell commands. The baseline Responses SSE phases often reported Limited with available projection at 77–90 KiB. The selected recipient response reported `identity_limit` for an oversized provider `/response/id`, with its selected text represented. The exact bounded tool proposals, results and recipient response above remained readable.

## Three concurrent configured producers

Each pair used `functions.exec` once to evaluate `text()` over a distinct synthetic token, then returned exactly its printed result. The verifier released the three starts from one barrier. Their first durable exchange intervals overlapped for **2.665 seconds** between `17:03:11.095878Z` and `17:03:13.761085Z` on December 10, 2026. All 12 phases reached capture-processing completion with reciprocal request/response pairing, exact Raw lengths and digests, allowed controls and response EOF.

| Pair | Producer | Reported session and thread | CLI wall time | Source tool interaction |
| --- | --- | --- | ---: | --- |
| A | `5c87e9daee674f248e23066487ec8b5d` | `01a260e8-a846-7762-bd10-a34cd278c56e` | 9.127 s | [`a9b0e8bdc23c5095aaf2edad1eae0028`](http://127.0.0.2:8080/api/sources/cortex/interactions/a9b0e8bdc23c5095aaf2edad1eae0028) |
| B | `2a0e8918f50f4690a3c831914a963565` | `01a260e8-a7aa-7a40-bc93-d94eab5f6ca3` | 9.167 s | [`60f0ad32969957c691b6aa12cbc4d83d`](http://127.0.0.2:8080/api/sources/cortex/interactions/60f0ad32969957c691b6aa12cbc4d83d) |
| C | `625e3eb93ea641b592273043ddbb2bbd` | `01a260e8-a8dd-7541-82c5-df97413e6016` | 10.957 s | [`7fe9f6689e51502dad5c7645ca423b7b`](http://127.0.0.2:8080/api/sources/cortex/interactions/7fe9f6689e51502dad5c7645ca423b7b) |

The interactions resolve different original callers and reported call IDs to a single shared `exec` entity `5832b47cc6335a65b123b6500808ce0b` in the Cortex Source. The verifier checks the complete typed output variant from each later request alongside the wire's separate literal report, and rejects a control lookup through a different producer namespace with HTTP `404`. The cohort's real producer access log shows four `201` Creates, four `200` Waits, two `200` Readies per pair and 50/49/44 `200` Appends over HTTP/1.1. The successful producer writes completed within Cortex's configured 10-second client deadline. Successful decisions completed within its configured five-minute deadline. The stock access log supplies statuses and request protocol. A distinct synthetic client measurement through the host port-forward measured Create `19.31–108.98 ms`, Append `17.56–53.97 ms`, Ready `7.37–8.66 ms`, immediate successful Wait `9.25–23.91 ms` and Cancel `16.75–35.01 ms`. These are client round trips for the public synthetic control verifier.

The Kubelet summary API provided seven samples at two-second polling intervals during the cohort. CPU is sampled millicores and memory is sampled working-set MiB. The classifier was also draining retained work during the cohort.

| Containers | Peak CPU / memory | Requests and limits |
| --- | --- | --- |
| Codex A / B / C | 49.8 / 80.6 · 77.2 / 18.7 · 76.5 / 43.6 | Each 100m and 256 MiB requested, 2 CPU and 2 GiB limited |
| Cortex A / B / C | 210.6 / 41.0 · 212.4 / 31.7 · 198.7 / 51.9 | Each 100m and 256 MiB requested, 2 CPU and 1 GiB limited |
| Preview API | 30.5 / 63.7 | 50m and 128 MiB requested, 512 MiB limited |
| Capture worker | 2.4 / 51.1 | No resource envelope in the checked-in preview manifest |
| Classifier | 2,974.4 / 1,256.9 | 500m and 1 GiB requested, 3 GiB limited |
| PostgreSQL | 287.8 / 183.2 | 100m and 256 MiB requested, 1 GiB limited |
| Readiness | 13.4 / 63.0 | 100m and 256 MiB requested, 512 MiB limited |
| Data lineage | 2.6 / 47.5 | 100m and 256 MiB requested, 1 GiB limited |
| Label lineage | 846.2 / 54.2 | 100m and 256 MiB requested, 1 GiB limited |
| Trace risk | 2.2 / 60.3 | 50m and 256 MiB requested, 512 MiB limited |
| OPA | 1.6 / 19.6 | 50m and 128 MiB requested, 256 MiB limited |

A real Source window returned 100 interactions and its matching endpoint request returned exactly the 49 referenced entities with the same change token and window. Earlier tokens for both reads produced `409 read_changed`. This same cursor protection caused one concurrent pilot verifier listing to restart from page one. The smoke helper now follows the opaque `next` link and retries a listing invalidated by publication.

## Real classifier and policy

The deployed public capture verifier exercised two bounded synthetic exchanges through Create, Ready and Wait. It compared the downloaded Raw bytes byte for byte against the submitted request and response bodies and recomputed each native payload SHA-256. All four native legs reached current classification with the real model, current data and label lineage, and ready status. Data lineage reported one source per leg. Label lineage's current sensitive-leg snapshots showed the two found labels. The public-case legs had no findings. Coverage represented the entire selected content of each phase.

| Fixture and phase | Decoded Raw / native canonical bytes | Native payload SHA-256 | Model result |
| --- | ---: | --- | --- |
| Public request | 107 / 176 | `c2aab492cfb5fd8dea0a95a0a34a69a6275ae56aee65360ae01aa5a065a83476` | PUBLIC |
| Public response | 188 / 212 | `2638b48607ab91dd3b3b26249ef12f2e67a710cf8edca7d576db74c31f74d633` | PUBLIC |
| Sensitive request | 165 / 234 | `8a493a05650eeb07d1197a58c1a1247385bd24af3de9d46e5ebd6d6bd6c84b30` | RESTRICTED, SSN and EMAIL |
| Sensitive response | 246 / 270 | `0d7dbae2f718623acc323311cec5b1e5c03956939af51e58a20ddb8c2c0dc7de` | RESTRICTED, SSN and EMAIL |

The public exchange returned DG Allow. The sensitive exchange returned DG Block with `DG-001` and `DG-004`. Chromium on port 8080 opened both request and response tabs, showed both Cortex Allows, and displayed DG Allow for the public fixture and DG Block with both rule IDs for the sensitive fixture. Both request and response controls in both cases returned Cortex Auto-Allow immediately on durable acceptance. The sensitive verifier waited behind the retained live native payloads. Sampled classifier attempts ran in less than one second for tiny native payloads, 8–12 seconds around 11–12 KiB stored values, and 20–25 seconds around 29–32 KiB. The first 240-second public verification poll expired with its captures retained. Replaying the same fixture IDs and waiting for current reads completed both cases using the unchanged worker. [Public analysis](http://127.0.0.2:8080/ui/sources/cortex/interactions/8a724872fa035d5483ef2a939c0a158d) · [Sensitive analysis](http://127.0.0.2:8080/ui/sources/cortex/interactions/def7538de4165034a6e5a9bb4299e7d7)

## Controls, negatives and browser

The deployed control verifier proved duplicate Create and Ready/Cancel replays, conflicting Create `409`, a cross-instance/unknown decision `404`, and `202` while an open response was awaiting Ready despite a provider terminal event. It sent two consecutive identical binary chunks. The two 100-byte Raw bodies and their suffix ranges matched every submitted byte. Ready produced EOF and Allow. Cancel retained the full prefix and kept EOF false. A 262,144-byte decoded request parsed with exact retained Raw. The 262,145-byte request retained exact Raw, zero examined bytes and no projection, with Cortex Auto-Allow on both. [Control, phase and cohort measurements](verification-416-evidence.json)

Chromium against `127.0.0.2:8080` passed the Source navigation, typed-value, Raw, native, and live specifications. They exercised declaration-only tools, exact large integers and long extracted values, binary and ranged Raw, retained selection, phase, expanded metadata and scroll during corrected-address navigation, Source-scoped events, fallback polling, reconnection, and filtered native updates. The coherent-view Retry test forces a stale response with Playwright routing. The remaining browser cases use the deployed API and processors. The first run reported ten passes and one navigation failure with a port-forward socket hangup. The navigation case passed on retry. A separate Chromium check navigated to the actual configured conversation from the Source catalogue, followed both allowed phases to the native interaction, and matched the browser Raw download SHA-256. Every Source request used the preview origin on port 8080.

The local PostgreSQL 17 verification used snapshots of the runtime SHA. It exercised the real migrations and processors with bounded deterministic capture cases, including worker loss and queued-work progression, correction/reprocessing, stale generation and read state, explicit cleanup and retained replay. Expected negatives include unsupported/limited inputs, unavailable native projections, pending/stalled responses, confirmed failures and removed content. The first full run collected 169 cases and yielded 166 passes and three failures within the rollback fault fixture. The original fixture renamed the table that Source queries need for processing status, so those reads returned 503 during its intended write-only fault. Test-only `a401c79f78a34ab0dc6f86fd2ced8c0d5f330d8c` injects an actual PostgreSQL INSERT fault while read tables remain accessible. The corrected capture module then passed all 15 cases, verifying the bounded control error, uncommitted work, and exact retained Raw. Deployment inputs and application code are identical between the tested revisions. A repeat of `tests/deploy/test_cortex_capture_pilot.py` and `tests/deploy/test_manifests.py` on the handoff tree passed all 48 checks.

```sh
python -m pytest tests/api/test_cortex_*.py \
  tests/db/test_latest_migration.py tests/db/test_native_publication_migration.py \
  tests/processors/interactions/test_native_publication.py \
  tests/processors/classification/test_driver.py \
  tests/deploy/test_cortex_capture_pilot.py tests/deploy/test_manifests.py
python -m pytest tests/api/test_cortex_capture.py --ff --tb=short
```

## Reproduce on the isolated preview

Compose the final images with the retained matching-config runtime bases listed above. Build only from the committed snapshot. In a reproducible rebuild the configuration digests can vary with build metadata.

```sh
runtime=23fed77c42bdc9f09cc1e1b2f6682e499a298f0a
preview_build=$(mktemp -d)
mkdir "$preview_build/source"
git archive "$runtime" | tar -x -C "$preview_build/source"
(cd "$preview_build/source/ui" && npm ci --offline --no-audit --no-fund && APP_VERSION="$runtime" npm run build)
for variant in receiver classification; do
  stage="$preview_build/$variant"
  mkdir "$stage"
  cp -a "$preview_build/source/data_governance" "$preview_build/source/alembic.ini" "$stage/"
  cat > "$stage/Containerfile" <<EOF
FROM localhost/data-governance/$variant:base-cve-20261210
LABEL org.opencontainers.image.revision=$runtime
USER root
RUN rm -rf /app/data_governance
COPY --chown=app:app data_governance /app/data_governance
COPY --chown=app:app alembic.ini /app/alembic.ini
EOF
  if [ "$variant" = receiver ]; then
    cp -a "$preview_build/source/ui/dist" "$stage/"
    printf 'ENV APP_VERSION=%s\nCOPY --chown=app:app dist /app/data_governance/api/ui\n' "$runtime" >> "$stage/Containerfile"
  fi
  printf 'USER app\n' >> "$stage/Containerfile"
  image="localhost/data-governance/$variant:capture-416-23fed77"
  podman build --pull=never --network=none -t "$image" "$stage"
  podman save -o "$preview_build/$variant.tar" "$image"
  KIND_EXPERIMENTAL_PROVIDER=podman kind load image-archive --name dg "$preview_build/$variant.tar"
done
```

Use the [preview runbook](README.md) to render the matching images, private database and OPA bundle on `kind-dg`. Keep the preview Secret and PVC. When upgrading an earlier preview, stop its old API, capture and analysis Deployments before applying the new manifest, and restart its OPA after applying the matching policy ConfigMap. Start three unused `codex-cortex-pilot-*` pods with the same configured Codex and pinned Cortex images. The originating terminal runs `harness-shell` in the pod's isolated workspace.

```sh
kubectl --context kind-dg -n harnesses exec -it codex-cortex-pilot-final-a -c codex -- \
  /usr/local/bin/harness-shell
```

```sh
kubectl --context kind-dg -n data-governance port-forward --address 127.0.0.2 \
  service/dg399-preview-api 8080:8080
```

Open [the pilot Source UI](http://127.0.0.2:8080/ui/sources/cortex) on the port-forward host. For a separate workstation with an existing VM login, forward `127.0.0.2:8080` locally to that same VM loopback listener with `ssh -N -L 127.0.0.2:8080:127.0.0.2:8080 "$DG_VM"`. The existing shared route continues on `127.0.0.1:8080`.

```sh
pilot=deploy/cortex-capture-pilot
origin=http://127.0.0.2:8080
python3 "$pilot/smoke.py" codex-cortex-pilot-final-b --origin "$origin"
# Restart only the Cortex container as in the runbook, then resume the reported thread.
python3 "$pilot/smoke.py" codex-cortex-pilot-final-b --origin "$origin" --resume "$thread"
python3 "$pilot/verify-controls.py" --origin "$origin"
python3 "$pilot/verify-cohort.py" --origin "$origin" \
  codex-cortex-pilot-final-a codex-cortex-pilot-final-b codex-cortex-pilot-final-c
python3 "$pilot/verify-analysis.py" --origin "$origin" --marker 'small yellow leaf' --timeout 1200
cd ui
DG_UI_URL="$origin" DG_CAPTURE_E2E=1 npm run test:e2e -- \
  source-navigation.spec.ts source-native.spec.ts source-content.spec.ts \
  source-live.spec.ts source-raw.spec.ts --reporter=list --workers=1
```

Repeat the peer trial in one disposable terminal with `codex exec --skip-git-repo-check --json "$prompt"`. Ask the root agent to spawn a recipient and wait for its first `PARKED` reply, then spawn a sender. Have only the sender use `functions.exec` with JavaScript `text(...)` and `Math.random` to generate a token with 16 random lowercase hex digits. Direct the sender to `collaboration.send_message` the token to the recipient, then say SENT without giving the root the token. Have the root use `followup_task` on the recipient with instructions to read the message and respond with the exact token, then wait for the recipient's reply. Compare the sender's generated output, the initial recipient Raw, the wire `agent_message` and the paired recipient response. Track the temporary provider `call_id` and Source URLs given by diagnostics. Keep Raw and CLI logs in private scratch.
