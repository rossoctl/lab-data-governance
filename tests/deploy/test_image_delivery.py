"""Host tooling and image delivery choices at the installer boundary."""
from __future__ import annotations

import hashlib
import importlib.util
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("image_delivery_review", ROOT / "deploy/image_delivery.py")
image_delivery = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(image_delivery)


@pytest.mark.parametrize("ref,expected", [
    ("receiver:latest", "docker.io/library/receiver:latest"),
    ("postgres@sha256:abc", "docker.io/library/postgres@sha256:abc"),
    ("data-governance/receiver:latest", "docker.io/data-governance/receiver:latest"),
    ("localhost:5000/team/dg:v1", "localhost:5000/team/dg:v1"),
    ("registry.example/team/dg@sha256:abc", "registry.example/team/dg@sha256:abc"),
])
def test_image_references_preserve_registries_tags_and_digests(ref, expected):
    assert image_delivery.image_name(ref) == expected


@pytest.mark.parametrize("tool,provider", [("/usr/bin/podman", "podman"), ("docker", "docker")])
def test_kind_runtime_selection_preserves_environment_and_rejects_conflicts(monkeypatch, tool, provider):
    monkeypatch.setenv("DG_RUNTIME_TEST", "preserved")
    monkeypatch.delenv("KIND_EXPERIMENTAL_PROVIDER", raising=False)
    env = image_delivery.kind_environment(tool)
    assert env["KIND_EXPERIMENTAL_PROVIDER"] == provider
    assert env["DG_RUNTIME_TEST"] == "preserved"
    monkeypatch.setenv("KIND_EXPERIMENTAL_PROVIDER", provider)
    assert image_delivery.kind_environment(tool) == env
    monkeypatch.setenv("KIND_EXPERIMENTAL_PROVIDER", "docker" if provider == "podman" else "podman")
    with pytest.raises(image_delivery.InstallError, match="disagrees with runtime"):
        image_delivery.kind_environment(tool)


def test_runtime_shim_keeps_a_usable_explicit_path_without_a_podman_binary(monkeypatch):
    candidate = "/opt/runtime/docker-shim"
    monkeypatch.setattr(image_delivery.shutil, "which", lambda name: candidate if name == candidate else None)
    calls = []
    def run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout="podman version 5.8.2" if argv[-1] == "--version" else "", stderr="")
    monkeypatch.setattr(image_delivery, "run", run)
    assert image_delivery.container_tool(candidate) == candidate
    assert calls == [[candidate, "--version"], [candidate, "info"]]


@pytest.mark.parametrize("context,cluster", [("kind-dg", "dg"), ("staging", None),
                                            ("dg-registry-acceptance", None), ("kind-", None)])
def test_context_uses_the_same_local_delivery_choice(context, cluster):
    assert image_delivery.kind_cluster_name(context) == cluster


def test_apple_silicon_bootstrap_downloads_and_verifies_darwin_arm64(monkeypatch, tmp_path):
    monkeypatch.delenv("DG_KIND_BIN", raising=False)
    monkeypatch.setenv("DG_TOOL_CACHE", str(tmp_path))
    monkeypatch.setattr(image_delivery.shutil, "which", lambda name: None)
    monkeypatch.setattr(image_delivery.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(image_delivery.platform, "machine", lambda: "arm64")
    content = b"#!/bin/sh\nprintf 'kind v0.33.0\\n'\n"
    digest = hashlib.sha256(content).hexdigest()
    urls = []
    def download(url, **kwargs):
        urls.append(url)
        return io.BytesIO((digest + "  kind-darwin-arm64\n").encode() if url.endswith(".sha256sum") else content)
    monkeypatch.setattr(image_delivery.urllib.request, "urlopen", download)
    binary = Path(image_delivery.compatible_kind())
    assert binary.name == "kind-v0.33.0-darwin-arm64"
    assert binary.read_bytes() == content
    assert binary.with_suffix(".sha256").read_text().strip() == digest
    assert urls == ["https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-darwin-arm64.sha256sum",
                    "https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-darwin-arm64"]
