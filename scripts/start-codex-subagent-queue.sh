#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/common.sh"

REPO_ROOT="$(repo_root_from_script "${BASH_SOURCE[0]}")"
require_wsl
require_wsl_filesystem_workspace "$REPO_ROOT"
PYTHON="$(resolve_python)"

extra_args=()
has_codex_arg=0
for arg in "$@"; do
  if [[ "$arg" == "-CodexExecutable" ]]; then
    has_codex_arg=1
    break
  fi
done

if [[ $has_codex_arg -eq 0 ]]; then
  CODEX="$(resolve_codex)"
  extra_args=(-CodexExecutable "$CODEX")
fi

exec "$PYTHON" \
  "$REPO_ROOT/scripts/start-codex-subagent-queue.py" \
  "${extra_args[@]}" \
  "$@"
