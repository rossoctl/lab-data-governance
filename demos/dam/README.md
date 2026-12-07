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

One pod in namespace `sentry-dam`, two containers:

- **`server`** (`policy-service/`) is Sentry's data check.
  - `POST /v1/data-check`, with the data check token DAM's gate presents: `{agent: {id, name}, connection: {id, name}, host, tool, operations, people, arguments}`.
    It answers `{"verdict": "allow"}`, `{"verdict": "deny", "policy": [sentence, ...], "carries": "<what data, in plain words>"}` or `{"verdict": "undecided"}`.
  - It emits the lineage request span with the call's arguments to dg's receiver and waits for dg's verdict (`dg_check.py`); only the dg rules the company policy maps onto can deny.
  - `PUT /v1/data-rules` and `GET /v1/data-rules`, with the data rules token only the onboarder holds: the company policy's data rules (`{version, rules: [{text, dg_rules}]}`), held in memory.
    Before they are written every check is undecided, and a company policy with no data rule refuses nothing.
- **`onboarder`** is aiac's `demo/dam/controller.py`, in the aiac repository.
  - For every agent with Sentry on, it decides each tool and operation from the agent's description and writes them to DAM as tool rules.
  - It splits each new version of the company policy once, with one LLM pass (aiac's `aiac.agent.company_policy`, in the onboarder's image), each rule quoting its own clause of the policy, into role rules, which it writes to DAM, and data rules mapped onto dg's catalogue (DG-001, ...), which it writes to the data check, again whenever the data check does not hold them.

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

2. **dg.** Build the images, import them into k3s, and deploy:

   ```sh
   uv lock && docker build -f Containerfile -t docker.io/data-governance/receiver:latest .
   docker build -f Containerfile.classification -t docker.io/data-governance/classification:latest .
   docker save docker.io/data-governance/receiver:latest -o /tmp/r.tar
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

4. **Sentry.** Run `demos/dam/deploy.sh`.
   It copies dg's verdict secret and the LiteLLM key, makes the tokens (restarting DAM's api-server once) and the Keycloak client `sentry-policy`, never printing any of them, and makes an empty `mcp-policy-data`.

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

## Tests

```sh
~/development/sentry/aiac/.venv/bin/pytest demos/dam/tests -c /dev/null --rootdir demos/dam   # the data check over HTTP, dg faked
```

## Files

| file | what |
|---|---|
| `policy-service/server.py` | the data check: its endpoints, the data rules held, the verdict |
| `policy-service/dg_check.py` | data governance: lineage request span (protobuf), verdict poll, what the data is in words |
| `tests/` | the data check through its HTTP interface |
| `k8s/policy-service.yaml` | the pod, RBAC and Service |
| `deploy.sh`, `deploy-dg.sh` | deploy Sentry, deploy dg |
| `dam-values.yaml` | DAM Helm values: Sentry's switch, its tokens, the data check's address, the roles and the people |
