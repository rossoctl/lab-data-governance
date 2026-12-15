# The verdict service

`GET /enforce/v1/verdicts/{trace_id}/{exchange_id}?wait_ms=N` (`data_governance/risk/api/verdict_routes.py`,
Deployment `deploy/k8s/45-verdict.yaml`) answers a Sentry gate holding one outbound request: the verdict of the
exchange's **Interaction risk record**, read, never written (leg-ready is its only writer). `wait_ms` 0..3000 makes it
a long poll; a larger value is refused, never clamped.

The verdict is decided on what the record's rules saw of the request payload; `RISK_INHERITED_LABELS` is `off` in the
shipped manifests, so that is the payload's own labels.

To see it work end to end — a gate in front of an app, a verdict that refuses, the fail mode with the service down,
a fail-mode table, observe mode — follow `deploy/enforcement-runbook/RUNBOOK.md`: every command with its output, from
GitHub clones only, and `run-all.sh` runs the whole experiment and checks each step.

## The answer (HTTP 200)

| field | when | what |
|---|---|---|
| `state` | always | `decided`, `unjudged` or `pending` (below) |
| `exchange_id`, `waited_ms` | always | the exchange asked about; the time this request waited |
| `verdict`, `version` | decided, unjudged | the record's enforcement type as the policy wrote it (a gate denies only those in its `deny_on`, by default `block`), and its version; `block` when a rule written from a policy's text fired (below) |
| `outcome` | decided, unjudged, when `verdict` was raised to `block` | the record's own enforcement type, the policy's outcome (`mask`, `redact`, `require_approval`, `escalate`), so the gate's refusal can name it (issue #418) |
| `reason` | unjudged | `body_not_captured` or `body_truncated` |
| `tier` | decided, unjudged, when the record has a tier row | the tier of evidence that decided the record: `0` classification, `1` the labels known inside the conversation, `2` the crossed labels (below); on a non-block, the highest tier asked; left out for a record with no tier row (below) |
| `rules` | decided, unjudged | the rule ids that fired on the record; `[]` when none |
| `sentences` | decided, unjudged, when a rule written from a policy's text fired | the sentences of those rules as OPA stated them when it decided, stored with the decision and the record (migration 0035), never the policy stored now; each once ([policy-text-rules.md](policy-text-rules.md)), so the gate's refusal can quote the policy; the verdict is then `block` and the policy's outcome is in `outcome`. Left out for a record written before migration 0035. A sentence above 2 KiB is cut and ends `…[truncated]`; past 16 KiB in all the rest are dropped and a last entry says how many (`…[3 more sentences]`) |
| `labels` | decided, unjudged | the sorted distinct categories of the request payload's own findings (a finding's entity type when its category is empty); `[]` when none or not classified; past 4 KiB the rest are dropped and a last entry says how many |
| `redacted_payload` | a `block`, decided or unjudged, whose payload renders | the classifier's text of the payload, each finding replaced by `[<label>]` |

**Size.** A gate reads 64 KiB of an answer, so every answer stays under 60 KiB JSON-encoded: the budgets above, and
should it still be larger, `redacted_payload` is left out, then the `rules` past what fits are dropped with a last entry
saying how many. `verdict`, `state` and `outcome` are never touched, so a block is never lost to the size of its text.

- **`decided`:** a record evidences the request leg, and the sidecar reported the body whole or there was none. With no
  request leg at all (a derivation that never writes one), the latest record.
- **`unjudged`:** such a record exists, but its rules did not see the whole request body, as the exchange's request span
  says (wire contract §5). A size above 0 beside no `input.value` is `body_not_captured` (`capture_io` off, a body that
  is not text or not whole, a parser that reduced it to nothing); so is neither a value nor a size, from a sidecar older
  than contract v1.8. A value ending `…[truncated]` is `body_truncated`. The answer comes at once, with no wasted wait.
- **`pending`:** `wait_ms` passed with no record, or before the read of it came back.

