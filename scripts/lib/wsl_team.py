from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .wsl_common import (
    LAUNCHER_VERSION,
    add_section,
    agent_stage,
    build_worker_prompt,
    close_process_handles,
    copy_existing_file,
    find_session_log_path,
    get_after_create_hook_info,
    get_bool,
    get_memory_config,
    get_optional_property,
    get_persona_guide_info,
    get_shared_directive_info,
    get_string_list,
    get_workflow_info,
    initialize_memory_store,
    invoke_hook,
    is_read_only_sandbox,
    json_dump,
    load_json,
    normalized_choice,
    parse_execution_metadata,
    path_has_content,
    preview_text,
    quote_arg,
    read_text,
    render_workflow_template,
    resolve_abs,
    safe_segment,
    sha256_file,
    sha256_text,
    utc_timestamp,
    validate_required_paths,
    worker_kind,
    worker_memory_mode,
    worker_persona_guide,
    worker_shared_directive,
    worker_workflow_render_info,
    write_text,
    write_worker_memory_context_file,
)


def _resolve_path_list(items: list[str], base_dir: Path) -> list[str]:
    resolved: list[str] = []
    for item in items:
        path = resolve_abs(item, base_dir, allow_missing=True)
        if path is not None:
            resolved.append(str(path))
    return resolved


def _resolve_executable(executable: str, base_dir: Path) -> str:
    if "/" in executable or executable.startswith(".") or executable.startswith("~"):
        resolved = resolve_abs(executable, base_dir, allow_missing=False)
        if resolved is None:
            raise FileNotFoundError(f"Executable not found: {executable}")
        return str(resolved)
    return executable


def _hook_should_run(hook_info: Any, workspace_root: Path) -> tuple[bool, str]:
    if not hook_info.enabled:
        return False, "disabled"
    sentinel_exists = [path.exists() for path in hook_info.sentinel_paths]
    if hook_info.sentinel_paths:
        if all(sentinel_exists):
            return False, "sentinels_present"
        return True, "missing_sentinel"
    if hook_info.if_workspace_empty:
        return not any(workspace_root.iterdir()), "workspace_empty"
    return True, "always"


def _render_issue_templates(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str) and ("{{" in value or "{%" in value):
        return render_workflow_template(value, context, strict=True)
    if isinstance(value, list):
        return [_render_issue_templates(item, context) for item in value]
    if isinstance(value, dict):
        return {key: _render_issue_templates(item, context) for key, item in value.items()}
    return value


