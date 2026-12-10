"""Run local RFE assessment through the Claude Code CLI.

The runner deliberately gives the agent a workspace cwd and local files. It
does not give the agent a Jira key to fetch, so local assessment remains a
Jira-free operation. The CLI is used instead of the SDK because the SDK
options do not expose Claude Code's session-only ``--plugin-dir`` behavior,
which is required for this checkout's plugin-shaped skill.
"""

import asyncio
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable


PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = PROJECT_ROOT / "workspace"
LOCAL_WORKSPACE_ROOT = WORKSPACE_ROOT / "local"
CI_WORKSPACE_ROOT = WORKSPACE_ROOT / "ci"
LEGACY_LOCAL_WORKSPACE_ROOT = PROJECT_ROOT / "workspace.local"
LEGACY_CI_WORKSPACE_ROOT = PROJECT_ROOT / "workspace.ci"
ASSESS_RFE_PROMPT = PROJECT_ROOT / "checkouts" / "assess-rfe" / "skills" / "assess-rfe" / "scripts" / "agent_prompt.md"
ASSESS_RFE_PLUGIN = PROJECT_ROOT / "checkouts" / "assess-rfe"
ASSESS_RFE_SKILL = ASSESS_RFE_PLUGIN / "skills" / "assess-rfe"
RFE_CREATOR_PLUGIN = PROJECT_ROOT / "checkouts" / "rfe-creator-plugin"
STRAT_CREATOR_PLUGIN = PROJECT_ROOT / "checkouts" / "strat-creator-plugin"
EPIC_CREATOR_PLUGIN = PROJECT_ROOT / "checkouts" / "epic-creator"
BREADBOARD_VENV = PROJECT_ROOT.parents[2] / ".venv"
ACTIVE_PROCESSES: dict[str, asyncio.subprocess.Process] = {}
CLAUDE_STREAM_LIMIT = 10 * 1024 * 1024
try:
    CLAUDE_STREAM_IDLE_TIMEOUT = max(1.0, float(os.getenv("CLAUDE_STREAM_IDLE_TIMEOUT_SECONDS", "300")))
except ValueError:
    CLAUDE_STREAM_IDLE_TIMEOUT = 300.0


def _strat_workspace(feature_id: str, mode: str) -> Path:
    root = LOCAL_WORKSPACE_ROOT if mode == "local" else CI_WORKSPACE_ROOT
    return root / feature_id


def _ensure_strat_workspace(feature_id: str, mode: str) -> Path:
    run_dir = _strat_workspace(feature_id, mode)
    run_dir.mkdir(parents=True, exist_ok=True)
    legacy_dir = WORKSPACE_ROOT / feature_id
    legacy_mode_dir = (LEGACY_LOCAL_WORKSPACE_ROOT if mode == "local" else LEGACY_CI_WORKSPACE_ROOT) / feature_id
    if mode == "ci":
        for relative in ("strat-tasks", "strat-reviews", "strat-originals"):
            source = next((candidate for candidate in (
                legacy_mode_dir / "artifacts" / relative,
                legacy_dir / "artifacts" / relative,
            ) if candidate.exists()), None)
            destination = run_dir / "artifacts" / relative
            if source and not destination.exists():
                shutil.copytree(source, destination, dirs_exist_ok=True)
    elif mode == "local":
        source = next((candidate for candidate in (
            legacy_mode_dir / "local",
            legacy_dir / "local",
        ) if candidate.exists()), None)
        destination = run_dir / "local"
        if source and not destination.exists():
            shutil.copytree(source, destination, dirs_exist_ok=True)
    local_context = LOCAL_WORKSPACE_ROOT / feature_id / ".context" / "architecture-context"
    if not local_context.exists():
        context_source = next((candidate for candidate in (
            LEGACY_LOCAL_WORKSPACE_ROOT / feature_id / ".context" / "architecture-context",
            LEGACY_CI_WORKSPACE_ROOT / feature_id / ".context" / "architecture-context",
            WORKSPACE_ROOT / feature_id / ".context" / "architecture-context",
        ) if candidate.exists()), None)
        if context_source:
            local_context.parent.mkdir(parents=True, exist_ok=True)
            if context_source.is_dir():
                shutil.copytree(context_source, local_context, dirs_exist_ok=True)
            else:
                shutil.copy2(context_source, local_context)
    context_link = run_dir / ".context" / "architecture-context"
    if local_context.exists() and not context_link.exists():
        context_link.parent.mkdir(parents=True, exist_ok=True)
        try:
            context_link.symlink_to(local_context, target_is_directory=True)
        except FileExistsError:
            pass
    return run_dir


def _current_strat_workspace(feature_id: str) -> Path:
    return _ensure_strat_workspace(feature_id, "local")


def _copy_local_strategy_to_ci(feature_id: str, strat_key: str) -> None:
    local_path = _strat_workspace(feature_id, "local") / "local" / "strat-tasks" / f"{strat_key}.md"
    if not local_path.exists():
        return
    destination = _strat_workspace(feature_id, "ci") / "artifacts" / "strat-tasks" / local_path.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    content = local_path.read_text(encoding="utf-8")
    content = re.sub(r"^workflow:\s*local\s*$\n?", "", content, count=1, flags=re.MULTILINE)
    destination.write_text(content, encoding="utf-8")


class _RawJsonlLog:
    """Write the unchanged Claude stdout stream to one or more files."""

    def __init__(self, paths: list[Path]):
        self._files = []
        try:
            self._files = [path.open("ab") for path in paths]
        except BaseException:
            self.close()
            raise

    def write(self, data: bytes) -> None:
        for output in self._files:
            output.write(data)

    def flush(self) -> None:
        for output in self._files:
            output.flush()

    def close(self) -> None:
        for output in self._files:
            output.close()
        self._files = []


@dataclass
class _ClaudeRun:
    raw_log: _RawJsonlLog
    api_dump_dir: Path
    strace_dir: Path
    otel_env: dict[str, str]
    strace_prefix: list[str]
    bwrap_prefix: list[str]

    def wrap_command(self, command: list[str]) -> list[str]:
        return [*self.strace_prefix, *self.bwrap_prefix, *command]


def _bwrap_parent_dirs(paths: list[Path]) -> list[str]:
    parents: set[Path] = set()
    for path in paths:
        current = path.parent
        while current != Path("/"):
            parents.add(current)
            current = current.parent
    return [str(path) for path in sorted(parents, key=lambda value: (len(value.parts), str(value)))]


