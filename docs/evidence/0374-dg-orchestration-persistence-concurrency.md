# DG orchestration persistence and concurrency guarantees

Research date: 2026-11-29. Resolves [Establish persistence and concurrency
guarantees for DG orchestration][ticket] for [Plan DG orchestration before LLM
source digestion][map].

DG source is immutable main
[`910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe`][dg-main], verified against the
remote main reference before creating this research worktree. Every DG citation
below uses that commit. PostgreSQL 16 documentation matches the tracked
`postgres:16-alpine` manifest. RabbitMQ 4.2 documentation is a versioned protocol
reference, not a selected deployment version or an attestation of a running
broker. Official pages were retrieved on the research date. Live database
settings, broker topology, storage, failover and worker capacity were not
inspected. [PostgreSQL manifest][dg-postgres]; [RabbitMQ reliability][rmq-reliability].

Scope follows the map: migrate existing interaction derivation, classification,
lineage/readiness and policy processing first, preserving supported native
behavior; add Cortex/Codex capture afterward. Central durable PostgreSQL
publication, RabbitMQ task/result queues and two fixed warm raw-text classifier
workers are agreed constraints. This note establishes their truth conditions and
native limitations; it selects no workflow units, schema, queue topology or
replay repair. Capture's one-minute gate deadline and Allow/Deny mapping are not
native telemetry contracts. [Map Notes][map].

The prior `dg-existing-pipeline-migration-facts-2026-11-29.md`,
`dg-orchestration-facts.md`, `dg-classification-scaling-facts.md` and
`classification-queue-facts.md` were reused as investigation pointers. Their
older `fce437362cad96186df7afc6ec728ebec316468f` baseline and previously
unretrieved external references are not substituted for current primary evidence.
In particular, current main includes persistent cross-conversation label
holdings. [Crossing migration][dg-cross-migration].

## PostgreSQL acceptance, progress and ordering

**A PostgreSQL transaction can atomically commit database facts, not a RabbitMQ
publication.** Its updates become visible as a unit; failure before commit leaves
none of those updates committed. DG's transaction wrapper commits on clean exit
and rolls back on exceptions. Normal synchronous commit waits for WAL flush;
`synchronous_commit=off` can report success before crash-safe persistence, and
`fsync=off` can permit corruption. Therefore a durable acceptance/result promise
depends on the actual commit and storage configuration, not just an API returning
success or a PVC being present. The tracked deployment has one PostgreSQL replica
and a 10 GiB PVC; it is not evidence of replication or backup guarantees.
[PostgreSQL transactions][pg-transactions], [WAL settings][pg-wal],
[asynchronous commit][pg-async]; [DG transaction wrapper][dg-transaction],
[deployment][dg-postgres].

Native OTLP acceptance persists one span per transaction. A batch is not one
atomic acceptance: earlier spans can already be committed when a later write
causes a retryable response. HTTP returns 503 for connection/other DB failures or
200 with partial-success rejection counts for integrity failures. Semantic
processors are not synchronously completed by that response.
[Per-span writer][dg-span-write], [HTTP acceptance][dg-otlp-http].

Finalization is accepted source mutation, distinct from a retry:

| Incoming/existing span state | Native persisted effect |
| --- | --- |
| First sight of `(trace_id, span_id)` | Insert the span; `seq` and `arrival_seq` start equal. |
| Completed incoming span over an existing partial | Replace mutable fields and allocate fresh `seq`; preserve `arrival_seq`, original start, parent, service and observation time. |
| Partial over partial, partial over completed, or completed retry over completed | Leave the stored row unchanged. |

These are the conditional SQL writer's rules, not an inference from transport
message count. Remembering only that a span identity was once processed cannot
also represent its later finalization obligation. Even a no-op conflict attempt
can consume a sequence value. [Finalization SQL][dg-span-sql],
[ADR: span finalization][dg-finalization], [PostgreSQL sequences][pg-sequence].

**A sequence is allocation order, not commit order or a completeness proof.**
`nextval` atomically allocates distinct values across sessions, is not rolled back
on transaction abort, and can leave gaps. At READ COMMITTED, an ordinary SELECT
sees rows committed before that statement began. Consequently this execution is
legal:

1. Transaction A allocates `seq=41` and remains uncommitted.
2. Transaction B allocates `seq=42` and commits.
3. A consumer reads `WHERE seq > 40`, sees 42 and commits its cursor at 42.
4. A commits 41; later `WHERE seq > 42` queries omit it.

