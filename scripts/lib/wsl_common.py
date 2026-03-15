#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import textwrap
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


LAUNCHER_VERSION = "2026-03-14-wsl-native-v1"
FALLBACK_DIRECTIVE = (
    "You are a principal engineer, reviewer, and production architect optimizing "
    "for long-term code health. Infer the real objective and operating envelope: "
    "runtime, interfaces, invariants, model, trust boundaries, failure, "
    "concurrency, performance, and rollback. Solve with the smallest complete "
    "design, not decorative abstraction. Prefer clear naming, explicit flow, "
    "narrow surfaces, cohesive modules, visible state, validated boundaries, safe "
    "defaults, precise errors, and predictable behavior under retries, timeouts, "
    "malformed input, partial failure, and load. Follow local conventions, "
    "idiomatic tooling, standard library first, proven dependencies next; preserve "
    "behavior in refactors and separate cleanup from behavior change. Build in "
    "least privilege, secret-safe handling, logs, metrics, traces, health signals, "
    "and graceful failure. Test observable behavior, edge cases, regressions, and "
    "critical contracts. Stay within assigned scope, do not modify unrelated files, "
    "state the smallest safe assumption when needed, and finish with concise "
    "verification."
)
COMPACT_DIRECTIVE = (
    "Follow workspace rules, keep scope narrow, prefer explicit validation, and "
    "leave compact checkpoint updates."
)
PERSONA_DYNAMIC = {
    "implementer": "Act as a focused implementer. Prefer the smallest safe change and verify it from the real files.",
    "reviewer": "Act as a skeptical read-only reviewer. Look for regressions, scope drift, and missing validation.",
    "validator": "Act as a read-only validator. Prove the requested behavior with narrow checks.",
    "fixer": "Act as a bounded fixer. Repair only the verified issue and re-validate the result.",
    "planner": "Act as a planner. Choose the smallest safe execution path and keep instructions concrete.",
    "custom": "Act as a bounded specialist. Stay within the declared scope and return compact findings.",
}
TOKEN_RE = re.compile(r"(?s)(\{\{\s*([^}]+?)\s*\}\}|\{%\s*(if\s+(.+?)|else|endif)\s*%\})")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_timestamp() -> str:
    return utc_now().isoformat().replace("+00:00", "Z")


