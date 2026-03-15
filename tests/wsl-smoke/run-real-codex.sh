#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$REPO_ROOT/scripts/lib/common.sh"
require_wsl
require_wsl_filesystem_workspace "$REPO_ROOT"

CODEX="$(resolve_codex)"
PYTHON="$(resolve_python)"
TEST_ROOT="$REPO_ROOT/test-output/real-wsl-native"

assert_file() {
  local path="$1"
  [[ -f "$path" ]] || {
    echo "missing file: $path" >&2
    exit 1
  }
}

assert_contains() {
  local path="$1"
  local pattern="$2"
  grep -F "$pattern" "$path" >/dev/null || {
    echo "expected pattern not found in $path: $pattern" >&2
    exit 1
  }
}

run_login_check() {
  codex login status >"$TEST_ROOT/login-status.txt" 2>&1
  assert_contains "$TEST_ROOT/login-status.txt" "Logged in"
}

run_direct_exec_check() {
  local workspace="/tmp/codex-real-direct"
  rm -rf "$workspace"
  mkdir -p "$workspace"

  cat >"$workspace/AGENTS.md" <<'EOF'
Follow the task exactly. Keep the response compact.
EOF

  printf '%s\n' \
    'Create or replace direct-result.txt in the current working directory.' \
    'The file must contain exactly: WSL-DIRECT-OK' \
    'After writing it, verify the content and reply with one short line.' \
    | codex exec \
      -C "$workspace" \
      --skip-git-repo-check \
      -s workspace-write \
      -c 'model_reasoning_effort="low"' \
      -o "$TEST_ROOT/direct.last.txt" \
      >"$TEST_ROOT/direct.stdout.log" \
      2>"$TEST_ROOT/direct.stderr.log"

  assert_file "$workspace/direct-result.txt"
  assert_contains "$workspace/direct-result.txt" "WSL-DIRECT-OK"
  assert_file "$TEST_ROOT/direct.last.txt"
}

run_team_check() {
  local workspace="/tmp/codex-real-team"
  local spec="$TEST_ROOT/real-team-spec.json"
  rm -rf "$workspace"
  mkdir -p "$workspace"

  cat >"$workspace/AGENTS.md" <<'EOF'
Stay in scope and keep responses short.
EOF

  cat >"$spec" <<EOF
{
  "cwd": "$workspace",
  "output_dir": "$TEST_ROOT/team-run",
  "manifest_file": "$TEST_ROOT/team-run/orchestration-manifest.json",
  "summary_file": "$TEST_ROOT/team-run/orchestration-summary.md",
  "skip_git_repo_check": true,
  "execution_mode": "sequential",
  "write_prompt_files": true,
  "write_summary_file": true,
  "shared_directive_mode": "hybrid",
  "persona_guide_mode": "disabled",
  "hooks": {
    "after_create": "printf \"bootstrapped\\n\" > BOOTSTRAPPED.txt",
    "after_create_shell": "bash",
    "after_create_sentinel_paths": ["BOOTSTRAPPED.txt"]
  },
  "defaults": {
    "sandbox": "workspace-write",
    "reasoning_effort": "low"
  },
  "agents": [
    {
      "name": "builder",
      "kind": "implementer",
      "stage": 1,
      "task": "Create or replace deliverables/team-result.txt with exactly WSL-TEAM-OK. Verify the file after writing it.",
      "required_paths": ["deliverables/team-result.txt"],
      "required_non_empty_paths": ["deliverables/team-result.txt"],
      "writable_scope": ["deliverables/team-result.txt"]
    },
    {
      "name": "reviewer",
      "kind": "reviewer",
      "stage": 2,
      "sandbox": "read-only",
      "task": "Read deliverables/team-result.txt and confirm whether the file exists and contains WSL-TEAM-OK.",
      "read_first": ["deliverables/team-result.txt"]
    }
  ]
}
EOF

  bash "$REPO_ROOT/scripts/start-codex-subagent-team.sh" \
    -SpecPath "$spec" \
    -AsJson >"$TEST_ROOT/team.result.json"

  assert_file "$workspace/BOOTSTRAPPED.txt"
  assert_file "$workspace/deliverables/team-result.txt"
  assert_contains "$workspace/deliverables/team-result.txt" "WSL-TEAM-OK"
  assert_file "$TEST_ROOT/team-run/orchestration-summary.md"
}