**The tier.** Leg-ready asks the policy per tier of evidence on one snapshot (classification; with
`RISK_INHERITED_LABELS=on` the labels known inside the conversation; with `LABEL_CROSS_CONVERSATION=on` too the
crossed labels), keeps the strictest decision on the catalog's enforcement order (among equals the highest tier's; an
enforcement type the order does not rank, or none, is restrictive (sentry's fail-closed rank, after `escalate`), so
no lower tier's permissive answer (`allow`, `warn`, ...) replaces the full evidence's answer, and a lower tier's
`block`, `redact` or `escalate` does; a version going from `allow` to such a type is `late`), and records the tier that decided it: the first
tier that blocks, else the highest asked (`interaction_risk_tiers`, one row per record version, `0` with inherited
labels off). A refusal is a block at the gate, so it has the same rule wherever dg returns one (tier selection, a
lower tier that cannot be asked, a held call): when a written rule's outcome decides (`mask`, ..., which the service
answers as `block`), or any decision the gate refuses, its tier is the first tier whose answer the gate refuses. A
tier-0 written mask is recorded at tier 0 whether a higher tier answered an operator's `allow`, `quarantine` or
`block`. A version's tier is the tier it was decided at when it was written: a later computation that reaches the
same record at another tier writes nothing, so the stored and served tier stays. When a lower tier cannot be asked, a
block already answered stands, at the first tier that blocked; if only the full evidence's answer blocks, the record
says the first tier past the failure that has the full evidence (the highest, unless nothing crossed into the leg),
and that tier stays when the policy answers again. A version with no tier row has no tier: one written before
migration 0033 or while the database was below it, one written by a leg-ready pod still on an older image during a
rollout, and every version written before a downgrade of 0033, which drops the table with its rows for good. Each
computation of a leg asks the policy for the full evidence when the evidence changed, and for each lower tier whose
input differs from the full evidence's and from the tier below it every time: with inherited labels off one round
trip, none for a leg re-delivered with unchanged evidence; with `RISK_INHERITED_LABELS=on` up to two, one on such a
leg; with the cross switch on too up to three, two on such a leg. A priority decision waits for each of those round
trips before its record is written; an early block (below) is written after one,
asked before them. A version stricter than the latest earlier one that evidenced the same legs is a
late finding (`late` on its row, leg-ready's `late_findings_total`); it does not reach back. Both are stored in
`interaction_risk_tiers`: this route is the only one that serves `tier`, and no API serves `late` (the `/risk/*` API
and the UI show neither).

**The early block.** A decision is released when it is a block, or when the evidence is complete. With
`RISK_INHERITED_LABELS=on` a request leg is ready only once label lineage has derived it, and a request the classifier
alone would block used to wait for that. Now, when a waited request is classified and label lineage is not ready for
it (not derived yet, or a correction pending), leg-ready's priority decision arm asks the policy once on the
classification alone. A block is written at once, at tier 0, and the service answers from it like any record; no later
tier relaxes a block. Any other answer is not written and the exchange waits for the full computation as before. The
early record is only ever the first for its legs: it is not written when one exists. The full computation follows when
label lineage is ready and writes a new version if the labels change the record; until then the latest record of that
exchange, in the console and in the trace's record too, carries the classification alone. The cost is
one more round trip for every waited request that label lineage has not made ready, blocked or not: the early answer is not cached and the full computation asks as ever.
When the policy cannot answer the early question, that request stays waiting and is asked again on the arm's next pass; the ready requests behind it are still reached in the same pass (one that needs the policy and cannot have it stops the pass, as it always did), and no other early question is asked in it.
`LEG_READY_EARLY_BLOCK=off` on leg-ready restores the wait; leg-ready counts `early_blocks_total`. The service itself is unchanged: it reads
records and never calls the policy. What is not built: an allow on incomplete evidence at the gate's limit, marked
with the tier reached; nothing changes in what the gate receives there.

**The tier after an early block.** The version that follows an early block states the tier its own computation
reached, which can be higher than the early record's when a lower tier cannot be asked. An example, with both switches
on:

1. The early block writes version 1 at tier 0.
2. Label lineage becomes ready, the labels change the record, and the full computation asks the policy again.
3. Its call for tier 0 times out, so tier 1 is not asked; the full evidence blocks.
4. Version 2 is written at tier 2 (the rule above for a tier that cannot be asked), and this route then serves
   tier 2 for a block the classification alone gives.

Both versions are a block and the second is not a late finding; the tier of version 1 stays in its row.

**What the gate does with `unjudged`.** It refuses the answer unless its verdict is one it denies anyway, with one
exception: with `capture_io` off it lets a `body_not_captured` body through, because whoever turned capture off gave up
judging bodies. With capture on it refuses a body longer than `max_payload_bytes` (default 4096) unless what was read blocks
it. Messages that carry no data, an agent card fetch and the plain MCP handshake messages, never reach the service: the gate
lets them through without asking. No setting changes any of this yet.

**`redacted_payload`.** The text the classifier judged, not the agent's bytes: for a tool call the canonical JSON of the
arguments, for a body cut at `max_payload_bytes` the cut text, with its `…[truncated]` end. Each finding is replaced, and
overlapping findings merge into one placeholder naming the first. It replaces findings and nothing else, so everything the
classifier did not flag stays: field names, other values, where each finding sits. A reader of it learns what the classifier
catches. It is text, not always JSON: a flagged bare number leaves `"quantity": [medical.codes]`. It is left out, and the verdict stands, when the request has no payload or it is not classified, when the stored payload is
above 32 KiB, when a finding does not fit the text at its offsets, or when the text would be above 32 KiB JSON-encoded. A
block with no findings of its own, reachable only with `RISK_INHERITED_LABELS=on`, sends the text unchanged with `labels` empty.
It covers a `block` only: a gate that also denies another verdict gets no text for it.

**What `decided` does not cover.** For a2a, mcp and inference, `input.value` is the parser's reduction of the body, not
the body. What a parser leaves out of it no record judges, and no span fact says it was left out, so the service cannot
tell. Plain HTTP carries the whole text body.

Errors: 400 (`bad_key`, `bad_wait_ms`, `wait_ms_too_large`), 401 `unauthorized`, 503 `verdict_busy` (the per-process
waiter cap, never a queue), 500 `verdict_unavailable` (the database failed, or did not answer within the manifest's
`DB_POOL_TIMEOUT` of 3 s, before `wait_ms` ran out; a read still waiting at `wait_ms` is answered `pending`, as an
undecided exchange is). The gate treats anything else as no verdict. A `pending` or `verdict_busy` answer, a 5xx, a
`decided` answer naming no verdict and no answer at all are a slow or dead service, which the gate's `fallback` decides (`deny` by default, set by `instrument
--fallback`, and per destination host, per source workload or per pair by a row of the namespace's fail-mode
document, which can also set the wait,
[cli.md](cli.md#the-fail-mode-document)); a 3xx or 4xx, a certificate the gate does not trust and an answer that is not a verdict stay refused as
setup faults.

## Who may ask

`Authorization: Bearer <VERDICT_SECRET>` (constant-time compare). The process refuses to start without the secret;
`dg.sh component install` creates Secret `dg-verdict-secret` when absent, and the manual steps create it by hand. The
NetworkPolicy admits namespaces labelled `rossoctl-enabled=true` to this port; the full API stays platform-only. The
secret identifies a gated sidecar, not a workload (issue #343). So the secret also guards a block's `redacted_payload`, which keeps
whatever the classifier did not flag.

A gate reads the value from its own config or a mounted file (`verdict_secret`, `verdict_secret_file`), so it has to be
copied into each gated namespace: `dg.sh namespace <ns> instrument --enforce` (or `--observe`) writes it into the
namespace's `authbridge-runtime-config` ([cli.md](cli.md#the-sentry-gate)), where whoever can read ConfigMaps in that
namespace can read it. `dg.sh component uninstall` without `--keep-data` deletes the
Secret and the next install draws a new value, after which gates holding the old one get 401 and refuse.

## How the wait is short

Three things keep the answer inside the time the gate holds the request:

- **One read per wake.** Each process keeps one waiter map and one dispatcher on the change hub (`dg_legs_inserted`,
  `dg_interaction_risk_written`). Every wake, and at least every 200 ms while anyone waits, it runs one read for all
  waited interactions.
- **Priority classification** (`VERDICT_PRIORITY_CLASSIFICATION`). A waited request payload not classified yet is
  classified in this process, through the classifier's own write-once `process_payload`, racing the cursor loop
  harmlessly. That is why the service runs from the classification image, and why it reports ready only after the model
  has classified a fixed sample. It keeps no queue: a payload that finds every worker busy is offered again on the next
  pass, while someone still waits on it.
- **Priority decision** (`VERDICT_PRIORITY_DECISION` here, `LEG_READY_PRIORITY_DECISION` on leg-ready). The service names
  the waited interaction on `dg_priority_decision`, and leg-ready computes it as soon as its request leg is ready, out
  of `seq` order, in a turn shared with the cursor arm; a request that is classified while label lineage is not ready
  is asked the early question first (the early block, above). A lost notify costs only latency; the cursor arm still reaches
  the leg.

The sidecar must export its request span well inside `wait_ms`, which is lineage's `export_delay_ms`: the service can
answer only once it has the span, and that setting's default of 5000 ms is past any wait; `instrument --enforce` sets it
to 10. A gate's `verdict_url` ends in `/enforce/v1`.

Classification cost grows with the body. Measured with the real model at a 2-CPU limit: 4 KB 1.2 s, 16 KB 3.9 s,
64 KB 16.7 s, 256 KB 70 s, and 512 KB killed the pod at its 3 GiB limit. So at the default `max_payload_bytes` one payload
fits a gate's wait, a burst of full-size payloads beyond the wait's worth of classifications does not (those requests
answer `pending` and are refused), and a raised cap or `-1` means bodies above about 10 KB cannot be decided in time and a very large
one can take the service down: raise it on gated sidecars only with that in mind. `VERDICT_READ_WORKERS` (4) plus
`VERDICT_PRIORITY_CLASSIFICATION_CONCURRENCY` (1) plus 1 is the pool the manifest sets in `DB_POOL_MAX_SIZE`; change
them together.

## What it does not do

It never calls OPA and never writes a risk record. A workload's call to the full API is still refused, and this service
serves the verdict, `/healthz` and `/readyz` only.
