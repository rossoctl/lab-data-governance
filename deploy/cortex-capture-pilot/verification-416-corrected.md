# Corrected Cortex capture pilot acceptance

The accepted runtime is **`b4fb140ef271da536cc4e523570407d7b861632d`**, with Alembic **`0044_source_live`**. This report records a fresh rerun of the reviewed build on the existing `kind-dg` cluster. The earlier `23fed77` results and their measurements are preserved in the [original report](verification-416.md). The handoff adds the corrected evidence and Playwright fixture changes. The deployed application source remains the reviewed runtime SHA above.

## Matching deployment

The active `dg399-preview-*` API, processors and OPA used the existing isolated PostgreSQL 16.16 database, Secret and PVC in `data-governance`. The rollout replaced only preview workloads. It reused the three disposable `codex-cortex-pilot-final-{a,b,c}` pairs and left shared DG and terminal services active.

| Component | Image and live SHA-256 |
| --- | --- |
| API/UI, migrators, capture, data lineage, label lineage, readiness and trace risk | `localhost/data-governance/receiver:capture-416-b4fb140` · configuration `16e6284f7daaa921728492fda48ff755f236e12e65fbfdaf9bf746d2be294ecd` · deployment manifest `c49948dce9dafff64c72c2bbbef90371606da17740d3cb6b3a7a7007b2651db4` |
| Real classifier and its migrator | `localhost/data-governance/classification:capture-416-b4fb140` · configuration `af8c92e20e557330da776afb0a40072202bee3ad0bec684aff9bdd934d11caa7` · deployment manifest `06583c02e5ac4133919f5510d33e717716e2a3c3150b6f311574411012a24d04` |
| OPA 1.19.0 | deployment manifest `e0c6e67aea0e65aa86d8d3b546e2ba455ac8242b224a048ea3a9c15450960043` · corrected build catalog Rego `6a1eb84d6a60fdac834d40f2b205302dd723e482e21918fefe8b23e9eb8a7e94` |
| Codex 0.172.0 | deployment manifest `03fed06c3f7a62620dfd4810d2aa513e43205865e07aa5deaad6785e53b25c96` |
| Cortex | deployment manifest `8564d6ba3d633038946139eb4dfc9d1d31443917be4f690637ef029a12f547be` · unchanged executable `1d789d2072fd2c6922095ae11661893f7e83051a0212727cd95abdea8ac65bdc` |

Both DG images copied the exact archived runtime source into the same hardened dependency bases used in the original build. The API reported the full corrected `APP_VERSION`. Its served Vite asset `index-fWUcCOhV.js` matched the built SHA-256 `1a0c4ba65573a79a1934ab8eff5badfc6af43768313a7243cccc1e0c8593313e`. The corrected classifier loaded its real RoBERTa model and tokenizer with networking disabled and the preview logged `model_version=2`. The 496,727,036-byte weights matched the source and earlier weight SHA-256 `cbe2bfe2e71012e65bc9178a2e92d456473c3dbe0c360e96f2a9e5a997f7f489`.

## First traffic used the real classifier and OPA

