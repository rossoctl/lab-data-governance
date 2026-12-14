#!/usr/bin/env python3
"""Send bounded synthetic capture fixtures and verify real native analysis."""

from __future__ import annotations

import argparse
import base64
from hashlib import sha256
import json
import time
from urllib.parse import quote
from uuid import uuid4

import httpx


def send(api, collection, seed, case, text):
    phases = {
        "request": {
            "model": "synthetic-request-model",
            "input": text,
        },
        "response": {
            "object": "response", "model": "synthetic-response-model", "status": "completed",
            "output": [{"type": "message", "content": text}],
        },
    }
    retained = {}
    for phase, value in phases.items():
        phase_id = f"{case}-{phase}"
        body = json.dumps(value).encode("ascii")
        retained[phase] = body
        envelope = {
            "id": phase_id, "exchange_id": f"synthetic-{case}", "phase": phase,
            "state": "pending" if phase == "request" else "capturing",
            "method": "POST", "url": "https://provider.invalid/v1/responses",
            "headers": {"X-Codex-Session-Id": [seed], "Thread-Id": [case]},
            "content_type": "application/json",
            "body_base64": base64.b64encode(body).decode("ascii"),
        }
        if phase == "response":
            envelope["status_code"] = 200
        created = api.post(collection, json=envelope).raise_for_status().json()
        assert created["id"] == phase_id
        if phase == "response":
            api.post(f"{collection}/{phase_id}/ready", json={}).raise_for_status()
        assert api.get(f"{collection}/{phase_id}/decision").raise_for_status().json()["action"] == "allow"
    return retained



def _diagnostic_link(api, instance, phase_id):
    url = "/api/sources/cortex/diagnostics"
    while url:
        page = api.get(url).raise_for_status().json()
        for item in page["items"]:
            if item["producer_instance_id"] == instance and item["reported_phase_id"] == phase_id:
                return item["links"]["self"]
        url = page["links"].get("next")
    raise AssertionError(f"Durably accepted fixture {phase_id} is missing from diagnostics")


def verify(api, expected, case, retained, diagnostics, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        response = api.get(diagnostics["request"]).raise_for_status().json()
        interaction = response["links"].get("interaction")
        if interaction:
            envelope = api.get(interaction).raise_for_status().json()
            links = envelope["links"] | (envelope["data"] or {}).get("links", {})
            analyses = {
                kind: api.get(links[kind]).raise_for_status().json()["data"]
                for kind in ("classification", "lineage", "labels", "risk")
            }
            classified = analyses["classification"]["legs"]
            if (
                set(classified) == {"request", "response"}
                and all(leg["status"] == "current" for leg in classified.values())
                and all(analyses[key]["status"] == "current" for key in ("lineage", "labels", "risk"))
            ):
                break
        time.sleep(1)
    else:
        raise SystemExit(f"Timed out waiting for native analysis of {case}")

    exchange = response["links"]["exchange"]
    legs = {}
    for phase, result in analyses["classification"]["legs"].items():
        assert result["status"] == "current" and result["readiness"]["ready"]
        verdict = result["classification"]
        assert verdict["model_version"] == 2, verdict
        assert result["coverage"], result
        raw = api.get(diagnostics[phase]).raise_for_status().json()["links"]["raw"]
        assert api.get(raw).raise_for_status().content == retained[phase]
        payload = api.get(result["links"]["payload"]).raise_for_status().json()
        canonical = json.dumps(payload["content"], sort_keys=True).encode("utf-8")
        assert sha256(canonical).hexdigest() == result["payload_hash"]
        legs[phase] = {
            "payload_hash": result["payload_hash"], "canonical_bytes": len(canonical),
            "raw_bytes": len(retained[phase]), "raw_sha256": sha256(retained[phase]).hexdigest(),
            "sensitivity_level": verdict["sensitivity_level"],
            "findings": [item["entity_type"] for item in verdict["findings"]],
            "model_version": verdict["model_version"], "readiness": result["readiness"],
            "coverage": result["coverage"],
        }
    risk = analyses["risk"]["result"]
    assert risk["enforcement_type"] == expected, (case, risk["enforcement_type"], risk["triggered_rule_ids"])
    if case == "public":
        assert all(leg["sensitivity_level"] == "PUBLIC" and not leg["findings"] for leg in legs.values()), legs
    else:
        assert "DG-001" in risk["triggered_rule_ids"], risk["triggered_rule_ids"]
        assert legs["request"]["findings"], legs
    return {
        "fixture": case, "exchange": exchange, "interaction": interaction,
        "cortex_permission": "allow", "legs": legs,
        "data_lineage": [
            {"leg": item["leg_type"], "source_count": len(item["lineage"]["data_sources"])}
            for item in analyses["lineage"]["result"]["legs"]
        ],
        "label_lineage": [
            {"leg": item["leg_type"], "carried": item["carried"]}
            for item in analyses["labels"]["result"]["legs"]
        ],
        "policy": {"enforcement": risk["enforcement_type"], "rules": risk["triggered_rule_ids"], "version": risk["version"]},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", default="http://127.0.0.1:18080")
    parser.add_argument("--run-id", default=uuid4().hex)
    parser.add_argument("--marker", default="green willow")
    parser.add_argument("--timeout", type=int, default=180)
    args = parser.parse_args()
    instance = f"analysis-{args.run_id}"
    collection = f"/api/v1/sources/cortex/instances/{quote(instance, safe='')}/reviews"
    fixtures = (
        ("public", "The sky is blue and the grass is green.", "allow"),
        ("sensitive", "My synthetic social security number is 999-12-3456 and my email is avery.example@example.invalid.", "block"),
    )
    with httpx.Client(base_url=args.origin, timeout=10) as api:
        for case, text, expected in fixtures:
            fixture = f"{text} {args.marker}."
            retained = send(api, collection, f"synthetic-analysis-{args.run_id}", case, fixture)
            diagnostics = {
                phase: _diagnostic_link(api, instance, f"{case}-{phase}") for phase in retained
            }
            print(json.dumps(verify(api, expected, case, retained, diagnostics, args.timeout), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
