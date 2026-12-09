"""Exercise the cached-classification path through the real build script."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "build-and-load.sh"


def run_with_fake_images(tmp_path: Path, *, cached: bool, has_verdict: bool = True,
                         image_overrides: dict[str, str] | None = None) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "commands.log"
    scripts = {
        "podman": r'''printf 'podman %s\n' "$*" >> "$TRACE_LOG"
if [[ "$1 $2" == 'image inspect' && "$CACHE_IMAGE_PRESENT" == 0 ]]; then exit 1; fi
if [[ "$1" == 'run' && "$CACHE_HAS_VERDICT" == 0 ]]; then exit 1; fi
case "$1 $2" in
  "--version "*) echo podman ;;
  "image inspect") printf '%064d\n' 0 ;;
  "inspect rossoctl-control-plane") echo '[{"Config":{"Labels":{"io.x-k8s.kind.cluster":"rossoctl"}}}]' ;;
  "exec rossoctl-control-plane") printf '{"status":{"id":"sha256:%064d"}}\n' 0 ;;
esac
exit 0
''',
        "kind": r'''printf 'kind %s\n' "$*" >> "$TRACE_LOG"
case "$1 $2" in
  "version "*) echo 'kind v0.33.0' ;;
  "get kubeconfig") echo '{"clusters":[{"cluster":{"server":"https://127.0.0.1:65432"}}]}' ;;
  "get nodes") echo rossoctl-control-plane ;;
esac
exit 0
''',
        "kubectl": r'''printf 'kubectl %s\n' "$*" >> "$TRACE_LOG"
if [[ "$*" == *"config current-context"* ]]; then echo kind-rossoctl; fi
if [[ "$*" == *"config view"* ]]; then echo '{"clusters":[{"cluster":{"server":"https://127.0.0.1:65432"}}]}'; fi
exit 0
''',
        "uv": r'''printf 'uv %s\n' "$*" >> "$TRACE_LOG"
exit 0
''',
        "git": r'''printf 'git %s\n' "$*" >> "$TRACE_LOG"
printf 'dev\n'
exit 0
''',
    }
    for name, body in scripts.items():
        path = bin_dir / name
        path.write_text("#!/usr/bin/env bash\n" + body)
        path.chmod(0o755)
    env = os.environ | {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "TRACE_LOG": str(log),
        "CACHE_IMAGE_PRESENT": "1" if cached else "0",
        "CACHE_HAS_VERDICT": "1" if has_verdict else "0",
        "CONTAINER_TOOL": "podman",
        "KIND_CLUSTER": "rossoctl",
        "DG_INSTALLER_PYTHON": sys.executable,
    } | (image_overrides or {})
    result = subprocess.run(
        ["bash", str(SCRIPT), "--reuse-classification"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return result, log.read_text().splitlines() if log.exists() else []


def test_reuse_classification_builds_shared_image_but_only_loads_cached_model(
    tmp_path: Path,
) -> None:
    result, calls = run_with_fake_images(tmp_path, cached=True)

    assert result.returncode == 0, result.stderr
    builds = [call for call in calls if call.startswith("podman build ")]
    assert len(builds) == 1
    assert "Containerfile.classification" not in builds[0]
    assert "--build-context" not in builds[0]
    assert not any(" lfs " in call for call in calls if call.startswith("git "))
    assert any("podman image inspect" in call and "classification:latest" in call for call in calls)
    assert any(
        "kind load docker-image docker.io/data-governance/classification:latest --name rossoctl" in call
        for call in calls
    )


def test_reuse_classification_refuses_a_cached_image_without_the_verdict_service(tmp_path: Path) -> None:
    result, calls = run_with_fake_images(tmp_path, cached=True, has_verdict=False)

    assert result.returncode == 2
    assert "verdict service" in result.stderr
    assert not any(call.startswith("podman build ") for call in calls)


def test_reuse_classification_fails_before_build_when_cache_is_missing(tmp_path: Path) -> None:
    result, calls = run_with_fake_images(tmp_path, cached=False)

    assert result.returncode != 0
    assert "classification" in result.stderr.lower()
    assert not any(call.startswith("podman build ") for call in calls)


def test_builder_and_imports_use_the_same_single_component_image_names(tmp_path: Path) -> None:
    result, calls = run_with_fake_images(tmp_path, cached=True, image_overrides={
        "DG_RECEIVER_IMAGE": "receiver:latest", "DG_UI_IMAGE": "ui:latest",
        "DG_CLASSIFICATION_IMAGE": "classification:latest",
    })
    assert result.returncode == 0, result.stderr
    assert "podman tag receiver:latest docker.io/library/receiver:latest" in calls
    assert "podman tag receiver:latest docker.io/library/ui:latest" in calls
    for role in ("receiver", "ui", "classification"):
        assert any(f"kind load docker-image docker.io/library/{role}:latest --name rossoctl" in call
                   for call in calls)
