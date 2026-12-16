#!/usr/bin/env python3
"""Run a bounded synthetic Codex turn and print public capture evidence."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import urlopen
from uuid import UUID, uuid4


def read(origin: str, path: str) -> tuple[dict, bytes, int]:
    with urlopen(origin + path, timeout=10) as reply:
        return {name.lower(): value for name, value in reply.headers.items()}, reply.read(), reply.version


def run_kube(args: list[str], timeout: int = 10) -> str:
    result = subprocess.run(
        ["kubectl", "--context", "kind-dg", "-n", "harnesses", *args],
        capture_output=True, text=True, timeout=timeout,
    )
    if result.returncode:
        raise RuntimeError("kubectl command failed; inspect pilot readiness before retrying")
    return result.stdout


def producer_identity(pod: str, expected_source: str | None = None) -> tuple[str, str]:
    raw = run_kube([
        "exec", pod, "-c", "codex", "--", "sh", "-ec",
        "test -s /run/pilot/instance; "
        "if test -s /run/pilot/producer.json; then cat /run/pilot/producer.json; "
        "else cat /run/pilot/instance; fi",
    ]).strip()
    if raw.startswith("{"):
        producer = json.loads(raw)
        source_id, instance = producer["source_id"], producer["instance_id"]
        if expected_source is not None and source_id != expected_source:
            raise RuntimeError(f"pod registered with source {source_id}, expected {expected_source}")
    else:
        # Older launchers publish only the instance ID.
        source_id, instance = expected_source or "cortex", raw
    UUID(hex=instance)
    return source_id, instance


def diagnostics(origin: str, instance: str, *, source_id: str = "cortex") -> dict[str, dict]:
    base = f"/api/sources/{source_id}/diagnostics?limit=100"
    for _ in range(3):
        path = base
        items = {}
        for _ in range(20):
            try:
                _, body, _ = read(origin, path)
            except HTTPError as exc:
                if exc.code == 404 and path == base:
                    return {}
                if exc.code != 409 or path == base:
                    raise
                # A new publication invalidated the page cursor. Start a fresh listing.
                break
            data = json.loads(body)
            items.update((item["id"], item) for item in data["items"]
                         if item["producer_instance_id"] == instance)
            path = data["links"].get("next")
            if not path:
                return items
        else:
            raise RuntimeError("Source listing exceeded the pilot's diagnostic page budget")
        time.sleep(0.2)
    raise RuntimeError("Source listing changed during all three diagnostic attempts")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pod")
    parser.add_argument("--origin", default="http://127.0.0.1:8080")
    parser.add_argument("--source-id", help="expected DG Source ID (required for custom IDs on older launchers)")
    parser.add_argument("--resume", type=UUID, metavar="THREAD_ID")
    args = parser.parse_args()
    if not re.fullmatch(r"codex-cortex-pilot-[a-z0-9-]+", args.pod):
        parser.error("use a disposable codex-cortex-pilot-* pod")
    if args.source_id is not None and (
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.source_id) or args.source_id == "events"
    ):
        parser.error("--source-id must be a DNS label other than 'events'")

    source_id, instance = producer_identity(args.pod, args.source_id)
    before = diagnostics(args.origin, instance, source_id=source_id)
    marker = "dg-pilot-" + uuid4().hex[:12]
    started = time.monotonic()
    events = run_kube([
        "exec", args.pod, "-c", "codex", "--", "/usr/local/bin/harness-shell", "-c", """
set -eu
cd "$HOME/workspace"
output=$(mktemp)
trap 'rm -f "$output"' EXIT
prompt="Reply with exactly $1 and no other text. Do not use tools."
if [ -n "$2" ]; then
    codex exec --skip-git-repo-check --output-last-message "$output" resume --json "$2" "$prompt"
else
    codex exec --skip-git-repo-check --output-last-message "$output" --json "$prompt"
fi
test "$(cat "$output")" = "$1"
""", "pilot-smoke", marker, str(args.resume or ""),
    ], timeout=120)
    elapsed = time.monotonic() - started
    thread_ids = [
        str(UUID(event["thread_id"]))
        for event in (json.loads(line) for line in events.splitlines() if line.startswith("{"))
        if event.get("type") == "thread.started"
    ]
    if len(thread_ids) != 1 or (args.resume and thread_ids[0] != str(args.resume)):
        raise RuntimeError("Codex did not report a single expected thread ID")

    snapshots = diagnostics(args.origin, instance, source_id=source_id)
    phases = [item for capture_id, item in snapshots.items() if capture_id not in before]
    by_id = {item["id"]: item for item in phases}
    if len(phases) != 2 or {item["affected_leg"] for item in phases} != {"request", "response"}:
        raise RuntimeError("expected one newly captured request and response for the pilot instance")
    evidence = []
    for phase in sorted(phases, key=lambda item: item["affected_leg"]):
        if phase["permission"]["action"] != "allow" or phase["cancelled_at"] is not None:
            raise RuntimeError("expected an uncancelled automatic Allow")
        pair = by_id.get(phase["paired_capture_id"])
        if pair is None or pair["reported_exchange_id"] != phase["reported_exchange_id"]:
            raise RuntimeError("request and response diagnostics did not pair")
        path = phase["links"]["raw"]
        headers, raw, version = read(args.origin, path)
        if headers["x-capture-complete"] != "true" or phase["body_bytes"] != len(raw):
            raise RuntimeError("public Raw length or completeness disagrees with diagnostics")
        if marker.encode() not in raw:
            raise RuntimeError("pilot marker was absent from the captured phase")
        if phase["affected_leg"] == "response" and not phase["transport_eof_observed"]:
            raise RuntimeError("response Ready did not establish EOF")
        evidence.append({
            "phase": phase["affected_leg"], "permission": phase["permission"]["action"],
            "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "reported_phase": phase["reported_phase_id"],
            "diagnostic": args.origin + phase["links"]["self"], "raw": args.origin + path,
            "public_http_version": f"HTTP/{version // 10}.{version % 10}",
        })
    print(json.dumps({
        "checked_at_unix": int(time.time()), "pod": args.pod, "source_id": source_id, "instance": instance,
        "thread": thread_ids[0], "marker": marker, "turn_seconds": round(elapsed, 3),
        "reported_exchange": phases[0]["reported_exchange_id"], "captures": evidence,
    }, indent=2))


if __name__ == "__main__":
    main()