def _bwrap_prefix(run_dir: Path, command: list[str], work_dir: Path | None = None) -> list[str]:
    """Build the fail-closed bwrap sandbox for an agent/helper process.

    The process retains network access for Claude/Jira/Vertex, can write only
    to its mode-specific feature workspace, and receives read-only views of
    the runtime, plugin checkouts, and executable dependencies. HOME and XDG
    config/cache are redirected to an empty temporary filesystem so host
    credentials and user configuration are not implicitly mounted.
    """
    bwrap_binary = shutil.which("bwrap")
    if not bwrap_binary:
        raise RuntimeError("bwrap is required to launch Claude and helper subprocesses")

    run_dir = run_dir.resolve()
    # The process starts in work_dir, a directory inside the writable
    # workspace (for example the epic stage's own directory).
    work_dir = (work_dir or run_dir).resolve()
    if not work_dir.is_relative_to(run_dir):
        raise RuntimeError(f"{work_dir} is outside the sandbox workspace {run_dir}")
    claude_path = Path(_claude_binary())
    python_path = Path(sys.executable)
    read_only_paths = [
        Path("/usr"),
        Path("/bin"),
        Path("/sbin"),
        Path("/lib"),
        Path("/lib64"),
        Path("/etc"),
        Path("/opt"),
        RFE_CREATOR_PLUGIN,
        ASSESS_RFE_PLUGIN,
        STRAT_CREATOR_PLUGIN,
        EPIC_CREATOR_PLUGIN,
        Path(sys.prefix),
        claude_path.parent,
        claude_path.resolve().parent,
        python_path.parent,
        python_path.resolve().parent,
    ]
    if BREADBOARD_VENV.is_dir():
        read_only_paths.append(BREADBOARD_VENV)
    uv_cache = os.getenv("UV_CACHE_DIR")
    if uv_cache and Path(uv_cache).is_dir():
        # uv-run helper processes need the same cached wheels/environments as
        # the backend.  /tmp is otherwise replaced by bwrap's private tmpfs.
        read_only_paths.append(Path(uv_cache))
    for argument in command:
        candidate = Path(argument)
        if candidate.is_absolute() and candidate.exists():
            read_only_paths.append(candidate if candidate.is_dir() else candidate.parent)

    for context_link in {run_dir / ".context" / "architecture-context", work_dir / ".context" / "architecture-context"}:
        if context_link.is_symlink():
            context_target = context_link.resolve()
            if not context_target.is_relative_to(run_dir):
                read_only_paths.append(context_target)

    unique_paths: list[Path] = []
    seen: set[Path] = set()
    for path in read_only_paths:
        mount_path = path
        if mount_path not in seen:
            seen.add(mount_path)
            unique_paths.append(mount_path)

    prefix = [
        bwrap_binary,
        "--die-with-parent",
        "--new-session",
        "--unshare-pid",
        "--share-net",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
    ]
    for directory in _bwrap_parent_dirs([run_dir, *unique_paths]):
        prefix.extend(["--dir", directory])
    for path in unique_paths:
        prefix.extend(["--ro-bind", str(path), str(path)])
    prefix.extend([
        "--bind",
        str(run_dir),
        str(run_dir),
        "--chdir",
        str(work_dir),
        "--dir",
        "/tmp/claude-home/.config",
        "--setenv",
        "PWD",
        str(work_dir),
        "--dir",
        "/tmp/claude-home",
        "--setenv",
        "HOME",
        "/tmp/claude-home",
        "--setenv",
        "XDG_CONFIG_HOME",
        "/tmp/claude-home/.config",
        "--setenv",
        "XDG_CACHE_HOME",
        "/tmp/claude-home/.cache",
        "--setenv",
        "PATH",
        os.pathsep.join([str(python_path.parent), os.environ.get("PATH", "/usr/local/bin:/usr/bin")]),
    ])
    gcloud_config = Path.home() / ".config" / "gcloud"
    if gcloud_config.is_dir() and (gcloud_config / "application_default_credentials.json").is_file():
        # Vertex-backed Claude needs ADC. Keep the isolated HOME, but expose
        # only the gcloud configuration read-only at the path the SDK checks.
        prefix.extend([
            "--ro-bind",
            str(gcloud_config),
            "/tmp/claude-home/.config/gcloud",
            "--setenv",
            "CLOUDSDK_CONFIG",
            "/tmp/claude-home/.config/gcloud",
            "--setenv",
            "GOOGLE_APPLICATION_CREDENTIALS",
            "/tmp/claude-home/.config/gcloud/application_default_credentials.json",
        ])
    return prefix


def _dependency_site_packages(package_name: str) -> Path | None:
    """Find a shared read-only dependency tree for helper subprocesses."""
    candidates = []
    if BREADBOARD_VENV.is_dir():
        candidates.extend(BREADBOARD_VENV.glob("lib*/python*/site-packages"))
    candidates.extend(Path(sys.prefix).glob("lib*/python*/site-packages"))
    for candidate in candidates:
        if (candidate / package_name).exists():
            return candidate
    return None


def _prepare_claude_run(feature_id: str, skill_name: str, mode: str = "local", work_dir: Path | None = None) -> _ClaudeRun:
    """Prepare per-run Claude, OTel API-body, and strace output paths.

    Claude's stream-json output is already newline-delimited JSON. Keep the
    bytes exactly as emitted so the file can be replayed or inspected without
    losing partial events, while the normal runner continues parsing a second
    copy for the live UI. Logs stay under the mode-specific feature workspace.
    """
    run_dir = _strat_workspace(feature_id, mode)
    run_dir.mkdir(parents=True, exist_ok=True)
    safe_skill = re.sub(r"[^A-Za-z0-9._-]+", "-", skill_name).strip("-") or "claude"
    timestamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S-%f")
    logs_dir = run_dir / "logs"
    api_dump_dir = logs_dir / "apidumps" / f"{safe_skill}-{timestamp}"
    strace_dir = logs_dir / "strace" / f"{safe_skill}-{timestamp}"
    api_dump_dir.mkdir(parents=True, exist_ok=True)
    strace_dir.mkdir(parents=True, exist_ok=True)
    log_name = f"{safe_skill}-{timestamp}.jsonl"
    raw_log = _RawJsonlLog([run_dir / log_name, logs_dir / log_name])
    strace_binary = shutil.which("strace")
    if not strace_binary:
        raw_log.close()
        raise RuntimeError("strace is required to launch Claude subprocesses")
    bwrap_prefix = _bwrap_prefix(run_dir, [], work_dir)
    return _ClaudeRun(
        raw_log=raw_log,
        api_dump_dir=api_dump_dir,
        strace_dir=strace_dir,
        otel_env={
            "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
            "OTEL_LOG_RAW_API_BODIES": f"file:{api_dump_dir}",
        },
        strace_prefix=[
            strace_binary,
            "-ffttv",
            "-s",
            "1000",
            "-o",
            str(strace_dir / "pid"),
        ],
        bwrap_prefix=bwrap_prefix,
    )


async def _logged_stdout(
    process: asyncio.subprocess.Process,
    log_file: _RawJsonlLog,
    idle_timeout: float | None = None,
):
    """Yield Claude stdout while preserving each raw line on disk."""
    assert process.stdout is not None
    while True:
        try:
            raw_line = await asyncio.wait_for(
                process.stdout.readline(), idle_timeout or CLAUDE_STREAM_IDLE_TIMEOUT
            )
        except asyncio.TimeoutError as exc:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()
            raise RuntimeError(
                f"Claude CLI produced no stdout for {idle_timeout or CLAUDE_STREAM_IDLE_TIMEOUT:g} seconds"
            ) from exc
        if not raw_line:
            return
        log_file.write(raw_line)
        log_file.flush()
        yield raw_line


async def cancel_active_process(feature_id: str) -> None:
    process = ACTIVE_PROCESSES.get(feature_id)
    if not process or process.returncode is not None:
        return
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), timeout=5)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()


def write_local_inputs(feature_id: str, rfe_markdown: str) -> tuple[Path, Path, Path]:
    run_dir = LOCAL_WORKSPACE_ROOT / feature_id
    run_dir.mkdir(parents=True, exist_ok=True)
    rfe_path = run_dir / f"RFE-{feature_id}.md"
    rubric_path = run_dir / "rubric.md"
    result_path = run_dir / "assessment.json"
    rfe_path.write_text(rfe_markdown, encoding="utf-8")

    source = ASSESS_RFE_PROMPT.read_text(encoding="utf-8")
    rubric = source.split("## Scoring Rubric", 1)[-1]
    rubric_path.write_text(
        "# Local RFE Assessment Rubric\n\n"
        "This is a local copy of the assess-rfe scoring rubric.\n\n"
        "## Scoring Rubric\n" + rubric,
        encoding="utf-8",
    )
    if result_path.exists():
        result_path.unlink()
    return run_dir, rfe_path, result_path


def _claude_binary() -> str:
    configured = os.getenv("CLAUDE_CLI_PATH")
    if configured:
        return configured
    discovered = shutil.which("claude")
    if discovered:
        return discovered
    try:
        import claude_agent_sdk
    except ImportError as exc:
        raise RuntimeError("claude-agent-sdk is required to provide the Claude CLI") from exc
    bundled = Path(claude_agent_sdk.__file__).resolve().parent / "_bundled" / "claude"
    if bundled.exists():
        return str(bundled)
    raise RuntimeError("Claude CLI was not found; set CLAUDE_CLI_PATH or install claude-agent-sdk")


def _claude_env(**updates: str) -> dict[str, str]:
    """Build the environment inherited by every Claude subprocess.

    The backend loads the project .env before importing this module. Keeping
    the copy in one helper makes the Jira emulator credentials available to
    REST-based RFE/STRAT skills as well as the workspace-specific variables.
    """
    environment = os.environ.copy()
    environment.update(updates)
    return environment


