# Codex Parent Session Orchestrator

WSL-first orchestration workspace for two execution styles:

- `parent-session`: keep the task inside one Codex parent session
- `/sub`: launch real child workers for bounded team or queue execution

The default path is parent-session-first. Use `/sub` only when you explicitly want child isolation or queue-driven dispatch.

## Why This Version Exists

This version is tuned for:

- WSL-native execution
- UTF-8-safe operation
- lower token overhead in parent-only workflows
- explicit on-disk checkpoints instead of replaying long chat history

The runtime is:

- `bash`
- `python3`
- native WSL `codex`

Windows `powershell.exe` and Windows `codex.exe` are not part of the supported execution path.

## Recommended Install Path

For the safest behavior, run this workspace from the WSL filesystem:

```bash
~/work/...
```

Do not keep the active working copy under:

```bash
/mnt/c/...
```

That path is more likely to trigger encoding, path, file-watch, and process-startup edge cases.

If you start from `/mnt/c/...`, the setup script will copy the workspace into a WSL-home path for you.

## Requirements

- WSL2
- Ubuntu 24.04 or another recent Linux distro
- `bash`
- `python3`
- `git`
- `node`
- `npm`
- native WSL `codex`

Install the Codex CLI with:

```bash
npm install -g @openai/codex
codex login
```

## First-Time Setup

From inside WSL, run:

```bash
bash ./scripts/setup-wsl.sh --yes --import-windows-auth
```

What setup does:

- installs missing system dependencies
- enables UTF-8 locale defaults
- applies UTF-8-friendly git settings
- installs or validates the native WSL `codex` CLI
- optionally imports an existing Windows Codex login
- copies the workspace into `~/work/...` when you started from `/mnt/...`

After setup, switch to the printed WSL-home workspace path and run:

```bash
bash ./scripts/doctor-wsl.sh
```

Doctor succeeds only when:

- WSL is detected
- UTF-8 locale is active
- the workspace is on the WSL filesystem
- required tools exist
- `codex login status` succeeds

If you are using this workspace from a Codex session, you can use:

```text
/setup
```

If you say `/setup` and include a task in the same message, the expected behavior is:

1. setup runs
2. the workspace switches to the WSL-home copy
3. the requested task continues there without needing you to repeat it

## Quick Start

### Parent-Session Path

Prepare a parent-session run scaffold:

```bash
cp \
  ./skills/codex-parent-session-orchestrator/assets/spec-templates/minimal-parent-session.template.json \
  ./minimal-parent-session.json

bash ./scripts/start-codex-parent-session.sh \
  -SpecPath ./minimal-parent-session.json \
  -AsJson
```

This writes a compact run directory with:

- `task-brief.md`
- `active-context.md`
- `phase-checklist.md`
- `session-summary.md`
- `phases/*.md`

Default parent phase loop:

1. `scan`
2. `plan`
3. `implement`
4. `verify`
5. `review`
6. optional `fix -> review`

### `/sub` Team Path

Run a one-off child-worker team:

```bash
cp \
  ./skills/codex-subagent-orchestrator/assets/spec-templates/implementer-reviewer.template.json \
  ./implementer-reviewer.json

bash ./scripts/start-codex-subagent-team.sh \
  -SpecPath ./implementer-reviewer.json \
  -AsJson
```

### `/sub` Queue Path

Run repeated issue dispatch:

```bash
cp \
  ./skills/codex-subagent-orchestrator/assets/spec-templates/queue-local-json.template.json \
  ./queue-local-json.json

bash ./scripts/start-codex-subagent-queue.sh \
  -ConfigPath ./queue-local-json.json \
  -AsJson
```

## Repository Layout

```text
.
|-- AGENTS.md
|-- README.md
|-- scripts/
|   |-- setup-wsl.sh
|   |-- doctor-wsl.sh
|   |-- sync-wsl-results.sh
|   |-- start-codex-parent-session.sh
|   |-- start-codex-subagent-team.sh
|   `-- start-codex-subagent-queue.sh
|-- skills/
|   |-- codex-parent-session-orchestrator/
|   |-- codex-subagent-orchestrator/
|   `-- codex-wsl-setup/
`-- tests/
    `-- wsl-smoke/
```

## Included Templates

Parent-session templates:

- `skills/codex-parent-session-orchestrator/assets/spec-templates/minimal-parent-session.template.json`
- `skills/codex-parent-session-orchestrator/assets/spec-templates/implement-review.template.json`

`/sub` templates:

- `skills/codex-subagent-orchestrator/assets/spec-templates/implementer-reviewer.template.json`
- `skills/codex-subagent-orchestrator/assets/spec-templates/parallel-implementers-reviewer.template.json`
- `skills/codex-subagent-orchestrator/assets/spec-templates/memory-enabled.template.json`
- `skills/codex-subagent-orchestrator/assets/spec-templates/queue-local-json.template.json`
- `skills/codex-subagent-orchestrator/assets/spec-templates/queue-local-files.template.json`
- `skills/codex-subagent-orchestrator/assets/spec-templates/queue-linear.template.json`

## Encoding And Path Safety

This repository now treats the following as part of the supported path:

- WSL-native filesystem
- UTF-8 locale
- UTF-8-friendly git config

That means:

- `bash ./scripts/setup-wsl.sh` is the first command to run
- `bash ./scripts/doctor-wsl.sh` is the readiness gate
- a workspace still running from `/mnt/c/...` should be treated as not ready
- if setup started from a Windows workspace, run `bash ./scripts/sync-wsl-results.sh` from the WSL-home copy after implementation and validation succeed
- package the Windows workspace only after that sync step completes

## Guardrails

- keep the active workspace on the WSL filesystem
- do not package `test-output/`, `__pycache__/`, or local runtime artifacts for distribution
- keep parent-session runs compact and file-backed
- use `/sub` only when child-worker isolation is actually needed
- treat `.codex-memory/` as opt-in support context only

## Testing

Smoke tests are included under:

- `tests/wsl-smoke/run-smoke.sh`
- `tests/wsl-smoke/run-real-codex.sh`

Typical verification flow:

```bash
bash ./scripts/doctor-wsl.sh
bash ./tests/wsl-smoke/run-smoke.sh
bash ./tests/wsl-smoke/run-real-codex.sh
```

## Local Skills

This workspace includes:

- `codex-parent-session-orchestrator`
- `codex-subagent-orchestrator`
- `codex-wsl-setup`

Use parent-session by default. Use `/sub` only for explicit child-worker workflows.
