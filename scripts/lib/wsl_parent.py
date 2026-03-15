from __future__ import annotations

from pathlib import Path
from typing import Any

from .wsl_common import (
    add_section,
    get_optional_property,
    get_string_list,
    json_dump,
    load_json,
    normalized_choice,
    read_text,
    resolve_abs,
    write_text,
    get_shared_directive_info,
)


def _task_brief_text(
    task: str,
    context: list[str],
    constraints: list[str],
    acceptance_criteria: list[str],
    requested_deliverables: list[str],
) -> str:
    lines = ["# Task Brief", "", "## Task", "", task]
    add_section(lines, "## Context", context)
    add_section(lines, "## Constraints", constraints)
    add_section(lines, "## Acceptance Criteria", acceptance_criteria)
    add_section(lines, "## Requested Deliverables", requested_deliverables)
    return "\n".join(lines).strip() + "\n"


def _active_context_text(task: str, shared: Any, requested_deliverables: list[str], first_phase_name: str) -> str:
    lines = [
        "# Active Context",
        "",
        "## Shared Contract",
        "",
        shared.text or "Shared directive injection is disabled for this run.",
        "",
        "## Task",
        "",
        task,
    ]
    add_section(lines, "## Deliverables", requested_deliverables)
    lines.extend(
        [
            "",
            "## Session Rules",
            "",
            "- Execute the workflow inside the current parent session only.",
            "- Use the current phase file and session-summary.md as the only durable handoff surfaces.",
            "- Avoid replaying full chat history, full AGENTS text, and full logs.",
            "- Read only the files listed for the current phase before broadening scope.",
            "- Keep parent-facing summaries compact and delta-oriented.",
            "",
            "## Current Phase",
            "",
            first_phase_name,
        ]
    )
    return "\n".join(lines).strip() + "\n"


def _checkpoint_template_text(first_phase_name: str) -> str:
    lines = [
        "# Session Summary",
        "",
        "## Current Status",
        "",
        f"- Current phase: {first_phase_name}",
        "- Status: not started",
        "",
        "## Touched Files",
        "",
        "- None yet.",
        "",
        "## Commands Run",
        "",
        "- None yet.",
        "",
        "## Risks Or Failures",
        "",
        "- None yet.",
        "",
        "## Next Step",
        "",
        f"- Start phase: {first_phase_name}",
    ]
    return "\n".join(lines) + "\n"


def _phase_checklist_text(resolved_phases: list[dict[str, Any]]) -> str:
    lines = ["# Phase Checklist", ""]
    for phase in resolved_phases:
        lines.append(f"- [ ] {phase['display_name']} [{phase['mode']}]")
    return "\n".join(lines) + "\n"