def _cli_event_text(payload: dict[str, Any]) -> str:
    event_type = payload.get("type")
    if event_type == "stream_event":
        # Partial content deltas are useful in the raw stream, but are not
        # individual messages. The completed assistant event below provides a
        # coherent parsed message without token-level duplication.
        return ""
    if event_type == "assistant":
        message = payload.get("message") or {}
        content = message.get("content") or []
        text = "\n".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
        if text.strip():
            return text
        thinking = "\n".join(
            block.get("thinking", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "thinking"
        )
        if thinking.strip():
            return f"Reasoning: {thinking.strip()}"
        tool_messages = []
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name = block.get("name", "tool")
            tool_input = block.get("input") or {}
            if name == "Bash":
                detail = str(tool_input.get("command", "")).splitlines()[0][:180]
            elif name in {"Read", "Write", "Edit"}:
                detail = str(tool_input.get("file_path", ""))[:180]
            elif name == "Skill":
                detail = str(tool_input.get("skill", ""))[:180]
            else:
                detail = ""
            tool_messages.append(f"Claude is using {name}" + (f": {detail}" if detail else ""))
        return "\n".join(tool_messages)
    if event_type == "system":
        subtype = payload.get("subtype")
        if subtype == "task_started":
            return f"Started task: {payload.get('description', 'background task')}"
        if subtype == "task_notification":
            status = payload.get("status", "updated")
            return f"Background task {status}: {payload.get('summary', '')}".rstrip(": ")
        if subtype == "task_progress":
            description = payload.get("description", "background task")
            elapsed = (payload.get("usage") or {}).get("duration_ms")
            suffix = f" ({elapsed / 1000:.0f}s)" if isinstance(elapsed, (int, float)) else ""
            return f"Background task: {description}{suffix}"
    if event_type == "tool_progress":
        tool_name = payload.get("tool_name", "tool")
        elapsed = payload.get("elapsed_time_seconds")
        return f"{tool_name} still running" + (f" ({elapsed}s)" if elapsed is not None else "")
    if event_type == "user":
        results = [
            block
            for block in (payload.get("message") or {}).get("content", [])
            if isinstance(block, dict) and block.get("type") == "tool_result"
        ]
        if results:
            failed = any(result.get("is_error") for result in results)
            return f"{'Tool error' if failed else 'Tool call completed'} ({len(results)})"
    if event_type == "result":
        return payload.get("result", "") or payload.get("error", "") or ""
    return ""


def _parse_markdown_result(candidate: str, artifact_path: Path) -> dict:
    scores: dict[str, int] = {}
    feedback: dict[str, str] = {}
    total = None
    passed = None
    names = {
        "what": "WHAT",
        "why": "WHY",
        "how": "Open to HOW",
        "not a task": "Not a task",
        "right-sized": "Right-sized",
        "right sized": "Right-sized",
        "size": "Right-sized",
    }
    for line in candidate.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 2:
            continue
        criterion = re.sub(r"[*_()]", "", cells[0]).strip().lower()
        score_match = re.search(r"(\d)\s*/\s*2", cells[1])
        if criterion == "total":
            total_match = re.search(r"(\d+)\s*/\s*10", cells[1])
            total = int(total_match.group(1)) if total_match else total
            passed = "pass" in " ".join(cells).lower() and "fail" not in " ".join(cells).lower()
            continue
        normalized = next((value for key, value in names.items() if key in criterion), None)
        if normalized and score_match:
            scores[normalized] = int(score_match.group(1))
            feedback[normalized] = cells[2] if len(cells) > 2 else ""
    if total is None and len(scores) == 5:
        total = sum(scores.values())
    if passed is None:
        passed = total is not None and total >= 7 and all(score > 0 for score in scores.values())
    if len(scores) < 5 or total is None:
        raise RuntimeError("assess-rfe did not produce a complete scoring table")
    verdict = re.search(r"###? Verdict\s*\n+(.+?)(?:\n+###|\Z)", candidate, re.DOTALL | re.IGNORECASE)
    summary = " ".join(verdict.group(1).split()) if verdict else "Assessment completed"
    criteria = [{"name": name, "score": score, "feedback": feedback.get(name, "")} for name, score in scores.items()]
    return {
        "status": "passed" if passed else "needs_revision",
        "pass": passed,
        "total": total,
        "criteria": criteria,
        "summary": summary,
        "artifact_path": str(artifact_path.relative_to(PROJECT_ROOT)),
        "model": os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL", "default"),
    }


def _parse_result(result_dir: Path, final_text: str) -> dict:
    result_files = sorted(result_dir.glob("*.result.md"), key=lambda path: path.stat().st_mtime, reverse=True) if result_dir.exists() else []
    if result_files:
        artifact_path = result_files[0]
        return _parse_markdown_result(artifact_path.read_text(encoding="utf-8"), artifact_path)
    match = re.search(r"\{.*\}", final_text, re.DOTALL)
    if match:
        result = json.loads(match.group(0))
        criteria = result.get("criteria") or []
        return {**result, "status": "passed" if result.get("pass") else "needs_revision", "artifact_path": "workspace/assessment-result"}
    raise RuntimeError("assess-rfe did not produce a result file")


def _strip_frontmatter(markdown: str) -> str:
    match = re.match(r"^---\s*\n.*?\n---\s*\n", markdown, re.DOTALL)
    return markdown[match.end() :] if match else markdown


def _frontmatter_value(value: str) -> object:
    value = value.strip().strip('"').strip("'")
    if value.lower() == "true":
        return True
    if value.lower() == "false":
        return False
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def _read_frontmatter(path: Path) -> dict[str, object]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", text, re.DOTALL)
    if not match:
        return {}
    metadata: dict[str, object] = {}
    for line in match.group(1).splitlines():
        field = re.match(r"^([A-Za-z][A-Za-z0-9_-]*):\s*(.*?)\s*$", line)
        if field:
            metadata[field.group(1)] = _frontmatter_value(field.group(2))
    return metadata


async def prepare_rfe(
    feature_id: str,
    local_rfe_id: str,
    title: str,
    priority: str,
    rfe_markdown: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Use rfe.create to materialize the final Jira-facing RFE artifact."""
    run_dir = LOCAL_WORKSPACE_ROOT / feature_id
    artifacts_dir = run_dir / "artifacts"
    task_dir = artifacts_dir / "rfe-tasks"
    task_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "draft-input.md").write_text(rfe_markdown, encoding="utf-8")
    task_path = task_dir / f"{local_rfe_id}.md"
    task_path.write_text(
        f"---\nrfe_id: {local_rfe_id}\ntitle: {json.dumps(title)}\npriority: {priority}\nstatus: Draft\n---\n",
        encoding="utf-8",
    )
    prompt = f"""Use the loaded `rfe.create` skill to prepare exactly one final RFE artifact.

Invoke `/rfe.create --headless --rfe-id {local_rfe_id} --priority {priority}`.
The project workspace is `{run_dir}`. Keep all `artifacts/` and `tmp/` files
under that workspace; the plugin checkout is only the source of the skill.
Do not invoke `strat.create.local`, any other strategy skill, or an RFE
assessment/review; the create skill may use the loaded assess-rfe plugin only
to export its rubric.
Do not ask questions, create a Jira issue, or create multiple RFEs. Use the
following existing human-owned draft as the source of truth:

{rfe_markdown}

The current feature title is: {title}
The artifact must remain WHAT/WHY-focused and must not prescribe implementation.
Write the final artifact to `artifacts/rfe-tasks/{local_rfe_id}.md` in the
current working directory. The user will inspect this exact artifact before it
is submitted to Jira. Do not merely describe the artifact in your response;
write the file."""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(RFE_CREATOR_PLUGIN),
        "--plugin-dir",
        str(ASSESS_RFE_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])

    if on_event:
        on_event("", "Loaded rfe.create plugin for final RFE preparation")
    claude_run = _prepare_claude_run(feature_id, "rfe-create", "local")
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env=_claude_env(**claude_run.otel_env),
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            payload = None
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-1500:] if stderr else final_text[-1500:]
        raise RuntimeError(f"rfe.create preparation failed (exit {return_code}): {detail}")
    if not task_path.exists():
        raise RuntimeError(f"rfe.create did not produce {task_path.relative_to(PROJECT_ROOT)}")
    markdown = _strip_frontmatter(task_path.read_text(encoding="utf-8")).strip()
    if not markdown:
        raise RuntimeError(
            f"rfe.create produced an empty artifact at {task_path.relative_to(PROJECT_ROOT)}"
        )
    return {
        "local_id": local_rfe_id,
        "artifact_path": str(task_path.relative_to(PROJECT_ROOT)),
        "markdown": markdown,
    }


async def review_rfe(
    feature_id: str,
    local_rfe_id: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run the rfe-creator review workflow against the saved local artifact."""
    run_dir = LOCAL_WORKSPACE_ROOT / feature_id
    task_path = run_dir / "artifacts" / "rfe-tasks" / f"{local_rfe_id}.md"
    review_path = run_dir / "artifacts" / "rfe-reviews" / f"{local_rfe_id}-review.md"
    if not task_path.exists():
        raise RuntimeError(f"RFE artifact does not exist: {task_path.relative_to(PROJECT_ROOT)}")
    if review_path.exists():
        review_path.unlink()

    prompt = f"""Run the loaded RFE creator review skill against exactly one local artifact.

Invoke `/rfe-creator:rfe-review --headless {local_rfe_id}`.
The project workspace is `{run_dir}`. Keep all `artifacts/`, `tmp/`, and
`.context/` files under that workspace; do not use the plugin checkout as the
working directory. The RFE creator plugin root is `{RFE_CREATOR_PLUGIN}` and
the assess-rfe plugin root is `{ASSESS_RFE_PLUGIN}`.
The local artifact is `artifacts/rfe-tasks/{local_rfe_id}.md` in the current working
directory. Review that file as it exists now. Do not fetch Jira, create a Jira
issue, review another RFE, or merely describe the result. Write the required
review artifact to `artifacts/rfe-reviews/{local_rfe_id}-review.md` and leave the
final reviewed RFE in `artifacts/rfe-tasks/{local_rfe_id}.md`.
"""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(RFE_CREATOR_PLUGIN),
        "--plugin-dir",
        str(ASSESS_RFE_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])

    if on_event:
        on_event("", "Loaded rfe-creator:rfe-review for the saved RFE artifact")
    review_env = _claude_env(
        RFE_WORKSPACE_ROOT=str(run_dir),
        RFE_PLUGIN_ROOT=str(RFE_CREATOR_PLUGIN),
        RFE_ASSESS_PLUGIN_ROOT=str(ASSESS_RFE_PLUGIN),
    )
    claude_run = _prepare_claude_run(feature_id, "rfe-review", "local")
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env={**review_env, **claude_run.otel_env},
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            payload = None
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-1500:] if stderr else final_text[-1500:]
        raise RuntimeError(f"rfe-creator review failed (exit {return_code}): {detail}")
    if not review_path.exists():
        raise RuntimeError(f"rfe-creator review did not produce {review_path.relative_to(PROJECT_ROOT)}")

    metadata = _read_frontmatter(review_path)
    passed = metadata.get("pass") is True
    reviewed_markdown = _strip_frontmatter(task_path.read_text(encoding="utf-8")).strip()
    if not reviewed_markdown:
        raise RuntimeError(f"rfe-creator review left an empty artifact at {task_path.relative_to(PROJECT_ROOT)}")
    return {
        "status": "passed" if passed else "needs_revision",
        "pass": passed,
        "score": metadata.get("score"),
        "recommendation": metadata.get("recommendation"),
        "summary": final_text[-2000:] if final_text else "RFE review completed",
        "artifact_path": str(review_path.relative_to(PROJECT_ROOT)),
        "markdown": reviewed_markdown,
    }