This is a deduction from the sequence and visibility contracts, explicitly
acknowledged by native trace-trigger and alert source. It applies equally to a
new work-intent/outbox table if discovery merely advances a maximum allocated
sequence. Gaps cannot distinguish aborted allocations from unfinished commits,
and `ORDER BY seq` cannot repair the visibility hole.
[PostgreSQL sequences][pg-sequence], [READ COMMITTED][pg-isolation];
[trace-trigger caveat][dg-trace-trigger], [alerts caveat][dg-alert-driver].

NOTIFY has a different ordering guarantee: delivered notifications from different
transactions follow commit order; identical channel/payload notifications inside
one transaction can coalesce. Notifications are delivered only to listening
sessions and registrations end with the session. LISTEN setup itself has a
documented race, with a commit-then-inspect rule. Commit-ordered notifications do
not turn an allocation-ordered table cursor into a commit-ordered stream, and
they provide no offline work replay. DG explicitly treats them as latency hints;
durable tables/progress and polling carry recovery.
[PostgreSQL NOTIFY][pg-notify], [LISTEN][pg-listen];
[shared driver contract][dg-driver].

The shared driver commits each derived write with its cursor advance and drains
existing backlog at startup. Separate correction obligations cover in-place
parent/endpoint/membership changes, payload/time/order changes, deletions and
specified behind-cursor leg insertions. Label lineage, interaction risk and trace
risk retain their own correction progress; consuming another processor's queue
cannot fulfill their obligations. This is the durable behavior orchestration is
replacing, not merely a collection of wake-up channels.
[Driver transactions and startup][dg-driver],
[correction migration][dg-corrections], [causal-order ADR][dg-causal-order].

Under the agreed PostgreSQL/RabbitMQ split, **recoverable accepted work requires
durable facts identifying unfinished accepted mutations and their obligations**.
Recording acceptance and work intent in one PostgreSQL transaction can supply
that property; an equivalent reconstructible pending-work record can also do so.
The precise representation is a decision. A committed source row plus only an
in-memory dispatch intention does not supply it, and RabbitMQ confirms do not
atomically cover the source transaction. Likewise, a committed output plus only
an in-memory intention to run its successor can strand downstream processing.
These are failure-window deductions from the independent PostgreSQL transaction
and RabbitMQ ownership-transfer contracts. [PostgreSQL transactions][pg-transactions];
[RabbitMQ acknowledgment semantics][rmq-reliability],
[independence of confirms and acks][rmq-relationship].

## RabbitMQ routing and the task/result handoffs

| Mechanism | Guarantee and boundary |
| --- | --- |
| Durable queue plus persistent publication | Queue/message recovery across broker restart, within the chosen queue/storage contract. Durable queue naming alone does not persist a transient message. |
| Positive publisher confirm | Broker acceptance. For persistent messages routed to durable queues, confirmation follows disk persistence; for quorum queues it follows quorum acceptance. It does not confirm inference, collector handling or a PostgreSQL commit. |
| `mandatory` publication and return handling | Reports an unroutable publication. An unroutable message can receive a positive confirm; `basic.return` is sent before that confirm when mandatory. The check establishes routing to at least one queue, not that an arbitrary complex binding topology reached the intended task/result destination. |
| Manual consumer acknowledgment | Transfers responsibility away from the broker, allowing deletion. The application determines what completed handling means. |
| Manual acknowledgment plus prefetch one | Bounds unacknowledged pushed deliveries for the configured consumer/channel scope; it does not itself serialize all inference calls in a process. Prefetch has no effect on `basic.get`. |
| Queue FIFO | Single-channel publication preserves enqueue order; different channels/connections interleave. Priorities and redelivery affect effective delivery order. Multiple consumers can complete processing out of order. Confirm callbacks can also arrive out of publication order. |

Sources: [queue durability and ordering][rmq-queues],
[confirm timing and unroutable messages][rmq-confirm-timing],
[required routing][rmq-routing], [consumer acks and confirms][rmq-confirms],
[prefetch][rmq-prefetch], [confirm ordering][rmq-confirm-order]. The completion
ordering consequence follows from independent consumers doing independent work.
The required destination's queue/exchange/bindings and their retained lifecycle
remain part of the actual routing contract; mandatory alone cannot detect a
message successfully routed to the wrong bound queue.