def _phase_prompt_text(phase: dict[str, Any], index: int, total_count: int, shared: Any) -> str:
    lines = [
        f"# Phase {index} of {total_count}: {phase['display_name']}",
        "",
        f"- role: {phase['role']}",
        f"- mode: {phase['mode']}",
        f"- reasoning_effort: {phase['reasoning_effort']}",
        f"- response_style: {phase['response_style']}",
        f"- max_response_lines: {phase['max_response_lines']}",
    ]
    if shared.text:
        lines.extend(["", "## Shared Contract", "", shared.text])
    task_text = phase.get("task") or phase["goal"]
    lines.extend(["", "## Goal", "", task_text])
    if phase.get("mission"):
        lines.extend(["", "## Mission", "", phase["mission"]])
    add_section(lines, "## Read First", phase["read_first"])
    add_section(lines, "## Focus Paths", phase["focus_paths"])
    add_section(lines, "## Writable Scope", phase["writable_scope"])
    add_section(lines, "## Outputs", phase["outputs"])
    add_section(lines, "## Success Criteria", phase["success_criteria"])
    add_section(lines, "## Validation", phase["validation"])
    add_section(lines, "## Stop When", phase["stop_when"])
    lines.extend(
        [
            "",
            "## Token Discipline",
            "",
            "- Use only the files needed for this phase.",
            "- Update session-summary.md with deltas instead of retelling history.",
            "- Do not paste full logs, full diffs, or unchanged file contents.",
            "- If you need more context, add it to session-summary.md first and then continue.",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def build_parent_session_scaffold(spec_path: str) -> dict[str, Any]:
    invocation_cwd = Path.cwd()
    spec_path_resolved = resolve_abs(spec_path, invocation_cwd, allow_missing=False)
    if spec_path_resolved is None:
        raise ValueError("SpecPath is required.")
    spec_dir = spec_path_resolved.parent
    spec = load_json(spec_path_resolved)
    if not isinstance(spec, dict):
        raise ValueError("Spec JSON must be an object.")
    task = str(get_optional_property(spec, "task") or "").strip()
    if not task:
        raise ValueError("Spec must define a non-empty 'task'.")
    phases = list(get_optional_property(spec, "phases") or [])
    if not phases:
        raise ValueError("Spec must define at least one phase.")

    cwd_resolution = normalized_choice(
        get_optional_property(spec, "cwd_resolution"),
        None,
        "invocation",
        ["invocation", "spec"],
        "cwd_resolution",
    )
    cwd_base = spec_dir if cwd_resolution == "spec" else invocation_cwd
    workspace_root = resolve_abs(str(get_optional_property(spec, "cwd")), cwd_base, allow_missing=False)
    if workspace_root is None:
        raise ValueError("Spec must define 'cwd'.")

    output_dir = resolve_abs(str(get_optional_property(spec, "output_dir") or "parent-session-runs"), workspace_root, allow_missing=True)
    task_brief_file = resolve_abs(str(get_optional_property(spec, "task_brief_file") or (output_dir / "task-brief.md")), workspace_root, allow_missing=True)
    active_context_file = resolve_abs(str(get_optional_property(spec, "active_context_file") or (output_dir / "active-context.md")), workspace_root, allow_missing=True)
    checkpoint_file = resolve_abs(str(get_optional_property(spec, "checkpoint_file") or (output_dir / "session-summary.md")), workspace_root, allow_missing=True)
    phase_checklist_file = resolve_abs(str(get_optional_property(spec, "phase_checklist_file") or (output_dir / "phase-checklist.md")), workspace_root, allow_missing=True)
    manifest_file = resolve_abs(str(get_optional_property(spec, "manifest_file") or (output_dir / "parent-session-manifest.json")), workspace_root, allow_missing=True)
    phase_directory = resolve_abs(str(get_optional_property(spec, "phase_directory") or (output_dir / "phases")), workspace_root, allow_missing=True)

    output_dir.mkdir(parents=True, exist_ok=True)
    phase_directory.mkdir(parents=True, exist_ok=True)

    shared = get_shared_directive_info(spec, workspace_root, spec_dir)
    defaults = get_optional_property(spec, "defaults") or {}
    resolved_phases: list[dict[str, Any]] = []

    for index, phase in enumerate(phases, start=1):
        if not isinstance(phase, dict):
            raise ValueError(f"Phase at index {index - 1} must be an object.")
        name = str(get_optional_property(phase, "name") or "").strip()
        if not name:
            raise ValueError("Each phase must define a non-empty 'name'.")
        goal = str(get_optional_property(phase, "goal") or "").strip()
        phase_task = str(get_optional_property(phase, "task") or "").strip()
        if not goal and not phase_task:
            raise ValueError(f"Phase '{name}' must define either 'goal' or 'task'.")
        default_mode = "write" if name.lower() in {"implement", "fix"} else "read-only"
        mode = normalized_choice(get_optional_property(phase, "mode"), get_optional_property(defaults, "mode"), default_mode, ["read-only", "write"], "phase.mode")
        display_name = f"{index:02d}-{name}"
        phase_file = phase_directory / f"{display_name}.md"
        resolved = {
            "name": name,
            "display_name": display_name,
            "role": str(get_optional_property(phase, "role") or "operator"),
            "mission": str(get_optional_property(phase, "mission") or "").strip(),
            "mode": mode,
            "goal": goal,
            "task": phase_task,
            "read_first": get_string_list(get_optional_property(phase, "read_first")),
            "focus_paths": get_string_list(get_optional_property(phase, "focus_paths")),
            "writable_scope": get_string_list(get_optional_property(phase, "writable_scope")),
            "outputs": get_string_list(get_optional_property(phase, "outputs")),
            "validation": get_string_list(get_optional_property(phase, "validation")),
            "success_criteria": get_string_list(get_optional_property(phase, "success_criteria")),
            "stop_when": get_string_list(get_optional_property(phase, "stop_when")),
            "reasoning_effort": str(get_optional_property(phase, "reasoning_effort") or get_optional_property(defaults, "reasoning_effort") or "low"),
            "response_style": str(get_optional_property(phase, "response_style") or get_optional_property(defaults, "response_style") or "compact"),
            "max_response_lines": int(get_optional_property(phase, "max_response_lines") or get_optional_property(defaults, "max_response_lines") or 6),
            "phase_file": str(phase_file),
        }
        write_text(phase_file, _phase_prompt_text(resolved, index, len(phases), shared))
        resolved_phases.append(resolved)

    context = get_string_list(get_optional_property(spec, "context"))
    constraints = get_string_list(get_optional_property(spec, "constraints"))
    acceptance = get_string_list(get_optional_property(spec, "acceptance_criteria"))
    deliverables = get_string_list(get_optional_property(spec, "requested_deliverables"))

    write_text(task_brief_file, _task_brief_text(task, context, constraints, acceptance, deliverables))
    write_text(active_context_file, _active_context_text(task, shared, deliverables, resolved_phases[0]["display_name"]))
    write_text(checkpoint_file, _checkpoint_template_text(resolved_phases[0]["display_name"]))
    write_text(phase_checklist_file, _phase_checklist_text(resolved_phases))

    manifest = {
        "spec_path": str(spec_path_resolved),
        "workspace_root": str(workspace_root),
        "invocation_cwd": str(invocation_cwd),
        "cwd_requested": str(get_optional_property(spec, "cwd")),
        "cwd_resolution_mode": cwd_resolution,
        "output_dir": str(output_dir),
        "task_brief_file": str(task_brief_file),
        "active_context_file": str(active_context_file),
        "checkpoint_file": str(checkpoint_file),
        "phase_checklist_file": str(phase_checklist_file),
        "phase_directory": str(phase_directory),
        "shared_directive_mode": shared.effective_mode,
        "shared_directive_source": shared.source,
        "shared_directive_chars": {
            "original": shared.original_char_count,
            "effective": shared.effective_char_count,
        },
        "requested_deliverables": deliverables,
        "task": task,
        "phase_count": len(resolved_phases),
        "read_only_phase_count": sum(1 for phase in resolved_phases if phase["mode"] == "read-only"),
        "writable_phase_count": sum(1 for phase in resolved_phases if phase["mode"] == "write"),
        "phases": [
            {
                "name": phase["name"],
                "display_name": phase["display_name"],
                "role": phase["role"],
                "mode": phase["mode"],
                "reasoning_effort": phase["reasoning_effort"],
                "response_style": phase["response_style"],
                "max_response_lines": phase["max_response_lines"],
                "phase_file": phase["phase_file"],
            }
            for phase in resolved_phases
        ],
        "generated_files": [
            str(task_brief_file),
            str(active_context_file),
            str(checkpoint_file),
            str(phase_checklist_file),
            str(manifest_file),
            *[phase["phase_file"] for phase in resolved_phases],
        ],
    }
    write_text(manifest_file, json_dump(manifest) + "\n")

    return {
        "workspace_root": str(workspace_root),
        "output_dir": str(output_dir),
        "task_brief_file": str(task_brief_file),
        "active_context_file": str(active_context_file),
        "checkpoint_file": str(checkpoint_file),
        "phase_checklist_file": str(phase_checklist_file),
        "manifest_file": str(manifest_file),
        "phase_files": [phase["phase_file"] for phase in resolved_phases],
    }
