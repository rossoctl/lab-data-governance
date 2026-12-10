# Kind DG capture pilot, 2026-12-10

Two disposable pods each ran the configured Codex image and the pinned Cortex
producer in separate containers. Cortex sent controls directly to the DG
preview service on port 8080. The normal DG API and capture worker used an
isolated PostgreSQL 16 database. The DG capture build was `011a26a` with Alembic
revision `0037_capture_interpretation`. The Cortex executable's SHA-256 is
pinned in the [Containerfile](Containerfile).

The shared browser on port 8080 and the preview browser on forwarded port
18080 both returned HTTP 200. The preview served the Source catalogue,
diagnostics, and Raw endpoints. The later Source UI requires a matching
integration build. The Kubernetes terminal launched Codex, and the pilot
opened a PTY in its disposable workspace.

## Synthetic capture evidence

Each turn returned its requested marker. Public diagnostics showed paired
request and response records under one producer instance per turn, with
separate instances for pilots A and B. Both phases received Auto-Allow, and
response Ready established transport EOF. The preview API access log showed
HTTP/1.1. Pilot A made two Create calls, 24 Append calls, one Ready and two
Wait calls. Pilot B made two Create calls, 28 Append calls, one Ready and two
Wait calls. Create returned 201 and the other controls returned 200. A
decision lookup that combined the two producer instances returned 404.

| Pilot phase | Raw bytes | SHA-256 |
| --- | ---: | --- |
| A request | 56,680 | `65b51187b10d7471b18009f065d8bd46e595f28aa9f34117f37dfb37d9ab9e46` |
| A response | 85,416 | `f1161663463a2446ac348868182705861c6a077b6ff565fa9d8f3d9d4ff8ff11` |
| B request | 56,680 | `b404751aa1f2d9e28bdb88ce11d0ae7b82a2701b22288fc6c001eeec7f853d2a` |
| B response | 85,682 | `2964c90e91370f576fe95664de3d956d0aab3f7559a1d4fc9726b16dd31fe443` |

The initial turns took 7.694 and 17.158 seconds, respectively. The pilot
smoke script prints the diagnostic and Raw links for each new run.

## Restart evidence

After the preview API and worker restarted, the four original phase reads
returned identical bytes and permissions. Pilot A resumed the same Codex
thread on the same Cortex instance and completed a turn in 5.650 seconds.

Restarting only the Cortex container increased its restart count from 0 to 1
and produced a new instance ID with the same shared public CA bundle. Codex
resumed the same thread and completed a turn in 6.217 seconds. Both resumed
turns returned their marker, received Auto-Allow for both phases, and
reported response EOF.

| Pilot phase | Raw bytes | SHA-256 |
| --- | ---: | --- |
| Request after DG restart | 57,131 | `9ff5d650ffe8816d3e9feb6ab2930e0d81b8d82b4c892718b4d39991fc961f15` |
| Response after DG restart | 85,430 | `8b995e69360fad30dd030cb6ab6caff7f9c32bbcb2e7b711de4c51b1ffd753d8` |
| Request after Cortex restart | 57,574 | `4f9000b9f53f0695b837e2d167ecd1790dfdcc5fd13afdf26dbadefb3dd6fcf6` |
| Response after Cortex restart | 85,938 | `1364ae4b66a3643c784268378072039954a14be42689e62af5f8165d8e78bb02` |

The public API and migration suite at the deployed DG commit passed 19
tests against an isolated PostgreSQL 17 instance. The [pilot runbook](README.md)
reproduces the live exercise.