def _build_run_record(
    agent: dict[str, Any],
    index: int,
    defaults: dict[str, Any],
    execution_mode: str,
    output_dir: Path,
    workspace_root: Path,
    shared_info: Any,
    persona_info: Any,
    workflow_info: Any,
    memory_config: Any,
    codex_executable: str,
    skip_git_repo_check: bool,
) -> dict[str, Any]:
    worker_name = str(get_optional_property(agent, "name") or f"worker-{index:02d}").strip()
    if not worker_name:
        raise ValueError(f"Agent at index {index} must define a non-empty 'name'.")
    kind = worker_kind(agent)
    sandbox = str(get_optional_property(agent, "sandbox") or get_optional_property(defaults, "sandbox") or "workspace-write")
    read_only = is_read_only_sandbox(sandbox)
    stage = agent_stage(agent, execution_mode, index)
    run_dir = output_dir / "workers" / f"{stage:02d}-{safe_segment(worker_name)}"
    run_dir.mkdir(parents=True, exist_ok=True)
    cwd = resolve_abs(str(get_optional_property(agent, "cwd") or workspace_root), workspace_root, allow_missing=True)
    assert cwd is not None
    cwd.mkdir(parents=True, exist_ok=True)

    shared_worker = worker_shared_directive(shared_info, kind, read_only)
    persona_worker = worker_persona_guide(persona_info, kind, read_only)
    workflow_render = worker_workflow_render_info(workflow_info, agent, worker_name, kind, stage, cwd, workspace_root)

    prompt_profile = str(get_optional_property(agent, "prompt_profile") or get_optional_property(defaults, "prompt_profile") or "compact").strip().lower()
    response_style = str(get_optional_property(agent, "response_style") or get_optional_property(defaults, "response_style") or "compact").strip().lower()
    max_response_lines = int(get_optional_property(agent, "max_response_lines") or get_optional_property(defaults, "max_response_lines") or 6)
    memory_mode = worker_memory_mode(agent, kind, read_only, memory_config)
    memory_context = write_worker_memory_context_file(memory_config, worker_name, memory_mode)
    prompt_text = build_worker_prompt(
        agent=agent,
        shared=shared_worker,
        persona=persona_worker,
        workflow_render=workflow_render,
        prompt_profile=prompt_profile,
        response_style=response_style,
        max_response_lines=max_response_lines,
        memory_context=memory_context,
    )

    prompt_path = run_dir / "prompt.md"
    stdout_path = run_dir / "stdout.log"
    stderr_path = run_dir / "stderr.log"
    last_path = run_dir / "last.txt"
    metadata_path = run_dir / "result.json"

    argv = [codex_executable, "exec", "-C", str(cwd), "-o", str(last_path)]
    if skip_git_repo_check:
        argv.append("--skip-git-repo-check")
    if sandbox:
        argv.extend(["-s", sandbox])
    reasoning = str(get_optional_property(agent, "reasoning_effort") or get_optional_property(defaults, "reasoning_effort") or "low")
    if reasoning:
        argv.extend(["-c", f'model_reasoning_effort="{reasoning}"'])
    if get_bool(get_optional_property(agent, "json"), get_optional_property(defaults, "json")):
        argv.append("--json")

    required_paths = _resolve_path_list(get_string_list(get_optional_property(agent, "required_paths")), cwd)
    required_non_empty_paths = _resolve_path_list(get_string_list(get_optional_property(agent, "required_non_empty_paths")), cwd)
    if get_bool(get_optional_property(defaults, "write_prompt_files"), True) or get_bool(get_optional_property(agent, "write_prompt_file"), True):
        write_text(prompt_path, prompt_text)

    return {
        "name": worker_name,
        "kind": kind,
        "stage": stage,
        "cwd": cwd,
        "sandbox": sandbox,
        "read_only": read_only,
        "reasoning_effort": reasoning,
        "prompt_text": prompt_text,
        "prompt_chars": len(prompt_text),
        "prompt_file": prompt_path,
        "stdout": stdout_path,
        "stderr": stderr_path,
        "last": last_path,
        "metadata_file": metadata_path,
        "run_dir": run_dir,
        "required_paths": required_paths,
        "required_non_empty_paths": required_non_empty_paths,
        "workflow_prompt_mode": workflow_render.get("mode", "disabled"),
        "memory_mode": memory_mode,
        "memory_context": memory_context,
        "argv": argv,
        "arg_line": " ".join(quote_arg(item) for item in argv),
        "requested_full_auto": False,
    }


def _launch_worker(run: dict[str, Any]) -> subprocess.Popen[str]:
    stdout_handle = run["stdout"].open("w", encoding="utf-8")
    stderr_handle = run["stderr"].open("w", encoding="utf-8")
    process = subprocess.Popen(
        run["argv"] + [run["prompt_text"]],
        cwd=str(run["cwd"]),
        stdout=stdout_handle,
        stderr=stderr_handle,
        text=True,
    )
    process._stdout_handle = stdout_handle  # type: ignore[attr-defined]
    process._stderr_handle = stderr_handle  # type: ignore[attr-defined]
    return process


def _finalize_worker(run: dict[str, Any], exit_code: int) -> dict[str, Any]:
    metadata = parse_execution_metadata(run["stdout"], run["stderr"])
    validation_failures: list[str] = []
    missing, empty = validate_required_paths(run)
    validation_failures.extend(f"missing required path: {item}" for item in missing)
    validation_failures.extend(f"required path is empty: {item}" for item in empty)
    session_log = find_session_log_path(metadata.get("session_id"))
    copied_session_log = run["run_dir"] / session_log.name if session_log else None
    if session_log and copied_session_log is not None:
        copy_existing_file(session_log, copied_session_log)

    last_text = read_text(run["last"])
    result = {
        "name": run["name"],
        "stage": run["stage"],
        "worker_kind": run["kind"],
        "is_read_only": run["read_only"],
        "requested_full_auto": run["requested_full_auto"],
        "actual_model": metadata.get("actual_model"),
        "actual_sandbox": metadata.get("actual_sandbox") or run["sandbox"],
        "actual_reasoning_effort": metadata.get("actual_reasoning_effort") or run["reasoning_effort"],
        "actual_workdir": metadata.get("actual_workdir") or str(run["cwd"]),
        "session_id": metadata.get("session_id"),
        "session_log": str(copied_session_log) if copied_session_log and copied_session_log.exists() else None,
        "exit_code": exit_code,
        "succeeded": exit_code == 0 and not validation_failures,
        "stdout": str(run["stdout"]),
        "stderr": str(run["stderr"]),
        "last": str(run["last"]),
        "prompt_file": str(run["prompt_file"]),
        "prompt_chars": run["prompt_chars"],
        "footer_tokens_used": metadata.get("footer_tokens_used"),
        "workflow_prompt_mode": run["workflow_prompt_mode"],
        "memory_mode": run["memory_mode"],
        "memory_context_file": run["memory_context"].relative_path,
        "memory_snippet_count": run["memory_context"].snippet_count,
        "memory_injected_chars": run["memory_context"].injected_chars,
        "validation_failures": validation_failures,
        "last_message_preview": preview_text(last_text),
        "required_paths": run["required_paths"],
        "required_non_empty_paths": run["required_non_empty_paths"],
        "command": run["arg_line"],
    }
    write_text(run["metadata_file"], json_dump(result) + "\n")
    return result


