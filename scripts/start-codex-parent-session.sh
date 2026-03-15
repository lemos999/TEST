#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/common.sh"

REPO_ROOT="$(repo_root_from_script "${BASH_SOURCE[0]}")"
require_wsl
require_wsl_filesystem_workspace "$REPO_ROOT"
PYTHON="$(resolve_python)"

exec "$PYTHON" \
  "$REPO_ROOT/scripts/start-codex-parent-session.py" \
  "$@"
