#!/usr/bin/env python3
"""The image-only entry point used by build-and-load.sh."""
import argparse
import sys
from component import Kubernetes
from image_delivery import Images, InstallError

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--context")
parser.add_argument("--kind-cluster")
parser.add_argument("--container-tool")
parser.add_argument("--preflight-only", action="store_true")
parser.add_argument("images", nargs="*")
args = parser.parse_args()
try:
    kube = Kubernetes(args.context)
    images = Images(kube, kind_cluster=args.kind_cluster, tool=args.container_tool, no_build=True, push=False)
    if not images.cluster:
        raise InstallError("build-and-load.sh kind delivery needs a kind context; use DG_IMAGE_DELIVERY=push/none on non-kind clusters")
    if not args.preflight_only:
        images.deliver(args.images, set(args.images))
except (InstallError, OSError, ValueError, KeyError) as exc:
    print(f"error: image delivery: {exc}", file=sys.stderr)
    sys.exit(1)
