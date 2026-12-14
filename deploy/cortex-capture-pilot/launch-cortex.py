#!/usr/bin/env python3
"""Configure the pinned Cortex producer for one process lifetime."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
import uuid


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", default="/usr/local/bin/cortex")
    parser.add_argument("--state", type=Path, default=Path("/var/lib/cortex"))
    parser.add_argument("--shared", type=Path, default=Path("/run/pilot"))
    parser.add_argument("--source-id", default="cortex")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.source_id) or args.source_id == "events":
        parser.error("--source-id must be a configured DG Source ID")

    instance = uuid.uuid4().hex
    endpoint = f"{os.environ['DG_CAPTURE_ORIGIN']}/api/v1/sources/{args.source_id}/instances/{instance}"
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
                "endpoint": endpoint, "protected_hosts": [os.environ["CORTEX_PROVIDER_HOST"]],
                "decision_timeout": "5m", "max_in_flight": 4,
            }},
        ]}},
        "session": {"enabled": True, "max_events": 32, "max_sessions": 8,
                    "process_attribution": "off", "archive": {"enabled": False}},
        "pricing": {"bundled": False}, "cost_ledger": {"enabled": False},
        "metrics_push": {"enabled": False}, "memory": {"limit_mb": 768},
    }
    path = args.state / "config.yaml"
    path.write_text(json.dumps(config))
    process = subprocess.Popen([args.binary, "--config", str(path)])
    signal.signal(signal.SIGTERM, lambda *_: process.terminate())
    signal.signal(signal.SIGINT, lambda *_: process.terminate())
    bundle = ca / "bundle.crt"
    try:
        while not (bundle.is_file() and bundle.stat().st_size > 0):
            if process.poll() is not None:
                return process.returncode
            time.sleep(0.1)
        # Keep the signing key in the sidecar. Publish only the trust bundle.
        public_bundle = args.shared / ".ca.pem.new"
        public_bundle.write_bytes(bundle.read_bytes())
        public_bundle.chmod(0o644)
        public_bundle.replace(args.shared / "ca.pem")
        instance_file = args.shared / ".instance.new"
        instance_file.write_text(instance + "\n")
        instance_file.replace(args.shared / "instance")
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
