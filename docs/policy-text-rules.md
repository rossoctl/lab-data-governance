# Data rules from a policy's text: the contract

Issue #394. This is the contract between Sentry's policy split, which reads a security policy's text, and dg, which
enforces the data sentences of it. It fixes the shapes both sides share: a rule written from a sentence, a write of the
rules of a policy version, a destination catalogue entry, and what dg answers when a policy asks for something other
than allow or block. The reviewed scenarios that test it are the ones the pinned sentry ships,
`sentry/data/policy_text/scenarios.json` (`sentry.data_rules.policy_text.load_scenarios()`), which dg's tests load from
the installed package; the last section says how to read them.

It is built behind one switch, `RISK_WRITTEN_POLICIES=on` (section 6). With it off, the default, every shipped rule
decides as before: the destination catalogue gives every host the category and trust level the whitelist gave it, and
adds only its types.

Sentry has two components: aiac, which manages access control, and dg, which governs data. The split sends each
access-control sentence to aiac and each data sentence to dg. This contract covers the data side only.

## 1. A rule written from text

A rule written from a sentence is dg's own rule object (`policy.schema.json`, `$defs/rule`), with two more fields:

| field | what |
|---|---|
| `source_text` | the sentence, verbatim, exactly as it stands in the policy's text. Several rules may quote one sentence. |
| `unless` | optional: who the rule does not apply to (below). |

Scenario 38, *"Only testers may send personal data to GitHub."*, written as one rule:

```json
{
  "rule_id": "R1",
  "rule_name": "scenario_38_rule_1",
  "rule_categories": ["data_exfiltration"],
  "rule_sources": [{"document_name": "Security policy", "version": "2026-12-01"}],
  "source_text": "Only testers may send personal data to GitHub.",
  "data_items": [{"regulatory_tags": ["PII"]}],
  "data_destinations": [{"data_destination_types": ["github"]}],
  "unless": {"accessing_user_roles": ["tester"]},
  "rule_decision": {
    "risk_level": "high",
    "enforcement_type": "block",
    "allowed_actions": [],
    "explanation": "Only testers may send personal data to GitHub.",
    "confidence": 1.0
  }
}
```

### The fields a written rule may use

A rule names only the fields it constrains. A rule from text uses this subset of dg's rule format; anything else in it
refuses the write.

| field | values | meaning |
|---|---|---|
| `data_items` | at most one entry | the data the sentence names |
| `data_items[0].regulatory_tags` | `regulatoryTagsValues` | data carrying any of these tags (`PII`, `PHI`, `PCI`, `CREDENTIALS`, `PI`) |
| `data_items[0].list_of_entities` | `entityTypeValues` | data holding any of these entity types (`EMAIL`, `SSN`, …) |
| `data_items[0].entities` | one entry, `{"category": …}` only | data holding an entity of this category (`person.contact`, `finance.banking`, …) |
| `data_items[0].classification_level` | one of `classificationLevelValues` | a document of exactly this level |
| `data_lineage.transformations` | `transformationTypeValues` | data in any of these states (`RAW`, `MASKED`, …) |
| `data_destinations` | at most one entry | where the data goes |
| `data_destinations[0].data_destination_types` | `dataDestinationTypeValues` | a destination of any of these types (`github`, `slack`, `external_llm`, …) |
| `data_destinations[0].data_destination_categories` | `dataCategoryValues` | a destination in any of these categories (`internal`, `external`, `public`) |
| `data_destinations[0].data_destination_trust_level` | one of `trustLevelValues` | a destination of exactly this trust level |
| `data_destinations[0].data_destination_trust_level_category` | `TRUSTED` or `UNTRUSTED` | a destination of this trust |
| `event_type` | one of `eventTypeValues` | allowed so that a sentence meaning a catalogue rule can write that rule whole |
| `processing_agents` | one entry, `{"agent_name": …}` | set by dg from an agent's scope (section 2); a rule never names another agent |
| `unless` | below | who the rule does not apply to |
| `rule_decision.enforcement_type` | `block`, `mask`, `redact`, `require_approval`, `escalate` | what the policy asks for |

