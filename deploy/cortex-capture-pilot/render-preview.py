#!/usr/bin/env python3
"""Render the normal DG API and capture worker against private pilot storage."""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="matching DG image already loaded into kind-dg")
    args = parser.parse_args()
    manifests = Path(__file__).resolve().parents[1] / "k8s"
    prefix = "dg399-preview"
    pg = prefix + "-postgres"
    api = prefix + "-api"
    worker = prefix + "-worker"

    def source(filename: str) -> list[dict]:
        content = (manifests / filename).read_text()
        for old, new in {
            "data-governance-postgres": pg, "data-governance-ui": api,
            "data-governance-capture": worker,
        }.items():
            content = content.replace(old, new)
        return list(yaml.safe_load_all(content))

    postgres_service, postgres = source("20-postgres.yaml")
    api_service, ui = source("40-ui.yaml")
    capture, = source("75-capture.yaml")
    postgres["spec"]["volumeClaimTemplates"][0]["spec"]["resources"]["requests"]["storage"] = "1Gi"
    ui["spec"]["template"]["spec"]["initContainers"] = copy.deepcopy(
        capture["spec"]["template"]["spec"]["initContainers"]
    )
    ingress = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": pg + "-ingress", "namespace": "data-governance"},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": pg}},
            "policyTypes": ["Ingress"],
            "ingress": [{
                "from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": name}}}
                         for name in (api, worker)],
                "ports": [{"port": 5432, "protocol": "TCP"}],
            }],
        },
    }
    resources = [postgres_service, postgres, api_service, ui, capture, ingress]
    for resource in resources:
        resource["metadata"].setdefault("labels", {})["app.kubernetes.io/part-of"] = prefix
        if resource["kind"] in ("Deployment", "StatefulSet"):
            template = resource["spec"]["template"]
            template["metadata"]["labels"]["app.kubernetes.io/part-of"] = prefix
            template["spec"]["automountServiceAccountToken"] = False
        if resource["kind"] == "Deployment":
            spec = resource["spec"]["template"]["spec"]
            for container in spec["initContainers"] + spec["containers"]:
                container["image"] = args.image
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": resources}, indent=2))


if __name__ == "__main__":
    main()