run_queue_check() {
  local queue_root="/tmp/codex-real-queue"
  local tasks_dir="$queue_root/tasks"
  local workspaces_dir="$queue_root/workspaces"
  local output_dir="$queue_root/output"
  local config="$TEST_ROOT/real-queue-config.json"
  rm -rf "$queue_root"
  mkdir -p "$tasks_dir" "$workspaces_dir" "$output_dir"

  cat >"$tasks_dir/queue.json" <<'EOF'
[
  {
    "id": "1",
    "identifier": "WSL-REAL-1",
    "title": "Real queue validation",
    "description": "Create one file through the WSL-native queue runner.",
    "state": "Todo"
  }
]
EOF

  cat >"$config" <<EOF
{
  "tracker": {
    "kind": "local-json",
    "source_file": "$tasks_dir/queue.json",
    "active_states": ["Todo", "In Progress"],
    "terminal_states": ["Done", "Closed"]
  },
  "polling": {
    "interval_seconds": 1,
    "max_polls": 1,
    "drain_on_exit": true
  },
  "workspace": {
    "root": "$workspaces_dir"
  },
  "output": {
    "root": "$output_dir"
  },
  "hooks": {
    "after_create": "printf \"Queue rules.\\n\" > AGENTS.md && printf \"# Workflow\\n{{ issue.identifier }}\\n\" > WORKFLOW.md && printf \"queue bootstrap\\n\" > BOOTSTRAPPED.txt",
    "after_create_shell": "bash",
    "after_create_sentinel_paths": ["BOOTSTRAPPED.txt"]
  },
  "launcher": {
    "execution_mode": "sequential",
    "shared_directive_mode": "hybrid",
    "defaults": {
      "sandbox": "workspace-write",
      "reasoning_effort": "low"
    },
    "agents_template": [
      {
        "name": "queue-builder",
        "kind": "implementer",
        "stage": 1,
        "task": "Create or replace deliverables/queue-result.txt with exactly WSL-QUEUE-OK. Verify the file after writing it.",
        "required_paths": ["deliverables/queue-result.txt"],
        "required_non_empty_paths": ["deliverables/queue-result.txt"],
        "writable_scope": ["deliverables/queue-result.txt"]
      },
      {
        "name": "queue-reviewer",
        "kind": "reviewer",
        "stage": 2,
        "sandbox": "read-only",
        "task": "Read deliverables/queue-result.txt and confirm whether the file exists and contains WSL-QUEUE-OK.",
        "read_first": ["deliverables/queue-result.txt"]
      }
    ]
  }
}
EOF

  bash "$REPO_ROOT/scripts/start-codex-subagent-queue.sh" \
    -ConfigPath "$config" \
    -AsJson >"$TEST_ROOT/queue.result.json"

  assert_file "$workspaces_dir/WSL-REAL-1/BOOTSTRAPPED.txt"
  assert_file "$workspaces_dir/WSL-REAL-1/deliverables/queue-result.txt"
  assert_contains "$workspaces_dir/WSL-REAL-1/deliverables/queue-result.txt" "WSL-QUEUE-OK"
  assert_file "$output_dir/queue-report.md"
  assert_contains "$output_dir/queue-report.md" "status=completed"
}

main() {
  rm -rf "$TEST_ROOT"
  mkdir -p "$TEST_ROOT"

  printf 'python3=%s\ncodex=%s\n' "$PYTHON" "$CODEX" >"$TEST_ROOT/runtime.txt"
  run_login_check
  run_direct_exec_check
  run_team_check
  run_queue_check

  echo "Real WSL-native Codex tests passed."
}

main "$@"
