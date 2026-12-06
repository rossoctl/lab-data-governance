#!/usr/bin/env bash
# Build the data-governance container image and load it into the local Kind
# cluster (issue #38).
#
# The manifests in deploy/k8s/ reference data-governance/receiver:latest and
# data-governance/ui:latest with imagePullPolicy: IfNotPresent. This script
# builds ONE image from the repo-root Containerfile, tags it under both names,
# and `kind load`s both tags into the cluster selected by kubectl (override with KIND_CLUSTER, which must agree).
#
# It ALSO builds the separate P-classification image
# data-governance/classification:latest (issue #79 / ADR-0022) from
# Containerfile.classification — a distinct image because its torch + ~500 MB
# model-weight closure diverges too heavily to share the receiver/UI image.
# Before that build it materializes the git-LFS model weights (ADR-0023) so the
# real weights are baked in, not the ~134-byte LFS pointer.
#
# Run from anywhere: paths are resolved relative to this file's location.
#
# Usage:
#   ./deploy/build-and-load.sh           # uses defaults
#   ./deploy/build-and-load.sh --reuse-classification
#
# Environment overrides (mostly for CI / non-default setups):
#   KIND_CLUSTER     Kind cluster name to load into (default: selected kind context)
#   IMAGE_REPO       Image repo prefix (default: data-governance)
#   IMAGE_TAG        Image tag (default: latest)
#   CONTAINER_TOOL   docker | podman (default: auto-detect; recognizes Docker/Podman shims)

set -euo pipefail

REUSE_CLASSIFICATION=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --reuse-classification) REUSE_CLASSIFICATION=1; shift ;;
        *) echo "error: unknown build-and-load option: $1" >&2; exit 2 ;;
    esac
done

KIND_CLUSTER="${KIND_CLUSTER:-}"
DG_IMAGE_DELIVERY="${DG_IMAGE_DELIVERY:-kind}"
IMAGE_REPO="${IMAGE_REPO:-data-governance}"
IMAGE_TAG="${IMAGE_TAG:-latest}"

RECEIVER_IMAGE="${DG_RECEIVER_IMAGE:-${IMAGE_REPO}/receiver:${IMAGE_TAG}}"
UI_IMAGE="${DG_UI_IMAGE:-${IMAGE_REPO}/ui:${IMAGE_TAG}}"
# The SEPARATE P-classification image (issue #79 / ADR-0022): its torch + ~500 MB
# model-weight closure diverges too heavily to fold into the shared image, so it
# is built from its own Containerfile.classification with the weights baked in.
CLASSIFICATION_IMAGE="${DG_CLASSIFICATION_IMAGE:-${IMAGE_REPO}/classification:${IMAGE_TAG}}"

# When containerd (the runtime under Kind) resolves a bare image reference
# like ``data-governance/receiver:latest``, it expands it to
# ``docker.io/data-governance/receiver:latest``. Some `kind load`
# / podman combinations end up storing the image under a ``localhost/``
# prefix instead, and kubelet then tries to actually pull from
# docker.io and fails with ErrImagePull. Loading both names below
# ensures the bare reference in the manifests resolves regardless of
# how the local toolchain ended up storing the image.
canonical_image() {
    local first="${1%%/*}"
    case "$first" in *.*|*:*|localhost) printf '%s' "$1" ;;
        *) printf 'docker.io/%s' "$1" ;;
    esac
}
RECEIVER_DOCKERIO="$(canonical_image "${RECEIVER_IMAGE}")"
UI_DOCKERIO="$(canonical_image "${UI_IMAGE}")"
CLASSIFICATION_DOCKERIO="$(canonical_image "${CLASSIFICATION_IMAGE}")"

# Resolve the repo root from this script's location so the build context is
# stable regardless of caller cwd.
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

# Pick a container tool: explicit override wins, then docker, then podman.
# Both the upstream Kagenti `kind` cluster and this repo are tested against
# both runtimes; on this dev machine `docker` is a podman shim.
if [[ -n "${CONTAINER_TOOL:-}" ]]; then
    : # caller-provided
elif command -v docker >/dev/null 2>&1; then
    CONTAINER_TOOL=docker
elif command -v podman >/dev/null 2>&1; then
    CONTAINER_TOOL=podman
else
    echo "error: no container tool found; install docker or podman" >&2
    exit 1
fi