def _summary_text(
    workspace_root: Path,
    execution_mode: str,
    shared_info: Any,
    persona_info: Any,
    workflow_info: Any,
    hook_result: dict[str, Any] | None,
    manifest_path: Path,
    results: list[dict[str, Any]],
    requested_deliverables: list[str],
    memory_metrics: dict[str, Any],
) -> str:
    success_count = sum(1 for result in results if result["succeeded"])
    prompt_chars_total = sum(int(result["prompt_chars"]) for result in results)
    footer_tokens_total = sum(int(result["footer_tokens_used"] or 0) for result in results)
    lines = [
        "# Orchestration Summary",
        "",
        f"- workspace_root: `{workspace_root}`",
        f"- execution_mode: {execution_mode}",
        f"- workers_succeeded: {success_count}/{len(results)}",
        f"- shared_directive_mode: {shared_info.effective_mode}",
        f"- shared_directive_chars: {shared_info.original_char_count} -> {shared_info.effective_char_count}",
        f"- persona_guide_mode: {persona_info.effective_mode}",
        f"- persona_guide_chars: {persona_info.original_char_count} -> {persona_info.effective_char_count}",
    ]
    if workflow_info.enabled:
        lines.extend(
            [
                f"- workflow_file: `{workflow_info.source}`",
                f"- workflow_prompt_mode: {workflow_info.prompt_mode}",
            ]
        )
    if hook_result:
        lines.extend(
            [
                f"- workspace_bootstrap_ran: {hook_result['ran']}",
                f"- workspace_bootstrap_shell: {hook_result['shell']}",
            ]
        )
        if hook_result["ran"]:
            lines.extend(
                [
                    f"- workspace_bootstrap_exit_code: {hook_result['exit_code']}",
                    f"- workspace_bootstrap_trigger: {hook_result['trigger']}",
                ]
            )
    lines.extend(
        [
            f"- total_prompt_chars: {prompt_chars_total}",
            f"- total_footer_tokens: {footer_tokens_total}",
            f"- memory_configured: {memory_metrics['configured']}",
            f"- memory_enabled: {memory_metrics['enabled']}",
            f"- memory_active: {memory_metrics['active']}",
            f"- memory_mode: {memory_metrics['mode']}",
            f"- manifest: `{manifest_path}`",
        ]
    )
    if requested_deliverables:
        lines.append(f"- requested_deliverables: {', '.join(requested_deliverables)}")
    lines.extend(["", "## Workers", ""])
    for result in results:
        status = "ok" if result["succeeded"] else "failed"
        footer = result["footer_tokens_used"] if result["footer_tokens_used"] is not None else "n/a"
        lines.append(
            f"- `{result['name']}`: {status}; stage={result['stage']}; kind={result['worker_kind']}; "
            f"read_only={result['is_read_only']}; model={result['actual_model']}; sandbox={result['actual_sandbox']}; "
            f"reasoning={result['actual_reasoning_effort']}; prompt_chars={result['prompt_chars']}; "
            f"footer_tokens={footer}; workflow_mode={result['workflow_prompt_mode']}"
        )
        if result["memory_mode"] != "off":
            lines.append(
                f"  memory: mode={result['memory_mode']}; snippets={result['memory_snippet_count']}; "
                f"chars={result['memory_injected_chars']}; file={result['memory_context_file']}"
            )
        if result["last_message_preview"]:
            lines.append(f"  preview: {result['last_message_preview']}")
        for failure in result["validation_failures"]:
            lines.append(f"  validation: {failure}")
    return "\n".join(lines).strip() + "\n"


