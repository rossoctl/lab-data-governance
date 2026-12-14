# Native analysis from synthetic Cortex captures

The isolated `dg399-preview` on the existing Kind `dg` used its private
PostgreSQL 16, production capture, classification, data-lineage, label-lineage,
leg-readiness and trace-risk processors, and a private OPA loaded from the
shipped DG rule catalog. Label lineage was enabled for risk and readiness.
The tested code was based on `7bcc659` plus the Source analysis adapters before
the later capture-observation and tool migrations. The deployed database ran
Alembic `0038_capture_native_publication`.

| Image | Tested configuration digest |
| --- | --- |
| API, UI and processors | `sha256:5e242cadd8f641afc84cfd82c28eeee4279c9f55ad70a6703e4e034e9c708a64` |
| Classifier with baked model | `sha256:08cbd9e33d9c2de9abc0f87b151081ac0eea3fc4c5ac6acdfff3682e4737be70` |

The classifier logged `classification NER model loaded (model_version=2)`.
The public capture controls sent each request and response with `Create`,
finished each response with `Ready`, and fetched both permissions through
`Wait`. The model received the complete native selected values through the
existing whole-value projection fallback. For each of the four payloads, the
reported coverage included one of one selected items and one of one parts with
zero omissions. The verifier downloaded each retained Raw phase, compared it
byte for byte with the submitted body, and recomputed the native hash from
the content returned by the native payload API.

```sh
python deploy/cortex-capture-pilot/verify-analysis.py \
  --origin http://127.0.0.1:18080 --run-id evidence-411
```

Use a new run ID to create new captures. A new prose `--marker` changes the
canonical payloads and exercises inference again. In the first run,
the model labeled the numeric part of a synthetic marker `LPN` and
the literal response role `PROF`. The fixture below uses shorthand messages
with plain text to reproduce the observed PUBLIC verdict.

| Fixture and phase | Native SHA-256 | Raw bytes | Native bytes | Model verdict | Findings |
| --- | --- | ---: | ---: | --- | --- |
| Public request | `03887309c6c496bf3ea018b00d393f3ad601b779c31b7c21518b75d1983de26f` | 102 | 171 | PUBLIC | None |
| Public response | `4d674de1ec488acd7a910139e56d04b2ad90fb59ae68afeaa007ee1f4d341817` | 183 | 207 | PUBLIC | None |
| Sensitive request | `22bd77f121992c6d51b1524070d61e362f840577df319dabfb2fd191b7d2746c` | 160 | 229 | RESTRICTED | SSN, EMAIL, PN |
| Sensitive response | `e77f9188f3eca8d89aee7bfdce2406a16b27cb122ea50fc85cde92288f4d2880` | 241 | 265 | RESTRICTED | SSN, EMAIL, PN |

All four legs were classified and ready. Data lineage reported one source
for each leg. Label lineage showed one origin for RESTRICTED PII carried
into the sensitive response. DG returned Allow for the public exchange and
Block for the sensitive exchange under `DG-001` and `DG-004`. Both request
and response permission reads returned Cortex Auto-Allow for both exchanges.

- Public interaction at `/api/sources/cortex/interactions/bdb27ba381435707bf74df607616eb2c`
- Sensitive interaction at `/api/sources/cortex/interactions/8d6dcf35a40f5cdea1ad5be5cb731bf3`

Chromium opened each exchange at the preview origin on port 18080. The request
tab showed Cortex Allowed. Following the native interaction link showed both
legs ready, classification, data lineage, label lineage, and the corresponding
DG policy decision. The configured existing port-8080 browser route also
returned HTTP 200.

The correction test uses real PostgreSQL and native processors with a
controlled detector and policy response. It classifies and derives the initial
request, adds a response with a corrected effective model, verifies superseded
risk and lineage during replay, and checks that the first risk result survives
unchanged in history after the new result becomes current.

The canonical Source DTO integration was also checked locally in Chromium
against a migrated PostgreSQL database using the capture worker and native
processors with the controlled detector and policy response. The browser
followed both original phase links and a diagnostic from the native detail,
showed DG Block alongside the two allowed capture phases, and opened the
caller's scoped data-lineage view.
