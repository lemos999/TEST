#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/common.sh"

require_wsl

REPO_ROOT="$(repo_root_from_script "${BASH_SOURCE[0]}")"
YES=0
IMPORT_WINDOWS_AUTH=0
SKIP_HOME_COPY=0
HOME_COPY_ROOT="$(default_wsl_workspace_root)"
MIGRATED_WORKSPACE=""

usage() {
  cat <<'EOF'
Usage: bash ./scripts/setup-wsl.sh [--yes] [--import-windows-auth] [--skip-home-copy] [--home-copy-root PATH]

Installs and configures the WSL prerequisites for this repository:
- python3
- git
- locales
- nodejs
- npm
- @openai/codex
- UTF-8 locale defaults
- UTF-8-friendly git settings

When run from /mnt/c or another Windows mount, setup also creates a UTF-8-safer
workspace copy under $HOME/work by default.

Flags:
  --yes                  Skip confirmation prompts for apt installs and workspace copy overwrite.
  --import-windows-auth  Copy Codex auth/config from the current Windows profile if found.
  --skip-home-copy       Leave the workspace on the current path even if it is under /mnt.
  --home-copy-root PATH  Override the default WSL workspace root used for the home copy.
  --help                 Show this help text.
EOF
}

log() {
  printf '[setup] %s\n' "$1"
}

need_cmd() {
  command -v "$1" >/dev/null 2>&1
}

confirm() {
  local prompt="$1"
  if [[ $YES -eq 1 ]]; then
    return 0
  fi

  read -r -p "$prompt [y/N] " reply
  [[ "$reply" =~ ^[Yy]$ ]]
}

windows_profile_path() {
  local raw
  if ! need_cmd cmd.exe; then
    return 1
  fi

  raw="$(cmd.exe /c "echo %USERPROFILE%" 2>/dev/null | tr -d '\r' | tail -n 1)"
  [[ -n "$raw" ]] || return 1

  if [[ "$raw" =~ ^([A-Za-z]):\\(.*)$ ]]; then
    local drive="${BASH_REMATCH[1],,}"
    local rest="${BASH_REMATCH[2]//\\//}"
    printf '/mnt/%s/%s\n' "$drive" "$rest"
    return 0
  fi

  return 1
}

ensure_system_package() {
  local package="$1"
  if dpkg -s "$package" >/dev/null 2>&1; then
    log "$package already installed"
    return 0
  fi

  confirm "Install missing package: $package?" || {
    echo "Missing required package: $package" >&2
    exit 1
  }

  sudo apt-get install -y "$package"
}

install_prereqs() {
  if ! need_cmd sudo; then
    echo "sudo is required for package installation." >&2
    exit 1
  fi

  log "Refreshing apt metadata"
  sudo apt-get update

  ensure_system_package wget
  ensure_system_package git
  ensure_system_package locales
  ensure_system_package python3
  ensure_system_package nodejs
  ensure_system_package npm
}

ensure_utf8_locale() {
  local locale_entry
  locale_entry="$(locale -a 2>/dev/null | tr '[:upper:]' '[:lower:]' | grep -E '^en_us\.utf-?8$' | head -n 1 || true)"
  if [[ -z "$locale_entry" ]]; then
    log "Generating UTF-8 locale en_US.UTF-8"
    sudo locale-gen en_US.UTF-8
    locale_entry="$(locale -a 2>/dev/null | tr '[:upper:]' '[:lower:]' | grep -E '^en_us\.utf-?8$' | head -n 1 || true)"
  fi

  if ! utf8_locale_ready; then
    log "Setting UTF-8 locale defaults"
    sudo update-locale LANG=en_US.UTF-8 LC_ALL=en_US.UTF-8
  fi

  export LANG="C.UTF-8"
  export LC_ALL="C.UTF-8"
}