async def submit_rfe(
    feature_id: str,
    local_rfe_id: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run the rfe-creator submission skill for one reviewed local RFE."""
    run_dir = LOCAL_WORKSPACE_ROOT / feature_id
    task_dir = run_dir / "artifacts" / "rfe-tasks"
    task_path = run_dir / "artifacts" / "rfe-tasks" / f"{local_rfe_id}.md"
    if not task_path.exists():
        # The Jira write can succeed before the Claude stream finishes. If a
        # previous attempt renamed the local artifact, reconcile that result
        # instead of creating a duplicate ticket on retry.
        submitted = []
        for candidate in sorted(task_dir.glob("*.md")):
            metadata = _read_frontmatter(candidate)
            if str(metadata.get("rfe_id", "")).startswith("RHAIRFE-") and metadata.get("status") == "Submitted":
                submitted.append((candidate, metadata))
        if len(submitted) == 1:
            submitted_path, metadata = submitted[0]
            return {
                "status": "submitted",
                "jira_key": str(metadata["rfe_id"]),
                "artifact_path": str(submitted_path.relative_to(PROJECT_ROOT)),
                "summary": "Recovered a submission completed by the previous attempt",
            }
        raise RuntimeError(f"RFE artifact does not exist: {task_path.relative_to(PROJECT_ROOT)}")

    prompt = f"""Run the loaded rfe-creator submission skill for exactly one reviewed local RFE.

Invoke `/rfe-creator:rfe-submit --headless {local_rfe_id}`.
The project workspace is `{run_dir}` and the only artifact to submit is
`artifacts/rfe-tasks/{local_rfe_id}.md`. Keep all artifacts and generated files
under this workspace; do not use the plugin checkout as the working directory.
Use the loaded rfe-creator plugin's `rfe.submit` skill and its deterministic
Jira submission script at `{RFE_CREATOR_PLUGIN}/scripts/submit.py`; run it with
`--artifacts-dir artifacts`. Do not submit any other task, ask for confirmation, or
merely describe the result. On success, leave the task and review artifacts in
the state produced by the skill, including the assigned RHAIRFE key.
"""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(RFE_CREATOR_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])

    if on_event:
        on_event("", "Loaded rfe-creator:rfe-submit for the reviewed RFE artifact")
    submit_env = _claude_env(
        RFE_WORKSPACE_ROOT=str(run_dir),
        RFE_PLUGIN_ROOT=str(RFE_CREATOR_PLUGIN),
    )
    claude_run = _prepare_claude_run(feature_id, "rfe-submit", "local")
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env={**submit_env, **claude_run.otel_env},
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    output_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            output_text += f"\n{text or line}"
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-2000:] if stderr else final_text[-2000:]
        raise RuntimeError(f"rfe-creator submission failed (exit {return_code}): {detail}")

    submitted_path = None
    submitted_key = None
    for candidate in sorted(task_dir.glob("*.md")):
        metadata = _read_frontmatter(candidate)
        candidate_id = str(metadata.get("rfe_id", ""))
        if candidate_id.startswith("RHAIRFE-") and metadata.get("status") == "Submitted":
            submitted_path = candidate
            submitted_key = candidate_id
            break
    if not submitted_path or not submitted_key:
        key_match = re.search(r"\b(RHAIRFE-\d+)\b", output_text)
        if key_match:
            submitted_key = key_match.group(1)
    if not submitted_key:
        raise RuntimeError("rfe-creator submission completed but no assigned RHAIRFE key was found")

    return {
        "status": "submitted",
        "jira_key": submitted_key,
        "artifact_path": str(submitted_path.relative_to(PROJECT_ROOT)) if submitted_path else None,
        "summary": final_text[-2000:] if final_text else "RFE submitted",
    }


def _ensure_rfe_ci_workspace(feature_id: str) -> Path:
    """Prepare the isolated workspace expected by rfe.auto-fix.

    The skill's scripts are intentionally resolved relative to its cwd.  The
    portal loads the plugin with ``--plugin-dir`` while keeping the feature's
    CI workspace as cwd, so expose the plugin's scripts and project skills
    there without making the checkout itself writable.
    """
    run_dir = CI_WORKSPACE_ROOT / feature_id
    run_dir.mkdir(parents=True, exist_ok=True)
    context_dir = run_dir / ".context"
    context_dir.mkdir(parents=True, exist_ok=True)
    assess_link = context_dir / "assess-rfe"
    if not assess_link.exists():
        assess_link.symlink_to(ASSESS_RFE_PLUGIN, target_is_directory=True)
    scripts_link = run_dir / "scripts"
    if not scripts_link.exists():
        scripts_link.symlink_to(RFE_CREATOR_PLUGIN / "scripts", target_is_directory=True)
    claude_link = run_dir / ".claude"
    if not claude_link.exists():
        claude_link.symlink_to(RFE_CREATOR_PLUGIN / ".claude", target_is_directory=True)
    local_context = LOCAL_WORKSPACE_ROOT / feature_id / ".context" / "architecture-context"
    ci_context = context_dir / "architecture-context"
    if local_context.exists() and not ci_context.exists():
        ci_context.symlink_to(local_context, target_is_directory=True)
    return run_dir


async def _run_logged_cli_command(
    feature_id: str,
    skill_name: str,
    mode: str,
    command: list[str],
    run_dir: Path,
    environment: dict[str, str],
    on_event: Callable[[str, str], None] | None = None,
    idle_timeout: float | None = None,
    result_holder: dict[str, str] | None = None,
) -> str:
    """Run Claude or a plugin helper with the portal's logging/sandbox path.

    The sandbox starts in ``run_dir``, which may be a directory inside the
    feature's mode workspace. When ``result_holder`` is given, the final
    Claude ``result`` text is stored under its ``"result"`` key.
    """
    claude_run = _prepare_claude_run(feature_id, skill_name, mode, work_dir=run_dir)
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env={**environment, **claude_run.otel_env},
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    output_text = ""
    try:
        async for raw_line in _logged_stdout(process, raw_log, idle_timeout):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            payload = None
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
                if result_holder is not None and isinstance(payload, dict) and payload.get("type") == "result":
                    result_holder["result"] = str(payload.get("result") or "")
            output_text += f"\n{text or line}"
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-2500:] if stderr else output_text[-2500:]
        raise RuntimeError(f"{skill_name} failed (exit {return_code}): {detail}")
    return output_text


def _ensure_epic_workspace(feature_id: str) -> Path:
    """Prepare the writable CI workspace expected by epic-creator.

    epic-creator's scripts resolve paths from their own ``__file__``.  The
    checkout is mounted read-only inside bwrap, so copy the scripts into the
    feature workspace; this also makes component discovery and pipeline state
    belong to this feature rather than to a shared checkout.
    """
    # The feature's CI workspace links scripts/ (and .claude/) to rfe-creator
    # for the RFE quality gate, so epic-creator gets its own directory below it
    # instead of copying its scripts through that read-only link.
    _ensure_strat_workspace(feature_id, "ci")
    run_dir = CI_WORKSPACE_ROOT / feature_id / "epic"
    run_dir.mkdir(parents=True, exist_ok=True)
    local_context = LOCAL_WORKSPACE_ROOT / feature_id / ".context" / "architecture-context"
    context_link = run_dir / ".context" / "architecture-context"
    if local_context.exists() and not context_link.exists() and not context_link.is_symlink():
        context_link.parent.mkdir(parents=True, exist_ok=True)
        context_link.symlink_to(local_context, target_is_directory=True)
    scripts_dir = run_dir / "scripts"
    source_dir = EPIC_CREATOR_PLUGIN / "scripts"
    shutil.copytree(source_dir, scripts_dir, dirs_exist_ok=True)
    # pipeline_state.py launches Agent tasks with prompt paths relative to the
    # session cwd (for example skills/epic-decompose/prompts/decompose-agent.md).
    # Keep those prompt files in the writable CI workspace so subagents do not
    # fall back to recursively invoking the parent skill from the read-only
    # plugin checkout.
    shutil.copytree(EPIC_CREATOR_PLUGIN / "skills", run_dir / "skills", dirs_exist_ok=True)
    (run_dir / "artifacts").mkdir(parents=True, exist_ok=True)
    (run_dir / "tmp").mkdir(parents=True, exist_ok=True)
    return run_dir


def _epic_artifact_snapshot(run_dir: Path, strat_key: str) -> dict[str, Any]:
    """Return small, renderable snapshots of the decomposition artifacts."""
    def read_artifact(path: Path) -> str:
        try:
            content = path.read_text(encoding="utf-8")
        except OSError:
            return ""
        return re.sub(r"^---\s*\n.*?\n---\s*\n", "", content, count=1, flags=re.DOTALL).strip()

    artifacts = run_dir / "artifacts"
    decomposition = artifacts / "epic-tasks" / f"{strat_key}-decomposition.md"
    review = artifacts / "epic-reviews" / f"{strat_key}-decomp-review.md"
    epic_files = sorted((artifacts / "epic-tasks").glob(f"{strat_key}-E*.md")) if (artifacts / "epic-tasks").exists() else []
    return {
        "decomposition_artifact": str(decomposition.relative_to(PROJECT_ROOT)) if decomposition.exists() else None,
        "decomposition_markdown": read_artifact(decomposition) if decomposition.exists() else "",
        "review_artifact": str(review.relative_to(PROJECT_ROOT)) if review.exists() else None,
        "review_markdown": read_artifact(review) if review.exists() else "",
        "epic_artifacts": [
            {"artifact_path": str(path.relative_to(PROJECT_ROOT)), "markdown": read_artifact(path)}
            for path in epic_files
            if "-decomposition" not in path.name and "-decomp-review" not in path.name and "-BRANCH-" not in path.name
        ],
    }


async def run_epic_decomposition(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run epic-creator's CI decomposition/review loop, then submit epics."""
    run_dir = _ensure_epic_workspace(feature_id)
    prompt = f"""Run `/epic-creator:epic-decompose {strat_key} --headless --announce-complete --skip-if-has-epics --batch-size 1` for exactly this signed-off strategy.

This is the portal's isolated CI epic stage. Process only `{strat_key}` and do
not ask questions or process another strategy. Complete the skill's full
decompose, review, and revise loop. Keep all pipeline state and artifacts under
`{run_dir}`. The strategy is fetched from Jira by the skill; use Jira REST and
the feature-scoped `.context/architecture-context` directory.
"""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format", "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir", str(EPIC_CREATOR_PLUGIN),
        "--setting-sources", "project",
        "--allowed-tools", "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("EPIC_DECOMPOSE_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])
    if on_event:
        on_event("", f"Loaded epic-creator:epic-decompose for {strat_key} (CI simulation)")
    environment = _claude_env(
        EPIC_CREATOR_WORKSPACE_ROOT=str(run_dir),
        EPIC_CREATOR_PLUGIN_ROOT=str(EPIC_CREATOR_PLUGIN),
        EPIC_CREATOR_ALLOW_INSECURE_HTTP="1" if os.getenv("JIRA_SERVER", "").startswith("http://") else "0",
        EPIC_SKIP_BOOTSTRAP="1" if (run_dir / ".context" / "architecture-context").exists() else "",
    )
    await _run_logged_cli_command(
        feature_id, "epic-decompose", "ci", command, run_dir, environment, on_event,
        idle_timeout=max(CLAUDE_STREAM_IDLE_TIMEOUT, 900.0),
    )

    dependency_site_packages = _dependency_site_packages("yaml")
    submit_environment = dict(environment)
    if dependency_site_packages:
        submit_environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, [str(dependency_site_packages), submit_environment.get("PYTHONPATH", "")])
        )
    submit_command = [
        sys.executable, "-u", str(run_dir / "scripts" / "submit.py"),
        str(strat_key), "--artifacts-dir", "artifacts",
    ]
    if on_event:
        on_event("", f"Running epic-creator/scripts/submit.py {strat_key} (CI simulation)")
    submit_output = await _run_logged_cli_command(
        feature_id, "epic-submit", "ci", submit_command, run_dir, submit_environment, on_event
    )
    snapshot = _epic_artifact_snapshot(run_dir, strat_key)
    if not snapshot["review_artifact"]:
        raise RuntimeError(f"epic-creator completed without a decomposition review for {strat_key}")
    return {
        "status": "submitted",
        "execution_mode": "ci-simulation",
        "summary": submit_output[-3000:] or f"Epics decomposed and submitted for {strat_key}",
        **snapshot,
    }


