#!/usr/bin/env bash
# Optional, explicit local target creation. component install never creates a
# cluster or changes kubectl's current context.
set -euo pipefail
script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec bash "${script_dir}/installer-python.sh" "${script_dir}/create-kind.py" "$@"