For the already agreed task/result-queue architecture, the necessary handoff
ordering is:

1. PostgreSQL durably records accepted work before relying on asynchronous
   processing. Dispatch stays recoverable until task publication is confirmed
   with successful required routing.
2. A worker consumes with manual acknowledgment and performs detection. It
   publishes the result to the retained result queue and obtains the required
   routing/persistence confirmation **before acknowledging the input task**.
3. Any result collector validates the result against authoritative durable work,
   then commits its accepted result/disposition and associated progress/next-work
   facts in PostgreSQL. It acknowledges the result delivery **after that commit**.

This is an ordering invariant derived from the separate ownership boundaries,
not a proposed workflow DAG or implementation. Worker task acknowledgment may
precede the collector's PostgreSQL commit because the confirmed durable result
queue then owns the result. That acknowledgment still must not be interpreted as
PostgreSQL completion. A durably recorded rejection of an obsolete result is
also a handling disposition; it cannot satisfy current work.
[RabbitMQ ownership transfer][rmq-reliability], [confirm timing][rmq-confirm-timing];
[PostgreSQL atomicity][pg-transactions].

| Interrupted boundary | Observable uncertainty or repeat |
| --- | --- |
| Source/work intent commits; process dies before task publication | Accepted work survives only if durable recovery can rediscover the unfinished dispatch. |
| Publish is sent; its confirm is lost | The broker might already own the message. Resending can create another delivery of the same logical task. |
| Task confirm succeeds; dispatcher dies before recording dispatch | Recovery may resend. The dispatcher cannot remove this duplicate window with acknowledgment ordering alone. |
| Result confirmation succeeds; worker dies before task ack reaches the broker | The task can be redelivered and inference/result publication repeated. The first result may already exist. |
| Collector commits result/progress; its result ack is lost | Result redelivery must observe the durable prior handling and avoid another effect. |
| Task is acked before reliable result handoff, or result is acked before PostgreSQL commit | A subsequent crash can leave no recoverable result; this is a lost-work window. |

The matrix follows from [RabbitMQ retransmission and duplication][rmq-publisher-safety],
[automatic requeueing][rmq-requeue], [ack ownership semantics][rmq-reliability]
and [PostgreSQL transactions][pg-transactions]. Confirms have no guaranteed
response time. Reconnecting creates new channels; delivery tags are
channel-local and must be acknowledged on their original channel. A delivery tag
is not a durable logical task identity. A retransmitted logical task can arrive
as a new message even when its `redelivered` flag is false.
[Confirm behavior][rmq-confirms], [delivery identifiers][rmq-delivery-tags],
[publisher retry][rmq-publisher-safety].

Correlation does not assign a result to the replica holding an HTTP waiter. A
shared result queue can deliver to any collector; durable keyed PostgreSQL
publication lets every waiter read the result regardless of collector or waiter
restart. Exclusive/auto-delete reply queues have connection/consumer-dependent
lifetimes. Direct Reply-To has at-most-once reply delivery and no durable buffer.
They cannot substitute for the selected durable result ownership.
[Queue lifetimes][rmq-queues], [Direct Reply-To][rmq-direct-reply].

Durability remains conditional on queue type, storage, retained queue lifecycle
and loss policies. Quorum queues protect confirmed messages while a majority of
their members are not permanently unavailable; a one-node durable queue is not
proof of replicated fault tolerance. TTL and delivery-limit policies can expire,
drop or dead-letter work. Default dead-letter republishing is not protected by
publisher confirms; quorum at-least-once dead-lettering has additional
configuration requirements and can duplicate forwarding. None of those policies
is chosen here. [Quorum data safety][rmq-quorum-safety],
[dead-letter safety][rmq-dlx], [quorum dead-lettering][rmq-quorum].

Message TTL governs queued lifetime, not cancellation of a running model call.
Expired messages may remain behind live messages until queue-head cleanup, and
expiry can race delivery. Queue TTL governs unused queue deletion. Neither is a
precise workflow timer or a terminal application outcome. The native detector is
synchronous and exposes no cancellation/deadline argument. Source-specific
budgets and result acceptance rules therefore remain application facts; the
capture gate's deadline is not automatically inherited by native processing.
[RabbitMQ TTL][rmq-ttl]; [detector interface and implementation][dg-detector];
[map scope][map].

## Duplicate effects, generations and owner fencing