async def run_rfe_quality_gate(
    feature_id: str,
    rfe_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run the CI RFE auto-fix gate and apply its result to Jira via REST."""
    run_dir = _ensure_rfe_ci_workspace(feature_id)
    prompt = f"""Run the RFE quality gate for exactly `{rfe_key}` in CI mode.

Invoke `/rfe-creator:rfe.auto-fix --headless --batch-size 1 {rfe_key}` and let
the pipeline reach DONE. Process no other RFE and do not ask questions. The
current working directory is `{run_dir}`. Use the loaded rfe-creator and
assess-rfe plugins and the Jira REST environment. Keep all snapshots,
artifacts, and temporary state under this workspace.
"""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(RFE_CREATOR_PLUGIN),
        "--plugin-dir",
        str(ASSESS_RFE_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])
    if on_event:
        on_event("", f"Loaded rfe-creator:rfe.auto-fix for {rfe_key} (CI simulation)")
    environment = _claude_env(
        RFE_WORKSPACE_ROOT=str(run_dir),
        RFE_PLUGIN_ROOT=str(RFE_CREATOR_PLUGIN),
        RFE_ASSESS_PLUGIN_ROOT=str(ASSESS_RFE_PLUGIN),
        RFE_SKIP_BOOTSTRAP="1",
    )
    auto_fix_result: dict[str, str] = {}
    output = await _run_logged_cli_command(
        feature_id, "rfe-auto-fix", "ci", command, run_dir, environment, on_event, result_holder=auto_fix_result,
    )

    dependency_site_packages = _dependency_site_packages("yaml")
    submit_environment = dict(environment)
    if dependency_site_packages:
        submit_environment["PYTHONPATH"] = os.pathsep.join(
            filter(None, [str(dependency_site_packages), submit_environment.get("PYTHONPATH", "")])
        )
    submit_command = [
        sys.executable,
        "-u",
        str(RFE_CREATOR_PLUGIN / "scripts" / "submit.py"),
        "--auto-approve",
        "--artifacts-dir",
        "artifacts",
    ]
    if on_event:
        on_event("", "Running rfe-creator/scripts/submit.py --auto-approve (CI simulation)")
    submit_output = await _run_logged_cli_command(
        feature_id,
        "rfe-submit-auto-approve",
        "ci",
        submit_command,
        run_dir,
        submit_environment,
        on_event,
    )
    report = auto_fix_result.get("result", "").strip()
    return {
        "status": "completed",
        "summary": (report or submit_output or output)[-3000:],
        # The auto-fix agent's own Markdown report, and the fixed-width text
        # that submit.py prints; the UI renders them differently.
        "report": report[-8000:],
        "submission_output": submit_output.strip()[-3000:],
    }


async def create_strategy(
    feature_id: str,
    rfe_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run the strat-creator strategy-create skill for one submitted RFE."""
    run_dir = _ensure_strat_workspace(feature_id, "ci")
    shared_rfe = next((candidate for candidate in (
        LOCAL_WORKSPACE_ROOT / feature_id / "artifacts" / "rfe-tasks" / f"{rfe_key}.md",
        LEGACY_LOCAL_WORKSPACE_ROOT / feature_id / "artifacts" / "rfe-tasks" / f"{rfe_key}.md",
        WORKSPACE_ROOT / feature_id / "artifacts" / "rfe-tasks" / f"{rfe_key}.md",
    ) if candidate.exists()), LOCAL_WORKSPACE_ROOT / feature_id / "artifacts" / "rfe-tasks" / f"{rfe_key}.md")
    rfe_task = run_dir / "artifacts" / "rfe-tasks" / f"{rfe_key}.md"
    strat_task_dir = run_dir / "artifacts" / "strat-tasks"
    if shared_rfe.exists() and not rfe_task.exists():
        rfe_task.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(shared_rfe, rfe_task)
    if not rfe_task.exists():
        raise RuntimeError(f"RFE artifact does not exist: {rfe_task.relative_to(PROJECT_ROOT)}")
    strat_task_dir.mkdir(parents=True, exist_ok=True)

    prompt = f"""Run the loaded `/strat-creator:strategy-create` skill for exactly one RFE.

This is the portal's `/strat-create` operation. Process only `{rfe_key}` and do
not ask the user questions. Use the local reviewed artifact
`artifacts/rfe-tasks/{rfe_key}.md` as the source of truth, while using Jira REST
to verify the source and create the RHAISTRAT clone. Do not process any other
RFE, use dry-run mode, or merely describe what should happen.

The current working directory is `{run_dir}`. Keep all generated artifacts
under this workspace, especially `artifacts/strat-tasks/` and
`artifacts/strat-originals/`. Create the RHAISTRAT Jira issue and Cloners link,
then write the strategy stub and required snapshots. Complete the skill's
normal strategy-create workflow and report the created RHAISTRAT key.
"""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(STRAT_CREATOR_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("STRAT_CREATE_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])

    if on_event:
        on_event("", "Loaded strat-creator:strategy-create for the submitted RFE")
    process_env = _claude_env(
        STRAT_WORKSPACE_ROOT=str(run_dir),
        STRAT_PLUGIN_ROOT=str(STRAT_CREATOR_PLUGIN),
        STRAT_ARCHITECTURE_CONTEXT=str(run_dir / ".context" / "architecture-context"),
    )
    claude_run = _prepare_claude_run(feature_id, "strategy-create", "ci")
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env={**process_env, **claude_run.otel_env},
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    output_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            output_text += f"\n{text or line}"
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-2000:] if stderr else final_text[-2000:]
        raise RuntimeError(f"strat-creator strategy-create failed (exit {return_code}): {detail}")

    strat_path = None
    strat_key = None
    for candidate in sorted(strat_task_dir.glob("*.md"), key=lambda path: path.stat().st_mtime, reverse=True):
        metadata = _read_frontmatter(candidate)
        candidate_source = str(metadata.get("source_rfe", ""))
        candidate_key = str(metadata.get("jira_key", ""))
        if candidate_source == rfe_key and candidate_key.startswith("RHAISTRAT-"):
            strat_path = candidate
            strat_key = candidate_key
            break
    if not strat_key:
        key_match = re.search(r"\b(RHAISTRAT-\d+)\b", output_text)
        if key_match:
            strat_key = key_match.group(1)
    if not strat_key:
        raise RuntimeError("strategy-create completed but no RHAISTRAT key was found")
    return {
        "status": "ready",
        "jira_key": strat_key,
        "artifact_path": str(strat_path.relative_to(PROJECT_ROOT)) if strat_path else None,
        "summary": final_text[-2000:] if final_text else f"Created {strat_key}",
    }


async def _run_strat_cli(
    feature_id: str,
    skill_name: str,
    prompt: str,
    on_event: Callable[[str, str], None] | None = None,
    workspace_root: Path | None = None,
) -> tuple[str, str]:
    """Run one strat-creator skill in an explicitly selected mode workspace."""
    run_dir = workspace_root or _current_strat_workspace(feature_id)
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(STRAT_CREATOR_PLUGIN),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,Skill,TaskGet",
    ]
    model = os.getenv("STRAT_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])
    mode = "ci" if run_dir.is_relative_to(CI_WORKSPACE_ROOT) else "local"
    claude_run = _prepare_claude_run(feature_id, skill_name, mode)
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env=_claude_env(
                STRAT_WORKSPACE_ROOT=str(run_dir),
                STRAT_PLUGIN_ROOT=str(STRAT_CREATOR_PLUGIN),
                STRAT_ARCHITECTURE_CONTEXT=str(run_dir / ".context" / "architecture-context"),
                **claude_run.otel_env,
            ),
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    output_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            output_text += f"\n{text or line}"
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-2000:] if stderr else final_text[-2000:]
        raise RuntimeError(f"strat-creator skill failed (exit {return_code}): {detail}")
    return output_text, final_text


def _find_strategy_file(run_dir: Path, strat_key: str) -> Path:
    for root in (run_dir / "local" / "strat-tasks", run_dir / "artifacts" / "strat-tasks"):
        exact = root / f"{strat_key}.md"
        if exact.exists():
            return exact
        candidates = sorted(root.glob("*.md")) if root.exists() else []
        if candidates:
            return candidates[0]
    raise RuntimeError(f"Strategy artifact does not exist for {strat_key}")


async def refine_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
    mode: str | None = None,
) -> dict:
    run_dir = _ensure_strat_workspace(feature_id, "ci") if mode == "ci" else _current_strat_workspace(feature_id)
    strategy_path = _find_strategy_file(run_dir, strat_key)
    ci_simulation = mode == "ci" or not (run_dir / "local" / "strat-tasks").exists()
    execution_mode = "CI simulation" if ci_simulation else "human/local"
    prompt = f"""Run `/strat-creator:strategy-refine {strat_key}` for exactly this strategy.

The portal has already supplied the human-owned SME input in the strategy's
`## Staff Engineer / SME Input` section. Incorporate it and the existing
review feedback into the strategy. Do not ask questions, process another
strategy, or merely describe the result. Keep the business need verbatim and
write the refined strategy artifact in the workspace's active local/artifacts
    directory. This run is a {execution_mode}; preserve the corresponding
    artifact mode. The current strategy file is `{strategy_path.relative_to(run_dir)}`.
"""
    await _run_strat_cli(feature_id, "strategy-refine", prompt, on_event=on_event, workspace_root=run_dir)
    strategy_path = _find_strategy_file(run_dir, strat_key)
    markdown = _strip_frontmatter(strategy_path.read_text(encoding="utf-8")).strip()
    if "## Strategy" not in markdown:
        raise RuntimeError(f"strategy-refine did not produce a Strategy section in {strategy_path.relative_to(run_dir)}")
    return {
        "status": "ready",
        "artifact_path": str(strategy_path.relative_to(PROJECT_ROOT)),
        "markdown": markdown,
        "execution_mode": "ci-simulation" if ci_simulation else "human/local",
        "summary": "Strategy refined with architecture context and SME input",
    }