Both fresh, short fixtures were submitted before starting any live tool turns. The public request/response retained 105/186 Raw bytes and the sensitive request/response retained 163/244. The verifier compared Raw bytes to the submitted bodies and recomputed all four native hashes. All four legs became classified, ready and current with data and label lineage. Both public phases were PUBLIC and the DG decision was Allow. Both sensitive phases were RESTRICTED with synthetic SSN and EMAIL findings. DG returned Block with `DG-001` and `DG-004`, while both Cortex controls returned Auto-Allow. Chromium on preview port 8080 showed the request and response Allows separately and both DG outcomes with ready legs and lineage. [Public analysis](http://127.0.0.2:8080/ui/sources/cortex/interactions/82629a51bb5958f68a2513bf42639167) · [Sensitive analysis](http://127.0.0.2:8080/ui/sources/cortex/interactions/a35fc0128090506ab0b9232d89286ec7)

## Configured conversation and resume

Codex 0.172.0 used the same configured LiteLLM Responses model `azure/gpt-6.1-sol`, with baseline collaboration flags `multi_agent=true` and `multi_agent_v2=false`. The actual capability namespace supplied `collaboration.send_message`, and the peer turn ran with those baseline flags. The same Cortex HTTP/1.1 path and limits applied, including four capture admissions, 10-second writes, 2-second detached Cancel and 5-minute decision timeout. The direct phase cap stayed 256 KiB decoded.

The real conversation and its resume each returned their exact synthetic reply. Cortex in pair B restarted from count 1 to 2, while Codex stayed at 0. The producer changed from `2a0e8918f50f4690a3c831914a963565` to `c44b1c2a790f4f93a27c9832e4c4b1da`. Reported thread `01a26117-f41f-7ac3-a00f-5a407e877e01`, nested Source thread and native caller `ac53c43501bd561eb7ada5ed3bbd85fe` stayed the same. Both exchanges had distinct native interaction IDs and all four phases allowed. [Conversation](http://127.0.0.2:8080/ui/sources/cortex/interactions/586b040fa4235ac7a9dd0e169976b155) · [Resume](http://127.0.0.2:8080/ui/sources/cortex/interactions/e6447a89bda35c33801244328a54ed31)

## Exact tool return and independent agent message

The sender and recipient reported the same session `01a26118-567f-7b52-bc8d-1c1251a646cd` with distinct threads `01a26118-83f7-7900-8dde-d2e116559984` and `01a26118-6791-7321-83ad-0ab30478a067`. The initial recipient Raw request lacked the full token. Only the sender generated it, using a pure configured `functions.exec` JavaScript call. Its exact provider call ID `call_HPdKR5kCCDkUphBAnhGcougM` joins the 88,398-byte response proposal to a later 66,613-byte request containing the reported return. The native `exec` interaction links that response-origin proposal and request-origin reported return. The typed value matches the provider's full output, with the same original caller and reporter. [Tool interaction](http://127.0.0.2:8080/ui/sources/cortex/interactions/b98ef04772ed5950b898e5c5fa2f7026)

The separate sender `send_message` call `call_Nm7MCkB7Xc6Aa31mcilKmrKd` has an empty function-output report. The recipient's later 64,787-byte Raw request contains wire item `amsg_01a26118-c2c5-7d00-8712-4243b7c348c8` with the sender as author and recipient as target. It supplies ordered `input_text` and `encrypted_content` parts. The ciphertext matched the sender's serialized argument byte for byte. The paired 86,481-byte recipient response returned the exact token the sender generated. DG published two request legs with the same native payload SHA-256 `c8034ce1061deeb42806018b64966d147fe62e5bb734884da6e870876f45b455` and the same captured item. They connect the sender agent to the `agent_message` tool and onward to the recipient agent, with reported provenance and unknown execution and delivery. The recipient's observed reply supplies separate receipt evidence. [Sender to tool](http://127.0.0.2:8080/ui/sources/cortex/interactions/ec52b9ccf0405126bb12a4f58b9edb94) · [Tool to recipient](http://127.0.0.2:8080/ui/sources/cortex/interactions/fae1a28b13f35a83ac4feb5ab6dcf4be)

## Three concurrent configured pairs

The barrier-released first exchanges overlapped **2.227 seconds**, from `18:06:49.514257Z` through `18:06:51.741551Z` on December 10, 2026. All 12 phases completed capture processing and retained exact Raw lengths, reciprocal request/response pairing, allowed controls and response EOF. Each pair produced an exact `functions.exec` proposal and later typed return. These interactions used distinct call IDs and caller identities with one canonical `exec` target `5832b47cc6335a65b123b6500808ce0b` in the Cortex Source.

| Pair | Producer instance | CLI wall time | Native tool interaction |
| --- | --- | ---: | --- |
| A | `5c87e9daee674f248e23066487ec8b5d` | 9.377 s | [Tool A](http://127.0.0.2:8080/api/sources/cortex/interactions/58bf6389385e5dab8044db39f711a30d) |
| B | `c44b1c2a790f4f93a27c9832e4c4b1da` | 8.574 s | [Tool B](http://127.0.0.2:8080/api/sources/cortex/interactions/21f25b4265b854e2be075b143b52b5de) |
| C | `625e3eb93ea641b592273043ddbb2bbd` | 8.466 s | [Tool C](http://127.0.0.2:8080/api/sources/cortex/interactions/c3997f9d5e125bb08ee8c0a7dd007660) |

Each producer's HTTP/1.1 log shows four successful Creates and Waits, 44 Appends and two Readies within the existing Cortex client deadlines. The deliberately cross-instance decision lookup returned 404. Seven Kubelet summary snapshots at two-second polling intervals observed peak CPU and memory below. CPU is in millicores and memory is working-set MiB. The full receipt includes the remaining preview workloads and per-pair phase, identity, typed tool evidence and control measurements. Producer resource requests and limits remained those in the [original pilot](verification-416.md#three-concurrent-configured-producers). [Corrected measurements and public read links](verification-416-corrected-evidence.json)

| Containers | Peak CPU / memory |
| --- | --- |
| Codex A / B / C | 19.3 / 42.0 · 71.2 / 13.4 · 85.0 / 13.1 |
| Cortex A / B / C | 182.0 / 79.9 · 203.9 / 34.0 · 200.7 / 89.3 |
| API / capture worker | 49.5 / 92.3 · 35.7 / 52.7 |
| Classifier / PostgreSQL | 32.0 / 424.5 · 982.2 / 208.5 |

## Review-specific public reads

The corrected reference smoke published native mapping `capture-native-5`. A later request with the same call ID and a conflicting direct provider item ID produced an independent `ambiguous` report. The original proposal kept its request leg. A separate report with the exact direct item ID resolved to its original caller and existing tool interaction despite an unrelated `previous_response_id`. [Conflicting report](http://127.0.0.2:8080/ui/sources/cortex/interactions/af33c6cafd805f53942d8691a806da71) · [Exact association](http://127.0.0.2:8080/ui/sources/cortex/interactions/786a39ceb71d5a4884baca09410d2e82)

The corrected typed-value smoke retained `0.123456789012345678901`, `0.123456789012345678902`, `1e-400` and `1e5000` as four distinct reported variants. Each public typed value, `value_json` and download parsed to its original decimal. The native payload retained all four values and the downloaded capture was byte-exact. A current Source graph read returned 100 interactions and its matching 83 referenced entities at the same token and window. Stale tokens returned `409 read_changed` on both endpoints. [Exact numeric capture](http://127.0.0.2:8080/api/sources/cortex/diagnostics/58400d388a9f47dea7abb7b459cbac27)

The deployed controls verifier reproduced two identical Append occurrences, exact Raw/ranges, replay, conflict, unknown control, open/Ready/Cancel and the cap boundary. Exactly 262,144 decoded bytes were processed with exact Raw. At 262,145, processing reported Limited with zero examined bytes, retained the exact Raw and kept Cortex Auto-Allow. The synthetic loopback client observed successful Create/replay at 25.75–251.57 ms, Append at 14.02–43.92 ms, Ready at 47.21–78.32 ms, immediate Wait at 18.76–40.61 ms and Cancel at 34.49–42.99 ms. These measurements are synthetic client round trips via the preview forward.

## Chromium and preview transport

The stock forwarded suite initially lost the Kubernetes port-forward and the API pod stayed ready with zero restarts. With the forward reopened, the default Playwright run yielded 9 passes, 2 retry-passes after `socket hang up` fixture requests, and one repeatable fixture `PATCH` socket hangup in the fallback/reconnect case. Before a direct Service retry, that exact open synthetic response still held two bytes. One Append through the allowed Cortex pod's direct Service path returned HTTP 200 and produced exact `{}\n` Raw, three bytes, with EOF false and no native response leg. The targeted Chromium fallback test passed through port 8080 on fresh fixture connections. It confirmed fallback polling, the byte update, reconnect and retained selection.

The next suite run used fresh connections only in the Playwright API fixture and passed 11 cases. Its declaration-only fixture looked only on the first entity page, which was full in the retained database. A direct read confirmed that the tool was published and reachable on page two. The test fixture now follows opaque API pagination and clicks through the original browser catalogue pages. The complete deployed Chromium suite then passed **12/12 in 59.6 seconds** without retries. It includes exact integer and typed-value inspection, phase-specific browser history, selected values after reload and back/forward, continued-page deep links, Raw downloads/ranges, and scoped live/reconnect cases. The corrected app and browser page fixture were unchanged by the transport and nonempty-catalogue setup adjustments.

After the timed cohort, both port-8080 addresses returned `ok` and the existing terminal service remained active. Chromium navigated the fresh real conversation through Source, Session, Thread and Exchange, verified the Raw download SHA-256 and opened its native interaction on the preview origin.

## Rerun and preview access

Use the [original image composition and isolated rollout commands](verification-416.md#reproduce-on-the-isolated-preview) with the corrected runtime SHA above and unique `capture-416-b4fb140` image tags. Reuse the private database and the three configured pairs. Verify the compiled and deployed schema, all matched live image manifests, served UI digest, real model startup and generated OPA bundle before sending captures. Run the classifier fixtures first, using a fresh run ID and fresh plain prose. Python verifiers that import HTTPX use the DG project Python environment.

```sh
pilot=deploy/cortex-capture-pilot
origin=http://127.0.0.2:8080
python "$pilot/verify-analysis.py" --origin "$origin" \
  --run-id corrected-b4fb140 --marker 'small pale leaf' --timeout 1200
python3 "$pilot/smoke.py" codex-cortex-pilot-final-b --origin "$origin"
# Restart just Cortex with the runbook command, then use the original reported thread.
python3 "$pilot/smoke.py" codex-cortex-pilot-final-b --origin "$origin" --resume "$thread"
python "$pilot/verify-controls.py" --origin "$origin"
python3 "$pilot/verify-cohort.py" --origin "$origin" \
  codex-cortex-pilot-final-a codex-cortex-pilot-final-b codex-cortex-pilot-final-c
```

In the corrected run both classifier fixtures were durably queued before polling either result. A new prose marker changes the canonical payload hashes. The [original peer prompt procedure](verification-416.md#reproduce-on-the-isolated-preview) uses the configured sender tool with no nested tools or shell. It also keeps the full initial token out of the root prompt and inherited context. Work in the disposable terminal and keep complete provider request/response bodies private.

The preview is bound to `127.0.0.2:8080` by the user-scoped transient unit `dg416-preview-portforward.service`. It restarts only the preview forward on exit. Restart it with `systemctl --user restart dg416-preview-portforward.service`. An operator can reopen the same scoped route manually if the transient unit is absent.

```sh
kubectl --context kind-dg -n data-governance port-forward --address 127.0.0.2 \
  service/dg399-preview-api 8080:8080
kubectl --context kind-dg -n harnesses exec -it codex-cortex-pilot-final-a -c codex -- \
  /usr/local/bin/harness-shell
```

Open [the corrected pilot Source UI](http://127.0.0.2:8080/ui/sources/cortex) on the forward host. On a separate workstation with an existing VM login, forward the same dedicated address with `ssh -N -L 127.0.0.2:8080:127.0.0.2:8080 "$DG_VM"`. The shared browser continues on `127.0.0.1:8080`.

For the forwarded Chromium suite, use a disposable source copy with npm dependencies from its lockfile. The [pilot fixture](browser-preview-request.ts) adds `Connection: close` only to the Playwright API `request` fixture. Use the original browser `page` fixture and original test assertions. From the disposable source root, run:

```sh
cp deploy/cortex-capture-pilot/browser-preview-request.ts ui/e2e/preview-request-fixture.ts
for spec in navigation native content live raw; do
  sed -i "s|from '@playwright/test';|from './preview-request-fixture';|" "ui/e2e/source-$spec.spec.ts"
done
cd ui
DG_UI_URL=http://127.0.0.2:8080 DG_CAPTURE_E2E=1 npm run test:e2e -- \
  source-navigation.spec.ts source-native.spec.ts source-content.spec.ts \
  source-live.spec.ts source-raw.spec.ts --reporter=list --workers=1
```
