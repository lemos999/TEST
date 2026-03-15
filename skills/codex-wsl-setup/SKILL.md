---
name: codex-wsl-setup
description: Run WSL-first onboarding for this workspace. Use when the user starts a request with /setup, asks to prepare a fresh WSL clone, wants dependency installation plus readiness checks, or needs a first-run setup and doctor flow for the WSL-native launcher path.
---

# Codex WSL Setup

## Purpose

This skill standardizes first-run onboarding for the WSL-first version of this repository.

Use it when the user:

- starts the request with `/setup`
- asks how to prepare a fresh clone
- wants dependency installation, auth import, or readiness checks
- wants to confirm that WSL-native `python3` and WSL-native `codex` are both ready before using `/sub`
- wants to move the workspace off `/mnt/c/...` and onto the WSL filesystem for UTF-8-safe operation
- wants `/setup` plus immediate follow-on work without manually restarting first

## Primary Flow

1. Confirm you are operating in the WSL-targeted workspace copy.
2. Run `bash ./scripts/setup-wsl.sh --yes --import-windows-auth` unless the user explicitly wants a manual or narrower path.
3. If setup prints a WSL-home workspace path, continue from that copied workspace.
4. Run `bash ./scripts/doctor-wsl.sh`.
5. If the original user request included follow-on implementation work after `/setup`, continue that work immediately against the WSL-home copy instead of stopping for a manual restart.
6. If setup created sync metadata for a Windows-origin workspace, sync the final repository files back with `bash ./scripts/sync-wsl-results.sh` after the follow-on work is implemented and validated in WSL.
7. If doctor fails because `codex` is not logged in, instruct the user to run `codex login` in WSL or run it if the request explicitly asks you to complete setup end-to-end and the environment supports it.
8. Report readiness in terms of:
   - WSL detected
   - workspace on the WSL filesystem
   - UTF-8 locale active
   - `python3` available
   - `node` and `npm` available
   - native WSL `codex` available
   - `codex login status`
   - entrypoints present

## Command Intent

Interpret:

```text
/setup
```

as:

- use the repository onboarding path
- prefer the automated setup and doctor scripts
- optimize for a first-time user cloning the workspace into WSL
- if extra task text follows `/setup`, treat setup as phase one and then continue the remaining task against the WSL-home copy

## Constraints

- Keep the setup path WSL-native.
- Prefer a workspace under `~/work/...` or another WSL-native path over `/mnt/c/...`.
- Do not rely on `codex.exe` from Windows.
- Prefer installing or validating native Linux dependencies rather than documenting them abstractly.
- Use `scripts/setup-wsl.sh` and `scripts/doctor-wsl.sh` instead of manually repeating long command sequences when possible.
- When `/setup` is combined with a build or edit request, do not force the user to restate the task. Carry the task forward into the WSL-home workspace automatically.
- When setup created sync metadata because the request started from a Windows workspace, sync the validated final files back with `scripts/sync-wsl-results.sh` before finishing.

## Reporting

When finished, report:

- whether setup completed
- whether doctor passed
- any remaining blocking step, if one exists
- the exact next command the user should run, if anything remains