The transport supports repeated delivery; **exactly-once inference is not
established**. Failure detection takes time, and an abandoned computation can
overlap a redelivered task. Two fixed warm workers plus one serial inference per
worker provide the agreed ordinary allocation shape, not a broker guarantee
that a paused old process can never still execute. Prefetch controls deliveries,
not CPU cancellation. DG already loads one detector at construction and has a
verdict warm-readiness precedent. [Automatic requeueing][rmq-requeue],
[prefetch][rmq-prefetch]; [model lifetime][dg-detector],
[warm readiness][dg-verdict-warm].

PostgreSQL unique constraints and conditional updates can arbitrate a single
durable effect. At READ COMMITTED, competing updates wait and re-evaluate the
WHERE predicate against the committed replacement row. To claim that repeated or
obsolete results cannot complete current work, publication must validate the
relevant identities/generations in the transaction that writes its effect:

| Distinct check | What it establishes |
| --- | --- |
| Logical work/result identity | A retry repeats the same obligation rather than creating another completion. |
| Source/evidence and computation generation | The result belongs to the intended accepted mutation and expected detector/output contract, rather than an earlier source version or incompatible worker. |
| Current owner/attempt generation, when takeover is used | A paused former owner cannot publish merely because it once held a lease or connection. |

The exact identities, owner unit and representation are later decisions.
Uniqueness alone rejects duplicate keys; it does not establish freshness,
correct input association, or compatibility. A process-local lease check before
network computation leaves a check-to-commit window. Generations carried in a
message are claims until compared with durable authority. These are deductions
from [PostgreSQL uniqueness][pg-unique], [conditional update behavior][pg-isolation]
and [RabbitMQ delivery scope][rmq-delivery-tags], with concrete native precedents:

- Correction queues refresh a generation per queued key. Label and trace-risk
  replay commit derivation first, then delete only the generation observed. A
  crash repeats work; a new correction survives acknowledgment. This uses
  generation equality, not a global `generation > watermark` claim.
  [Correction migration][dg-corrections], [label acknowledgment][dg-label-ack],
  [trace correction acknowledgment][dg-trace-correction].
- Leg-ready holds a dedicated session advisory lock and serializes cursor,
  correction and priority computations through `Turns`. Its write transaction
  conditionally updates the observed cursor sequence **and timestamp** before
  writing the risk record. The timestamp catches another publication that left
  the cursor sequence unchanged. This closes the window in which the lock's
  separate connection dies after checking but before a paused writer publishes
  after its replacement. Correction publication also claims the observed request
  generation in the same transaction. [Sole-consumer ownership][dg-leg-owner],
  [Turns][dg-turns], [cursor/stamp fence][dg-leg-fence],
  [correction publication][dg-leg-correction].
- Interaction-level risk locks recheck cached fingerprints and normalized latest
  records to suppress identical versions. Evidence is gathered before the final
  write transaction; two different evidence computations can still land the
  older one last if uncoordinated callers bypass the serial authority. The OPA
  cache commits separately and can survive a later risk-record rollback.
  [Risk prepare/write contract][dg-risk-write], [risk cache boundary][dg-risk-cache],
  [native compute ordering][dg-turns].

These are specific native contracts, not a generic leased workflow engine or a
proof that every source correction is absent at a result's commit. Corrections
can require subsequent re-gather/replay. Advisory locks are cooperative and
expire with their session/transaction; losing a database lock does not cancel
already running external computation. [PostgreSQL advisory locks][pg-locks];
[native session lock][dg-session-lock], [correction replay][dg-causal-order].

Native generation meanings must remain separate. Classification is write-once
by `content_hash` alone; `model_version` is metadata and any existing row
satisfies native classification readiness. Automatic model/config invalidation
is absent. The operational reclassification runbook and dependent label replay
remain distinct from retries of the same queued detector work. The risk evidence
fingerprint includes current effective OPA input but excludes policy contents;
policy-only changes need a separate trigger. Introducing task/owner generation
checks does not authorize changing those native semantics.
[Classification writer][dg-classification], [write-once ADR][dg-write-once],
[readiness SQL][dg-ready], [policy fingerprint][dg-policy-fingerprint],
[documented reclassification limit][dg-label-limits].