def launch_team(spec_path: str, codex_executable: str = "codex") -> dict[str, Any]:
    invocation_cwd = Path.cwd()
    spec_path_resolved = resolve_abs(spec_path, invocation_cwd, allow_missing=False)
    if spec_path_resolved is None:
        raise ValueError("SpecPath is required.")
    spec_dir = spec_path_resolved.parent
    spec = load_json(spec_path_resolved)
    if not isinstance(spec, dict):
        raise ValueError("Spec JSON must be an object.")

    cwd_resolution = normalized_choice(
        get_optional_property(spec, "cwd_resolution"),
        None,
        "invocation",
        ["invocation", "spec"],
        "cwd_resolution",
    )
    cwd_base = spec_dir if cwd_resolution == "spec" else invocation_cwd
    workspace_root = resolve_abs(str(get_optional_property(spec, "cwd") or "."), cwd_base, allow_missing=True)
    assert workspace_root is not None
    workspace_root.mkdir(parents=True, exist_ok=True)
    output_dir = resolve_abs(str(get_optional_property(spec, "output_dir") or (workspace_root / "subagent-runs")), workspace_root, allow_missing=True)
    assert output_dir is not None
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest_file = resolve_abs(str(get_optional_property(spec, "manifest_file") or (output_dir / "orchestration-manifest.json")), workspace_root, allow_missing=True)
    summary_file = resolve_abs(str(get_optional_property(spec, "summary_file") or (output_dir / "orchestration-summary.md")), workspace_root, allow_missing=True)
    assert manifest_file is not None and summary_file is not None

    execution_mode = normalized_choice(
        get_optional_property(spec, "execution_mode"),
        None,
        "sequential",
        ["sequential", "parallel"],
        "execution_mode",
    )
    skip_git_repo_check = get_bool(get_optional_property(spec, "skip_git_repo_check"), True)
    defaults = dict(get_optional_property(spec, "defaults") or {})
    shared_info = get_shared_directive_info(spec, workspace_root, spec_dir)
    repo_root = Path(__file__).resolve().parents[2]
    persona_info = get_persona_guide_info(spec, workspace_root, spec_dir, repo_root)
    workflow_info = get_workflow_info(spec, workspace_root, spec_dir)
    hook_info = get_after_create_hook_info(spec, workspace_root, output_dir)
    memory_config = get_memory_config(spec, workspace_root)
    memory_metrics = initialize_memory_store(memory_config)

    hook_result: dict[str, Any] | None = None
    should_run, trigger = _hook_should_run(hook_info, workspace_root)
    if hook_info.enabled:
        hook_result = {"enabled": True, "ran": False, "shell": hook_info.shell.name if hook_info.shell else None, "trigger": trigger, "exit_code": None}
        if should_run:
            hook_run = invoke_hook(hook_info.command, hook_info.shell, workspace_root, hook_info.stdout, hook_info.stderr)
            hook_result.update(hook_run)
            hook_result["ran"] = True
            hook_result["trigger"] = trigger
            if int(hook_run["exit_code"]) != 0:
                raise RuntimeError(f"after_create hook failed with exit code {hook_run['exit_code']}.")
        for sentinel in hook_info.sentinel_paths:
            if not sentinel.exists():
                raise RuntimeError(f"after_create hook did not create sentinel path: {sentinel}")

    raw_agents = list(get_optional_property(spec, "agents") or [])
    if not raw_agents:
        raise ValueError("Spec must define at least one agent.")
    runs = [
        _build_run_record(
            agent=dict(agent),
            index=index,
            defaults=defaults,
            execution_mode=execution_mode,
            output_dir=output_dir,
            workspace_root=workspace_root,
            shared_info=shared_info,
            persona_info=persona_info,
            workflow_info=workflow_info,
            memory_config=memory_config,
            codex_executable=codex_executable,
            skip_git_repo_check=skip_git_repo_check,
        )
        for index, agent in enumerate(raw_agents, start=1)
    ]
    runs.sort(key=lambda item: (item["stage"], item["name"].lower()))

    results: list[dict[str, Any]] = []
    stage_failed = False
    for stage in sorted({run["stage"] for run in runs}):
        stage_runs = [run for run in runs if run["stage"] == stage]
        if stage_failed:
            for run in stage_runs:
                skipped = {
                    "name": run["name"],
                    "stage": run["stage"],
                    "worker_kind": run["kind"],
                    "is_read_only": run["read_only"],
                    "requested_full_auto": False,
                    "actual_model": None,
                    "actual_sandbox": run["sandbox"],
                    "actual_reasoning_effort": run["reasoning_effort"],
                    "actual_workdir": str(run["cwd"]),
                    "session_id": None,
                    "session_log": None,
                    "exit_code": None,
                    "succeeded": False,
                    "stdout": str(run["stdout"]),
                    "stderr": str(run["stderr"]),
                    "last": str(run["last"]),
                    "prompt_file": str(run["prompt_file"]),
                    "prompt_chars": run["prompt_chars"],
                    "footer_tokens_used": None,
                    "workflow_prompt_mode": run["workflow_prompt_mode"],
                    "memory_mode": run["memory_mode"],
                    "memory_context_file": run["memory_context"].relative_path,
                    "memory_snippet_count": run["memory_context"].snippet_count,
                    "memory_injected_chars": run["memory_context"].injected_chars,
                    "validation_failures": ["skipped because an earlier stage failed"],
                    "last_message_preview": None,
                    "required_paths": run["required_paths"],
                    "required_non_empty_paths": run["required_non_empty_paths"],
                    "command": run["arg_line"],
                }
                write_text(run["metadata_file"], json_dump(skipped) + "\n")
                results.append(skipped)
            continue

        if execution_mode == "sequential":
            for run in stage_runs:
                process = _launch_worker(run)
                exit_code = process.wait()
                close_process_handles(process)
                result = _finalize_worker(run, exit_code)
                results.append(result)
                if not result["succeeded"]:
                    stage_failed = True
                    break
            continue

        processes: list[tuple[dict[str, Any], subprocess.Popen[str]]] = []
        for run in stage_runs:
            processes.append((run, _launch_worker(run)))
        for run, process in processes:
            exit_code = process.wait()
            close_process_handles(process)
            result = _finalize_worker(run, exit_code)
            results.append(result)
            if not result["succeeded"]:
                stage_failed = True

    requested_deliverables = get_string_list(get_optional_property(spec, "requested_deliverables"))
    manifest = {
        "launcher_version": LAUNCHER_VERSION,
        "spec_path": str(spec_path_resolved),
        "workspace_root": str(workspace_root),
        "output_dir": str(output_dir),
        "invocation_cwd": str(invocation_cwd),
        "execution_mode": execution_mode,
        "codex_executable": codex_executable,
        "shared_directive": {
            "requested_mode": shared_info.requested_mode,
            "effective_mode": shared_info.effective_mode,
            "source": shared_info.source,
            "char_count": shared_info.effective_char_count,
            "sha256": shared_info.sha256,
        },
        "persona_guide": {
            "requested_mode": persona_info.requested_mode,
            "effective_mode": persona_info.effective_mode,
            "source": persona_info.source,
            "char_count": persona_info.effective_char_count,
            "sha256": persona_info.sha256,
        },
        "workflow": {
            "enabled": workflow_info.enabled,
            "source": workflow_info.source,
            "prompt_mode": workflow_info.prompt_mode,
            "template_sha256": workflow_info.prompt_template_sha256,
            "template_chars": workflow_info.prompt_template_chars,
        },
        "hooks": hook_result or {"enabled": False},
        "requested_deliverables": requested_deliverables,
        "results": results,
        "memory": memory_metrics,
        "generated_at_utc": utc_timestamp(),
    }
    write_text(manifest_file, json_dump(manifest) + "\n")
    write_text(
        summary_file,
        _summary_text(
            workspace_root=workspace_root,
            execution_mode=execution_mode,
            shared_info=shared_info,
            persona_info=persona_info,
            workflow_info=workflow_info,
            hook_result=hook_result,
            manifest_path=manifest_file,
            results=results,
            requested_deliverables=requested_deliverables,
            memory_metrics=memory_metrics,
        ),
    )

    if any(not result["succeeded"] for result in results):
        overall_status = "failed"
    else:
        overall_status = "completed"
    return {
        "status": overall_status,
        "spec_path": str(spec_path_resolved),
        "workspace_root": str(workspace_root),
        "output_dir": str(output_dir),
        "manifest": str(manifest_file),
        "summary": str(summary_file),
        "results": results,
    }
    codex_executable = _resolve_executable(codex_executable, invocation_cwd)