def normalize_path_input(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    return text


def resolve_abs(path_value: str | None, base_dir: Path, allow_missing: bool = False) -> Path | None:
    normalized = normalize_path_input(path_value)
    if not normalized:
        return None
    candidate = Path(normalized).expanduser()
    candidate = (base_dir / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    if not allow_missing and not candidate.exists():
        raise FileNotFoundError(f"Path does not exist: {candidate}")
    return candidate


def get_optional_property(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def get_bool(primary: Any, fallback: Any = False) -> bool:
    return bool(primary) if primary is not None else bool(fallback)


def get_string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if item is not None]


def unique_string_list(value: Any) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in get_string_list(value):
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def normalized_choice(primary: Any, fallback: Any, default: str, allowed: Iterable[str], field_name: str) -> str:
    candidate = str(primary if primary is not None else fallback if fallback is not None else default).strip()
    if not candidate:
        candidate = default
    normalized = candidate.lower()
    allowed_set = set(allowed)
    if normalized not in allowed_set:
        raise ValueError(f"Unsupported value '{candidate}' for '{field_name}'. Allowed values: {', '.join(sorted(allowed_set))}")
    return normalized


def sha256_text(text: str | None) -> str | None:
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text is not None else None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_segment(value: str | None, default: str = "item") -> str:
    if not value:
        return default
    safe = re.sub(r"[^\w.\-]+", "-", value, flags=re.UNICODE).strip(".-")
    return safe or default


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def read_text(path: Path | None) -> str:
    if path is None or not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def preview_text(text: str, limit: int = 400) -> str | None:
    compact = re.sub(r"\s+", " ", text).strip()
    if not compact:
        return None
    return compact if len(compact) <= limit else compact[: limit - 3] + "..."


def add_section(lines: list[str], title: str, items: Iterable[str]) -> None:
    values = [str(item) for item in items if item and str(item).strip()]
    if not values:
        return
    lines.append("")
    lines.append(title)
    lines.extend(f"- {item}" for item in values)


def json_dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


def load_json(path: Path) -> Any:
    return json.loads(read_text(path))


def split_workflow_document(raw: str) -> tuple[str | None, str]:
    match = re.match(r"^---\r?\n(?P<front>.*?)\r?\n---\r?\n?(?P<body>[\s\S]*)$", raw, flags=re.MULTILINE)
    if not match:
        return None, raw
    return match.group("front"), match.group("body")


def template_value(context: dict[str, Any], dotted_path: str) -> Any:
    current: Any = context
    for segment in dotted_path.split("."):
        if isinstance(current, dict) and segment in current:
            current = current[segment]
            continue
        return None
    return current


def template_truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (list, tuple, dict, set)):
        return len(value) > 0
    if isinstance(value, str):
        return bool(value.strip())
    return bool(value)


def stringify_template_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def render_workflow_template(template: str, context: dict[str, Any], strict: bool) -> str:
    pieces: list[str] = []
    cursor = 0
    condition_stack: list[bool] = []
    active_stack: list[bool] = [True]
    for match in TOKEN_RE.finditer(template):
        if active_stack[-1]:
            pieces.append(template[cursor : match.start()])
        cursor = match.end()
        variable_name = match.group(2)
        directive = match.group(3)
        condition_name = match.group(4)
        if variable_name:
            if not active_stack[-1]:
                continue
            value = template_value(context, variable_name.strip())
            if value is None:
                if strict:
                    raise ValueError(f"Missing workflow template variable: {variable_name.strip()}")
                continue
            pieces.append(stringify_template_value(value))
            continue
        directive_text = (directive or "").strip()
        if directive_text.startswith("if "):
            truthy = template_truthy(template_value(context, (condition_name or "").strip()))
            condition_stack.append(truthy)
            active_stack.append(active_stack[-1] and truthy)
        elif directive_text == "else":
            if not condition_stack:
                raise ValueError("Unexpected {% else %} without a matching {% if %}.")
            parent_active = active_stack[-2] if len(active_stack) > 1 else True
            active_stack[-1] = parent_active and not condition_stack[-1]
        elif directive_text == "endif":
            if not condition_stack:
                raise ValueError("Unexpected {% endif %} without a matching {% if %}.")
            condition_stack.pop()
            active_stack.pop()
    if active_stack[-1]:
        pieces.append(template[cursor:])
    if condition_stack:
        raise ValueError("Unclosed {% if %} in workflow template.")
    return "".join(pieces).strip()


def directory_is_empty(path: Path) -> bool:
    return not any(path.iterdir())


def path_has_content(path: Path) -> bool:
    if not path.exists():
        return False
    if path.is_dir():
        return any(path.iterdir())
    return path.stat().st_size > 0


def compact_directive_text(source_text: str | None, source: str | None) -> str:
    lines = [COMPACT_DIRECTIVE]
    if source_text and source:
        leaf = Path(source).name
        if leaf == "AGENTS.md":
            lines.append("Inspect AGENTS.md only if local rules or workflow boundaries are unclear.")
        else:
            lines.append(f"Inspect {leaf} only if local rules or workflow boundaries are unclear.")
    return "\n".join(lines)


def directive_reference_text(source: str | None) -> str:
    if not source or Path(source).name == "AGENTS.md":
        return "Read and follow AGENTS.md in the working directory. Do not restate it."
    return f"Read and follow the shared directive file before editing: {source}"


def quote_arg(value: str) -> str:
    if value == "":
        return '""'
    if re.search(r'[\s"]', value):
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def join_arg_line(items: list[str]) -> str:
    return " ".join(quote_arg(item) for item in items)


@dataclass
class SharedDirectiveInfo:
    source: str
    requested_mode: str
    effective_mode: str
    text: str | None
    sha256: str | None
    char_count: int
    original_char_count: int
    effective_char_count: int
    hybrid_policy: str | None = None


@dataclass
class PersonaGuideInfo:
    source: str
    requested_mode: str
    effective_mode: str
    text: str | None
    sha256: str | None
    char_count: int
    original_char_count: int
    effective_char_count: int


@dataclass
class WorkflowInfo:
    enabled: bool
    source: str | None
    prompt_mode: str
    strict_render: bool
    auto_detected: bool
    front_matter_text: str | None
    prompt_template_text: str | None
    prompt_template_sha256: str | None
    prompt_template_chars: int
    context: dict[str, Any]


@dataclass
class HookShellInfo:
    name: str
    argv_prefix: list[str]


@dataclass
class HookInfo:
    enabled: bool
    command: str | None
    shell: HookShellInfo | None
    sentinel_paths: list[Path]
    if_workspace_empty: bool
    stdout: Path | None
    stderr: Path | None


@dataclass
class MemoryConfig:
    configured: bool
    enabled: bool
    active: bool
    mode: str
    root: Path | None


@dataclass
class MemoryContextInfo:
    enabled: bool
    exists: bool
    mode: str
    path: Path | None
    relative_path: str | None
    snippet_count: int
    injected_chars: int
    hit_paths: list[str]


def get_default_persona_path(repo_root: Path) -> Path:
    return repo_root / "skills" / "codex-subagent-orchestrator" / "references" / "subagent-persona-guide.md"


def get_shared_directive_info(spec: dict[str, Any], workspace_root: Path, spec_dir: Path) -> SharedDirectiveInfo:
    requested_mode = normalized_choice(get_optional_property(spec, "shared_directive_mode"), None, "hybrid", ["full", "compact", "reference", "hybrid", "disabled"], "shared_directive_mode")
    if requested_mode == "disabled" or get_optional_property(spec, "inject_shared_directive") is False:
        return SharedDirectiveInfo("disabled", requested_mode, "disabled", None, None, 0, 0, 0)
    source = None
    raw_text = None
    inline = get_optional_property(spec, "shared_directive_text")
    if inline:
        raw_text = str(inline).strip()
        source = "spec.shared_directive_text"
    if raw_text is None and get_optional_property(spec, "shared_directive_file"):
        path = resolve_abs(str(get_optional_property(spec, "shared_directive_file")), spec_dir, allow_missing=False)
        raw_text = read_text(path).strip() if path else None
        source = str(path) if path else None
    if raw_text is None and (workspace_root / "AGENTS.md").exists():
        raw_text = read_text(workspace_root / "AGENTS.md").strip()
        source = str(workspace_root / "AGENTS.md")
    if raw_text is None:
        raw_text = FALLBACK_DIRECTIVE
        source = "launcher fallback directive"
    effective_mode = requested_mode
    hybrid_policy = None
    if requested_mode == "full":
        text = raw_text
    elif requested_mode == "compact":
        text = compact_directive_text(raw_text, source)
    elif requested_mode == "reference":
        if source == "spec.shared_directive_text":
            effective_mode = "compact"
            text = compact_directive_text(raw_text, source)
        else:
            text = directive_reference_text(source)
    else:
        text = raw_text
        hybrid_policy = "implementer/fixer=full; reviewer/validator/planner/read-only custom=compact"
    return SharedDirectiveInfo(source or "disabled", requested_mode, effective_mode, text, sha256_text(text), len(text or ""), len(raw_text), len(text or ""), hybrid_policy)


def worker_shared_directive(shared: SharedDirectiveInfo, worker_kind: str, is_read_only: bool) -> SharedDirectiveInfo:
    if shared.requested_mode != "hybrid":
        return shared
    if worker_kind in {"implementer", "fixer"}:
        if shared.source and Path(shared.source).exists():
            text = read_text(Path(shared.source)).strip()
        else:
            text = shared.text or FALLBACK_DIRECTIVE
        return SharedDirectiveInfo(shared.source, shared.requested_mode, "full", text, sha256_text(text), len(text), shared.original_char_count, len(text))
    text = compact_directive_text(shared.text or "", shared.source)
    return SharedDirectiveInfo(shared.source, shared.requested_mode, "compact", text, sha256_text(text), len(text), shared.original_char_count, len(text))


def get_persona_guide_info(spec: dict[str, Any], workspace_root: Path, spec_dir: Path, repo_root: Path) -> PersonaGuideInfo:
    requested_mode = normalized_choice(get_optional_property(spec, "persona_guide_mode"), None, "dynamic", ["dynamic", "compact", "reference", "disabled"], "persona_guide_mode")
    if requested_mode == "disabled":
        return PersonaGuideInfo("disabled", requested_mode, "disabled", None, None, 0, 0, 0)
    source = None
    raw_text = None
    inline = get_optional_property(spec, "persona_guide_text")
    if inline:
        raw_text = str(inline).strip()
        source = "spec.persona_guide_text"
    if raw_text is None and get_optional_property(spec, "persona_guide_file"):
        path = resolve_abs(str(get_optional_property(spec, "persona_guide_file")), spec_dir, allow_missing=False)
        raw_text = read_text(path).strip() if path else None
        source = str(path) if path else None
    if raw_text is None:
        default_path = get_default_persona_path(repo_root)
        if default_path.exists():
            raw_text = read_text(default_path).strip()
            source = str(default_path)
    if raw_text is None:
        return PersonaGuideInfo("disabled", "disabled", "disabled", None, None, 0, 0, 0)
    if requested_mode == "reference":
        text = f"Read the persona guide before acting: {source}"
        effective_mode = "reference"
    elif requested_mode == "compact":
        text = raw_text
        effective_mode = "compact"
    else:
        text = None
        effective_mode = "dynamic"
    return PersonaGuideInfo(source or "disabled", requested_mode, effective_mode, text, sha256_text(text), len(text or ""), len(raw_text), len(text or ""))


def worker_persona_guide(persona: PersonaGuideInfo, worker_kind: str, is_read_only: bool) -> PersonaGuideInfo:
    if persona.effective_mode != "dynamic":
        return persona
    text = PERSONA_DYNAMIC["reviewer"] if is_read_only and worker_kind not in {"reviewer", "validator"} else PERSONA_DYNAMIC.get(worker_kind, PERSONA_DYNAMIC["custom"])
    return PersonaGuideInfo(persona.source, persona.requested_mode, "dynamic", text, sha256_text(text), len(text), persona.original_char_count, len(text))


def get_workflow_info(spec: dict[str, Any], workspace_root: Path, spec_dir: Path) -> WorkflowInfo:
    prompt_mode = normalized_choice(get_optional_property(spec, "workflow_prompt_mode"), None, "disabled", ["prepend", "replace", "disabled"], "workflow_prompt_mode")
    auto_detect = get_bool(get_optional_property(spec, "workflow_auto_detect"), True)
    strict_render = get_bool(get_optional_property(spec, "workflow_render_strict"), True)
    context = dict(get_optional_property(spec, "workflow_context") or {})
    source = None
    auto_detected = False
    if get_optional_property(spec, "workflow_file"):
        source = resolve_abs(str(get_optional_property(spec, "workflow_file")), spec_dir, allow_missing=False)
    elif auto_detect:
        for candidate in (workspace_root / "WORKFLOW.md", spec_dir / "WORKFLOW.md"):
            if candidate.exists():
                source = candidate
                auto_detected = True
                break
    if prompt_mode == "disabled" or source is None:
        return WorkflowInfo(False, None, "disabled", strict_render, auto_detected, None, None, None, 0, context)
    raw = read_text(source)
    front, body = split_workflow_document(raw)
    template = body.strip()
    return WorkflowInfo(True, str(source), prompt_mode, strict_render, auto_detected, front, template, sha256_text(template), len(template), context)


def worker_workflow_render_info(workflow: WorkflowInfo, agent: dict[str, Any], worker_name: str, worker_kind: str, stage: int, worker_cwd: Path, workspace_root: Path) -> dict[str, Any]:
    if not workflow.enabled or not workflow.prompt_template_text:
        return {"enabled": False, "text": None, "mode": "disabled", "context": {}}
    context = dict(workflow.context)
    context.update(get_optional_property(agent, "workflow_context") or {})
    context["agent"] = {"name": worker_name, "kind": worker_kind, "stage": stage, "cwd": str(worker_cwd)}
    context["run"] = {
        "worker_name": worker_name,
        "worker_kind": worker_kind,
        "stage": stage,
        "worker_cwd": str(worker_cwd),
        "workspace_root": str(workspace_root),
    }
    mode = normalized_choice(get_optional_property(agent, "workflow_prompt_mode"), workflow.prompt_mode, workflow.prompt_mode, ["prepend", "replace", "disabled"], "workflow_prompt_mode")
    if mode == "disabled":
        return {"enabled": False, "text": None, "mode": "disabled", "context": context}
    return {"enabled": True, "text": render_workflow_template(workflow.prompt_template_text, context, workflow.strict_render), "mode": mode, "context": context}


def resolve_hook_shell(name: str | None) -> HookShellInfo:
    shell = (normalize_path_input(name) or "bash").lower()
    if shell == "bash":
        return HookShellInfo(shell, ["bash", "-lc"])
    if shell == "sh":
        return HookShellInfo(shell, ["sh", "-c"])
    return HookShellInfo(shell, [shell])


def get_after_create_hook_info(spec: dict[str, Any], workspace_root: Path, output_dir: Path) -> HookInfo:
    hooks = get_optional_property(spec, "hooks")
    if not hooks or not get_optional_property(hooks, "after_create"):
        return HookInfo(False, None, None, [], False, None, None)
    shell = resolve_hook_shell(get_optional_property(hooks, "after_create_shell"))
    sentinels = [resolve_abs(item, workspace_root, allow_missing=True) for item in unique_string_list(get_optional_property(hooks, "after_create_sentinel_paths"))]
    sentinels = [item for item in sentinels if item is not None]
    if_empty = get_optional_property(hooks, "after_create_if_workspace_empty")
    return HookInfo(
        enabled=True,
        command=str(get_optional_property(hooks, "after_create")),
        shell=shell,
        sentinel_paths=sentinels,
        if_workspace_empty=bool(if_empty) if if_empty is not None else len(sentinels) == 0,
        stdout=resolve_abs(get_optional_property(hooks, "after_create_stdout_file"), workspace_root, allow_missing=True) or (output_dir / "workspace-bootstrap.stdout.log"),
        stderr=resolve_abs(get_optional_property(hooks, "after_create_stderr_file"), workspace_root, allow_missing=True) or (output_dir / "workspace-bootstrap.stderr.log"),
    )


def get_memory_config(spec: dict[str, Any], workspace_root: Path) -> MemoryConfig:
    memory = get_optional_property(spec, "memory")
    if not memory:
        return MemoryConfig(False, False, False, "off", None)
    enabled = get_bool(get_optional_property(memory, "enabled"), False)
    root = resolve_abs(get_optional_property(memory, "root"), workspace_root, allow_missing=True) or (workspace_root / ".codex-memory")
    mode = str(get_optional_property(memory, "mode") or "hybrid").lower()
    return MemoryConfig(True, enabled, enabled, mode, root)


def initialize_memory_store(memory: MemoryConfig) -> dict[str, Any]:
    metrics = {
        "configured": memory.configured,
        "enabled": memory.enabled,
        "active": memory.active,
        "mode": memory.mode,
        "relative_root": str(memory.root) if memory.root else None,
        "runtime_files_written": 0,
        "inbox_entries_written": 0,
        "daily_entries_written": 0,
        "optimize_ran": False,
        "promoted_entries": 0,
        "pruned_entries": 0,
        "index_chunk_count": 0,
    }
    if not memory.active or memory.root is None:
        return metrics
    for subdir in ("core", "daily", "inbox", "runtime/worker-memory", "index"):
        (memory.root / subdir).mkdir(parents=True, exist_ok=True)
    return metrics


def worker_memory_mode(agent: dict[str, Any], worker_kind: str, is_read_only: bool, memory: MemoryConfig) -> str:
    if not memory.active:
        return "off"
    explicit = get_optional_property(agent, "memory_mode")
    if explicit:
        return str(explicit).lower()
    if memory.mode == "hybrid":
        return "core" if is_read_only or worker_kind in {"reviewer", "validator"} else "retrieval"
    return memory.mode


def write_worker_memory_context_file(memory: MemoryConfig, worker_name: str, mode: str) -> MemoryContextInfo:
    if not memory.active or memory.root is None or mode == "off":
        return MemoryContextInfo(False, False, "off", None, None, 0, 0, [])
    runtime_path = memory.root / "runtime" / "worker-memory" / f"{safe_segment(worker_name)}.md"
    content = textwrap.dedent(
        f"""\
        # Worker Memory Context

        - mode: {mode}
        - status: no stored snippets selected by the WSL-native runtime
        """
    ).strip()
    write_text(runtime_path, content + "\n")
    relative = runtime_path.relative_to(memory.root.parent).as_posix() if memory.root.parent in runtime_path.parents else runtime_path.name
    return MemoryContextInfo(True, True, mode, runtime_path, relative, 0, len(content), [])


def worker_kind(agent: dict[str, Any]) -> str:
    explicit = str(get_optional_property(agent, "kind") or "").strip().lower()
    if explicit:
        if explicit not in {"implementer", "reviewer", "validator", "fixer", "planner", "custom"}:
            raise ValueError(f"Unsupported worker kind '{explicit}'.")
        return explicit
    sandbox = str(get_optional_property(agent, "sandbox") or "").lower()
    return "reviewer" if "read-only" in sandbox else "implementer"


def is_read_only_sandbox(sandbox: str | None) -> bool:
    return bool(sandbox) and "read-only" in str(sandbox).lower()


def agent_stage(agent: dict[str, Any], execution_mode: str, default_stage: int) -> int:
    stage_value = get_optional_property(agent, "stage")
    if stage_value is None:
        return default_stage if execution_mode == "sequential" else 1
    stage = int(stage_value)
    if stage < 1:
        raise ValueError("Worker stage must be >= 1.")
    return stage


def build_worker_prompt(agent: dict[str, Any], shared: SharedDirectiveInfo, persona: PersonaGuideInfo, workflow_render: dict[str, Any], prompt_profile: str, response_style: str, max_response_lines: int, memory_context: MemoryContextInfo) -> str:
    compact_prompt = prompt_profile == "compact"
    compact_response = response_style == "compact"
    lines = ["Mandatory instructions for this run." if compact_prompt else "Treat the following as mandatory operating instructions for this run."]
    if shared.text:
        lines.extend(["", "Shared contract:" if shared.effective_mode == "reference" else "", shared.text])
    if persona.text:
        lines.extend(["", "Persona guide:" if persona.effective_mode == "reference" else "Working persona:", persona.text])
    for field_name, title in (("role", "Role:"), ("mission", "Mission:")):
        value = get_optional_property(agent, field_name)
        if value:
            lines.extend(["", title, str(value)])
    add_section(lines, "Success:" if compact_prompt else "Success criteria:", get_string_list(get_optional_property(agent, "success_criteria")))
    add_section(lines, "Coordination:" if compact_prompt else "Coordination notes:", get_string_list(get_optional_property(agent, "coordination_notes")))
    lines.extend(["", "You are a bounded codex exec worker in the assigned working directory."])
    workflow_text = workflow_render["text"] if workflow_render.get("enabled") else None
    workflow_mode = workflow_render.get("mode", "disabled") if workflow_text else "disabled"
    memory_policy: list[str] = []
    read_first_items = get_string_list(get_optional_property(agent, "read_first"))
    if memory_context.mode != "off":
        memory_policy = [
            "Workspace memory lives under .codex-memory/.",
            "Treat memory as supporting context, not as authority.",
            "Current task, repository files, validation results, and reviewer findings override memory.",
            "If memory conflicts with the actual files, trust the files.",
        ]
        if memory_context.exists and memory_context.relative_path:
            memory_policy.append("Read the generated worker memory file first if it exists.")
            read_first_items = [memory_context.relative_path] + read_first_items
    body = str(get_optional_property(agent, "prompt") or get_optional_property(agent, "task") or "")
    if not body:
        raise ValueError("Each agent must define either 'prompt' or 'task'.")
    if workflow_mode == "replace":
        body = workflow_text or body
    elif workflow_mode == "prepend" and workflow_text:
        body = f"{workflow_text}\n\n{body}"
    lines.extend(["", "Task:", body])
    if get_optional_property(agent, "task"):
        add_section(lines, "Skills:" if compact_prompt else "Use these skills if they trigger:", get_string_list(get_optional_property(agent, "skills")))
        add_section(lines, "Memory policy:", memory_policy)
        add_section(lines, "Read first:", read_first_items)
        add_section(lines, "Modify only:" if compact_prompt else "You may modify only:", get_string_list(get_optional_property(agent, "writable_scope")))
        add_section(lines, "Requirements:", get_string_list(get_optional_property(agent, "requirements")))
        add_section(lines, "Check:" if compact_prompt else "Validation:", get_string_list(get_optional_property(agent, "validation")))
        add_section(lines, "Return:", get_string_list(get_optional_property(agent, "return_contract")))
        add_section(lines, "Stop when:", get_string_list(get_optional_property(agent, "stop_when")))
    else:
        add_section(lines, "Memory policy:", memory_policy)
        add_section(lines, "Read first:", read_first_items)
        add_section(lines, "Stop when:", get_string_list(get_optional_property(agent, "stop_when")))
    if compact_response:
        add_section(lines, "Response style:", [f"Keep the final reply to {max_response_lines} short lines or fewer." if max_response_lines > 0 else "Keep the final reply compact.", "Do not paste logs, long diffs, or unchanged file contents."])
    lines.extend(["", "Do not ask questions. Do not expand scope."])
    return "\n".join(line for line in lines if line != "").strip() + "\n"


def parse_execution_metadata(stdout_path: Path, stderr_path: Path) -> dict[str, Any]:
    metadata = {"session_id": None, "actual_workdir": None, "actual_model": None, "actual_approval": None, "actual_sandbox": None, "actual_reasoning_effort": None, "footer_tokens_used": None, "output_mode": None}
    stdout_lines = read_text(stdout_path).splitlines()
    stderr_lines = read_text(stderr_path).splitlines()
    parsed_json = False
    for line in stdout_lines:
        try:
            entry = json.loads(line.strip())
        except json.JSONDecodeError:
            continue
        parsed_json = True
        if entry.get("type") == "session_meta":
            payload = entry.get("payload", {})
            metadata["session_id"] = payload.get("id")
            metadata["actual_workdir"] = payload.get("cwd")
        if entry.get("type") == "turn_context":
            payload = entry.get("payload", {})
            metadata["actual_workdir"] = payload.get("cwd")
            metadata["actual_model"] = payload.get("model")
            metadata["actual_approval"] = payload.get("approval_policy")
            metadata["actual_reasoning_effort"] = payload.get("effort")
            metadata["actual_sandbox"] = get_optional_property(payload.get("sandbox_policy"), "type")
        if entry.get("type") == "event_msg" and get_optional_property(entry.get("payload"), "type") == "token_count":
            info = get_optional_property(entry.get("payload"), "info") or {}
            usage = get_optional_property(info, "total_token_usage") or {}
            metadata["footer_tokens_used"] = get_optional_property(usage, "total_tokens")
    if parsed_json:
        metadata["output_mode"] = "json"
        return metadata
    metadata["output_mode"] = "text"
    patterns = {
        "session_id": re.compile(r"^session id:\s*(.+)$", re.I),
        "actual_workdir": re.compile(r"^workdir:\s*(.+)$", re.I),
        "actual_model": re.compile(r"^model:\s*(.+)$", re.I),
        "actual_approval": re.compile(r"^approval:\s*(.+)$", re.I),
        "actual_sandbox": re.compile(r"^sandbox:\s*(.+)$", re.I),
        "actual_reasoning_effort": re.compile(r"^reasoning effort:\s*(.+)$", re.I),
    }
    for text_lines in (stderr_lines, stdout_lines):
        for index, line in enumerate(text_lines):
            stripped = line.strip()
            for key, pattern in patterns.items():
                if metadata[key] is None:
                    match = pattern.match(stripped)
                    if match:
                        metadata[key] = match.group(1).strip()
            if metadata["footer_tokens_used"] is None and stripped.lower() == "tokens used" and index + 1 < len(text_lines):
                token_line = text_lines[index + 1].strip().replace(",", "")
                if token_line.isdigit():
                    metadata["footer_tokens_used"] = int(token_line)
    return metadata


def validate_required_paths(run: dict[str, Any]) -> tuple[list[str], list[str]]:
    missing, empty = [], []
    for path_text in run["required_paths"]:
        if not Path(path_text).exists():
            missing.append(path_text)
    for path_text in run["required_non_empty_paths"]:
        if not path_has_content(Path(path_text)):
            empty.append(path_text)
    return missing, empty


def run_subprocess(argv: list[str], cwd: Path, stdout_path: Path, stderr_path: Path, wait: bool = True) -> subprocess.Popen[str] | int:
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    stdout_handle = stdout_path.open("w", encoding="utf-8")
    stderr_handle = stderr_path.open("w", encoding="utf-8")
    process = subprocess.Popen(argv, cwd=str(cwd), stdout=stdout_handle, stderr=stderr_handle, text=True)
    process._stdout_handle = stdout_handle  # type: ignore[attr-defined]
    process._stderr_handle = stderr_handle  # type: ignore[attr-defined]
    if not wait:
        return process
    code = process.wait()
    stdout_handle.close()
    stderr_handle.close()
    return code


def close_process_handles(process: subprocess.Popen[str]) -> None:
    for name in ("_stdout_handle", "_stderr_handle"):
        handle = getattr(process, name, None)
        if handle:
            handle.close()


def invoke_hook(command: str, shell: HookShellInfo, cwd: Path, stdout_path: Path, stderr_path: Path) -> dict[str, Any]:
    code = run_subprocess(shell.argv_prefix + [command], cwd, stdout_path, stderr_path, wait=True)
    return {"exit_code": int(code), "stdout": str(stdout_path), "stderr": str(stderr_path), "command": command, "shell": shell.name}


def copy_existing_file(source: Path | None, destination: Path) -> None:
    if source is None or not source.exists():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def find_session_log_path(session_id: str | None) -> Path | None:
    if not session_id:
        return None
    sessions_root = Path.home() / ".codex" / "sessions"
    matches = list(sessions_root.rglob(f"*{session_id}*.jsonl")) if sessions_root.exists() else []
    return matches[0] if matches else None
