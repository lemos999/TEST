from __future__ import annotations

from pathlib import Path
from typing import Any

from .wsl_common import (
    get_bool,
    get_optional_property,
    get_string_list,
    json_dump,
    load_json,
    normalized_choice,
    render_workflow_template,
    resolve_abs,
    safe_segment,
    sha256_text,
    utc_timestamp,
    write_text,
)
from .wsl_team import launch_team


def _load_state(state_file: Path) -> dict[str, Any]:
    if not state_file.exists():
        return {"issues": {}}
    data = load_json(state_file)
    if not isinstance(data, dict):
        return {"issues": {}}
    data.setdefault("issues", {})
    return data


def _normalize_issue(raw_issue: dict[str, Any]) -> dict[str, Any]:
    identifier = (
        str(get_optional_property(raw_issue, "identifier") or "")
        or str(get_optional_property(raw_issue, "id") or "")
        or str(get_optional_property(raw_issue, "key") or "")
    ).strip()
    if not identifier:
        raise ValueError("Tracker issue is missing identifier/id/key.")
    title = (
        str(get_optional_property(raw_issue, "title") or "")
        or str(get_optional_property(raw_issue, "name") or "")
        or identifier
    ).strip()
    state = str(get_optional_property(raw_issue, "state") or get_optional_property(raw_issue, "status") or "Todo").strip()
    return {
        "id": str(get_optional_property(raw_issue, "id") or identifier),
        "identifier": identifier,
        "title": title,
        "description": str(get_optional_property(raw_issue, "description") or "").strip(),
        "state": state,
        "raw": raw_issue,
    }


def _render_value(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str) and ("{{" in value or "{%" in value):
        return render_workflow_template(value, context, strict=True)
    if isinstance(value, list):
        return [_render_value(item, context) for item in value]
    if isinstance(value, dict):
        return {key: _render_value(item, context) for key, item in value.items()}
    return value


def _build_issue_spec(
    queue_config: dict[str, Any],
    issue: dict[str, Any],
    workspace_path: Path,
    issue_output_root: Path,
    generated_spec_path: Path,
) -> dict[str, Any]:
    launcher = dict(get_optional_property(queue_config, "launcher") or {})
    hooks = dict(get_optional_property(queue_config, "hooks") or {})
    memory = get_optional_property(queue_config, "memory")
    context = {"issue": issue}
    agents_template = list(get_optional_property(launcher, "agents_template") or [])
    spec: dict[str, Any] = {
        "cwd": str(workspace_path),
        "output_dir": str(issue_output_root),
        "manifest_file": str(issue_output_root / "orchestration-manifest.json"),
        "summary_file": str(issue_output_root / "orchestration-summary.md"),
        "skip_git_repo_check": True,
        "execution_mode": str(get_optional_property(launcher, "execution_mode") or "sequential"),
        "write_prompt_files": get_bool(get_optional_property(launcher, "write_prompt_files"), True),
        "write_summary_file": get_bool(get_optional_property(launcher, "write_summary_file"), True),
        "shared_directive_mode": str(get_optional_property(launcher, "shared_directive_mode") or "hybrid"),
        "requested_deliverables": get_string_list(get_optional_property(launcher, "requested_deliverables")),
        "defaults": _render_value(dict(get_optional_property(launcher, "defaults") or {}), context),
        "agents": _render_value(agents_template, context),
    }
    if hooks:
        spec["hooks"] = _render_value(hooks, context)
    if memory:
        spec["memory"] = memory
    write_text(generated_spec_path, json_dump(spec) + "\n")
    return spec


def _load_tracker_issues(queue_config: dict[str, Any], config_dir: Path) -> list[dict[str, Any]]:
    tracker = dict(get_optional_property(queue_config, "tracker") or {})
    tracker_kind = normalized_choice(
        get_optional_property(tracker, "kind"),
        None,
        "local-json",
        ["local-json"],
        "tracker.kind",
    )
    if tracker_kind != "local-json":
        raise ValueError("Only tracker.kind=local-json is supported by the WSL-native runtime.")
    source_file = resolve_abs(str(get_optional_property(tracker, "source_file") or ""), config_dir, allow_missing=False)
    if source_file is None:
        raise ValueError("tracker.source_file is required.")
    issues = load_json(source_file)
    if not isinstance(issues, list):
        raise ValueError("tracker.source_file must contain a JSON array.")
    return [_normalize_issue(dict(issue)) for issue in issues]


def _queue_report_text(
    queue_config: dict[str, Any],
    state: dict[str, Any],
    poll_count: int,
    dispatch_count: int,
    completed_count: int,
    running_count: int,
) -> str:
    lines = [
        "# Queue Report",
        "",
        f"- generated_at_utc: {utc_timestamp()}",
        f"- tracker_kind: {get_optional_property(get_optional_property(queue_config, 'tracker') or {}, 'kind') or 'local-json'}",
        f"- poll_count: {poll_count}",
        f"- dispatch_count: {dispatch_count}",
        f"- completed_count: {completed_count}",
        f"- running_count: {running_count}",
        "",
        "## Issues",
        "",
    ]
    for issue_key in sorted((state.get("issues") or {}).keys()):
        record = state["issues"][issue_key]
        lines.append(
            f"- {issue_key}: status={record.get('status')}; dispatch_count={record.get('dispatch_count', 0)}; "
            f"last_state={record.get('last_state')}; last_exit_code={record.get('last_exit_code')}; "
            f"workspace_path={record.get('workspace_path')}"
        )
    return "\n".join(lines).strip() + "\n"


