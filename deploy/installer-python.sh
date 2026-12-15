#!/usr/bin/env bash
# Run a deployment helper in its own dependency environment. Never repair or
# install into an unrelated repository venv (which may have a different Python).
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "${DG_INSTALLER_PYTHON:-}" ]]; then
    "${DG_INSTALLER_PYTHON}" -c 'import sys, yaml, jsonschema, sentry.data_rules.compile; assert sys.version_info >= (3, 11)' \
        || { echo 'error: DG_INSTALLER_PYTHON needs Python >=3.11 and deploy/requirements-installer.txt (PyYAML, jsonschema, sentry)' >&2; exit 1; }
    exec "${DG_INSTALLER_PYTHON}" "$@"
fi
command -v uv >/dev/null 2>&1 \
    || { echo 'error: install uv, or set DG_INSTALLER_PYTHON to Python >=3.11 with deploy/requirements-installer.txt installed' >&2; exit 1; }
exec uv run --no-project --python 3.11 \
    --with-requirements "${script_dir}/requirements-installer.txt" python "$@"