async def push_refined_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Run the CI pipeline's deterministic post-refine Jira push."""
    run_dir = _ensure_strat_workspace(feature_id, "ci")
    artifacts_dir = run_dir / "artifacts" / "strat-tasks"
    strategy_path = _find_strategy_file(run_dir, strat_key)
    script = STRAT_CREATOR_PLUGIN / "scripts" / "push_refined_strategies.py"
    command = [sys.executable, str(script), "--artifacts-dir", str(artifacts_dir)]
    process_run = _prepare_claude_run(feature_id, "push-refined-strategies", "ci")
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            process_run.wrap_command(command),
            cwd=str(run_dir),
            env=_claude_env(
                STRAT_WORKSPACE_ROOT=str(run_dir),
                STRAT_PLUGIN_ROOT=str(STRAT_CREATOR_PLUGIN),
                **process_run.otel_env,
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        process_run.raw_log.write(result.stdout or b"")
        process_run.raw_log.flush()
    finally:
        process_run.raw_log.close()
    output = (result.stdout or b"").decode(errors="replace").strip()
    if on_event and output:
        for line in output.splitlines():
            on_event("", line)
    if result.returncode != 0:
        raise RuntimeError(f"CI post-refine Jira push failed for {strat_key}: {output[-2000:]}")
    return {
        "status": "submitted",
        "artifact_path": str(strategy_path.relative_to(PROJECT_ROOT)),
        "execution_mode": "ci-simulation",
        "summary": output[-2000:] or f"Refined strategy pushed to Jira for {strat_key}",
    }


def newest_review_file(run_dir: Path, strat_key: str, since: float | None = None) -> Path | None:
    """Newest strategy review file in a workspace, optionally only one written at or after ``since``."""
    for root in (run_dir / "local" / "strat-reviews", run_dir / "artifacts" / "strat-reviews"):
        if not root.exists():
            continue
        candidates = sorted(root.glob(f"*{strat_key}*review.md"), key=lambda path: path.stat().st_mtime, reverse=True)
        if since is not None:
            # One second of slack for filesystems with coarse timestamps.
            candidates = [path for path in candidates if path.stat().st_mtime >= since - 1]
        if candidates:
            return candidates[0]
    return None


async def review_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
    mode: str | None = None,
) -> dict:
    run_dir = _ensure_strat_workspace(feature_id, "ci") if mode == "ci" else _current_strat_workspace(feature_id)
    strategy_path = _find_strategy_file(run_dir, strat_key)
    architecture_context = run_dir / ".context" / "architecture-context"
    ci_simulation = mode == "ci" or not (run_dir / "local" / "strat-tasks").exists()
    execution_mode = "CI simulation" if ci_simulation else "human/local"
    prompt = f"""Run `/strat-creator:strategy-review {strat_key} --architecture-context {architecture_context}` for exactly this strategy.

Score the current refined strategy, run the four independent prose reviews,
write the review artifact, and apply the normal Jira verdict label when this is
an artifact-mode run. This run is a {execution_mode}; preserve the corresponding
artifact mode. Do not ask questions, review another strategy, or merely
describe the result. The current strategy file is `{strategy_path.relative_to(run_dir)}`.
The architecture context is explicitly available at `{architecture_context}`;
all forked reviewers must use that feature-scoped path rather than resolving
`.context/architecture-context` from the plugin or portal root.
"""
    # Only a file written by this run is its result. An earlier review file
    # stays on disk, and reading it after a run that stopped early reports
    # that older verdict as this run's.
    started = datetime.now().timestamp()
    output_text, final_text = await _run_strat_cli(feature_id, "strategy-review", prompt, on_event=on_event, workspace_root=run_dir)
    review_path = newest_review_file(run_dir, strat_key, since=started)
    if not review_path:
        raise RuntimeError(f"strategy-review did not write a review file for {strat_key} in this run")
    metadata = _read_frontmatter(review_path)
    review_markdown = _strip_frontmatter(review_path.read_text(encoding="utf-8")).strip()
    needs_attention = metadata.get("needs_attention") is True or str(metadata.get("recommendation", "")).upper() in {"REVISE", "REJECT"}
    passed = not needs_attention
    score = metadata.get("total") or metadata.get("score")
    return {
        "status": "passed" if passed else "needs_revision",
        "pass": passed,
        "needs_attention": needs_attention,
        "score": score,
        "recommendation": metadata.get("recommendation"),
        "artifact_path": str(review_path.relative_to(PROJECT_ROOT)),
        "markdown": review_markdown,
        "execution_mode": "ci-simulation" if ci_simulation else "human/local",
        "stale": False,
        "summary": final_text[-2000:] if final_text else output_text[-2000:] or "Strategy review completed",
    }


