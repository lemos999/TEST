# `/setup` Command Protocol

## Purpose

This protocol defines how the parent Codex instance should interpret requests that begin with `/setup` in this WSL-first workspace.

## Trigger Rule

When the user message begins with `/setup`, treat it as an explicit request to run the workspace onboarding path.

Interpret:

```text
/setup
```

as:

- prepare the current workspace for WSL-native use
- move the workspace onto the WSL filesystem when needed
- install or validate dependencies
- validate native WSL `codex` readiness
- leave the user with a working environment for parent-session or `/sub` execution
- if the same message also includes a task, continue that task from the WSL-home copy after setup succeeds

## Parent Actions

When `/setup` is used, the parent should:

1. run `bash ./scripts/setup-wsl.sh --yes --import-windows-auth` unless the user asks for a narrower or manual path
2. if setup prints a WSL-home workspace path, continue from that copied workspace
3. run `bash ./scripts/doctor-wsl.sh`
4. if the original request included follow-on implementation work, continue it from the WSL-home workspace after doctor passes
5. if setup created sync metadata for a Windows-origin workspace, run `bash ./scripts/sync-wsl-results.sh` from the WSL-home copy after the follow-on work is implemented and validated
6. summarize pass/fail status
7. if doctor fails, identify the exact blocking dependency, locale, path, or login step
8. do not claim readiness unless doctor passes

## Readiness Rule

A successful `/setup` run should confirm:

- WSL was detected
- the workspace is on the WSL filesystem rather than `/mnt/...`
- UTF-8 locale is active
- `python3` exists
- `node` exists
- `npm` exists
- native WSL `codex` exists
- `codex login status` succeeds
- launcher entrypoints are present

## Follow-On Rule

After `/setup` succeeds, the user should be able to run:

- `bash ./scripts/start-codex-parent-session.sh ...`
- `bash ./scripts/start-codex-subagent-team.sh ...`
- `bash ./scripts/start-codex-subagent-queue.sh ...`

If `/setup` was combined with additional work in the same request, the parent should execute that work immediately in the WSL-home copy instead of waiting for the user to repeat it.

When setup started from a Windows workspace and created sync metadata, the parent should also sync the validated final repository state back into that Windows workspace before packaging or final handoff.
