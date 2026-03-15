#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/lib/common.sh"

require_wsl

REPO_ROOT="$(repo_root_from_script "${BASH_SOURCE[0]}")"
PASS=0
FAIL=0

line() {
  printf '%s\n' "$1"
}

pass() {
  PASS=$((PASS + 1))
  printf '[pass] %s\n' "$1"
}

fail() {
  FAIL=$((FAIL + 1))
  printf '[fail] %s\n' "$1"
}

check_cmd() {
  local name="$1"
  if command -v "$name" >/dev/null 2>&1; then
    pass "$name: $(command -v "$name")"
  else
    fail "$name not found"
  fi
}

line 'WSL doctor'
line '----------'

if is_wsl; then
  pass "running inside WSL"
else
  fail "not running inside WSL"
fi

if [[ -f /etc/os-release ]]; then
  pass "distro: $(. /etc/os-release && printf '%s %s' "$NAME" "$VERSION_ID")"
else
  fail "/etc/os-release missing"
fi

if utf8_locale_ready; then
  pass "UTF-8 locale active: LANG=${LANG:-unset}, LC_ALL=${LC_ALL:-unset}, charmap=$(locale charmap 2>/dev/null || echo unknown)"
else
  fail "UTF-8 locale not active: LANG=${LANG:-unset}, LC_ALL=${LC_ALL:-unset}, charmap=$(locale charmap 2>/dev/null || echo unknown)"
fi

if workspace_on_windows_mount "$REPO_ROOT"; then
  fail "workspace is on a Windows mount: $REPO_ROOT"
else
  pass "workspace is on the WSL filesystem: $REPO_ROOT"
fi

check_cmd bash
check_cmd python3
check_cmd git
check_cmd node
check_cmd npm
check_cmd codex

if command -v python3 >/dev/null 2>&1; then
  pass "python3 version: $(python3 --version)"
fi

if command -v git >/dev/null 2>&1; then
  pass "git version: $(git --version)"
  if [[ "$(git config --global --get i18n.commitEncoding 2>/dev/null || true)" == "utf-8" ]]; then
    pass "git commit encoding: utf-8"
  else
    fail "git commit encoding not set to utf-8"
  fi
  if [[ "$(git config --global --get i18n.logOutputEncoding 2>/dev/null || true)" == "utf-8" ]]; then
    pass "git log output encoding: utf-8"
  else
    fail "git log output encoding not set to utf-8"
  fi
  if [[ "$(git config --global --get core.quotepath 2>/dev/null || true)" == "false" ]]; then
    pass "git core.quotepath: false"
  else
    fail "git core.quotepath not set to false"
  fi
fi

if command -v node >/dev/null 2>&1; then
  pass "node version: $(node --version)"
fi

if command -v npm >/dev/null 2>&1; then
  pass "npm version: $(npm --version)"
fi

if command -v codex >/dev/null 2>&1; then
  pass "codex version: $(codex --version)"
  if codex login status > /tmp/codex-login-status.txt 2>&1; then
    pass "codex login status: $(tr -d '\r' < /tmp/codex-login-status.txt | tr '\n' ' ' | sed 's/[[:space:]]\+/ /g')"
  else
    fail "codex login status failed: $(tr -d '\r' < /tmp/codex-login-status.txt | tr '\n' ' ' | sed 's/[[:space:]]\+/ /g')"
  fi
fi

for entrypoint in \
  "$SCRIPT_DIR/start-codex-parent-session.sh" \
  "$SCRIPT_DIR/start-codex-subagent-team.sh" \
  "$SCRIPT_DIR/start-codex-subagent-queue.sh"; do
  if [[ -f "$entrypoint" ]]; then
    pass "entrypoint present: $entrypoint"
  else
    fail "entrypoint missing: $entrypoint"
  fi
done

line ''
line "Summary: $PASS passed, $FAIL failed"

if [[ $FAIL -gt 0 ]]; then
  line 'Recommended next step: bash ./scripts/setup-wsl.sh --yes --import-windows-auth'
  exit 1
fi

line 'Environment is ready.'