async def re_evaluate_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Mirror strat-pipeline's reprocess flow: refine, push, then review."""
    if on_event:
        on_event("", "CI re-evaluation: Jira strategy refreshed; starting strategy-refine")
    refined = await refine_strategy(feature_id, strat_key, on_event=on_event, mode="ci")
    if on_event:
        on_event("", "CI re-evaluation: strategy-refine complete; pushing refined strategy to Jira")
    pushed = await push_refined_strategy(feature_id, strat_key, on_event=on_event)
    if on_event:
        on_event("", "CI re-evaluation: Jira push complete; starting strategy-review")
    reviewed = await review_strategy(feature_id, strat_key, on_event=on_event, mode="ci")
    reviewed["ci_refine"] = refined
    reviewed["ci_push"] = pushed
    reviewed["summary"] = (
        "CI re-evaluation completed: strategy-refine → Jira push → strategy-review\n"
        + reviewed.get("summary", "")
    ).strip()
    return reviewed


async def initial_ci_review_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Mirror the initial CI handoff: deterministic push, then review."""
    if on_event:
        on_event("", "Initial CI review: pushing refined strategy to Jira")
    pushed = await push_refined_strategy(feature_id, strat_key, on_event=on_event)
    if on_event:
        on_event("", "Initial CI review: Jira push complete; starting strategy-review")
    reviewed = await review_strategy(feature_id, strat_key, on_event=on_event, mode="ci")
    reviewed["ci_push"] = pushed
    reviewed["summary"] = (
        "Initial CI review completed: Jira push → strategy-review\n"
        + reviewed.get("summary", "")
    ).strip()
    return reviewed


async def push_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    run_dir = _ensure_strat_workspace(feature_id, "local")
    strategy_path = _find_strategy_file(run_dir, strat_key)
    prompt = f"""Run `/strat-creator:strategy-push {strat_key}` for exactly this local strategy.

