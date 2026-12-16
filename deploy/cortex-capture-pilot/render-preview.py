#!/usr/bin/env python3
"""Render DG capture and optional native analysis against private pilot storage."""
from __future__ import annotations

import argparse
import copy
import json
import os
from pathlib import Path

import yaml


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True, help="matching DG image already loaded into kind-dg")
    parser.add_argument("--classification-image", help="matching offline model image for native analysis")
    args = parser.parse_args()
    manifests = Path(__file__).resolve().parents[1] / "k8s"
    prefix = "dg399-preview"
    pg = prefix + "-postgres"
    api = prefix + "-api"
    worker = prefix + "-worker"
    processors = {
        "80-classification.yaml": "classification",
        "85-leg-ready.yaml": "leg-ready",
        "90-data-lineage.yaml": "data-lineage",
        "91-risk-trace-trigger.yaml": "risk-trace-trigger",
        "93-label-lineage.yaml": "label-lineage",
    }
    opa = prefix + "-opa"

    def source(filename: str) -> list[dict]:
        content = (manifests / filename).read_text()
        for old, new in {
            "data-governance-postgres": pg, "data-governance-ui": api,
            "data-governance-capture": worker,
            **{f"data-governance-{name}": f"{prefix}-{name}" for name in processors.values()},
            "http://opa:8181": f"http://{opa}:8181",
        }.items():
            content = content.replace(old, new)
        return list(yaml.safe_load_all(content))

    postgres_service, postgres = source("20-postgres.yaml")
    api_service, ui = source("40-ui.yaml")
    source_names = os.environ.get("DG_CORTEX_SOURCE_NAMES")
    api_env = ui["spec"]["template"]["spec"]["containers"][0]["env"]
    if source_names is not None:
        api_env.append({"name": "DG_CORTEX_SOURCE_NAMES", "value": source_names})
    capture, = source("75-capture.yaml")
    postgres["spec"]["volumeClaimTemplates"][0]["spec"]["resources"]["requests"]["storage"] = "1Gi"
    ui["spec"]["template"]["spec"]["initContainers"] = copy.deepcopy(
        capture["spec"]["template"]["spec"]["initContainers"]
    )
    analysis = []
    extra_ingress = []
    if args.classification_image:
        from data_governance.risk.rules.compile import compile_bundle

        catalog = manifests.parents[1] / "data_governance" / "risk" / "rules" / "_policy_data" / "rules_source.json"
        policy = {
            "apiVersion": "v1", "kind": "ConfigMap",
            "metadata": {"name": opa + "-policy", "namespace": "data-governance"},
            "data": {"data_governance.rego": compile_bundle(catalog), "rules_source.json": catalog.read_text()},
        }
        opa_resources = list(yaml.safe_load_all(
            (manifests / "95-opa.yaml").read_text().replace("name: opa", f"name: {opa}")
        ))
        analysis = [resource for filename in processors for resource in source(filename)]
        extra_ingress = [f"{prefix}-{name}" for name in processors.values()]
        api_env.append({"name": "RISK_INHERITED_LABELS", "value": "on"})
        leg_ready = next(resource for resource in analysis if resource["metadata"]["name"] == prefix + "-leg-ready")
        for var in leg_ready["spec"]["template"]["spec"]["containers"][0]["env"]:
            if var["name"] == "RISK_INHERITED_LABELS":
                var["value"] = "on"
        opa_ingress = {
            "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
            "metadata": {"name": opa + "-ingress", "namespace": "data-governance"},
            "spec": {
                "podSelector": {"matchLabels": {"app.kubernetes.io/name": opa}},
                "policyTypes": ["Ingress"],
                "ingress": [{
                    "from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": prefix + "-leg-ready"}}}],
                    "ports": [{"port": 8181, "protocol": "TCP"}],
                }],
            },
        }
        analysis += [policy, *opa_resources, opa_ingress]

    ingress = {
        "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
        "metadata": {"name": pg + "-ingress", "namespace": "data-governance"},
        "spec": {
            "podSelector": {"matchLabels": {"app.kubernetes.io/name": pg}},
            "policyTypes": ["Ingress"],
            "ingress": [{
                "from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": name}}}
                         for name in (api, worker, *extra_ingress)],
                "ports": [{"port": 5432, "protocol": "TCP"}],
            }],
        },
    }
    resources = [postgres_service, postgres, api_service, ui, capture, ingress, *analysis]
    for resource in resources:
        resource["metadata"].setdefault("labels", {})["app.kubernetes.io/part-of"] = prefix
        if resource["kind"] in ("Deployment", "StatefulSet"):
            template = resource["spec"]["template"]
            template["metadata"]["labels"]["app.kubernetes.io/part-of"] = prefix
            template["spec"]["automountServiceAccountToken"] = False
        if resource["kind"] == "Deployment" and resource["metadata"]["name"] != opa:
            image = args.classification_image if resource["metadata"]["name"] == prefix + "-classification" else args.image
            spec = resource["spec"]["template"]["spec"]
            for container in spec.get("initContainers", []) + spec["containers"]:
                container["image"] = image
    print(json.dumps({"apiVersion": "v1", "kind": "List", "items": resources}, indent=2))


if __name__ == "__main__":
    main()