# Detect Docker compatibility shims so build and kind target the same runtime.
if "${CONTAINER_TOOL}" --version 2>/dev/null | grep -qi podman; then
    CONTAINER_TOOL=podman
fi
case "${DG_IMAGE_DELIVERY}" in
    kind)
        delivery_args=()
        [[ -z "${KIND_CLUSTER}" ]] || delivery_args+=(--kind-cluster "${KIND_CLUSTER}")
        [[ -z "${DG_KUBE_CONTEXT:-}" ]] || delivery_args+=(--context "${DG_KUBE_CONTEXT}")
        delivery_args+=(--container-tool "${CONTAINER_TOOL}")
        bash "${SCRIPT_DIR}/installer-python.sh" "${SCRIPT_DIR}/deliver-images.py" \
            "${delivery_args[@]}" --preflight-only ;;
    none|push) ;;
    *) echo 'error: DG_IMAGE_DELIVERY takes kind, push or none' >&2; exit 2 ;;
esac

# A fresh Kind node still needs the classification image loaded, even when its
# expensive model image is reused. Check the host cache before building the
# shared image so this mode fails without leaving a partially prepared install.
CACHED_CLASSIFICATION_IMAGE=""
if [[ "${REUSE_CLASSIFICATION}" -eq 1 ]]; then
    if "${CONTAINER_TOOL}" image inspect "${CLASSIFICATION_DOCKERIO}" >/dev/null 2>&1; then
        CACHED_CLASSIFICATION_IMAGE="${CLASSIFICATION_DOCKERIO}"
    elif "${CONTAINER_TOOL}" image inspect "${CLASSIFICATION_IMAGE}" >/dev/null 2>&1; then
        CACHED_CLASSIFICATION_IMAGE="${CLASSIFICATION_IMAGE}"
    else
        echo "error: --reuse-classification requires ${CLASSIFICATION_IMAGE} in the local ${CONTAINER_TOOL} image cache" >&2
        exit 2
    fi
    # The verdict service runs from this image too, so an image built before it
    # would leave its pods crash-looping.
    if ! "${CONTAINER_TOOL}" run --rm --entrypoint python "${CACHED_CLASSIFICATION_IMAGE}" \
            -c 'import data_governance.risk.api.verdict_app' >/dev/null 2>&1; then
        echo "error: the cached ${CACHED_CLASSIFICATION_IMAGE} has no verdict service; rebuild it (drop --reuse-classification)" >&2
        exit 2
    fi
fi

# Refresh uv.lock to match pyproject.toml BEFORE either build. Both Containerfiles
# `COPY ... uv.lock` and run `uv sync --frozen`, which ABORTS if the lockfile is
# missing or out of sync with pyproject.toml — and uv.lock is .gitignored, so a
# checkout carries whatever (possibly stale, possibly absent) lock the host last
# generated. This matters acutely for the classification image: issue #79 added
# torch/transformers to pyproject's `classification` extra, so a pre-#79 lock lacks
# them and `uv sync --frozen --extra classification` would fail the build. `uv lock`
# is idempotent — a no-op when already in sync. If uv is not installed, we can only
# proceed when a lockfile already exists (the `--frozen` builds need one either way).
if command -v uv >/dev/null 2>&1; then
    echo ">> Refreshing uv.lock to match pyproject.toml (uv lock)"
    uv lock --project "${REPO_ROOT}"
elif [[ ! -f "${REPO_ROOT}/uv.lock" ]]; then
    echo "error: uv.lock is absent and 'uv' is not installed to generate it; the " \
         "'uv sync --frozen' build step requires a lockfile. Install uv " \
         "(https://docs.astral.sh/uv/) or provide uv.lock." >&2
    exit 1
fi

# Materialize the git-LFS model weights BEFORE building the classification image
# (ADR-0023). classification/model/<generation>/model.safetensors is a ~500 MB
# git-LFS artifact; a fresh checkout holds only a ~134-byte pointer. Without this
# step the classification build would bake the pointer, not the weights, and the
# model load would fail at startup. `git lfs pull` is idempotent — a no-op once
# the object is present.
if [[ "${REUSE_CLASSIFICATION}" -eq 0 ]]; then
    if ! command -v git-lfs >/dev/null 2>&1 && ! git lfs version >/dev/null 2>&1; then
        echo "error: git-lfs is required to materialize the ~500 MB model weights " \
             "for the classification image; install it from https://git-lfs.com" >&2
        exit 1
    fi
    echo ">> Materializing git-LFS model weights (classification/model/)"
    git -C "${REPO_ROOT}" lfs install --local
    git -C "${REPO_ROOT}" lfs pull --include="classification/model/**"