Push the locally refined strategy to Jira and remove its current Jira review
verdict label so Jira can re-evaluate it. Do not ask questions or process another
strategy. The local strategy file is `{strategy_path.relative_to(run_dir)}`.
"""
    output_text, final_text = await _run_strat_cli(feature_id, "strategy-push", prompt, on_event=on_event, workspace_root=run_dir)
    _copy_local_strategy_to_ci(feature_id, strat_key)
    return {"status": "submitted", "summary": final_text[-2000:] if final_text else output_text[-2000:] or "Strategy pushed to Jira for review"}


async def pull_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    """Pull the post-CI Jira strategy into the human/local workspace."""
    run_dir = _ensure_strat_workspace(feature_id, "local")
    local_dir = run_dir / "local"
    prompt = f"""Run `/strat-creator:strategy-pull {strat_key}` for exactly this strategy.

Pull the current post-CI strategy and its review artifacts from Jira into the
absolute directory `{local_dir}`. Use the loaded skill's pull script with this
exact destination:

python3 {STRAT_CREATOR_PLUGIN}/scripts/pull_strategy.py {strat_key} --local-dir {local_dir}

Do not change directory to the portal root or plugin checkout. Do not use or
copy anything from the CI workspace. Do not ask questions; complete the pull
so the following sign-off step can read `{local_dir}/strat-tasks/{strat_key}.md`.
"""
    output_text, final_text = await _run_strat_cli(
        feature_id,
        "strategy-pull",
        prompt,
        on_event=on_event,
        workspace_root=run_dir,
    )
    strategy_path = run_dir / "local" / "strat-tasks" / f"{strat_key}.md"
    if not strategy_path.exists():
        raise RuntimeError(f"strategy-pull did not produce {strategy_path.relative_to(PROJECT_ROOT)}")
    return {
        "status": "pulled",
        "artifact_path": str(strategy_path.relative_to(PROJECT_ROOT)),
        "execution_mode": "human/local",
        "summary": final_text[-2000:] if final_text else output_text[-2000:] or f"Pulled {strat_key} from Jira",
    }


async def pull_strategy_direct(feature_id: str, strat_key: str) -> dict:
    """Pull the Jira strategy into the human/local workspace with strat-creator's
    pull script directly (deterministic; no Claude run). Used by Jira sync."""
    run_dir = _ensure_strat_workspace(feature_id, "local")
    local_dir = run_dir / "local"
    script = STRAT_CREATOR_PLUGIN / "scripts" / "pull_strategy.py"
    command = [sys.executable, str(script), strat_key, "--local-dir", str(local_dir)]
    process_run = _prepare_claude_run(feature_id, "strategy-pull-sync", "local")
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            process_run.wrap_command(command),
            cwd=str(run_dir),
            env=_claude_env(STRAT_WORKSPACE_ROOT=str(run_dir), STRAT_PLUGIN_ROOT=str(STRAT_CREATOR_PLUGIN), **process_run.otel_env),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        process_run.raw_log.write(result.stdout or b"")
        process_run.raw_log.flush()
    finally:
        process_run.raw_log.close()
    output = (result.stdout or b"").decode(errors="replace").strip()
    strategy_path = local_dir / "strat-tasks" / f"{strat_key}.md"
    if result.returncode != 0 or not strategy_path.exists():
        raise RuntimeError(f"pull_strategy.py failed for {strat_key}: {output[-2000:]}")
    return {
        "status": "pulled",
        "artifact_path": str(strategy_path.relative_to(PROJECT_ROOT)),
        "execution_mode": "human/local",
        "summary": output[-2000:] or f"Pulled {strat_key} from Jira",
    }


async def signoff_strategy(
    feature_id: str,
    strat_key: str,
    on_event: Callable[[str, str], None] | None = None,
) -> dict:
    run_dir = _ensure_strat_workspace(feature_id, "local")
    pulled = await pull_strategy(feature_id, strat_key, on_event=on_event)
    strategy_path = _find_strategy_file(run_dir, strat_key)
    prompt = f"""Run `/strat-creator:strategy-signoff {strat_key}` for exactly this strategy.

The portal user has explicitly confirmed final sign-off. Proceed without asking
for another confirmation. Validate the Jira rubric-pass precondition, push the
final local strategy content, post/attach the review, and add the
`strat-creator-human-sign-off` label. Do not process another strategy. The
local strategy file is `{strategy_path.relative_to(run_dir)}`.
    """
    output_text, final_text = await _run_strat_cli(feature_id, "strategy-signoff", prompt, on_event=on_event, workspace_root=run_dir)
    return {
        "status": "signed_off",
        "pulled": pulled,
        "artifact_path": str(strategy_path.relative_to(PROJECT_ROOT)),
        "summary": final_text[-2000:] if final_text else output_text[-2000:] or "Strategy signed off",
    }


async def assess_rfe(feature_id: str, rfe_markdown: str, on_event: Callable[[str, str], None] | None = None) -> dict:
    run_dir, rfe_path, _ = write_local_inputs(feature_id, rfe_markdown)
    relative_rfe = rfe_path.relative_to(run_dir)
    prompt = f"""Use the loaded `assess-rfe` skill now for a single local-file assessment.

Working directory: `{run_dir}`
Local RFE file, relative to that working directory: ./{relative_rfe}
The plugin is mounted at: {ASSESS_RFE_PLUGIN}
The skill definition is at: {ASSESS_RFE_SKILL / 'SKILL.md'}

Invoke the skill with:
/assess-rfe ./{relative_rfe}

This is a local file, not a Jira key. Follow the skill's single-input procedure,
score the file using its bundled rubric, and write the required `.result.md`
artifact into `tmp/rfe-assess/single/`. Do not search for another copy of the
skill, do not fetch Jira, and do not stop after describing the procedure."""
    command = [
        _claude_binary(),
        "--dangerously-skip-permissions",
        "--print",
        "--output-format",
        "stream-json",
        "--include-partial-messages",
        "--include-hook-events",
        "--verbose",
        "--plugin-dir",
        str(ASSESS_RFE_PLUGIN),
        "--add-dir",
        str(ASSESS_RFE_SKILL),
        "--add-dir",
        str(run_dir / "tmp" / "rfe-assess"),
        "--setting-sources",
        "project",
        "--allowed-tools",
        "Read,Write,Edit,Glob,Grep,Bash,Agent,TaskGet",
    ]
    model = os.getenv("RFE_ASSESS_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL")
    if model:
        command.extend(["--model", model])
    command.extend(["--", prompt])

    if on_event:
        on_event("", "Loaded assess-rfe plugin via Claude CLI")
    claude_run = _prepare_claude_run(feature_id, "assess-rfe", "local")
    raw_log = claude_run.raw_log
    try:
        process = await asyncio.create_subprocess_exec(
            *claude_run.wrap_command(command),
            cwd=str(run_dir),
            env=_claude_env(**claude_run.otel_env),
            limit=CLAUDE_STREAM_LIMIT,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except BaseException:
        raw_log.close()
        raise
    ACTIVE_PROCESSES[feature_id] = process
    stderr_task = asyncio.create_task(process.stderr.read())
    final_text = ""
    assert process.stdout is not None
    try:
        async for raw_line in _logged_stdout(process, raw_log):
            line = raw_line.decode(errors="replace").strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                text = line
            else:
                text = _cli_event_text(payload)
            if on_event:
                # The final result repeats the assistant response; keep it for
                # fallback parsing, but do not show it as another live message.
                parsed_text = "" if isinstance(payload, dict) and payload.get("type") == "result" else text
                on_event(line, parsed_text)
            if text:
                final_text = text
    except asyncio.CancelledError:
        await cancel_active_process(feature_id)
        stderr_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await stderr_task
        raise
    finally:
        ACTIVE_PROCESSES.pop(feature_id, None)
        raw_log.close()
    return_code = await process.wait()
    stderr = (await stderr_task).decode(errors="replace").strip()
    if return_code != 0:
        detail = stderr[-1500:] if stderr else final_text[-1500:]
        raise RuntimeError(f"Claude CLI assessment failed (exit {return_code}): {detail}")
    return _parse_result(run_dir / "tmp" / "rfe-assess" / "single", final_text)