configure_git_utf8() {
  if ! need_cmd git; then
    return 0
  fi

  git config --global i18n.commitEncoding utf-8
  git config --global i18n.logOutputEncoding utf-8
  git config --global core.quotepath false
  log "Applied UTF-8-friendly git defaults"
}

install_codex_cli() {
  if need_cmd codex; then
    log "codex already installed: $(command -v codex)"
    return 0
  fi

  confirm "Install @openai/codex globally with npm?" || {
    echo "Missing required tool: codex" >&2
    exit 1
  }

  npm install -g @openai/codex
}

import_windows_auth() {
  local win_profile
  win_profile="$(windows_profile_path)" || {
    log "Windows profile not detected; skipping auth import"
    return 0
  }

  local source_root="$win_profile/.codex"
  local source_auth="$source_root/auth.json"
  local source_config="$source_root/config.toml"

  if [[ ! -f "$source_auth" ]]; then
    log "No Windows Codex auth found at $source_auth"
    return 0
  fi

  mkdir -p "$HOME/.codex"
  cp "$source_auth" "$HOME/.codex/auth.json"
  if [[ -f "$source_config" ]]; then
    cp "$source_config" "$HOME/.codex/config.toml"
  fi
  log "Imported Windows Codex auth into $HOME/.codex"
}

copy_workspace_to_home() {
  if [[ $SKIP_HOME_COPY -eq 1 ]]; then
    return 0
  fi

  if ! workspace_on_windows_mount "$REPO_ROOT"; then
    return 0
  fi

  local repo_name target
  repo_name="$(basename "$REPO_ROOT")"
  target="$HOME_COPY_ROOT/$repo_name"

  mkdir -p "$HOME_COPY_ROOT"
  if [[ -d "$target" ]] && [[ -n "$(find "$target" -mindepth 1 -maxdepth 1 2>/dev/null | head -n 1)" ]]; then
    confirm "Overwrite existing WSL-home workspace at $target?" || {
      log "Keeping existing WSL-home workspace: $target"
      MIGRATED_WORKSPACE="$target"
      return 0
    }
    rm -rf "$target"
  fi

  log "Copying workspace from $REPO_ROOT to $target"
  mkdir -p "$target"
  (
    cd "$REPO_ROOT"
    tar \
      --exclude='./test-output' \
      --exclude='*/test-output' \
      --exclude='*/__pycache__' \
      --exclude='*.pyc' \
      -cf - .
  ) | (
    cd "$target"
    tar -xf -
  )
  mkdir -p "$target/test-output"
  cat >"$target/test-output/wsl-sync.json" <<EOF
{
  "original_workspace": "$REPO_ROOT",
  "wsl_workspace": "$target"
}
EOF
  MIGRATED_WORKSPACE="$target"
}

print_next_steps() {
  cat <<EOF

Next steps:
1. Open the WSL-safe workspace:
   - \`cd ${MIGRATED_WORKSPACE:-$REPO_ROOT}\`
2. Run \`bash ./scripts/doctor-wsl.sh\`
3. If doctor reports not logged in, run \`codex login\`
4. Start the launcher from the WSL-safe workspace:
   - \`bash ./scripts/start-codex-parent-session.sh ...\`
   - \`bash ./scripts/start-codex-subagent-team.sh ...\`
   - \`bash ./scripts/start-codex-subagent-queue.sh ...\`
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --yes)
      YES=1
      ;;
    --import-windows-auth)
      IMPORT_WINDOWS_AUTH=1
      ;;
    --skip-home-copy)
      SKIP_HOME_COPY=1
      ;;
    --home-copy-root)
      [[ $# -ge 2 ]] || {
        echo "--home-copy-root requires a value" >&2
        exit 1
      }
      HOME_COPY_ROOT="$2"
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
  shift
done

install_prereqs
ensure_utf8_locale
configure_git_utf8
install_codex_cli

if [[ $IMPORT_WINDOWS_AUTH -eq 1 ]]; then
  import_windows_auth
fi

copy_workspace_to_home

log "Setup complete"
print_next_steps