fi

# Compute the UI version stamp HERE on the host (short SHA + commit date): the
# .git tree is not in the image build context, so vite.config.ts cannot derive
# it inside the container. Passed in as --build-arg APP_VERSION; the ui-builder
# stage exports it to `npm run build`, which bakes it into the masthead. Falls
# back to 'dev' if git fails. Changes every commit → fresh each deploy.
APP_VERSION="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo dev)"
if [[ "${APP_VERSION}" != "dev" ]]; then
    APP_VERSION="${APP_VERSION} ($(git -C "${REPO_ROOT}" show -s --format=%cd --date=short HEAD 2>/dev/null))"
fi
echo ">> UI version stamp: ${APP_VERSION}"

echo ">> Building ${RECEIVER_IMAGE} from ${REPO_ROOT}/Containerfile"
"${CONTAINER_TOOL}" build \
    -f "${REPO_ROOT}/Containerfile" \
    --build-arg "APP_VERSION=${APP_VERSION}" \
    -t "${RECEIVER_IMAGE}" \
    "${REPO_ROOT}"

echo ">> Tagging ${RECEIVER_IMAGE} as ${UI_IMAGE} and as docker.io/* aliases"
"${CONTAINER_TOOL}" tag "${RECEIVER_IMAGE}" "${UI_IMAGE}"
"${CONTAINER_TOOL}" tag "${RECEIVER_IMAGE}" "${RECEIVER_DOCKERIO}"
"${CONTAINER_TOOL}" tag "${RECEIVER_IMAGE}" "${UI_DOCKERIO}"

# The SEPARATE classification image (issue #79 / ADR-0022): built from
# Containerfile.classification with the classification extra (torch/transformers)
# and the baked-in model weights. Built and loaded as its own image because its
# dependency closure diverges too heavily to share the receiver/UI image.
if [[ "${REUSE_CLASSIFICATION}" -eq 1 ]]; then
    echo ">> Reusing cached ${CACHED_CLASSIFICATION_IMAGE} (no classification build)"
    "${CONTAINER_TOOL}" tag "${CACHED_CLASSIFICATION_IMAGE}" "${CLASSIFICATION_IMAGE}"
    "${CONTAINER_TOOL}" tag "${CACHED_CLASSIFICATION_IMAGE}" "${CLASSIFICATION_DOCKERIO}"
else
    echo ">> Building ${CLASSIFICATION_IMAGE} from ${REPO_ROOT}/Containerfile.classification"
    "${CONTAINER_TOOL}" build \
        -f "${REPO_ROOT}/Containerfile.classification" \
        -t "${CLASSIFICATION_IMAGE}" \
        "${REPO_ROOT}"

    echo ">> Tagging ${CLASSIFICATION_IMAGE} as its docker.io/* alias"
    "${CONTAINER_TOOL}" tag "${CLASSIFICATION_IMAGE}" "${CLASSIFICATION_DOCKERIO}"
fi

case "${DG_IMAGE_DELIVERY}" in
    kind)
        # Each image is imported separately (kind load docker-image), with host
        # config IDs checked against every node CRI ID. Do not combine archives.
        bash "${SCRIPT_DIR}/installer-python.sh" "${SCRIPT_DIR}/deliver-images.py" \
            "${delivery_args[@]}" "${RECEIVER_DOCKERIO}" "${UI_DOCKERIO}" "${CLASSIFICATION_DOCKERIO}" ;;
    push)
        for image in "${RECEIVER_DOCKERIO}" "${UI_DOCKERIO}" "${CLASSIFICATION_DOCKERIO}"; do
            "${CONTAINER_TOOL}" push "${image}"
        done ;;
esac
printf '\nApplication images prepared (%s):\n  %s\n  %s\n  %s\n' \
    "${DG_IMAGE_DELIVERY}" "${RECEIVER_DOCKERIO}" "${UI_DOCKERIO}" "${CLASSIFICATION_DOCKERIO}"
echo 'Next: ./deploy/dg.sh component install --no-build (provisions policy, support images and all components)'
