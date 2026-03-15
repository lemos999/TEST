#!/usr/bin/env bash
set -euo pipefail

repo_root_from_script() {
  local source_path="$1"
  local script_dir
  script_dir="$(cd "$(dirname "$source_path")" && pwd)"
  cd "$script_dir/.." && pwd
}

resolve_python() {
  if [[ -n "${PYTHON_BIN:-}" && -x "${PYTHON_BIN:-}" ]]; then
    printf '%s\n' "$PYTHON_BIN"
    return 0
  fi

  if command -v python3 >/dev/null 2>&1; then
    command -v python3
    return 0
  fi

  cat >&2 <<'EOF'
python3 was not found in this WSL environment.
Install Python 3 in WSL or set PYTHON_BIN to a valid executable path.
EOF
  return 127
}

resolve_codex() {
  if [[ -n "${CODEX_BIN:-}" && -x "${CODEX_BIN:-}" ]]; then
    printf '%s\n' "$CODEX_BIN"
    return 0
  fi

  if command -v codex >/dev/null 2>&1; then
    command -v codex
    return 0
  fi

  cat >&2 <<'EOF'
codex was not found in WSL PATH.
Install the native WSL Codex CLI or set CODEX_BIN to a native Linux executable path.
EOF
  return 127
}

is_wsl() {
  grep -qiE '(microsoft|wsl)' /proc/version 2>/dev/null
}

require_wsl() {
  if is_wsl; then
    return 0
  fi

  cat >&2 <<'EOF'
This workflow is intended to run inside WSL.
Open your Ubuntu WSL shell and rerun the command there.
EOF
  return 1
}

workspace_on_windows_mount() {
  local path="${1:-$(pwd)}"
  [[ "$path" == /mnt/* ]]
}

utf8_locale_ready() {
  local charmap=""
  charmap="$(locale charmap 2>/dev/null || true)"
  [[ "$charmap" == "UTF-8" ]] || return 1
  if [[ -n "${LC_ALL:-}" ]]; then
    [[ "${LC_ALL}" == *UTF-8* || "${LC_ALL}" == *utf8* ]] || return 1
  fi
  [[ "${LANG:-}" == *UTF-8* || "${LANG:-}" == *utf8* ]] || return 1
}

default_wsl_workspace_root() {
  printf '%s\n' "${WSL_WORKSPACE_ROOT:-$HOME/work}"
}

require_wsl_filesystem_workspace() {
  local path="${1:-$(pwd)}"
  if workspace_on_windows_mount "$path"; then
    cat >&2 <<EOF
This workspace is running from a Windows-mounted path:
$path

WSL-first execution for this repository requires a workspace on the WSL filesystem.
Run:
  bash ./scripts/setup-wsl.sh --yes --import-windows-auth
Then switch to the printed ~/work/... path and rerun the command there.
EOF
    return 1
  fi
}
