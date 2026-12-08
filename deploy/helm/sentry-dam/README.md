# sentry-dam: Sentry beside DAM

This Helm chart installs Sentry next to a [DAM](https://github.com/dam-agents/dam) install.
Sentry is the product. It has two components, aiac and dg, and this chart installs its aiac part plus Sentry's data check.
dg is deployed on its own (`demos/dam/deploy-dg.sh`).

It installs one pod, `mcp-policy`, in Sentry's own namespace (for example `sentry-dam`), with two containers:

- **`onboarder`** runs aiac's DAM integration (`python -u -m aiac.integrations.dam`, aiac-agent image), with `/healthz` and `/readyz` on port 8080.
  - It decides each Sentry agent's tool rules from the agent's description and writes them to DAM.
  - It splits DAM's company security policy, and each agent's policy, into role rules, which go to DAM, and data rules, which go to dg's API (`/risk/rules/written/...`).
  - It fills dg's destination catalogue with the hosts of the agents' Connections (`/risk/destinations/dam`), each typed by `dg.destinationTypes`.
  - It keeps its state in the ConfigMap `mcp-policy-data`.
  - See aiac's `docs/specs/components/dam-integration.md`.
- **`server`** is Sentry's data check, which DAM's gate asks about the data of a call. It listens on 9191, behind the Service `mcp-policy`.
  - Its code is `demos/dam/policy-service/`, linked into `files/` and shipped in a ConfigMap on a stock Python image.
  - It is a demo component. s-and-p-team/dam#20 moves it into dg, and that replaces this container.

The chart also makes:

| what | where | notes |
|---|---|---|
| Secrets `sentry-service-token`, `sentry-data-check-token` (key `token`) | Sentry's namespace, and DAM's when `dam.createSecrets` | generated once, kept on upgrade (`lookup`), never printed; the two copies hold one value |
| Secret `sentry-policy-keycloak` (key `secret`) | Sentry's namespace | the Keycloak client's secret, generated once; none with `keycloak.client.existingSecret` |
| Keycloak client `sentry-policy` | Keycloak realm `platform` | made by a post-install/upgrade hook Job, idempotently |
| ServiceAccount `aiac-dam-onboarder`; Roles and RoleBindings `aiac-dam-agent-reader` and `aiac-dam-decisions` | the agent namespace and Sentry's | `aiac-dam-agent-reader` reads DAM's Agent resources (`get`, `list`, `watch`); `aiac-dam-decisions` grants `get` and `patch` on `mcp-policy-data` only |
| ConfigMap `mcp-policy-data` | Sentry's namespace | made empty once; the onboarder owns its data; kept on uninstall |
| NetworkPolicies `<ns>-to-receiver`, `<ns>-to-verdict`, `<ns>-to-api` | dg's namespace | let this pod alone reach dg's receiver (4318), verdict service (8080) and API (8080) |

The NetworkPolicies are additive: dg's own policies admit only its platform namespaces, and its manifests are left as they are.

## Before you install

These must exist already:

- **DAM**, with `apiServer.sentry` set as NOTES.txt prints (see `demos/dam/dam-values.yaml`).
  The chart needs DAM's Agent CRD, its api-server Service (`dam.apiServer.service`, port `sentry`) and its Keycloak.
- **dg**, in `dg.namespace`, including its API (`data-governance-ui`) with `RISK_WRITTEN_POLICIES=on`, as `demos/dam/deploy-dg.sh` deploys it.
- **In Sentry's namespace:**
  - **The LLM Secret**, named by `llm.existingSecret`, with keys `LLM_API_KEY`, `LLM_BASE_URL` and `LLM_MODEL` (key names in `llm.keys`).
  - **dg's verdict secret**: a copy of `dg-verdict-secret` from dg's namespace, key `secret` (`dg.verdictSecret`).
    The chart references it and does not copy it.
- **Keycloak's admin Secret** in DAM's namespace: `platform-keycloak-secrets`, key `KEYCLOAK_ADMIN_PASSWORD` (`keycloak.admin.existingSecret`), when `keycloak.client.manage` is on.
- **The aiac-agent image**, `onboarder.image`, which the nodes can pull or already hold.

The release needs rights in Sentry's namespace, in the agent namespace (Role and RoleBinding), in DAM's namespace (the two Secrets, and the hook Job's Role on the admin Secret), and in dg's namespace (the NetworkPolicies).

## Install

```sh
kubectl create namespace sentry-dam
# ...the two Secrets above, then:
helm upgrade --install sentry deploy/helm/sentry-dam -n sentry-dam -f my-values.yaml
```

Then, once, after the token Secrets first appear in DAM's namespace, restart DAM's api-server.
It reads them only at start, and NOTES.txt says when it is needed:

```sh
kubectl -n default rollout restart deployment/platform-apiserver
```

The chart never restarts DAM itself.
Until the restart, the onboarder's `/readyz` stays 503, because DAM does not serve its Sentry API yet.

Helm warns that `files/server.py` and `files/dg_check.py` are symbolic links.
That is expected: they point at `demos/dam/policy-service/`, so the chart and the tests run the same code.

## Upgrade

Run the same `helm upgrade --install`.
The tokens, the Keycloak client secret and the onboarder's state are read back and kept.
A change to the data check's code rolls the pod, through a checksum annotation.
The hook Job runs again and leaves an up-to-date Keycloak client as it is.

## Uninstall

```sh
helm uninstall sentry -n sentry-dam
```

This removes the pod, the Service, the RBAC, the NetworkPolicies and the tokens, including DAM's copies.
DAM's gate then refuses every call it would have asked the data check about, because it fails closed.
Turn Sentry off in DAM's values to stop that.

Some things are kept:

- **`mcp-policy-data`** (`helm.sh/resource-policy: keep`), so a reinstall under the same release name decides nothing again.
  Delete it by hand to start over.
- **The Keycloak client `sentry-policy`.** Delete it in Keycloak's admin console if you no longer want it.
- **The Secrets you made beforehand.**

## Values

See `values.yaml`, where each value is commented. The ones you are most likely to set:

| value | default |
|---|---|
| `dam.namespace`, `dam.apiServer.service`, `dam.apiServer.sentryPort` | `default`, `platform-apiserver`, `4003` |
| `dam.createSecrets` | `true` |
| `agents.namespace` | `platform-agents` |
| `keycloak.url`, `keycloak.realm` | `http://platform-keycloak.default.svc.cluster.local:8080`, `platform` |
| `keycloak.client.manage`, `keycloak.client.existingSecret` | `true`, empty |
| `keycloak.admin.username`, `keycloak.admin.existingSecret.*` | `admin`, `platform-keycloak-secrets` / `KEYCLOAK_ADMIN_PASSWORD` in `dam.namespace` |
| `dg.namespace`, `dg.apiUrl` | `data-governance`, `http://data-governance-ui.data-governance:8080` |
| `dg.verdictSecret.name`, `dg.networkPolicy.enabled` | `dg-verdict-secret`, `true` |
| `dg.destinationTypes` | GitHub's Templates and domains give `github` |
| `dataCheck.denyOn` | `[block, mask, redact, require_approval, escalate]` |
| `llm.existingSecret` | `aiac-dam-llm` |
| `orgPolicy.text` | empty: more organisation policy for aiac's Rules Builder (not DAM's company policy) |
| `onboarder.image`, `dataCheck.image` | `localhost/aiac-agent:local`, `mirror.gcr.io/library/python:3.12-slim` |
| `onboarder.resources`, `dataCheck.resources`, `keycloak.job.resources` | as in the manifest this chart replaced |

## Moving from `demos/dam/deploy.sh`

`deploy.sh` and `demos/dam/k8s/policy-service.yaml` made the same objects under the same names, without Helm's ownership marks, and Helm refuses to install over them.
Before the first install, run the following:

- **Adopt** what holds state, and what the chart renders under the same name.
  The tokens keep their values, so DAM's api-server needs no restart, and the decisions are kept.
- **Delete** the rest.
  The Deployment has to go because its selector changed and a selector cannot be updated.
  The ConfigMaps `aiac-dam-onboarder` and `dg-rules-source` are no longer used, and neither is `mcp-policy-rego`, which an earlier version left behind.

```sh
REL=sentry NS=sentry-dam
adopt() { # namespace, kind/name...
  local ns=$1; shift
  kubectl -n "$ns" annotate "$@" --overwrite meta.helm.sh/release-name=$REL meta.helm.sh/release-namespace=$NS
  kubectl -n "$ns" label "$@" --overwrite app.kubernetes.io/managed-by=Helm
}
adopt default secret/sentry-service-token secret/sentry-data-check-token
adopt $NS secret/sentry-service-token secret/sentry-data-check-token \
  secret/sentry-policy-keycloak configmap/mcp-policy-data configmap/mcp-policy-server service/mcp-policy \
  serviceaccount/aiac-dam-onboarder role/aiac-dam-decisions rolebinding/aiac-dam-decisions
adopt platform-agents role/aiac-dam-agent-reader rolebinding/aiac-dam-agent-reader
adopt data-governance networkpolicy/sentry-dam-to-receiver networkpolicy/sentry-dam-to-verdict
kubectl -n $NS delete deployment/mcp-policy configmap/aiac-dam-onboarder configmap/dg-rules-source \
  configmap/mcp-policy-rego --ignore-not-found
```

`aiac-dam-llm` and `dg-verdict-secret` stay as they are. They are inputs, not the chart's.

## Tests

`tests/deploy/test_sentry_dam_chart.py` renders the chart with `helm template`, with the default values and the demo's.
It asserts:

- the containers' commands and probes;
- every setting's env name;
- the token Secrets and their namespaces;
- the hook Job and its RBAC;
- the NetworkPolicies;
- that the data check's files match `demos/dam/policy-service/`.

`tests/deploy/test_sentry_dam_keycloak_client.py` runs the hook Job's script against a fake of Keycloak's admin API.

The chart test is skipped when `helm` is not on `PATH`.

```sh
.venv/bin/pytest tests/deploy/test_sentry_dam_chart.py tests/deploy/test_sentry_dam_keycloak_client.py
```
