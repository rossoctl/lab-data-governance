# Sentry on DAM, the third film: DAM's tool access on OPA, filled in by Sentry

The second film's story, on DAM's `dam_integration` branch: DAM's own tool access keeps its screens and approvals, its decision moves to OPA in a sidecar of the api-server, and Sentry fills in its rules.
Sentry is one product on screen: reasons name the agent's description or the company policy, never aiac or dg.

## Scenes

| # | Scene | Picture |
| --- | --- | --- |
| 1 | Title | still d01 |
| 2 | DAM as it is | architecture diagram, with DAM's tool access in the gateway |
| 3 | The people | Keycloak: Alice a developer, Bob a tester |
| 4 | The cast | the two agents and their descriptions |
| 5 | The agents in DAM | UI: description, People, and the tool access Alice chose (every tool allowed) |
| 6 | Act 1, DAM as it is | UI: five requests, all go through |
| 7 | Sentry | diagram: OPA in the api-server, the rules as data in DAM's database, Sentry filling them in |
| 8 | Sentry on | UI: the Sentry card in General settings; bubbles: each agent's operations, its rules as data, the one fixed policy |
| 9 | The rules on screen | UI: tool access marked "From the description", `issue_write` opened into its operations |
| 10 | Act 2, descriptions | UI: six requests; two gaps left |
| 11 | The company security policy | UI: dev writes it; bubbles: its rules, and the same rules as data; UI: the rules listed read-only; qa-signoff's rule with a lock |
| 12 | Act 3, plus the policy | UI: seven requests (Alice's recorded read is cut) |
| 13 | Ask once | UI: label set to Ask once, the card that says the answer is remembered, the next call not asked, the remembered answer |
| 14 | Summary | table: the requests by act |
| 15 | Close | logo card |

## Pipeline

1. `ui/record.mjs <take>` (KC_ADMIN_PASSWORD from the cluster; PW_FROM a directory resolving `@playwright/test`).
   It resets the story's start off camera: Sentry off, no rules from a description, a company policy without rules, the issue clean.
2. `scripts/film_data.py <take>` -> `film/data/film-data.js`.
3. `scripts/narration.txt` -> `scripts/tts.py` -> `scripts/fit_holds.py <take>` -> `scripts/tts.py` -> `scripts/cues.sh`.
4. `film/film.html` + `film/timeline.js`, rendered by `scripts/render.mjs` and muxed by `scripts/mux.sh` into `sentry_tool_access_on_opa.mp4`.

## Status

- [ ] take, narration, render: awaiting the user's review of the first cut
