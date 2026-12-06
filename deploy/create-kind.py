#!/usr/bin/env python3
"""Create/reuse a private kind target using the supported runtime and tooling."""
import argparse
import os
import sys
from pathlib import Path
from component import namespace_name
from image_delivery import InstallError, compatible_kind, container_tool, run

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--name", type=namespace_name, default="dg")
parser.add_argument("--kubeconfig", default=".dg/kubeconfig")
parser.add_argument("--container-tool")
parser.add_argument("--node-image", default="kindest/node:v1.35.8")
parser.add_argument("--config", help="optional kind cluster creation settings")
args = parser.parse_args()
try:
    tool = container_tool(args.container_tool)
    provider = "podman" if "podman" in Path(tool).name else "docker"
    configured = os.environ.get("KIND_EXPERIMENTAL_PROVIDER")
    if configured and configured != provider:
        raise InstallError("KIND_EXPERIMENTAL_PROVIDER disagrees with selected container runtime")
    env = os.environ | {"KIND_EXPERIMENTAL_PROVIDER": provider}
    binary = compatible_kind()
    config = Path(args.kubeconfig).resolve()
    config.parent.mkdir(parents=True, exist_ok=True)
    clusters = run([binary, "get", "clusters"], env=env).stdout.split()
    if args.name not in clusters:
        if config.exists():
            raise InstallError(f"{config} already exists; choose a new private --kubeconfig")
        argv = [binary, "create", "cluster", "--name", args.name,
                "--image", args.node_image, "--kubeconfig", str(config)]
        if args.config:
            argv += ["--config", args.config]
        run(argv, env=env, capture=False)
    else:
        config.write_text(run([binary, "get", "kubeconfig", "--name", args.name], env=env).stdout)
    config.chmod(0o600)
    print(f"Target ready: kind/{args.name}. Install with:")
    print(f"KUBECONFIG={config} ./deploy/dg.sh component install --context kind-{args.name} --container-tool {provider}")
except (InstallError, OSError, ValueError) as exc:
    print(f"error: kind target: {exc}", file=sys.stderr)
    sys.exit(1)