**Per-key fences do not fix global downstream sequence discovery.** Native
trace-trigger consumes `interaction_risk_records` by a sequence watermark and
explicitly relies on one serial leg-ready producer. Native alerts consume
`trace_risk_records` by a sequence watermark and explicitly rely on a serial
trace-risk producer; involuntary producer overlap reopens the allocation/commit
hole. Central publication can be replicated only with coordinated durable
authority; merely centralizing code or making each interaction idempotent does
not satisfy these downstream contracts. [Trace-trigger source][dg-trace-trigger],
[alert source][dg-alert-driver], [shared cursor implementation][dg-driver].

Trace rollup reads current live interaction membership and compares its latest
normalized aggregate under the shared trace lock. Alerts apply their lifecycle
to an exact committed trace-risk record, with an alert lock and record-reference
deduplication. Those are durable downstream obligations distinct from successful
classification or interaction-risk publication.
[Trace computation][dg-trace-compute], [alert generation][dg-alert-generation].

## Trace locks, shared entities and cross-conversation readiness

Sidecar reconciliation, structural lineage, label lineage and trace-risk
aggregation take the shared transaction-scoped trace advisory lock before their
trace reads and hold it through commit. Multi-trace callers acquire locks in
sorted order before queue/derived-row locks. READ COMMITTED matters: later
statements then observe the participating prior writer's commit after the lock
wait. This prevents the documented reconciliation/lineage deletion race.
Graph/streaming upserts instead rely on correction triggers. It is not a lock
automatically enforced on every span, entity or external computation.
[Trace lock contract][dg-trace-lock], [READ COMMITTED snapshots][pg-isolation],
[cooperative advisory locking][pg-locks].

One READ COMMITTED transaction is not a fixed snapshot across all its statements.
A trace lock covers only cooperating writers using that key, not every shared
entity/holding writer in another trace. Taking the lock only when publishing a
remotely computed plan cannot make the plan's earlier inputs current. Row locks,
unique keys and sorted lock order likewise do not prove complete prior
cross-conversation evidence. These limitations follow from the lock and snapshot
contracts above and the native multi-statement [label loader][dg-label-loader].

Locking also does not establish producer ownership. Sidecar reconciliation's
wanted set comes from all native spans of the trace; its delete predicates
remove interactions/legs absent from that set with no producer discriminator.
Another semantic writer using the same trace can have its rows removed even if
all writes lock correctly. This is an ownership fact for later adapter/coexistence
decisions, not a selected new-source fix. [Sidecar planning][dg-sidecar-plan],
[reconciliation deletes][dg-sidecar-delete].

Current native label lineage has shared persistent state:

- Entities have cross-trace stable identities. Label memory defaults to `call`
  for LLM/tool/user/client, `conversation` for agent, and `persistent` for service;
  `LABEL_MEMORY_SCOPES` overrides by natural key. Structural data lineage does
  not consume these label-memory declarations. [Entity vocabulary][dg-entities],
  [memory scope][dg-memory], [domain distinction][dg-memory-domain].
- With `LABEL_CROSS_CONVERSATION` on, the fold loads other-conversation holdings
  of persistent senders. Migration 0031 persists `label_occurrences`,
  `label_crossings` and `label_crossed_edges`; rows are replaced by receiving
  trace rederivation. Holding validity is an event-time open interval, not
  ingestion/commit order or an expiry-job guarantee. [Crossing tables][dg-cross-migration],
  [prior loader][dg-priors], [crossing rules][dg-cross-rules].
- Current prior lookup uses the receiving interaction's **current** trace
  membership and the origin interaction's current membership where available.
  The row's stored trace identifies the writer and can lag a membership move
  until rederivation. The lookup does not mean already published dependent edges
  have been replayed. [Membership-aware prior lookup][dg-priors],
  [documented dependent limits][dg-cross-limits].
- Changed inherited summaries or carried levels queue interaction-risk work in
  the same label-write transaction. Risk forwards crossed labels only when
  inherited labels and the crossing switch are both on. These are existing
  outputs/configuration behavior, not proposed capture-aware inheritance.
  [Label publication and requests][dg-label-publish], [carried change detection][dg-label-store],
  [risk forwarding][dg-cross-forward].

**Local leg readiness does not mean complete shared prior context.** Normal risk
readiness is no payload or a stored classification. With inherited labels enabled,
payload-bearing readiness additionally matches the label row's current trace and
payload and requires no pending local label-dirty trace. It does not compare a
shared-entity holdings generation, assert that all earlier conversations have
arrived/replayed, or require structural data-lineage completion.
[Exact readiness SQL][dg-ready], [risk observer dependency][dg-risk-observer].

