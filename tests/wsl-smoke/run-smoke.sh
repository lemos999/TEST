#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
source "$REPO_ROOT/scripts/lib/common.sh"
require_wsl
require_wsl_filesystem_workspace "$REPO_ROOT"

MOCK_CODEX="$REPO_ROOT/tests/wsl-smoke/mock-codex"
TEST_ROOT="$REPO_ROOT/test-output/wsl-smoke"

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

run_parent_session_smoke() {
  local workspace="$TEST_ROOT/parent-workspace"
  local spec="$TEST_ROOT/parent-session.json"
  mkdir -p "$workspace"
  printf '# Parent smoke\n' >"$workspace/README.md"
  printf 'Follow local rules.\n' >"$workspace/AGENTS.md"

  cat >"$spec" <<EOF
{
  "cwd": "$workspace",
  "output_dir": "$TEST_ROOT/parent-runs/run-one",
  "task": "Generate a parent-session scaffold for WSL smoke testing.",
  "constraints": ["Do not launch child workers."],
  "acceptance_criteria": ["The scaffold files are created."],
  "shared_directive_mode": "reference",
  "phases": [
    {
      "name": "scan",
      "role": "planner",
      "mode": "read-only",
      "goal": "Inspect the workspace.",
      "read_first": ["README.md", "AGENTS.md"],
      "outputs": ["task-brief.md", "session-summary.md"],
      "validation": ["Record the initial files."]
    },
    {
      "name": "review",
      "role": "reviewer",
      "mode": "read-only",
      "goal": "Confirm the scaffold is ready.",
      "validation": ["Ensure the run directory is complete."]
    }
  ]
}
EOF

  bash "$REPO_ROOT/scripts/start-codex-parent-session.sh" -SpecPath "$spec" -AsJson >"$TEST_ROOT/parent-session.result.json"
  assert_file "$TEST_ROOT/parent-runs/run-one/task-brief.md"
  assert_file "$TEST_ROOT/parent-runs/run-one/active-context.md"
  assert_file "$TEST_ROOT/parent-runs/run-one/phase-checklist.md"
  assert_file "$TEST_ROOT/parent-runs/run-one/session-summary.md"
}

run_team_smoke() {
  local workspace="$TEST_ROOT/team-workspace"
  local spec="$TEST_ROOT/team-spec.json"
  mkdir -p "$workspace"
  printf 'WSL smoke AGENTS.\n' >"$workspace/AGENTS.md"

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
    "after_create": "printf 'bootstrapped\\n' > BOOTSTRAPPED.txt",
    "after_create_sentinel_paths": ["BOOTSTRAPPED.txt"]
  },
  "defaults": {
    "sandbox": "workspace-write",
    "reasoning_effort": "low",
    "json": true
  },
  "agents": [
    {
      "name": "builder",
      "kind": "implementer",
      "stage": 1,
      "task": "MOCK_WRITE deliverables/team-result.txt team-ok",
      "required_paths": ["deliverables/team-result.txt"],
      "required_non_empty_paths": ["deliverables/team-result.txt"],
      "writable_scope": ["deliverables/team-result.txt"]
    },
    {
      "name": "reviewer",
      "kind": "reviewer",
      "stage": 2,
      "sandbox": "read-only",
      "task": "Inspect deliverables/team-result.txt and return a short review.",
      "read_first": ["deliverables/team-result.txt"]
    }
  ]
}
EOF

  bash "$REPO_ROOT/scripts/start-codex-subagent-team.sh" \
    -SpecPath "$spec" \
    -CodexExecutable "$MOCK_CODEX" \
    -AsJson >"$TEST_ROOT/team.result.json"

  assert_file "$workspace/BOOTSTRAPPED.txt"
  assert_file "$workspace/deliverables/team-result.txt"
  assert_contains "$workspace/deliverables/team-result.txt" "team-ok"
  assert_file "$TEST_ROOT/team-run/orchestration-manifest.json"
  assert_file "$TEST_ROOT/team-run/orchestration-summary.md"
  assert_contains "$TEST_ROOT/team-run/orchestration-summary.md" "workspace_bootstrap_shell: bash"
}

run_queue_smoke() {
  local tracker_dir="$TEST_ROOT/queue"
  local tasks_dir="$tracker_dir/tasks"
  local workspaces_dir="$tracker_dir/workspaces"
  local output_dir="$tracker_dir/output"
  local config="$tracker_dir/queue-config.json"
  mkdir -p "$tasks_dir" "$workspaces_dir" "$output_dir"

  cat >"$tasks_dir/queue.json" <<EOF
[
  {
    "id": "1",
    "identifier": "WSL-1",
    "title": "Queue smoke issue",
    "description": "Create one file through the queue runner.",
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
    "after_create": "printf 'Queue rules.\\n' > AGENTS.md && printf '# Workflow\\n{{ issue.identifier }}\\n' > WORKFLOW.md && printf 'queue bootstrap\\n' > BOOTSTRAPPED.txt",
    "after_create_sentinel_paths": ["BOOTSTRAPPED.txt"]
  },
  "launcher": {
    "execution_mode": "sequential",
    "shared_directive_mode": "hybrid",
    "defaults": {
      "sandbox": "workspace-write",
      "reasoning_effort": "low",
      "json": true
    },
    "agents_template": [
      {
        "name": "queue-builder",
        "kind": "implementer",
        "stage": 1,
        "task": "MOCK_WRITE deliverables/queue-result.txt queue-ok",
        "required_paths": ["deliverables/queue-result.txt"],
        "required_non_empty_paths": ["deliverables/queue-result.txt"],
        "writable_scope": ["deliverables/queue-result.txt"]
      },
      {
        "name": "queue-reviewer",
        "kind": "reviewer",
        "stage": 2,
        "sandbox": "read-only",
        "task": "Inspect deliverables/queue-result.txt and report whether it exists.",
        "read_first": ["deliverables/queue-result.txt"]
      }
    ]
  }
}
EOF

  bash "$REPO_ROOT/scripts/start-codex-subagent-queue.sh" \
    -ConfigPath "$config" \
    -CodexExecutable "$MOCK_CODEX" \
    -AsJson >"$TEST_ROOT/queue.result.json"

  assert_file "$workspaces_dir/WSL-1/BOOTSTRAPPED.txt"
  assert_file "$workspaces_dir/WSL-1/deliverables/queue-result.txt"
  assert_contains "$workspaces_dir/WSL-1/deliverables/queue-result.txt" "queue-ok"
  assert_file "$output_dir/queue-report.md"
  assert_file "$output_dir/queue-state.json"
  assert_contains "$output_dir/queue-report.md" "WSL-1"
}

main() {
  rm -rf "$TEST_ROOT"
  mkdir -p "$TEST_ROOT"
  chmod +x "$MOCK_CODEX"

  run_parent_session_smoke
  run_team_smoke
  run_queue_smoke

  echo "WSL smoke tests passed."
}

main "$@"