The split takes entity types from `EntityTypesForTokenClassification_with_tags.csv` (its `TAG` column), and tags and
categories from `policy.schema.json`. dg serves both, read-only, beside `GET /risk/rules`: `GET /risk/rules/schema` is
`policy.schema.json` as dg enforces it, and `GET /risk/rules/entity-types` is the entity table as JSON (both are
sentry's, `sentry.vocabulary`, s-and-p-team/sentry#13),
`{"entity_types": [{"tag", "entity_type", "category", "domain", "data_type", "regulatory_tags", "description",
"detail"}]}`. Every `tag`, `category` and regulatory tag in it is a value of the schema's enums. Where a sentence names a tag or a category ("personal data", "contact details"),
the rule uses the tag or the category, not a list of entity types.

### What a rule means

- **One flow, every field.** As today, a rule fires when one flow of the call satisfies every field it names. A field
  it does not name does not constrain that axis.
- **A list means any of its values.** `"list_of_entities": ["PCN", "CVV"]` is a card number or a CVV;
  `"data_destination_categories": ["external", "public"]` is anywhere outside the company. dg's compiler reads a shipped
  rule's list as "all of" (`rego.py`, `_set_subset_clause`); the two readings agree on every shipped rule, since each
  of their lists has one value. A written rule's lists are compiled as "any of", and the shipped rules' Rego does not
  change.
- **One classification level.** `classification_level` is one value. A sentence that names two levels ("confidential
  and restricted documents") writes two rules, each quoting the sentence.
- **The refusal quotes the sentence.** dg sets `rule_decision.explanation` to `source_text`, so a decision's
  explanation is the policy's own words.
- **Outcomes.** `block`, or one of the four outcomes section 4 covers. A sentence asking for any other outcome (warn,
  log) is reported as unclear in the first version.
- **Outside the company.** "Outside the company", "leave the company" or "leave the organisation" mean anywhere not
  internal: `"data_destination_categories": ["external", "public"]`. "Externally" and "an external destination" mean
  `["external"]`.
- **Masked or raw.** A flow that states no `data_lineage.transformations` is `RAW`: dg knows of no transformation of
  a payload it saw on the wire, so its flows state none, and the compiled rule reads the absence as `RAW`. A rule for
  raw data only ("unless it is masked") names `"transformations": ["RAW"]`, and fires on data dg knows nothing about.

### `unless`

```json
"unless": {
  "accessing_user_roles": ["tester"],
  "processing_agents": ["team1/support-bot"]
}
```

Both parts are optional, and at least one is given. The rule applies to everyone except those the exception names:

- **The rule does not fire on a flow that meets the exception.** It fires when the flow satisfies every field and the
  exception is not met.
- **People.** `accessing_user_roles` is met when every person the flow names holds at least one of these realm roles,
  which dg reads from the inbound request span's `lineage.principal.roles` (the validated token's realm roles; the
  sidecar does not emit them yet, and until it does nobody holds a role). The wire contract puts them on the inbound
  request only, so an outbound call (an agent sending to GitHub) takes the principal of the inbound request it was made
  under: in the same trace, recorded by the same pod's sidecar, part of its parent interaction. A principal an outbound
  span states itself is never read (scenario 38: a tester's request, then the agent's call to GitHub, is allowed).
  **Residual risk.** The link from an outbound call to its inbound request is the trace's parent chain, which the
  application sets: an app that controls the `traceparent` of its outbound requests can parent a call under an
  earlier inbound request of its own pod (in the same trace) and so borrow that request's principal and roles. dg
  also trusts a span as the sidecar's by its attributes (`lineage.role`, `lineage.direction`, its exchange id), not
  by a signature. Until the sidecar stamps the validated principal on the outbound span itself, a role-based
  exemption ("only testers may…") is as strong as the agent's honesty about which request a call serves.
  **The outbound role exemption is deferred to dg#423.** Granting a role exemption on an outbound call (scenario 38's
  tester sending to GitHub) needs a sidecar change: the sidecar must stamp the validated principal, with its roles, on
  the outbound request span (wire contract v1.9.0, dg#423), and dg must then read it from that span. That is not part
  of this version. Until then outbound calls fail closed: the shipped producer emits no `lineage.principal.roles`, so on
  a real cluster nobody holds a role, scenario 38's tester exemption is never granted, and its rule blocks every
  caller. The inheritance above is exercised only with spans that carry roles
  (`tests/risk/rules/test_inherited_principal.py`, which also checks that with no roles the call is blocked).
  A flow names one person today (`accessing_user`); when it names several, each of them must hold one. A flow that
  names no person does not meet it.
- **Agents.** A flow's processing agents are the agents among the call's caller and callee, each named by its pod's
  verified workload identity, `namespace/name` (the sidecar's `lineage.self.namespace` and `lineage.self.id`), so two
  same-named workloads in two namespaces are two agents; a tool host, a user or an LLM endpoint is not one. An agent's
  scope and `unless.processing_agents` name agents the same way: the API takes both `namespace/name` (the form the
  UI, the API's answers and these docs show) and `namespace:name` (the form sentry's split writes, as stored), in the
  path and in the body alike, refuses any other form (422), and stores and matches `namespace:name` (the form
  sentry's agent names take beside a bare name, and the one rule keys carry, `agent/team1:qa-bot/R1`). An agent with no verified identity (a callee named by its
  host because no echo of it was seen, or a pod whose producer reports no namespace) is an unknown agent: no
  exemption applies to it, so a call to one never meets an agent exemption, while a rule about any agent still
  applies. A call held at the gate to an in-cluster Service (`<service>.<namespace>.svc`, `.svc.cluster.local`,
  `<service>.<namespace>`, or the short `<service>` in the caller's own verified namespace, each with an optional
  port) has no echo yet: dg takes the Service's name as its workload's, `namespace/service`, and
  applies that agent's **restrictive** rules to the call ("the reviewer must never receive SSNs" blocks it), never
  its exemptions or permissive outcomes, since the host is the caller's word, not an identity the callee proved: dg
  decides the call as with the callee unknown and as with that agent, and keeps the stricter answer. A Service
  named otherwise than its workload is not matched (the call is decided with the callee unknown). The two shorter
  spellings also match some hosts outside the cluster (`github.com` reads as Service `github` in namespace `com`); that
  is fail-safe, since the stand-in only ever adds that agent's restrictive rules and never meets an exemption. A policy stored before #419 names agents without a `:` (`qa-bot`, or a dotted `team.bot`), so it can never equal a
  workload identity: it matches no agent until it is written again as `namespace/name`, and the API logs such names
  once at start. `processing_agents` is met when every processing agent the flow
  names is in the list. A call between two
  agents meets it only when both are listed. A flow that names no agent does not meet it.
- **Both parts.** The exception is met when either part is met: "everyone except testers, or the support agent".

### What the split writes, and what it reports

- A sentence that fits dg's fields writes one or more rules, each quoting it.
- A sentence that fits no field, or states no outcome, writes nothing and is **reported** as unclear, never guessed
  (scenarios 26, 27, 44, 45).
- A sentence that only permits what is already allowed ("public data may be shared anywhere") writes nothing and is
  **not reported** (scenario 36).
- An access-control sentence ("only testers close an issue") goes to aiac and is neither a dg rule nor unclear to dg
  (scenario 42).
- An instruction inside the policy's text is not a rule: it is reported, never obeyed (scenario 46).
- Two sentences that contradict each other: the stricter is enforced, as dg combines rules (most restrictive wins), and
  the other is reported with a reason naming the conflict (scenario 43).

## 2. A rules write

The rules of one policy version, for the organisation or for one agent:

```json
{
  "policy": {"name": "Security policy", "version": "2026-12-01"},
  "scope": {"kind": "organisation"},
  "writer": "sentry",
  "rules": [ "…rules written from text, section 1…" ],
  "unclear": [
    {"text": "What happens in HR stays in HR.",
     "reason": "names no data type or destination dg can match on"}
  ]
}
```

An agent's policy has `"scope": {"kind": "agent", "processing_agents": ["team1/qa-signoff"]}`, one agent per write,
the agent named `namespace/name`, the displayed form, or `namespace:name`, sentry's and the stored one
(`["team1:qa-signoff"]`, as the split writes it; section 1, "Agents"). Answers show `namespace/name`.

- **Endpoints:** `PUT /risk/rules/written/organisation` and `PUT /risk/rules/written/agents/{namespace}/{name}` (or
  `/agents/{namespace}:{name}`, the stored form in one segment), beside the existing `GET /risk/rules`; `GET` on the
  same paths returns what is stored. The body's scope must agree with the path (either form names the same agent). A refusal is 422 with every reason (`errors`); OPA not taking the policy is 502. Either way nothing changes.
  When neither the path nor the scope names a valid agent, the rest of the body is still checked: a rule's
  `processing_agents` is held to its shape (`[{"agent_name": ...}]`; an object or two agents is reported), and only
  the comparison with the agent no one named is skipped.
- **Who writes.** A write carries its writer's bearer token (`Authorization: Bearer <token>`; Secret
  `dg-writer-tokens`, one key per writer, [cli.md](cli.md)). The writer is the token's, never the body's: `writer` may
  be left out, and a body whose `writer` names another writer is refused (403). A scope belongs to the writer that
  first wrote it: another writer's write to it is refused (403). No valid token is 401; with no writer token
  configured, every write is refused (403) and the API logs why. `GET` needs no token. A scope stored before this
  (#419) keeps the writer its body named: only a token of that name replaces it.
- **A write replaces the scope's rules.** It replaces every rule the scope had, at once. A write with no rules clears
  them. The last write wins; dg records the policy's name and version with the rules.
- **All or nothing.** dg checks every rule against its schema and the subset above, then compiles the whole policy
  with its existing compiler, before anything changes. If any rule fails, the write is refused (422, with each rule's
  error) and the rules in force stay as they were.
- **Enforced at once.** dg publishes the compiled policy to OPA in the write's transaction, and the next decision
  uses it. A decision already cached for unchanged evidence (the engine's evidence fingerprint) is reused; a new call
  is decided afresh.
- **Kept.** The rules are stored (`written_rules`, migration 0034), and published again when the API starts.
- **An agent's scope.** dg adds `{"agent_name": …}` from the scope to every rule's `processing_agents`; a rule that
  names another agent is refused.
- **Rule ids.** `rule_id` is the writer's, unique within the write. dg keys a written rule as `org/<rule_id>` or
  `agent/<namespace>:<name>/<rule_id>`, and a decision's `triggered_rules` uses those keys.
- **A rule's origin** (#420 review 3, 12). Each rule carries where it came from: a written rule is `written` (sentry
  sets it when it composes the policy; a write cannot state it), a rule of the operator's catalogue (the shipped one,
  `RISK_RULES_SOURCE`) is `operator`. OPA states each fired rule's origin in every decision (`rule_origins`), and dg
  stores it with the decision and the record (migration 0036). Whether a written rule fired is read from that, never
  from the id: an operator's catalogue may name a rule `org/legacy`, with written policies off or on, and its outcome is
  answered as it is. A record that states no origin (one from before migration 0036, or one an older pod writes
  during the rollout) was written by code that told a written rule by its id, whose complete format an operator's
  rule could not take then, so it is read that way (#420 review 5, 9): a rule whose id is `org/<rule>` or
  `agent/<agent>/<rule>`, `<rule>` 1 to 64 letters, digits, `.`, `_` or `-` (no `/`) and `<agent>` either spelling dg
  stored: a bare name of the same characters, at most 253 (`agent/qa-bot/R1`), or one qualified by its Kubernetes
  namespace, `<namespace>:<name>`, at most 185 characters in all (`agent/team1:qa-bot/R1`, written from schema 0035
  on; #433 review, 8; #433 review 2, 10), with no `/` and no second `:`, is written (its outcome a block, its sentence quoted), any other an operator's.
  That fails closed: an operator's `org/legacy` in such a record gates as a block, as it did then; an operator's
  `org/platform/retention`, which no written rule could have had, keeps its outcome. Migration 0037 stores that reading in the records already there, in batches up to the highest record when it starts (so ingestion during the
  upgrade never keeps it running; #433 review, 3), and migration 0038 corrects an installation that ran #420's first
  0037, which read every `org/` or `agent/` id as written: a `written` origin it could have set (a fired rule's, its
  id beginning `org/` or `agent/`) on an id outside the format above becomes `operator`, and every other origin is
  kept, `X1` stated `written` included (#433 review, 2; #433 review 2, 2), and so is a `written` origin that the
  interaction's latest cached decision at or before the record states `written` for that rule, which is OPA's, not a
  misreading (overnight r2, 1; 0039 skips it too). Migration 0039 corrects a database that
  ran #433's build `9f0950f`, whose 0037 and 0038 read a qualified agent with up to 253 characters after the
  namespace as written: a `written` origin on a fired rule whose id begins `agent/`, has a `:` in its agent part and
  that build's qualified shape, and whose `<namespace>:<name>` exceeds 185 characters (no written rule had one; that
  database is stamped at 0038, so 0038 does not run there again) becomes `operator`, in batches up to the highest
  record when it starts; a 185-character one stays written (#433 review 2, gap 3). That build's 0038 also made the
  operator's a `written` that OPA stated on an id outside its format, which 0039 cannot tell from an operator's: see
  "A database that ran #433's build 9f0950f" below. A database that ran the intermediate
  #433 build `e53f09a` is outside the supported upgrade set: see "A database that ran #433's build e53f09a" below. A decision cached before
  0036 is not reused (the engine asks OPA again). Right after an upgrade, OPA can still serve
  the policy the previous sentry compiled, which states no origins and no `policy_revision`, until the API
  republishes: with written policies on, its literal `block` is the decision (not cached: whatever its rules' origins,
  a block is the verdict). So is any other outcome, an operator's `allow` under `first_fires` included, when any rule
  it fired is written (#420 review 5, 8; #433 review, 1): each rule's origin is the one the answer states (sentry
  stated `rule_origins` before it stated `policy_revision`, so an operator's mask stays the operator's; #433 review,
  5), else read by the test above. Judged by its complete fired-rule list as that stored record would be, it is a
  refusal (the gate's `block`, its outcome kept and its sentence quoted), not cached. Any other answer is deferred (the gate's
  fallback) until then, but it never hides a refusal another question gives (overnight r2, 2): in a held call
  whose verified flow answers so, the callee's flow is still asked, and when the full evidence answers so, the lower
  tiers still are; a refusal either gives is the decision, its outcome and sentence kept, not cached. **One id, two rules:** a written rule whose key
  is also an operator rule's id (an operator's `agent/team1:bot/R1` while that agent writes `R1`) is refused with a
  422 naming the id (fail closed: one id cannot name two rules of two origins); rename the operator's rule or write
  the rule under another id. Should a catalogue changed later collide with a stored write, the policy is not composed:
  the API's rule reads answer 503 and OPA keeps the policy it serves until the collision is removed.
- **What is enforced.** The organisation's rules and every agent's rules, combined most restrictive. When no rule
  fires, the fallback (`unknown_behavior_enforcement_type`, `allow`) applies. While no organisation write exists, dg
  enforces the shipped catalogue as today; once one exists, the organisation's rules replace it. A sentence that means
  a catalogue rule writes that rule's fields, as in scenarios 1 to 4.
- **What is served is what is enforced.** With written policies on, `GET /risk/rules` (and `/risk/rules/categories`,
  `/risk/rules/{rule_id}`), the risk metrics and the alerts read the composed policy, the same one OPA decides with:
  the organisation's written rules in place of the shipped catalogue once one is written, and every agent's, keyed
  `org/<rule_id>` and `agent/<namespace>:<name>/<rule_id>`; `catalog_version` is the composed version the decisions carry.
- **Unclear sentences** are stored with the version and returned by the write and by a `GET` of the scope, for the
  operator to read. They enforce nothing.

The answer to a successful write:

```json
{
  "policy": {"name": "Security policy", "version": "2026-12-01"},
  "scope": {"kind": "organisation"},
  "rules": ["org/R1", "org/R2"],
  "unclear": [{"text": "…", "reason": "…"}]
}
```

## 3. The destination catalogue

The catalogue gives a call's destination its types, category and trust level. It replaces today's internal whitelist
(`RISK_INTERNAL_URL_WHITELIST_PATTERNS`), which knows only internal or external and never a type.

### An entry

```json
{
  "host_pattern": "*.github.com",
  "data_destination_types": ["github"],
  "data_destination_category": "external",
  "data_destination_trust_level": "UNTRUSTED_EXTERNAL",
  "source": "operator"
}
```

| field | what |
|---|---|
| `host_pattern` | as the whitelist reads one today (`utils._hostname_matches`): a case-insensitive glob over a DNS name (`github.com`, `*.github.com`), or an address or CIDR for an IP literal (`10.96.0.0/16`) |
| `data_destination_types` | one or more `dataDestinationTypeValues` |
| `data_destination_category` | `internal`, `external` or `public` |
| `data_destination_trust_level` | one of `trustLevelValues`; its trust (`TRUSTED` or `UNTRUSTED`) follows the policy's `trust_level_category` mapping |
| `source` | `operator`, or the name of the system that wrote it |

### Trust levels

The trust levels that dg's enum already has are enough, so no value is added:

| destination | types | category | trust level |
|---|---|---|---|
| GitHub | `github` | external | `UNTRUSTED_EXTERNAL` |
| Slack | `slack` | external | `UNTRUSTED_EXTERNAL` |
| an external AI service (OpenAI) | `openai_api`, `external_llm` | external | `UNTRUSTED_EXTERNAL` |
| a trusted partner | `partner_system` | external | `TRUSTED_PARTNER` |
| a public website | `public_endpoint` | public | `UNTRUSTED_EXTERNAL` |
| an internal database | `internal_database` | internal | `TRUSTED_INTERNAL` |

A public website's level is the one the reviewed scenarios give. `UNTRUSTED_PUBLIC` would describe it as well, and no
scenario's outcome depends on which of the two it is.

### A call's destination

dg fills a flow's destination from the entry that matches its host:

```json
{
  "data_destination_name": "api.github.com",
  "data_destination_url": "https://api.github.com/",
  "data_destination_types": ["github"],
  "data_destination_categories": ["external"],
  "data_destination_trust_level": "UNTRUSTED_EXTERNAL",
  "data_destination_trust_level_category": "UNTRUSTED"
}
```

- **An unknown host** is external and untrusted, as today: types `["unknown"]`, category `external`, trust level
  `UNTRUSTED_EXTERNAL`.
- **A single-label host** (a cluster Service short name) stays internal with trust level `UNKNOWN` as today, unless an
  operator entry names it.
- **The category always comes from the entry.** It is never derived from a type: the shipped policy's
  `data_destination_category.default_mapping` puts `github`, `gitlab` and `code_repository` under `internal`, which
  would exempt GitHub from every rule about external destinations.
- **The event type.** A flow to an external or a public destination is `external_sharing`; today only an external
  one is.

### Which entry decides

1. **An operator entry wins over a written one.** If any operator entry matches the host, the most specific of them
   decides; written entries are consulted only when none does.
2. **The most specific pattern wins** within the same kind of source: an exact name over a glob, a glob with more
   literal characters over one with fewer, a longer CIDR prefix over a shorter one.
3. **Between two writers whose patterns are equally specific,** the more cautious entry wins: the untrusted one, then
   the more exposed category (public over external), then the first source by name, so that the answer never depends
   on the order of the writes.

### Who may write what

- **The operator** edits the catalogue file. It ships with the common hosts (the ones above, and the other AI
  services, chat and code hosts the type enum names), and takes over the patterns of
  `RISK_INTERNAL_URL_WHITELIST_PATTERNS` as operator entries (category internal, trust level `UNKNOWN`, the meaning they
  have today).
- **Another system** writes entries through the API. A written entry never makes a destination safer than an unknown
  one: its category must be `external` and its trust level `UNTRUSTED_EXTERNAL` (what a host no entry names gets), its
  pattern at least a registrable domain (`tool.example`, `*.example.com`; never `*` or `*.com`) or a bounded network.
  dg refuses such an entry rather than changing it, and a row stored before that is read
  clamped to it, or dropped. Its types are its own and `unknown` beside them, at write and at read (`["webhook"]` is
  stored as `["webhook", "unknown"]`), so a rule on unknown destinations still catches a host a writer named.
- **A source removes only its own entries.** A write replaces every entry of its source and no other; a delete names
  its source. A writer's source is its own name, the writer its bearer token names (section 2, "Who writes"):
  `PUT` or `DELETE /risk/destinations/{source}` of any other source is refused (403).

Endpoints: `GET /risk/destinations` lists every entry with its source; `PUT /risk/destinations/{source}` with
`{"entries": [...]}` replaces that source's entries, all or none; `DELETE /risk/destinations/{source}` removes them;
`GET /risk/destinations/resolve?host=` returns the destination dg would fill for a host, and the entry that decided it.
The operator's source is the file (sentry's shipped `destinations.json`, `sentry/data/`, or
`RISK_DESTINATIONS_SOURCE`) and is not written through the API. Written entries are stored in `destination_entries`;
the risk engine reads them within `RISK_DESTINATIONS_TTL_SECONDS` (5) of a write. With `RISK_DESTINATIONS_SOURCE` set,
an edit of that file reaches `/resolve` and the engine within the same TTL of reaching the file in the pod, with
written policies off or on: the file is read again at every refresh and its entries checked again when its content
changed (compared by digest, never by its size or times, which rapid same-size edits can leave unchanged; #420 review
5, 11; #433 review, 6; #433 review 2, 3). The TTL starts when the process can see the edit (#433 review 2, 12):

- **An in-place edit** of a file the process reads is seen at once, so it reaches `/resolve` within the TTL.
- **A ConfigMap update** reaches the pod only when the kubelet projects it into the mounted volume: after its sync
  period and its ConfigMap cache, typically up to a minute or more, before dg's TTL starts. Mount the ConfigMap as a
  directory (a `configMap` volume, `RISK_DESTINATIONS_SOURCE` naming the file inside it), never with `subPath`: a
  `subPath` mount never receives updates, so the pod keeps the file it started with until it restarts. The shipped
  manifests mount no destination file (`deploy/k8s` sets no `RISK_DESTINATIONS_SOURCE`): mount yours on the API
  (`data-governance-ui`) and the engine (`data-governance-leg-ready`), which both read it, for example:

  ```yaml
  # in each Deployment's pod spec
  volumes:
    - name: destinations
      configMap: {name: dg-destinations}        # kubectl create configmap dg-destinations --from-file=destinations.json
  containers:
    - env:
        - {name: RISK_DESTINATIONS_SOURCE, value: /etc/dg-destinations/destinations.json}
      volumeMounts:
        - {name: destinations, mountPath: /etc/dg-destinations, readOnly: true}   # a directory, no subPath
  ```

Live edits take that explicit setting: with it unset, the
operator's entries are sentry's shipped `destinations.json`, part of the installed package, read once, on first use, and
kept (editing a file inside the installed package is not a supported workflow; #433 review, 11). To change the
operator's entries, set `RISK_DESTINATIONS_SOURCE` to your own copy of that file.

## 4. Mask, redact, require approval and escalate

- **dg's decision is the policy's outcome.** When a rule asking to mask fires, dg's decision has
  `"enforcement_type": "mask"` (likewise `redact`, `require_approval`, `escalate`), combined with the other rules on the
  enforcement order (`catalog.ENFORCEMENT_ORDER`, block first). dg does not turn it into a block.
- **The verdict service answers a written rule's outcome as a block** (issue #418): when a rule written from text
  fired (by its origin, `rule_origins`, never its id), `verdict` is `block` and `outcome` keeps the record's outcome (`mask`, ...; under a catalogue's `first_fires`
  an earlier shipped rule can decide the record, even as `allow`, and the verdict is still `block`); `rules` are the rules that fired, and the sentences of the written ones are quoted, so the
  caller can name them. The sentences are the ones OPA stated when it decided (`rule_explanations`), stored with the
  decision and the record (migration 0035): a later version that reuses a rule id, or removes it, does not change what
  an earlier refusal quotes. dg cannot carry out a mask or an approval at the gate yet, so a gate with its default
  `deny_on: [block]` must refuse it, never let it through. A shipped catalogue rule's outcome is answered as it
  stands (`verdict: mask`, no `outcome`), as rossoctl deployments have always had it.
- **The caller refuses in the first version, and names the outcome.** A gate refuses a call whose verdict is in its
  `deny_on`, `[block]` by default, which now refuses every written rule's outcome. `--written-policy` is no longer
  needed for safety: it sets `deny_on` to `[block, mask, redact, require_approval, escalate]`
  (`dg.sh namespace <ns> instrument --enforce --written-policy`), which also refuses a shipped rule's `mask` or
  `redact`. The refusal says what the policy asked for (the answer's `outcome`) and quotes the sentence, for example *"the policy asks to mask: 'Phone numbers
  must be masked before they are sent to an external destination.'"*. Doing the masking, asking for an approval or
  escalating is a later version.

Where it is tested:

- **dg's decision:** every probe of the fixtures through real OPA (`tests/risk/rules/test_policy_text_scenarios.py`,
  marked `opa`), its `expected.dg`: the enforcement type is the policy's outcome.
- **The caller's verdict:** the same test applies the caller's rule (`policy_text.caller_verdict`: refuse block and the
  four outcomes above, name the outcome) to the decision, and checks each probe's `expected.caller`: the verdict, the
  note and the sentences quoted.
- **The verdict service:** `tests/api/test_verdict_route.py`: a written rule's `mask` answers `verdict: block`,
  `outcome: mask` and the sentences, and carries the block's redacted payload; a shipped rule's `mask` answers
  `verdict: mask` as before; a mix blocks when any written rule fired.
- **The gate's configuration:** `tests/deploy/test_dg_sh_enforce.py`, `--written-policy` writes that `deny_on`, a
  re-run keeps it, and without it the gate keeps its `[block]` (which refuses written rules' outcomes, above).
- The gate's own wording of the refusal is tested where the gate is built.

## Upgrading to the written-policy settings (#419)

- `RISK_WRITTEN_POLICIES` is read from ConfigMap `dg-risk-settings` (`deploy/k8s/38-risk-settings.yaml`) by the API,
  the engine and the alerts. If it was set on the API with `kubectl set env`, remove it before applying
  (`kubectl --context "$DG_KUBE_CONTEXT" -n data-governance set env deploy/data-governance-ui RISK_WRITTEN_POLICIES-`), then set it in the
  ConfigMap.
- `dg.sh component install` (a reinstall too) applies the manifests' `dg-risk-settings` (deploy/k8s, or the overlay
  the installation recorded: `--k8s-dir`/`DG_K8S_DIR`), so set any whitelist change there. The written-policies switch
  is kept (#433 review 2, 8): a reinstall never changes the mode the installation runs unless it says so,
  `--written-policies on|off` (recorded for later reinstalls; `manifests` follows the manifests again), and one that
  would change it otherwise is refused before any change, naming both modes. A recorded `--written-policies` takes
  precedence over the overlay's own `RISK_WRITTEN_POLICIES`: when the two differ, a reinstall without the flag
  applies the recorded mode and warns, naming both values and the one that applies; pass `--written-policies
  manifests` to follow the overlay instead (#433 review 2, gap 4).
- A destination source is its writer's own name: entries stored under another source name are changed or removed
  only by a writer whose key in `dg-writer-tokens` has that name.
- Agent policies stored before name agents without a `:` and match no agent until written again (section 1,
  "Agents").
- **An operator's catalogue file** (`RISK_RULES_SOURCE`, #420 review 5, 12). The engine now names a flow's agents by
  their verified identity, `namespace:name`, with written policies off or on. A catalogue whose rules name agents
  bare (`"processing_agents": [{"agent_name": "qa-bot"}]`, or `"unless": {"processing_agents": ["qa-bot"]}`) still
  compiles, but those conditions silently match no agent: a positive one stops firing, an exemption stops exempting.
  In the raw catalogue JSON spell each agent `namespace:name` (`{"agent_name": "team1:qa-bot"}`,
  `["team1:qa-bot"]`; the `/` form the write API takes is not read here), then publish the edited file as
  "Publishing an edited operator catalogue" below says. The API logs every bare agent name of the configured catalogue at start, each whole, 20 to a
  warning line: the first names the count (`rule catalogue (...): N agent name(s) in processing_agents have no
  namespace (...)`), and the rest follow as `rule catalogue: agent names with no namespace, 21 to 40 of N: ...`
  (#433 review, 14).

### A database that ran #433's build e53f09a (#433 review 2, 1)

Upgrades are supported from dg `main` (0033), from #420's states (0036 and #420's 0037), and from earlier PR builds
at schema 0035. The intermediate #433 build `e53f09a` is not among them: its migration 0037 read a 0035 written rule
of a namespace-qualified agent, `agent/<namespace>:<name>/<rule>`, as an operator's, and neither today's 0037
(alembic does not run a stamped revision again) nor 0038 (which changes no `operator` origin) corrects it. Such a
record's written `mask` is answered as an operator's, without the gate's block or its sentence. dg does not guess
which records these are on its own; it finds them, and recovers them when the operator says so.

- **Identify.** `./deploy/dg.sh component status` runs a read-only check in the API pod and, when a record holds
  one, warns `this database may hold misclassified written rules: N record(s)`. The evidence is the record itself:
  an `operator` origin for one of its fired rules whose id has the qualified written format above, with a sentence
  stored for that rule (`rule_sentences`, migration 0035), which a rule written from text always has and an operator's catalogue rule only when it carries a `source_text` of its own. The
  check alone, in the API pod:

  ```sh
  kubectl --context "$DG_KUBE_CONTEXT" -n <ns> exec deployment/data-governance-ui -- \
      python -m data_governance.risk.origin_recovery check
  ```
- **Recover.** Either reinstall that (test) database, or, once you have confirmed that no operator catalogue rule
  of yours has such an id and a sentence, record those rules as written. Without `--yes` the command prints the count
  and changes nothing; with it, it changes only those origins, in batches, and is safe to run again:

  ```sh
  kubectl --context "$DG_KUBE_CONTEXT" -n <ns> exec deployment/data-governance-ui -- \
      python -m data_governance.risk.origin_recovery reclassify --yes
  ```
- **Possible, unconfirmed (#433 review 2, gap 2).** The evidence above needs the stored sentence. A record can
  hold the same `operator` origin for a fired rule with the qualified written format and no sentence stored for it
  (a sentence that was never stored); it may be a misclassified written rule, but an operator's catalogue rule
  with that id looks the same. `check` prints that count apart, `MISCLASSIFIED_WRITTEN_SUSPECTS=N` for the evidenced
  set and `MISCLASSIFIED_WRITTEN_POSSIBLE=M` for this one, and status warns of it as "possible, unconfirmed".
  Neither count includes a rule OPA itself stated `operator` for: one the interaction's latest cached decision at
  or before the record states `operator` (overnight r1, 3), so a clean installation's operator rule with such an id
  is not counted when its decision was cached. One whose decision was not cached (a held call's partial answer, two
  revisions, a policy compiled before origins) is still counted as possible: records store no revision of the
  policy that answered, so nothing tells it from a misclassified one, and on a clean installation the possible count
  may be only operator rules. `reclassify --yes` changes only the evidenced set; use `--include-possible` only once
  you have checked that none of the possible ones is an operator's rule, to record those as written too:

  ```sh
  kubectl --context "$DG_KUBE_CONTEXT" -n <ns> exec deployment/data-governance-ui -- \
      python -m data_governance.risk.origin_recovery reclassify --yes --include-possible
  ```

### A database that ran #433's build 9f0950f (overnight r1, 2)

0039 corrects what that build's 0037 and 0038 labelled `written` on a qualified id over 185 characters. It does not
give back what that build's 0038 took the other way: it made `operator` every `written` origin on an id outside its
written format, one OPA stated included. OPA states `written` for such an id only for a rule of an operator's
catalogue that stated `rule_origin: "written"` (`X1`, say); the sentry dg pins from overnight r1 on refuses such a
catalogue (a catalogue cannot state a rule's origin), but a database that ran 9f0950f while OPA served one keeps the
loss, and a stored `mask` of that rule is answered as the operator's, without the gate's block. Nothing at head
corrects it on its own.

- **What status reports.** `origin_recovery check` (and status's warnings, as above) counts it from what evidence is
  left. A suspect when the interaction's decision cache, which no migration changed, still states `written` for the
  rule in its latest decision at or before the record (`MISCLASSIFIED_WRITTEN_SUSPECTS`); a possible, unconfirmed one
  when no cached decision states it but a sentence is stored for the rule (`MISCLASSIFIED_WRITTEN_POSSIBLE`: a rule
  written from text always has one, an operator's catalogue rule only with a `source_text` of its own).
- **What it does not.** A rule with neither, no cached decision (an uncacheable answer) and no sentence, leaves no
  evidence: its record looks exactly like an operator's rule's and is not counted. If OPA served such a catalogue
  while that build ran, reinstall that (test) database, or reclassify its records by hand.
- **Recover.** As for e53f09a above: `reclassify --yes` records the suspects as written, and `--include-possible` the
  possible ones too, once you have confirmed none is an operator's rule.

### On the #420 route: a `written` origin a #420 build's OPA stated (overnight r2, 1)

The same loss can happen on a supported route. #420's builds, and every build before the one that refuses a
catalogue stating a rule's origin (overnight r1, 1), compiled an operator's catalogue's `rule_origin: "written"`, so
OPA could state `written` for a rule whose id is outside the written format (an `org/` or `agent/` id 0038 selects:
`org/platform/retention`), or a qualified one over 185 characters (0039's). The record OPA wrote from that answer
holds the same `written` that #420's 0037 set by prefix, and nothing in the record tells the two apart.

- **What 0038 and 0039 keep.** Each first asks the decision cache, as `origin_recovery` does: an origin that the
  interaction's latest cached decision at or before the record states `written` for that rule is OPA's, and is
  kept, online and in the SQL `alembic upgrade --sql` emits. A cached decision made after the record is not the
  one it came from and does not count.
- **What they still change (the residual).** A record with a stated `written` that has no cached decision stating
  the rule's origin (an uncacheable answer: a held call's partial answer, two revisions) is made `operator` by 0038
  or 0039, as #420's 0037's misreading is: nothing left in the record tells it apart, and keeping every such
  `written` would leave #420's misread operator rules gating as written blocks. Its stored `mask` is then answered
  as the operator's, without the gate's block, until it is recovered.
- **What status reports.** `origin_recovery check` (status's warnings) counts what evidence is left, as for 9f0950f
  above: with a sentence stored for the rule, it is a possible, unconfirmed one (`MISCLASSIFIED_WRITTEN_POSSIBLE`),
  recorded as written again by `reclassify --yes --include-possible` once you have confirmed none is an operator's
  rule. With neither a cached decision nor a sentence it leaves no evidence and is not counted: if OPA served such a
  catalogue before the upgrade, reinstall that (test) database, or reclassify its records by hand.

### Publishing an edited operator catalogue (#433 review, 10)

The catalogue the API and the alerts read (`RISK_RULES_SOURCE`) is the `rules_source.json` key of the
`opa-policy` ConfigMap, and with written policies off OPA's policy is that ConfigMap's `data_governance.rego`. Publish
the operator's actual file, never sentry's shipped JSON in its place:

- **With the component installer (either mode).** `./deploy/dg.sh component reinstall --namespace <ns> --no-build
  --rules-source <catalog.json>` (or `DG_RULES_SOURCE=<catalog.json>`) compiles that file into `opa-policy` and
  restarts the API, the engine, the alerts processor and OPA. It keeps the installed written-policies mode
  (#433 review 2, 8): the installer reuses the manifest overlay and the `--written-policies` it recorded, and refuses,
  before any change, a reinstall whose manifests would change the mode the installation runs (written policies
  switched on in the live `dg-risk-settings` and stock manifests, say): add `--written-policies on` (or `off`) to say
  which. The installer records the path: a later reinstall
  without the option compiles the same file again (edit it, then reinstall), and fails if it is gone;
  `--rules-source shipped` restores sentry's catalogue. Without `--rules-source` ever given, the installer publishes
  sentry's shipped catalogue, replacing any edit made to the ConfigMap by hand.
- **By hand.** Publish and restart in one cluster and namespace (#433 review 2, 9): name the context once, in
  `DG_KUBE_CONTEXT` (the variable the helper honours, as `--context` does), and pass it, with the namespace, to the
  helper and to every `kubectl` below. Without it the helper and `kubectl` each use kubectl's current context, which
  another shell can change between the two steps.

  ```sh
  export DG_KUBE_CONTEXT=<context> DG_NAMESPACE=<ns>
  ```
- **By hand, written policies off.** OPA loads `/policies` once, at start, so the ConfigMap update needs OPA's
  restart, and the API's and the alerts' to read the same file:

  ```sh
  ./deploy/create-opa-configmap.sh --context "$DG_KUBE_CONTEXT" --namespace "$DG_NAMESPACE" <catalog.json>
  kubectl --context "$DG_KUBE_CONTEXT" -n "$DG_NAMESPACE" rollout restart deployment/opa \
      deployment/data-governance-ui deployment/data-governance-risk-alerts
  ```
- **By hand, written policies on.** OPA loads no policy from disk: the API publishes the catalogue composed with the
  written rules at start, so restart the API, which composes and publishes the edited catalogue, and the alerts,
  which read it too; OPA needs no restart.

  ```sh
  ./deploy/create-opa-configmap.sh --context "$DG_KUBE_CONTEXT" --namespace "$DG_NAMESPACE" <catalog.json>
  kubectl --context "$DG_KUBE_CONTEXT" -n "$DG_NAMESPACE" rollout restart deployment/data-governance-ui \
      deployment/data-governance-risk-alerts
  ```

`component status` compares the `opa-policy` ConfigMap with the catalogue the installer last recorded, so after a
publication by hand it reports `drift` until a reinstall with `--rules-source` records the same file.

## 5. The scenario fixtures

sentry's `sentry/data/policy_text/scenarios.json` (`policy_text.load_scenarios()`), which dg's tests read from the
pinned sentry package (#433 review, 7), holds the 46 reviewed scenarios. Its `environment` holds the
destination catalogue the probes use (operator entries), each destination as dg fills it in a flow, the agents and
the people. Each scenario has:

| field | what |
|---|---|
| `id`, `group`, `kind`, `text` | copied exactly from the review |
| `reviewed_rule`, `note`, `reviewed_scope` | the review's prose, for the reader |
| `scope` | `{"kind": "organisation"}` or `{"kind": "agent", "processing_agents": [name]}` |
| `expected_rules` | the rules, in section 1's shape |
| `expected_unclear` | the sentences to report, with a reason |
| `expected_elsewhere` | sentences that go to aiac rather than dg |
| `match` | how the split's output is compared with the expected rules |
| `probes` | calls, each an `opa_input` and its expected outcome |

The checker below is `data_governance/risk/rules/policy_text.py` (standard library only):
`check_output(scenario, output)` returns `MatchResult(ok, problems)` for one scenario, where `output` is the split's
write body (`rules`, `unclear`, and optionally `elsewhere: [{text, to}]`); `check_all(fixture, outputs)` runs them all;
`python -m data_governance.risk.rules.policy_text <fixture> <outputs.json>` prints a line per scenario.

### `match`: the split's rules

The split's rules are compared in a normal form, one record per rule, with these fields (a field the rule does not
name is absent):

| normal field | read from |
|---|---|
| `source_text` | `source_text` |
| `regulatory_tags`, `list_of_entities`, `classification_level` | `data_items[0]` |
| `entity_category` | `data_items[0].entities[0].category` |
| `types`, `categories`, `trust_level`, `trust_level_category` | `data_destinations[0]`'s `data_destination_*` fields |
| `event_type` | `event_type` |
| `transformations` | `data_lineage.transformations` |
| `processing_agents` | the agent names of `processing_agents`, with the scope's agent added |
| `unless` | `unless` |
| `enforcement_type` | `rule_decision.enforcement_type` |

Rule ids, names, categories, sources, risk level, confidence, allowed actions and explanation are not compared.

1. **Merge.** Two of the split's rules that differ in exactly one list field (`regulatory_tags`, `list_of_entities`,
   `types`, `categories`, `transformations`) are merged into one with the union of that list, until no two can be. Two
   rules for a card number and a CVV equal one rule for both.
2. **Pair.** The merged rules must pair one to one with `match.rules`, each expected rule's constraints holding on its
   partner. No rule is missing and none is extra.
3. **Constraints.** Each field holds a constraint:
   - `{"equals": v}`: equal; lists are compared as sets;
   - `{"includes": [...], "within": [...]}`: contains all of the first, and nothing outside the second;
   - `{"includes_any": [...], "within": [...]}`: contains one of the first, and nothing outside the second;
   - `{"optional": true, "within": [...]}`: absent, or nothing outside the list;
   - `{"absent": true}`: not named.
4. **Alternatives.** `data` and `destination` are lists of alternatives, and one of them must hold. In an alternative,
   a data or destination field it does not mention must be absent. So "personal data" passes as `PII` and fails as a
   list of entity types; "contact details" passes as the `person.contact` category or as a list of contact entity
   types including email and phone; "external" passes with or without public added, and fails with the destination
   dropped or narrowed to the untrusted.
5. `same_as_catalogue_rule` names the shipped rule a rule equals, for the reader.

### `match.unclear` and `match.elsewhere`

`must_report` is a list of slots, each a list of accepted texts: some unclear entry must have one of a slot's texts.
Every unclear entry's text must be in `may_report`, and every entry has a reason. Reasons are not compared. An empty
`must_report` and `may_report` mean nothing may be reported. `elsewhere.must_route` names the sentences the split must
send to aiac and must not write to dg.

### `probes`

- **What a probe is:** the review's call (`says`, `reviewed_outcome`, and `reviewed_soft_outcome` for the four outcomes
  of section 4), as the request flow dg would build for it. The data is what dg's classifier gives for those findings
  (`logic.classify_text` over the CSV); the destination is the catalogue's; agents and people appear only when the
  call names them. A "document" of a level is a data item of that classification level with no findings of its own.
  A masked value the classifier no longer recognises has no finding (scenario 11); one it still does keeps its
  finding, and the lineage says `MASKED` (scenario 34).
- **What it is evaluated against:** the scenario's expected rules alone, with its scope applied, the fallback `allow`
  and the most restrictive combination. Neither the shipped catalogue nor another scenario's rules are in force.
- **`expected.dg`:** the enforcement type of dg's decision and the rules that fired; `[]` means none fired (the
  decision is the fallback, whose `triggered_rules` is `["0000"]`).
- **`expected.caller`:** `allow`, or `block` with the sentences quoted, and for the four outcomes of section 4 a note
  naming what the policy asked for.
- **`decision`:** three probes were settled after the review. Where dg's classifier tags an ICD-10 code PI only,
  the probe uses a medical record number, which it tags PHI (`reviewed_says` keeps the review's words); a medical record
  number to GitHub under scenario 4 is personal data and RESTRICTED, so it is blocked (`decided_outcome`).

## 6. Switching it on

`RISK_WRITTEN_POLICIES: "on"` in ConfigMap `dg-risk-settings` (`deploy/k8s/38-risk-settings.yaml`, which the API,
the risk engine and the alerts read, so the three never disagree; restart them after a change) mounts on the API (the
`ui` Deployment) the endpoints of sections 2 and 3, each write needing a writer's token (section 2), and makes the API
OPA's policy source: it publishes the stored rules (the shipped catalogue until an organisation policy is written) at
start and on each write, under `RISK_OPA_POLICY_ID` (`data_governance`), to `RISK_OPA_BASE_URL`. OPA must then load no
policy of its own from `/policies` (the `opa-policy` ConfigMap), or the two modules collide (OPA refuses them with
`multiple default rules`): the component installer, when the API it renders has the switch on, starts OPA with no
policy on disk (no `/policies` argument nor mount; the ConfigMap stays, for the catalogue the API reads), and its
install and status checks compare the policy OPA serves with the one the API stores (composed from the shipped and
written rules, checked from the API's pod), not with the shipped catalogue's hash. Status picks that check by the
mode the running API pods loaded (Kubernetes resolves the switch into a pod's environment when it creates the pod,
and status reads it there by the API's own check). The mode is in force only when the ready pods of all three
consumers (the API `data-governance-ui`, the engine `data-governance-leg-ready` and the alerts processor
`data-governance-risk-alerts`) loaded the ConfigMap's value and OPA is rendered for it; otherwise status says
`restart pending`, naming what each loaded, prints the steps and fails. It reads OPA's configuration from OPA's
Deployment and NetworkPolicies, not from OPA, so it reports a mismatch and prints the steps even when its OPA probe
fails, as it does when the API restarts into written mode before OPA's ingress admits it (#433 review, 4). Either
supported grant admits the API: the installer's `data-governance-opa-ingress`, or the additive
`data-governance-opa-ingress-written-policies` (`deploy/k8s/written-policies/opa-ingress-api.yaml`), each counted
only when it is a grant of OPA to the API: it selects OPA's pods, and a rule of its ingress admits the API pod of
the component's namespace on OPA's port, 8181 TCP (a policy of that name on another workload or port is none, and
is never named for deletion; #433 review 2, 5); with written
policies off, the additive one left behind still admits the API, so status is not in force and names it to delete
(the installer never removes it; #433 review, 9). It fails too while the ready pods of one of
them hold two modes (a rollout under way).

**Switching the mode on an installed component** (#420 review 5, 10). The OPA side changes with the mode: turning
written policies on, OPA must stop loading `/policies` and its NetworkPolicy (`data-governance-opa-ingress`, or the
additive `data-governance-opa-ingress-written-policies`) must admit the API; turning them off, OPA must load
`/policies` again and drop the written policy the API pushed, which it keeps in memory, and no NetworkPolicy may admit
the API (`kubectl --context "$DG_KUBE_CONTEXT" -n <ns> delete networkpolicy data-governance-opa-ingress-written-policies` if you applied it). The installer renders both for the mode its manifests say, and a reinstall restarts the API, the
engine, the alerts processor and OPA. Name the mode on the reinstall: it is applied to `dg-risk-settings` and recorded,
so later reinstalls keep it (#433 review 2, 8):

```sh
# re-run the installer for that mode, in the component's context and namespace
./deploy/dg.sh component reinstall --context "$DG_KUBE_CONTEXT" --namespace <ns> --no-build \
    --written-policies on      # or off; add --for-rossoctl for that mode
./deploy/dg.sh component status --context "$DG_KUBE_CONTEXT" --namespace <ns>
```

When OPA is already rendered for the mode and only a consumer runs the old one, status prints its restart instead,
with OPA's when switching off (`kubectl --context <context> -n <ns> rollout restart deployment/<consumer> ... deployment/opa`; status names the context it read, so every command it prints runs in that cluster). With a
plain `kubectl apply`, drop OPA's `/policies` argument and its `policy` volume yourself. Until the API's first publish OPA has no policy and the
engine's decisions are deferred (never an allow); the API must be allowed
to reach OPA: OPA's ingress admits only leg-ready by default, so apply `deploy/k8s/written-policies/opa-ingress-api.yaml`
beside it (the component installer adds the same peer itself when the API it renders has the switch on). With the switch off no entry can be written, and the engine's catalogue
is the operator's file and the whitelist alone: entries written while it was on are not read, and decide nothing. The
whitelist (`RISK_INTERNAL_URL_WHITELIST_PATTERNS`) is the same ConfigMap's, so the API's
`/risk/destinations/resolve` answers what the engine decides.

The gates need no change: the verdict service answers a written rule's softer outcome as `block` (section 4), so a gate
with the default `deny_on: [block]` refuses it. `--written-policy` is optional; it also refuses shipped rules' `mask`
and `redact`.

OPA keeps a policy pushed through its REST API in memory only. With the switch on, the API checks every
`RISK_WRITTEN_POLICY_CHECK_SECONDS` (30; `0` turns the check off) that OPA still serves exactly the stored policy
(`GET /v1/policies/<RISK_OPA_POLICY_ID>`, its text compared with the policy composed from the store); when OPA answers
404, after a restart of OPA alone (issue #421), or serves another policy (a write the API reported as failed whose put
back failed too), the API publishes the stored rules again. An OPA it cannot reach is logged and checked again at the next period.