The baseline explicitly documents these cross-conversation limits:

| Trigger or timing | Current documented limitation |
| --- | --- |
| Receiving conversation derived before an earlier relevant value arrives | No automatic rederivation of the dependent conversation; event-time validity/common-value rules reflect available holdings until it is derived again. |
| Source interactions move to another trace | Dependent crossing edges can retain old `from_trace_id` and a chain can stop at the crossing until dependent rederivation. |
| Another conversation's receiver, time or deleted leg changes its holdings | A previously derived dependent conversation can keep a removed crossing or miss an added one until rederivation. Ready-run derivation precedes correction replay, so a receiving conversation arriving with the correction can also see old holdings. |
| Cross-enabled overlapping processors or interleaved conversations | A crossing can be missing until rederivation. Sorting touched traces by first-leg event time within one ready run is not a global event-order/completeness guarantee. |
| Crossing/scope configuration changes; late entity rows; reclassification | Switching crossings on does not look back; scope changes do not automatically rebuild history. Late entity arrival and reclassification do not automatically trigger label rederivation; documented recovery uses explicit replay. |

Sources: [dependent replay limits][dg-cross-limits],
[overlap/interleaving manifest][dg-label-deploy],
[ready-run ordering and replay order][dg-label-run],
[configuration/reclassification documentation][dg-label-limits],
[scope declarations][dg-label-config]. A local trace lock, clean local dirty
queue or stored `complete` label status cannot upgrade these documented facts
into a cross-conversation completion promise. The migration preserves supported
behavior and records these limits; repairing them requires separate scope and
decisions. [Map scope boundary][map].

## Questions sharpened for the decision tickets

The evidence resolves the research question. It leaves concrete contract choices
for the map's human decision sessions:

- Which accepted native mutation/obligation identity and publication generation
  will the selected workflow units bind, including finalization, corrections and
  any shared-entity input? A once-processed span ID, broker delivery tag and
  native content-hash classification each answer different questions.
- How will downstream trace-risk/alert obligations remain discoverable if
  central publication commits independent results concurrently? Existing
  per-key locks and global sequence watermarks do not answer this together.
- What evidence snapshot/ownership contract will describe cross-enabled native
  work while preserving the baseline's supported crossings and documented
  delayed-replay limits? Local readiness must not be renamed into a stronger
  global completion claim.

No orchestration was implemented or tested, no cluster/private state was changed,
and no integration branch or PR was created. Verification here is primary-source
inspection, immutable-source citation checking and Markdown/diff validation;
it is not runtime fault-injection or capacity evidence.

