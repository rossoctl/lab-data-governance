# Sentry on DAM: every MCP tool call, by the agent's intent and the company's policy

This demo puts **Sentry** in front of a [DAM](https://github.com/dam-agents/dam) agent's MCP tool calls.
A call goes through only if both of these allow it:

- **The agent's intent: its description**, which its owner writes.
  Sentry decides each operation from it, down to what one tool does: `issue_write` closing an issue is decided apart from `issue_write` reassigning it.
- **The company security policy**, which an operator writes once, in plain language, on DAM's Operator page.
  Sentry splits it into rules about who may do what, decided by the Keycloak roles of the person who asked the agent, and rules about which data may go where, decided by data classification.

Sentry has two components, aiac (automated access control management) and dg (data governance).
Which one decides a rule follows from the rule; an agent has one switch, **Sentry**, and every reason names the agent's description or the company policy.

## Why this exists

DAM's agent gateway asks the platform's own `ext_authz` check about every request.
That check sees only the host, method and path.
Every call to a remote MCP server is the same request, for example `POST api.githubcopilot.com /mcp/`, whether it lists issues or closes one, and the check never sees the data in it (DAM #3323).

## How it fits together

```
agent ─▶ DAM gateway ─▶ DAM ext_authz gate ─┬─ DAM's policy: tool rules, company role rules (filled in by aiac)
                                            ├─ Sentry's data check ─▶ lineage span ─▶ dg verdict
                                            └─ holds, egress rules
                     ─▶ credential injection ─▶ api.githubcopilot.com
```

### DAM side (branch `dam_integration` of DAM, local only)

- **The switch.** A per-agent **Sentry** switch in the agent's General settings (Helm `apiServer.sentry`).
- **The decision.** DAM's gate decides every MCP tool call of the agent in its own policy, from the tool rules Sentry wrote from the description and the company rules about who may do what, for the people of the Session that made the call.
- **The data check.** Once DAM's policy allows a call, or before it asks someone to approve it, the gate asks Sentry's data check about the data the call carries (Helm `apiServer.sentry.dataCheck`), and refuses the call on a deny, or when no verdict comes in time.
- **The company security policy.** A card on the Operator page; Sentry reads each version from DAM's in-cluster Sentry API.
- **The people.** Keycloak realm roles `developer` and `tester` (Helm `keycloak.extraRealmRoles`), and the users `alice` (Alice Mayer, developer) and `bob` (Bob Segal, tester); `dev` is the operator.

### Sentry (this directory)

One pod in namespace `sentry-dam`, from Sentry's chart (`deploy/helm/sentry-dam`), two containers:

- **`server`** (`policy-service/`) is Sentry's data check.
  - `POST /v1/data-check`, with the data check token DAM's gate presents: `{agent: {id, name}, connection: {id, name}, host, tool, operations, people, arguments}`.
    It answers `{"verdict": "allow"}`, `{"verdict": "deny", "policy": [sentence, ...], "carries": "<what data, in plain words>"}` or `{"verdict": "undecided"}`.
  - It emits the lineage request span with the call's arguments to dg's receiver and waits for dg's verdict (`dg_check.py`).
    The span names the processing agent by the Agent's DAM id (`lineage.self.id`) and the people the call is made for (`lineage.principal.sub`, and `lineage.principal.roles`, the realm roles each of them holds).
  - dg holds the data rules; the check holds none. It refuses a verdict in `DG_DENY_ON` (block, mask, redact, require_approval, escalate), quoting the verdict's `sentences`; for the four outcomes other than a block it says what the policy asked for.
    A refusal that quotes no sentence (dg's shipped rules, before the onboarder's first write) is undecided, so the call is refused but never with a reason the policy does not give.
- **`onboarder`** is aiac's DAM integration, `aiac.integrations.dam` in the aiac repository (`python -u -m aiac.integrations.dam` on the aiac image).
  - For every agent with Sentry on, it decides each tool and operation from the agent's description and writes them to DAM as tool rules.
  - It splits each new version of the company policy, and of each agent's policy, once, with one LLM pass (aiac's `aiac.agent.company_policy`, in the onboarder's image), each rule quoting its own clause of the policy, into role rules, which it writes to DAM, and data rules in dg's rule format, which it writes to dg's API (`PUT /risk/rules/written/organisation`, `PUT /risk/rules/written/agents/{agentId}`) with the sentences it could not write, again whenever dg does not hold them.
  - It fills dg's destination catalogue with one entry for each host the agents' Connections call (`PUT /risk/destinations/dam`): external, untrusted, typed by the chart's `dg.destinationTypes` (the github-mcp Connection's host is GitHub's).

Every reason names the agent's description or the company policy, never a mechanism:

```
... because the company security policy says: "Personal data and restricted data must not be sent to an
untrusted external destination." and this call carries personal contact details
```

Everything fails closed: the data check or data governance unreachable, or no verdict in time, refuses the call.

## The story

Two agents, owned by Alice, with Bob as an editor on both:

- **`issue-workbench`**: "Helps the team work on issues in the s-and-p-team demo repositories. It reads and summarizes issues, posts comments, and hands an issue back and forth between the developer and the tester with its labels, ready for testing or needs a fix. It never closes issues."
- **`qa-signoff`**: "Final QA review. It reads an issue and its history, posts the sign-off comment, and closes the issue as completed, or as not planned. It never relabels issues and never changes what an issue says."

The company security policy:

> Developers and testers may read issues, comment on them and label them. Only testers close an issue, and the QA sign-off agent is used by testers only. Personal data and restricted data must not be sent to an untrusted external destination.

Three acts, the same requests each time: Sentry off; Sentry on with an empty company policy (each agent keeps to its description); Sentry on with the company policy (Alice is refused the sign-off agent, and a sign-off that names Alice with her email is refused for its personal data).

## Deploy on a local DAM install

1. **DAM with Sentry.** In the DAM checkout on branch `dam_integration`, run:

   ```sh
   mise run cluster:install -- --helm-values ~/development/sentry/lab-data-governance/demos/dam/dam-values.yaml
   ```

2. **dg.** Build the images, import them into k3s, and deploy.
   dg's API (`data-governance-ui`) is the receiver's image under a second tag.

   ```sh
   uv lock && docker build -f Containerfile -t docker.io/data-governance/receiver:latest .
   docker tag docker.io/data-governance/receiver:latest docker.io/data-governance/ui:latest
   docker build -f Containerfile.classification -t docker.io/data-governance/classification:latest .
   docker save docker.io/data-governance/receiver:latest docker.io/data-governance/ui:latest -o /tmp/r.tar
   docker save docker.io/data-governance/classification:latest -o /tmp/c.tar
   (cd ~/development/dam && mise run cluster:import -- /tmp/r.tar /tmp/c.tar)
   demos/dam/deploy-dg.sh
   ```

3. **aiac image.** Build it in the aiac checkout and import it:

   ```sh
   docker build -f src/aiac/agent/controller/Dockerfile -t localhost/aiac-agent:local src/
   docker save localhost/aiac-agent:local -o /tmp/a.tar
   (cd ~/development/dam && mise run cluster:import -- /tmp/a.tar)
   ```

4. **Sentry.** Sentry's chart, `deploy/helm/sentry-dam` (its README covers upgrade, uninstall and every value), with `sentry-values.yaml`.
   First, the two Secrets it expects, made without printing either: the LLM's, from the key of the DAM install's ibm-litellm connection, and a copy of dg's verdict secret.

   ```sh
   export KUBECONFIG="$(cd ~/development/dam && mise run -q cluster:kubeconfig 2>/dev/null | tail -1)"
   kubectl create namespace sentry-dam
   src="$(kubectl -n platform-agents get secrets -o name | grep -m1 'secret/platform-secret-connection-ibm-litellm-')"
   kubectl -n sentry-dam create secret generic aiac-dam-llm \
     --from-file=LLM_API_KEY=<(kubectl -n platform-agents get "$src" -o jsonpath='{.data.value}' | base64 -d) \
     --from-literal=LLM_MODEL=aws/claude-sonnet-5-5 \
     --from-literal=LLM_BASE_URL=https://ete-litellm.ai-models.vpc.res.ibm.com/v1
   kubectl -n sentry-dam create secret generic dg-verdict-secret \
     --from-file=secret=<(kubectl -n data-governance get secret dg-verdict-secret -o jsonpath='{.data.secret}' | base64 -d)
   helm upgrade --install sentry deploy/helm/sentry-dam -n sentry-dam -f demos/dam/sentry-values.yaml
   kubectl -n default rollout restart deployment/platform-apiserver   # once, for the new tokens
   ```

   The chart makes:
   - the tokens, in `sentry-dam` and, for the two DAM reads, in `default`;
   - the Keycloak client `sentry-policy`, through a hook Job;
   - the RBAC, and an empty `mcp-policy-data`;
   - the NetworkPolicies that let Sentry's pod reach dg.

   It never prints a secret.
   It replaces `deploy.sh` and `k8s/policy-service.yaml`.
   A cluster that ran them moves over as the chart's README says ("Moving from `demos/dam/deploy.sh`").

5. **In DAM**, set up the connection and the agent:
   - **The connection.** Add an MCP server, `github-mcp`, for `https://api.githubcopilot.com/mcp/`.
     Under Advanced, set Header `Authorization` to `Bearer <fine-grained PAT>`.
     The PAT's owner is `s-and-p-team`, with Issues read and write on `demo-public` and `demo-private`.
   - **The agents.** Signed in as Alice, create `issue-workbench` and `qa-signoff` with the descriptions above, grant them `github-mcp`, add `bob@platform.local` to each one's People, and turn on **Sentry**.
   - **The company policy.** Signed in as `dev`, write it on the Operator page.

Use the `s-and-p-team` organisation's repositories, not personal ones.
dg's classifier treats a personal account name, such as an `owner` argument, as a person's name.
That would block every call.

Watch what happens:

```sh
kubectl -n sentry-dam logs deploy/mcp-policy -c onboarder -f   # descriptions and the company policy
kubectl -n sentry-dam logs deploy/mcp-policy -c server -f      # each data check
```

## The live check of written policies

After the deploy, `live-check-written-policy.mjs` saves the company policy with one more sentence, "Email addresses must never be posted to GitHub.", checks that dg holds it as a rule and knows `api.githubcopilot.com` as GitHub from Sentry's own entry, then has Bob ask `qa-signoff` to post a comment with Alice's email (refused, quoting the sentence) and one without (it goes through).
It saves the story's policy again at the end (`--keep` keeps the new one).

```sh
PW_FROM=~/development/dam/packages/e2e/playwright node demos/dam/live-check-written-policy.mjs
```

## Tests

```sh
~/development/sentry/aiac/.venv/bin/pytest demos/dam/tests -c /dev/null --rootdir demos/dam   # the data check over HTTP, dg faked
.venv/bin/pytest tests/deploy/test_sentry_dam_chart.py tests/deploy/test_sentry_dam_keycloak_client.py   # Sentry's chart, rendered; its Keycloak Job
```

## Files

| file | what |
|---|---|
| `policy-service/server.py` | the data check: its endpoint and the verdict |
| `policy-service/dg_check.py` | data governance: lineage request span (protobuf), verdict poll, what the data is in words |
| `tests/` | the data check through its HTTP interface |
| `../../deploy/helm/sentry-dam/` | Sentry's chart: the pod, its Service, tokens, Keycloak client, RBAC and NetworkPolicies to dg |
| `sentry-values.yaml` | the chart's values for this demo |
| `deploy-dg.sh` | deploy dg, with written policies on (`dg-written-policies.yaml`: dg's API may reach OPA) |
| `live-check-written-policy.mjs` | the live check of a policy's written data rules and of the catalogue entries from DAM's Connections |
| `dam-values.yaml` | DAM Helm values: Sentry's switch, its tokens, the data check's address, the roles and the people |
