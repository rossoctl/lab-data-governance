#!/usr/bin/env python3
"""Render one disposable Codex/Cortex pilot pod and its additive DG ingress."""
from __future__ import annotations

import argparse
import json
import re


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name", required=True)
    parser.add_argument("--codex-image", required=True)
    parser.add_argument("--cortex-image", required=True)
    parser.add_argument("--provider-host", required=True)
    parser.add_argument("--model-secret", required=True, help="name of the model provider Secret in harnesses")
    parser.add_argument("--codex-home", default="/var/lib/codex-pilot",
                        help="container home directory compatible with the selected image")
    parser.add_argument("--dg-service", default="data-governance-ui")
    parser.add_argument("--source-id", help="stable DG Source ID (defaults to the pod hostname)")
    parser.add_argument("--display-name", help="Source display name (defaults to the pod name)")
    args = parser.parse_args()
    if not re.fullmatch(r"codex-cortex-pilot-[a-z0-9](?:[-a-z0-9]{0,41}[a-z0-9])?", args.name):
        parser.error("--name must start with codex-cortex-pilot- and end with a DNS label")
    if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", args.provider_host):
        parser.error("--provider-host must be the literal provider hostname")
    if not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)+", args.codex_home):
        parser.error("--codex-home must be an absolute container path")
    if not re.fullmatch(r"[a-z](?:[-a-z0-9]{0,36}[a-z0-9])?", args.dg_service):
        parser.error("--dg-service must be a DG Service DNS label of at most 38 characters")
    if args.source_id is not None and (
        not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.source_id) or args.source_id == "events"
    ):
        parser.error("--source-id must be a DNS label other than 'events'")
    if args.display_name is not None and not 1 <= len(args.display_name.strip()) <= 256:
        parser.error("--display-name must contain 1 to 256 characters")
    ingress = "cortex-capture-pilot-ingress"
    if args.dg_service != "data-governance-ui":
        ingress = f"{args.dg_service}-cortex-pilot-ingress"

    label = {"app.kubernetes.io/name": "codex-cortex-capture-pilot"}
    security = {
        "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
        "capabilities": {"drop": ["ALL"]}, "runAsNonRoot": True,
        "runAsUser": 1001, "runAsGroup": 1001,
    }
    probe = ["python3", "-c",
             "from pathlib import Path; from urllib.request import urlopen; "
             "assert Path('/run/pilot/instance').is_file(); "
             "assert urlopen('http://127.0.0.1:47604/healthz', timeout=2).status == 200"]
    proxy = "http://127.0.0.1:47600"
    codex_environment = {
        "HOME": args.codex_home, "HTTP_PROXY": proxy, "HTTPS_PROXY": proxy,
        "NO_PROXY": "localhost,127.0.0.1,::1", "SSL_CERT_FILE": "/run/pilot/ca.pem",
        "GIT_SSL_CAINFO": "/run/pilot/ca.pem", "NODE_EXTRA_CA_CERTS": "/run/pilot/ca.pem",
    }
    codex_start = """
umask 077
mkdir -p "$HOME/.codex" "$HOME/workspace"
if [ ! -f "$HOME/.codex/config.toml" ]; then
    cp /opt/harness-codex-config.toml "$HOME/.codex/config.toml"
    printf '\n[projects."%s/workspace"]\ntrust_level = "trusted"\n' "$HOME" >> "$HOME/.codex/config.toml"
fi
exec sleep infinity
"""
    codex = {
        "name": "codex", "image": args.codex_image, "imagePullPolicy": "Never",
        "command": ["/bin/sh", "-ec", codex_start],
        "workingDir": args.codex_home,
        "env": [{"name": k, "value": v} for k, v in codex_environment.items()],
        "securityContext": security,
        "resources": {"requests": {"cpu": "100m", "memory": "256Mi"},
                      "limits": {"cpu": "2", "memory": "2Gi"}},
        "readinessProbe": {"exec": {"command": [
            "sh", "-c", "test -s /run/pilot/ca.pem && test -s \"$HOME/.codex/config.toml\"",
        ]}, "periodSeconds": 3},
        "volumeMounts": [
            {"name": "home", "mountPath": args.codex_home},
            {"name": "codex-temporary", "mountPath": "/tmp"},
            {"name": "model-credentials", "mountPath": "/run/harness-credentials", "readOnly": True},
            {"name": "pilot-trust", "mountPath": "/run/pilot", "readOnly": True},
        ],
    }
    cortex = {
        "name": "cortex", "image": args.cortex_image, "imagePullPolicy": "Never",
        "env": [
            {"name": "DG_CAPTURE_ORIGIN", "value":
             f"http://{args.dg_service}.data-governance.svc.cluster.local:8080"},
            {"name": "CORTEX_PROVIDER_HOST", "value": args.provider_host},
        ],
        "securityContext": security,
        "resources": {"requests": {"cpu": "100m", "memory": "256Mi"},
                      "limits": {"cpu": "2", "memory": "1Gi"}},
        "startupProbe": {"exec": {"command": probe}, "periodSeconds": 2, "failureThreshold": 30},
        "readinessProbe": {"exec": {"command": probe}, "periodSeconds": 3},
        "volumeMounts": [
            {"name": "cortex-state", "mountPath": "/var/lib/cortex"},
            {"name": "pilot-trust", "mountPath": "/run/pilot"},
        ],
    }
    cortex_args = []
    if args.source_id is not None:
        cortex_args.extend(["--source-id", args.source_id])
    if args.display_name is not None:
        cortex_args.append(f"--display-name={args.display_name}")
    if cortex_args:
        cortex["args"] = cortex_args
    pod = {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": args.name, "namespace": "harnesses", "labels": label},
        "spec": {
            "automountServiceAccountToken": False, "terminationGracePeriodSeconds": 15,
            "securityContext": {"fsGroup": 1001, "seccompProfile": {"type": "RuntimeDefault"}},
            "containers": [codex, cortex],
            "volumes": [
                {"name": "home", "emptyDir": {}},
                {"name": "codex-temporary", "emptyDir": {"sizeLimit": "1Gi"}},
                {"name": "cortex-state", "emptyDir": {"sizeLimit": "64Mi"}},
                {"name": "pilot-trust", "emptyDir": {"medium": "Memory", "sizeLimit": "1Mi"}},
                {"name": "model-credentials", "secret": {
                    "secretName": args.model_secret, "defaultMode": 0o440,
                }},
            ],
        },
    }
    policy = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": ingress, "namespace": "data-governance"},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": args.dg_service}},
            "policyTypes": ["Ingress"],
            "ingress": [{
                "from": [{
                    "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "harnesses"}},
                    "podSelector": {"matchLabels": label},
                }],
                "ports": [{"port": 8080, "protocol": "TCP"}],
            }],
        },
    }
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": [policy, pod]}, indent=2))


if __name__ == "__main__":
    main()