[ticket]: https://github.com/rossoctl/lab-data-governance/issues/374
[map]: https://github.com/rossoctl/lab-data-governance/issues/372
[dg-main]: https://github.com/rossoctl/lab-data-governance/commit/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe
[dg-postgres]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/deploy/k8s/20-postgres.yaml#L31-L106
[dg-transaction]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/db/__init__.py#L203-L234
[dg-span-write]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/otlp_receiver/write_span.py#L192-L247
[dg-span-sql]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/otlp_receiver/write_span.py#L159-L188
[dg-otlp-http]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/otlp_receiver/server.py#L277-L337
[dg-finalization]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/adr/0004-span-finalization-model.md
[dg-driver]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/_driver.py#L11-L258
[dg-corrections]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/db/migrations/versions/2026_11_04_0028_correction_replay.py#L1-L262
[dg-causal-order]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/adr/0035-trace-local-causal-leg-order.md
[dg-trace-trigger]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/risk/trace_trigger/driver.py#L1-L39
[dg-alert-driver]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/risk/alerts/driver.py#L1-L26
[dg-detector]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/classification/detector.py#L27-L150
[dg-verdict-warm]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/api/verdict_app.py#L52-L104
[dg-label-ack]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/driver.py#L329-L351
[dg-trace-correction]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/risk/trace_trigger/driver.py#L128-L145
[dg-leg-owner]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/leg_ready/__main__.py#L156-L192
[dg-turns]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/leg_ready/driver.py#L224-L273
[dg-leg-fence]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/leg_ready/driver.py#L561-L597
[dg-leg-correction]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/leg_ready/driver.py#L497-L555
[dg-risk-write]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/compute.py#L366-L417
[dg-risk-cache]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/compute.py#L183-L255
[dg-session-lock]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/db/__init__.py#L394-L464
[dg-classification]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/classification/driver.py#L83-L156
[dg-write-once]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/adr/0024-classifications-are-write-once-keyed-on-content-hash.md
[dg-ready]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/leg_ready/driver.py#L177-L221
[dg-policy-fingerprint]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/utils.py#L598-L643
[dg-trace-compute]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/trace_compute.py#L227-L261
[dg-alert-generation]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/alerts/generate.py#L282-L308
[dg-trace-lock]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/trace_lock.py#L1-L66
[dg-label-loader]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/driver.py#L127-L213
[dg-sidecar-plan]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/interactions/sidecar.py#L374-L390
[dg-sidecar-delete]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/interactions/sidecar.py#L663-L684
[dg-entities]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/CONTEXT.md#L127-L149
[dg-memory]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/data_lineage/memory.py#L208-L286
[dg-memory-domain]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/CONTEXT.md#L895-L914
[dg-cross-migration]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/db/migrations/versions/2026_11_13_0031_label_crossings.py#L1-L42
[dg-priors]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/driver.py#L162-L213
[dg-cross-rules]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/label-lineage.md#L239-L271
[dg-label-publish]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/driver.py#L229-L251
[dg-label-store]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/store.py#L257-L273
[dg-cross-forward]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/labels.py#L58-L85
[dg-risk-observer]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/risk/engine/observer.py#L66-L89
[dg-cross-limits]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/label-lineage.md#L273-L284
[dg-label-deploy]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/deploy/k8s/93-label-lineage.yaml#L19-L34
[dg-label-run]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/data_governance/processors/label_lineage/driver.py#L254-L294
[dg-label-limits]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/docs/label-lineage.md#L262-L300
[dg-label-config]: https://github.com/rossoctl/lab-data-governance/blob/910f3bbfd5f4a71f521d9aa2de5b878e9dfd6abe/deploy/k8s/93-label-lineage.yaml#L148-L175
[pg-transactions]: https://www.postgresql.org/docs/16/tutorial-transactions.html
[pg-wal]: https://www.postgresql.org/docs/16/runtime-config-wal.html#GUC-SYNCHRONOUS-COMMIT
[pg-async]: https://www.postgresql.org/docs/16/wal-async-commit.html
[pg-sequence]: https://www.postgresql.org/docs/16/functions-sequence.html
[pg-isolation]: https://www.postgresql.org/docs/16/transaction-iso.html#XACT-READ-COMMITTED
[pg-notify]: https://www.postgresql.org/docs/16/sql-notify.html
[pg-listen]: https://www.postgresql.org/docs/16/sql-listen.html
[pg-locks]: https://www.postgresql.org/docs/16/explicit-locking.html#ADVISORY-LOCKS
[pg-unique]: https://www.postgresql.org/docs/16/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS
[rmq-reliability]: https://www.rabbitmq.com/docs/4.2/reliability
[rmq-relationship]: https://www.rabbitmq.com/docs/4.2/confirms#relation
[rmq-queues]: https://www.rabbitmq.com/docs/4.2/queues
[rmq-confirm-timing]: https://www.rabbitmq.com/docs/4.2/confirms#when-publishes-are-confirmed
[rmq-routing]: https://www.rabbitmq.com/docs/4.2/reliability#routing
[rmq-confirms]: https://www.rabbitmq.com/docs/4.2/confirms
[rmq-prefetch]: https://www.rabbitmq.com/docs/4.2/confirms#channel-qos-prefetch
[rmq-confirm-order]: https://www.rabbitmq.com/docs/4.2/confirms#publisher-confirms-ordering
[rmq-publisher-safety]: https://www.rabbitmq.com/docs/4.2/reliability#publisher-side
[rmq-requeue]: https://www.rabbitmq.com/docs/4.2/confirms#automatic-requeueing
[rmq-delivery-tags]: https://www.rabbitmq.com/docs/4.2/confirms#consumer-acks-delivery-tags
[rmq-direct-reply]: https://www.rabbitmq.com/docs/4.2/direct-reply-to#when-to-avoid
[rmq-quorum-safety]: https://www.rabbitmq.com/docs/4.2/quorum-queues#data-safety
[rmq-dlx]: https://www.rabbitmq.com/docs/4.2/dlx#safety
[rmq-quorum]: https://www.rabbitmq.com/docs/4.2/quorum-queues#dead-lettering
[rmq-ttl]: https://www.rabbitmq.com/docs/4.2/ttl
