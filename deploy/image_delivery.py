"""Resolve image delivery once for the same cluster kubectl will operate on."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import urllib.request
from pathlib import Path

import yaml


class InstallError(RuntimeError):
    pass


def run(argv: list[str], *, data: str | None = None, capture: bool = True,
        check: bool = True, env: dict | None = None) -> subprocess.CompletedProcess:
    result = subprocess.run(argv, input=data, text=True, capture_output=capture, env=env)
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "").strip() if capture else ""
        raise InstallError(f"{' '.join(argv[:5])} failed: {detail}")
    return result


def image_name(ref: str) -> str:
    """Expand short names without corrupting an existing registry or digest."""
    first = ref.split("/")[0]
    if "/" in ref and ("." in first or ":" in first or first == "localhost"):
        return ref
    return "docker.io/" + (ref if "/" in ref else "library/" + ref)


def kind_cluster_name(context: str) -> str | None:
    if not context.startswith("kind-"):
        return None
    return context.removeprefix("kind-") or None


def container_tool(explicit: str | None = None) -> str:
    candidate = explicit or os.environ.get("CONTAINER_TOOL")
    if not candidate:
        candidate = shutil.which("docker") or shutil.which("podman")
    if not candidate or not shutil.which(candidate):
        raise InstallError("building/loading images requires a usable docker or podman runtime")
    version = run([candidate, "--version"]).stdout.lower()
    # On several distributions /usr/bin/docker is Podman's compatibility shim.
    if "podman" in version:
        candidate = shutil.which("podman") or candidate
    run([candidate, "info"])
    return candidate


def kind_environment(tool: str) -> dict:
    provider = "podman" if "podman" in Path(tool).name else "docker"
    selected = os.environ.get("KIND_EXPERIMENTAL_PROVIDER")
    if selected and selected != provider:
        raise InstallError(f"KIND_EXPERIMENTAL_PROVIDER={selected} disagrees with runtime {tool}")
    return os.environ | {"KIND_EXPERIMENTAL_PROVIDER": provider}


def compatible_kind() -> str:
    selected = os.environ.get("DG_KIND_BIN") or shutil.which("kind")
    if selected:
        version = run([selected, "version"], check=False)
        match = re.search(r"v(\d+)\.(\d+)\.(\d+)", version.stdout)
        if version.returncode == 0 and match and tuple(map(int, match.groups())) >= (0, 33, 0):
            return selected
        if os.environ.get("DG_KIND_BIN"):
            raise InstallError("DG_KIND_BIN must be kind >=v0.33.0 (containerd config v4 support)")
    system = platform.system().lower()
    arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    if system not in {"linux", "darwin"} or not arch:
        raise InstallError("install kind >=v0.33.0 and set DG_KIND_BIN on this host architecture")
    cache = Path(os.environ.get("DG_TOOL_CACHE", Path.home() / ".cache/data-governance"))
    cache.mkdir(parents=True, exist_ok=True)
    binary = cache / f"kind-v0.33.0-{system}-{arch}"
    checksum = binary.with_suffix(".sha256")
    url = f"https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-{system}-{arch}"
    if not binary.exists():
        print(">> bootstrapping checksum-verified kind v0.33.0; leaving system kind unchanged", flush=True)
        try:
            with urllib.request.urlopen(url + ".sha256sum", timeout=60) as response:
                expected = response.read().decode().split()[0]
            with urllib.request.urlopen(url, timeout=60) as response:
                content = response.read()
        except Exception as exc:
            raise InstallError(f"kind download failed; install kind >=v0.33.0 or set DG_KIND_BIN: {exc}") from exc
        if not re.fullmatch(r"[0-9a-f]{64}", expected) or hashlib.sha256(content).hexdigest() != expected:
            raise InstallError("kind download checksum mismatch; refusing to execute")
        temporary = binary.with_suffix(".tmp")
        temporary.write_bytes(content)
        temporary.chmod(0o755)
        temporary.replace(binary)
        checksum.write_text(expected + "\n")
    if not checksum.exists():
        with urllib.request.urlopen(url + ".sha256sum", timeout=60) as response:
            checksum.write_text(response.read().decode().split()[0] + "\n")
    expected = checksum.read_text().strip()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or hashlib.sha256(binary.read_bytes()).hexdigest() != expected:
        raise InstallError("cached kind checksum mismatch; remove the cache entry and rerun")
    version = run([str(binary), "version"]).stdout
    if "v0.33.0" not in version:
        raise InstallError(f"unexpected cached kind version: {version}")
    return str(binary)


class Images:
    def __init__(self, kube, *, kind_cluster: str | None, tool: str | None,
                 no_build: bool, push: bool):
        self.kube = kube
        context = kube.context
        inferred = kind_cluster_name(context)
        if kind_cluster and kind_cluster != inferred:
            raise InstallError(f"--kind-cluster {kind_cluster} disagrees with Kubernetes context {context}")
        self.cluster = kind_cluster or inferred
        self.tool = None
        self.kind = None
        self.nodes: list[str] = []
        self.push = push
        if self.cluster or not no_build:
            self.tool = container_tool(tool)
        if self.cluster:
            self.env = kind_environment(self.tool)
            self.kind = compatible_kind()
            cluster_config = yaml.safe_load(run(
                [self.kind, "get", "kubeconfig", "--name", self.cluster], env=self.env).stdout)
            kind_server = cluster_config["clusters"][0]["cluster"]["server"]
            target_server = kube.call(["config", "view", "--minify", "-o", "json"], json_output=True)["clusters"][0]["cluster"]["server"]
            if kind_server != target_server:
                raise InstallError(f"kubectl server {target_server} differs from kind/{self.cluster} server {kind_server}")
            self.nodes = run([self.kind, "get", "nodes", "--name", self.cluster], env=self.env).stdout.split()
            if not self.nodes:
                raise InstallError(f"kind cluster {self.cluster} has no nodes")
            for node in self.nodes:
                labels = json.loads(run([self.tool, "inspect", node]).stdout)[0]["Config"]["Labels"]
                if labels.get("io.x-k8s.kind.cluster") != self.cluster:
                    raise InstallError(f"{node} does not belong to kind/{self.cluster} in runtime {self.tool}")
        elif not no_build and not push:
            raise InstallError("non-kind builds require --push and a registry --image-repo; alternatively use --no-build with prebuilt images")

    def build(self, root: Path, refs: dict[str, str], *, reuse: bool) -> None:
        # build-and-load.sh remains the supported model/lock/build entry point.
        # Delivery here verifies every tag, including support images, individually.
        env = os.environ | {
            "CONTAINER_TOOL": self.tool, "DG_IMAGE_DELIVERY": "none",
            "DG_RECEIVER_IMAGE": refs["receiver"], "DG_UI_IMAGE": refs["ui"],
            "DG_CLASSIFICATION_IMAGE": refs["classification"],
        }
        helper = os.environ.get("DG_BUILD_AND_LOAD", str(root / "deploy/build-and-load.sh"))
        run([helper] + (["--reuse-classification"] if reuse else []), capture=False, env=env)
        if self.push and not self.cluster:
            for ref in dict.fromkeys(refs[key] for key in ("receiver", "ui", "classification")):
                run([self.tool, "push", ref], capture=False)

    def deliver(self, refs: list[str], app_refs: set[str]) -> None:
        if not self.cluster:
            # Kubernetes pulls registry images with its normal imagePullSecrets.
            return
        for ref in dict.fromkeys(map(image_name, refs)):
            cached = run([self.tool, "image", "inspect", ref, "--format", "{{.Id}}"], check=False)
            if cached.returncode:
                # --no-build may use published app images too. Never assume a
                # stale node tag represents the requested host image.
                print(f">> pulling {ref}", flush=True)
                result = run([self.tool, "pull", ref], check=False, capture=False)
                if result.returncode:
                    hint = "build the application images or configure registry images" if ref in app_refs else "check registry access/credentials or rate limits"
                    raise InstallError(f"unable to obtain {ref}; {hint}")
                cached = run([self.tool, "image", "inspect", ref, "--format", "{{.Id}}"])
            host_id = cached.stdout.strip().removeprefix("sha256:")
            if not re.fullmatch("[0-9a-f]{64}", host_id):
                raise InstallError(f"runtime returned no valid image config identity for {ref}")
            print(f">> loading {ref} individually into kind/{self.cluster}", flush=True)
            run([self.kind, "load", "docker-image", ref, "--name", self.cluster],
                capture=False, env=self.env)
            for node in self.nodes:
                loaded = json.loads(run([self.tool, "exec", node, "crictl", "inspecti", ref]).stdout)
                node_id = loaded["status"]["id"].removeprefix("sha256:")
                if node_id != host_id:
                    raise InstallError(f"image identity mismatch for {ref} on {node}: host sha256:{host_id}, node sha256:{node_id}; refusing deployment")


if __name__ == "__main__":
    import argparse
    import sys
    parser = argparse.ArgumentParser(description="Resolve builder runtime and image names using the installer rules.")
    parser.add_argument("--container-tool", nargs="?", const="")
    parser.add_argument("images", nargs="*")
    args = parser.parse_args()
    try:
        if args.container_tool is not None:
            print(container_tool(args.container_tool or None))
        if args.images:
            print(" ".join(image_name(ref) for ref in args.images))
    except (InstallError, OSError) as exc:
        print(f"error: builder inputs: {exc}", file=sys.stderr)
        sys.exit(1)
