#!/usr/bin/env python3
"""Configure the pinned Cortex producer for one process lifetime."""
from __future__ import annotations

import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
import uuid


def register(endpoint: str, source_id: str, instance: str, display_name: str) -> None:
    request = Request(
        endpoint, method="PUT", headers={"Content-Type": "application/json"},
        data=json.dumps({"display_name": display_name}).encode(),
    )
    with build_opener(ProxyHandler({})).open(request, timeout=3) as reply:
        if reply.status not in (200, 201):
            raise ValueError(f"unexpected HTTP {reply.status}")
        registered = json.load(reply)
        if (
            not isinstance(registered, dict)
            or registered.get("source_id") != source_id
            or registered.get("instance_id") != instance
        ):
            raise ValueError("DG returned a different producer identity")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default="/usr/local/bin/cortex")
    parser.add_argument("--state", type=Path, default=Path("/var/lib/cortex"))
    parser.add_argument("--shared", type=Path, default=Path("/run/pilot"))
    hostname = socket.gethostname()
    parser.add_argument("--source-id", default=os.environ.get("DG_CAPTURE_SOURCE_ID", hostname))
    parser.add_argument("--display-name", default=os.environ.get("DG_CAPTURE_SOURCE_DISPLAY_NAME", hostname))
    args = parser.parse_args()

    process = None
    stopping = False

    def stop(*_) -> None:
        nonlocal stopping
        stopping = True
        if process is not None:
            process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    readiness_paths = [args.shared / name for name in ("instance", "producer.json", "ca.pem")]
    for path in readiness_paths:
        path.unlink(missing_ok=True)

    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.source_id) or args.source_id == "events":
        parser.error("source ID must be a DNS label other than 'events'")
    display_name = args.display_name.strip()
    if not 1 <= len(display_name) <= 256:
        parser.error("display name must contain 1 to 256 characters")

    instance = uuid.uuid4().hex
    origin = os.environ["DG_CAPTURE_ORIGIN"].rstrip("/")
    provider = os.environ["CORTEX_PROVIDER_HOST"]
    endpoint = f"{origin}/api/v1/sources/{args.source_id}/instances/{instance}"
    for delay in (0.25, 0.5, 1, 2, 4, 5, 5, None):
        if stopping:
            return 0
        try:
            register(endpoint, args.source_id, instance, display_name)
            break
        except HTTPError as exc:
            if exc.code not in (408, 429, 500, 502, 503, 504):
                delay = None
            reason = f"HTTP {exc.code}"
            exc.close()
        except (URLError, OSError, HTTPException) as exc:
            reason = str(exc)
        except ValueError as exc:
            reason = str(exc)
            delay = None
        print(f"DG registration failed for {args.source_id}: {reason}", file=sys.stderr, flush=True)
        if stopping:
            return 0
        if delay is None:
            return 1
        deadline = time.monotonic() + delay
        while not stopping and (remaining := deadline - time.monotonic()) > 0:
            time.sleep(min(0.1, remaining))

    if stopping:
        return 0
    ca = args.state / "ca"
    ca.mkdir(mode=0o700, exist_ok=True)
    config = {
        "mode": "proxy-sidecar",
        "listener": {
            "roles": ["forward"], "bind_loopback_only": True,
            "forward_proxy_addr": "127.0.0.1:47600",
            "session_api_addr": "127.0.0.1:47601",
            "transparent_proxy_addr": "127.0.0.1:47603",
            "health_addr": "127.0.0.1:47604", "responses_websockets": "decline",
        },
        "stats": {"address": "127.0.0.1:47602"},
        "tls_bridge": {
            "mode": "enabled", "generate_ca": True, "fail_closed": True, "ca_dir": str(ca),
        },
        "pipeline": {"inbound": {"plugins": []}, "outbound": {"plugins": [
            {"name": "human-review", "on_error": "enforce", "config": {
                "endpoint": endpoint, "protected_hosts": [provider],
                "decision_timeout": "5m", "max_in_flight": 4,
            }},
        ]}},
        "session": {"enabled": True, "max_events": 32, "max_sessions": 8,
                    "process_attribution": "off", "archive": {"enabled": False}},
        "pricing": {"bundled": False}, "cost_ledger": {"enabled": False},
        "metrics_push": {"enabled": False}, "memory": {"limit_mb": 768},
    }
    config_path = args.state / "config.yaml"
    config_path.write_text(json.dumps(config))
    bundle = ca / "bundle.crt"
    try:
        process = subprocess.Popen([args.binary, "--config", str(config_path)])
        while not (bundle.is_file() and bundle.stat().st_size > 0):
            if stopping or process.poll() is not None:
                break
            time.sleep(0.1)
        if stopping:
            return 0
        if process.poll() is None:
            # Keep the signing key in the sidecar. Publish the trust bundle and producer identity.
            public_bundle = args.shared / ".ca.pem.new"
            public_bundle.write_bytes(bundle.read_bytes())
            public_bundle.chmod(0o644)
            public_bundle.replace(args.shared / "ca.pem")
            producer = args.shared / ".producer.json.new"
            producer.write_text(json.dumps({"source_id": args.source_id, "instance_id": instance}) + "\n")
            producer.replace(args.shared / "producer.json")
            instance_file = args.shared / ".instance.new"
            instance_file.write_text(instance + "\n")
            instance_file.replace(args.shared / "instance")
        return process.wait()
    finally:
        for path in readiness_paths:
            path.unlink(missing_ok=True)
        if process is not None and process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