def run_queue(config_path: str, codex_executable: str = "codex") -> dict[str, Any]:
    invocation_cwd = Path.cwd()
    config_path_resolved = resolve_abs(config_path, invocation_cwd, allow_missing=False)
    if config_path_resolved is None:
        raise ValueError("ConfigPath is required.")
    config_dir = config_path_resolved.parent
    queue_config = load_json(config_path_resolved)
    if not isinstance(queue_config, dict):
        raise ValueError("Queue config JSON must be an object.")

    polling = dict(get_optional_property(queue_config, "polling") or {})
    poll_interval = max(int(get_optional_property(polling, "interval_seconds") or 1), 1)
    max_polls = int(get_optional_property(polling, "max_polls") or 1)
    drain_on_exit = get_bool(get_optional_property(polling, "drain_on_exit"), True)

    workspace_root = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "workspace") or {}, "root") or "./queue-workspaces"), config_dir, allow_missing=True)
    output_root = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "output") or {}, "root") or "./queue-output"), config_dir, allow_missing=True)
    assert workspace_root is not None and output_root is not None
    generated_specs_root = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "output") or {}, "generated_specs_root") or (output_root / "generated-specs")), config_dir, allow_missing=True)
    issue_runs_root = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "output") or {}, "issue_runs_root") or (output_root / "issue-runs")), config_dir, allow_missing=True)
    state_file = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "output") or {}, "state_file") or (output_root / "queue-state.json")), config_dir, allow_missing=True)
    report_file = resolve_abs(str(get_optional_property(get_optional_property(queue_config, "output") or {}, "report_file") or (output_root / "queue-report.md")), config_dir, allow_missing=True)
    assert generated_specs_root and issue_runs_root and state_file and report_file
    workspace_root.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)
    generated_specs_root.mkdir(parents=True, exist_ok=True)
    issue_runs_root.mkdir(parents=True, exist_ok=True)

    state = _load_state(state_file)
    dispatch_count = 0
    completed_count = 0
    running_count = 0
    processed_issues: list[dict[str, Any]] = []

    active_states = {item.lower() for item in get_string_list(get_optional_property(get_optional_property(queue_config, "tracker") or {}, "active_states"))}
    terminal_states = {item.lower() for item in get_string_list(get_optional_property(get_optional_property(queue_config, "tracker") or {}, "terminal_states"))}
    poll_count = 0

    while True:
        poll_count += 1
        issues = _load_tracker_issues(queue_config, config_dir)
        for issue in issues:
            state_key = issue["identifier"]
            normalized_state = issue["state"].lower()
            if terminal_states and normalized_state in terminal_states:
                continue
            if active_states and normalized_state not in active_states:
                continue

            issue_state = state.setdefault("issues", {}).setdefault(state_key, {})
            issue_fingerprint = sha256_text(json_dump(issue["raw"]))
            if issue_state.get("status") == "completed" and issue_state.get("last_success_fingerprint") == issue_fingerprint:
                continue

            workspace_path = workspace_root / safe_segment(issue["identifier"], "issue")
            workspace_path.mkdir(parents=True, exist_ok=True)
            issue_output_root = issue_runs_root / safe_segment(issue["identifier"], "issue")
            issue_output_root.mkdir(parents=True, exist_ok=True)
            generated_spec_path = generated_specs_root / f"{safe_segment(issue['identifier'], 'issue')}.json"

            issue_state["workspace_path"] = str(workspace_path)
            issue_state["status"] = "running"
            issue_state["last_started_at_utc"] = utc_timestamp()
            issue_state["dispatch_count"] = int(issue_state.get("dispatch_count", 0)) + 1
            issue_state["last_state"] = issue["state"]
            dispatch_count += 1
            running_count = 1

            _build_issue_spec(queue_config, issue, workspace_path, issue_output_root, generated_spec_path)
            team_result = launch_team(str(generated_spec_path), codex_executable=codex_executable)

            issue_state["spec_path"] = str(generated_spec_path)
            issue_state["last_finished_at_utc"] = utc_timestamp()
            issue_state["last_exit_code"] = 0 if team_result["status"] == "completed" else 1
            issue_state["status"] = "completed" if team_result["status"] == "completed" else "failed"
            issue_state["last_success_fingerprint"] = issue_fingerprint if team_result["status"] == "completed" else None
            issue_state["result"] = team_result
            processed_issues.append({"identifier": issue["identifier"], "status": issue_state["status"], "workspace_path": str(workspace_path), "spec_path": str(generated_spec_path)})
            completed_count += 1
            running_count = 0

            write_text(state_file, json_dump(state) + "\n")
            write_text(report_file, _queue_report_text(queue_config, state, poll_count, dispatch_count, completed_count, running_count))

        if max_polls > 0 and poll_count >= max_polls:
            break
        if not drain_on_exit:
            break
        if poll_interval > 0:
            import time

            time.sleep(poll_interval)

    write_text(state_file, json_dump(state) + "\n")
    write_text(report_file, _queue_report_text(queue_config, state, poll_count, dispatch_count, completed_count, running_count))
    return {
        "config_path": str(config_path_resolved),
        "state_file": str(state_file),
        "report_file": str(report_file),
        "poll_count": poll_count,
        "dispatch_count": dispatch_count,
        "completed_count": completed_count,
        "running_count": running_count,
        "workspace_root": str(workspace_root),
        "output_root": str(output_root),
        "tracker_kind": "local-json",
        "issues": state.get("issues", {}),
        "processed_issues": processed_issues,
    }
