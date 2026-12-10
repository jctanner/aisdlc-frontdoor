import asyncio
import base64
import contextlib
import hashlib
import json
import os
import shutil
import threading
import time
import uuid
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
import re
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = PROJECT_ROOT / "workspace"
LOCAL_WORKSPACE_ROOT = WORKSPACE_ROOT / "local"
CI_WORKSPACE_ROOT = WORKSPACE_ROOT / "ci"
LEGACY_LOCAL_WORKSPACE_ROOT = PROJECT_ROOT / "workspace.local"
LEGACY_CI_WORKSPACE_ROOT = PROJECT_ROOT / "workspace.ci"

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from agent_runner import assess_rfe as run_local_rfe_assessment
from agent_runner import cancel_active_process
from agent_runner import prepare_rfe as prepare_local_rfe
from agent_runner import review_rfe as review_local_rfe
from agent_runner import submit_rfe as submit_local_rfe
from agent_runner import run_rfe_quality_gate
from agent_runner import create_strategy as create_local_strategy
from agent_runner import refine_strategy as refine_local_strategy
from agent_runner import initial_ci_review_strategy
from agent_runner import re_evaluate_strategy as re_evaluate_ci_strategy
from agent_runner import review_strategy as review_local_strategy
from agent_runner import push_strategy as push_local_strategy
from agent_runner import pull_strategy as pull_local_strategy
from agent_runner import pull_strategy_direct
from agent_runner import signoff_strategy as signoff_local_strategy
from agent_runner import run_epic_decomposition


app = FastAPI(title="AI SDLC Front Door API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5137", "http://127.0.0.1:5137"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

RFE_RUBRIC_PASS = "rfe-creator-autofix-rubric-pass"


def normalize_product_documentation_required(value: object) -> str | None:
    if value is True or value == "True":
        return "True"
    if value is False or value == "False":
        return "False"
    if isinstance(value, dict):
        return normalize_product_documentation_required(value.get("value") or value.get("name"))
    return None


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def strip_frontmatter(markdown: str) -> str:
    match = re.match(r"^---\s*\n.*?\n---\s*\n", markdown, re.DOTALL)
    return markdown[match.end():] if match else markdown


def activity(text: str, kind: str = "done") -> dict:
    return {"text": text, "kind": kind, "at": "just now"}


def workflow(rfe_state: str, strat_state: str | None = None, target_version: str | None = None, rfe_labels: list[str] | None = None, preview_status: str | None = None, preview_review_status: str | None = None, product_documentation_required: str | None = None) -> list[dict]:
    gate_passes = bool(target_version) and normalize_product_documentation_required(product_documentation_required) in {"True", "False"} and RFE_RUBRIC_PASS in (rfe_labels or [])
    rfe_submitted = rfe_state == "Submitted"
    rfe_ci_passed = rfe_submitted and RFE_RUBRIC_PASS in (rfe_labels or [])
    # The local assessment promotes the RFE state to Approved. Keep the
    # grouped local stage active until Jira submission, but expose completion
    # for each individual skill inside that stage.
    rfe_intent_done = rfe_state != "Draft"
    rfe_assessment_done = rfe_state in {"Approved", "Submitted"}
    rfe_creation_done = rfe_submitted or preview_status in {"ready", "stale"} or preview_review_status in {"running", "passed", "needs_revision"}
    rfe_review_done = rfe_submitted or preview_review_status in {"passed", "needs_revision"}
    rfe_submission_ready = rfe_review_done and preview_review_status == "passed" and not rfe_submitted
    rfe_local_skill_states = [
        "done" if rfe_intent_done else "active",
        "done" if rfe_assessment_done else "active" if rfe_intent_done else "waiting",
        "done" if rfe_creation_done else "active" if rfe_assessment_done else "waiting",
        "done" if rfe_review_done else "active" if rfe_creation_done else "waiting",
        "done" if rfe_submitted else "active" if rfe_submission_ready else "waiting",
    ]
    initial_review_done = strat_state in {"Needs SME input", "Needs refinement", "STRAT refinement running", "STRAT refinement complete", "STRAT refinement failed", "STRAT refinement cancelled", "STRAT review running", "STRAT review failed", "STRAT needs SME input", "Ready to push to Jira", "STRAT push running", "Ready for sign-off", "STRAT ready for sign-off", "Awaiting Jira review", "STRAT Jira review running", "STRAT Jira review failed", "STRAT sign-off running", "STRAT signoff failed", "Feature ready", "STRAT feature-ready", "EPIC decomposition running", "EPIC decomposition failed", "EPIC submission running", "EPIC submission failed", "Epics submitted"}
    refinement_active = strat_state in {"Needs refinement", "Refining", "STRAT refinement running", "STRAT refinement complete", "STRAT refinement failed", "STRAT refinement cancelled", "STRAT review running", "STRAT review failed", "STRAT needs SME input"}
    sme_active = strat_state in {"Needs SME input", "STRAT needs SME input", "STRAT input saved"}
    review_active = strat_state == "STRAT review running"
    push_active = strat_state in {"Ready to push to Jira", "STRAT push running"}
    # Once the strategy has reached sign-off or the later Epic stage, the
    # earlier human/local stage remains complete.  Keep these states in one
    # set so starting or failing Epic creation cannot make SME input appear
    # unfinished again after a refresh.
    strat_post_signoff = strat_state in {
        "Feature ready",
        "STRAT feature-ready",
        "EPIC decomposition running",
        "EPIC decomposition failed",
        "EPIC submission running",
        "EPIC submission failed",
        "Epics submitted",
    }
    push_done = strat_state in {"Awaiting Jira review", "Ready for sign-off", "STRAT ready for sign-off", "STRAT sign-off running", "STRAT signoff failed"} or strat_post_signoff
    human_strat_active = sme_active or refinement_active or push_active
    human_strat_done = push_done
    human_strat_state = "active" if human_strat_active else "done" if human_strat_done else "locked"
    jira_review_active = strat_state in {"Awaiting Jira review", "Jira review", "STRAT awaiting Jira review", "STRAT Jira review running", "STRAT Jira review failed"}
    jira_review_done = strat_state in {"Ready for sign-off", "STRAT ready for sign-off", "STRAT sign-off running", "STRAT signoff failed"} or strat_post_signoff
    signoff_active = strat_state in {"Ready for sign-off", "STRAT ready for sign-off", "STRAT sign-off running", "STRAT signoff failed"}
    signoff_done = strat_state in {"Feature ready", "STRAT feature-ready", "EPIC decomposition running", "EPIC decomposition failed", "EPIC submission running", "EPIC submission failed", "Epics submitted"}
    epic_active = strat_state in {"Feature ready", "STRAT feature-ready", "EPIC decomposition running", "EPIC decomposition failed", "EPIC submission running", "EPIC submission failed"}
    epic_done = strat_state == "Epics submitted"
    initial_strat_active = strat_state in {"STRAT creation running", "STRAT initial refinement running", "STRAT initial review running", "STRAT initial refinement complete"}
    initial_strat_skill_states = ["waiting", "waiting", "waiting", "waiting"]
    if strat_state in {"STRAT creation running"}:
        initial_strat_skill_states = ["active", "waiting", "waiting", "waiting"]
    elif strat_state in {"STRAT initial refinement running"}:
        initial_strat_skill_states = ["done", "active", "waiting", "waiting"]
    elif strat_state in {"STRAT initial refinement complete"}:
        # strategy-refine has completed; the deterministic CI push happens
        # when the user starts the initial review action.
        initial_strat_skill_states = ["done", "done", "active", "waiting"]
    elif strat_state in {"STRAT initial review running"}:
        initial_strat_skill_states = ["done", "done", "done", "active"]
    elif initial_review_done:
        initial_strat_skill_states = ["done", "done", "done", "done"]
    initial_strat_state = (
        "active" if initial_strat_active else
        "done" if initial_review_done else
        "active" if gate_passes else
        "waiting" if rfe_state == "Submitted" else
        "locked"
    )
    return [
        {
            "label": "Create and submit RFE (human/local)",
            "skills": ["Human input", "/assess-rfe:assess-rfe", "/rfe-creator:rfe.create", "/rfe-creator:rfe-review", "/rfe-creator:rfe-submit"],
            "skill_states": rfe_local_skill_states,
            "state": "done" if rfe_submitted else "active",
        },
        {
            "label": "RFE quality gate (CI)",
            "skills": ["/rfe-creator:rfe.auto-fix", "scripts/submit.py --auto-approve"],
            "skill_states": (
                ["done", "done"] if rfe_ci_passed else
                ["active", "waiting"] if rfe_submitted else
                ["waiting", "waiting"]
            ),
            "state": "done" if rfe_ci_passed else "active" if rfe_submitted else "waiting",
        },
        {
            "label": "Approval (human)",
            "skills": ["Human approval"],
            "state": "done" if gate_passes else "active" if rfe_ci_passed else "waiting",
        },
        {"label": "Create initial STRAT (CI)", "skills": ["/strat-creator:strategy-create", "/strat-creator:strategy-refine", "push_refined_strategies.py", "/strat-creator:strategy-review"], "skill_states": initial_strat_skill_states, "state": initial_strat_state},
        {"label": "SME input (human/local)", "skills": ["/strat-creator:strategy-pull", "Human input", "/strat-creator:strategy-refine", "/strat-creator:strategy-review", "/strat-creator:strategy-push"], "state": human_strat_state},
        {"label": "CI re-evaluation: refine → review", "skills": ["/strat-creator:strategy-refine", "push_refined_strategies.py", "/strat-creator:strategy-review"], "state": "active" if jira_review_active else "done" if jira_review_done else "waiting"},
        {"label": "Sign off STRAT (human)", "skills": ["/strat-creator:strategy-pull", "/strat-creator:strategy-signoff"], "state": "active" if signoff_active else "done" if signoff_done else "locked"},
        {"label": "Create epics (CI)", "skills": ["epic-creator/scripts/fetch_strategy.py", "epic-creator/scripts/fetch-architecture-context.sh", "epic-creator/scripts/fetch_components.py", "/epic-creator:epic-decompose", "epic-creator/scripts/submit.py"], "skill_states": (["done", "done", "done", "done", "done"] if epic_done else ["waiting", "waiting", "waiting", "active", "waiting"] if epic_active else ["waiting", "waiting", "waiting", "waiting", "waiting"]), "state": "done" if epic_done else "active" if epic_active else "waiting"},
    ]


def feature(
    feature_id: str,
    title: str,
    description: str,
    rfe_key: str,
    rfe_state: str,
    strat_key: str | None,
    state: str,
    next_action: str,
    *,
    rfe_input: dict | None = None,
    local_rfe_id: str | None = None,
    target_version: str | None = None,
    product_documentation_required: str | None = None,
    rfe_labels: list[str] | None = None,
    sme_input: str = "",
) -> dict:
    strat_state = "Needs SME input" if strat_key else None
    return {
        "id": feature_id,
        "title": title,
        "description": description,
        "rfe": {
            "key": rfe_key,
            "local_id": local_rfe_id,
            "state": rfe_state,
            "input": rfe_input or {},
            "target_version": target_version,
            "product_documentation_required": normalize_product_documentation_required(product_documentation_required),
            "labels": rfe_labels or [],
            "assessment": None,
            "preview": None,
        },
        "strat": {"key": strat_key, "state": strat_state, "sme_input": sme_input} if strat_key else None,
        "epics": {"status": "not_started"} if strat_key else None,
        "state": state,
        "next_action": next_action,
        "mode": "strat" if strat_key else "rfe",
        "revision": 1,
        "updated_at": now(),
        "workflow": workflow(rfe_state, strat_state, target_version, rfe_labels, product_documentation_required=product_documentation_required),
        "activity": [activity("Feature loaded from Jira")],
        "conversation": [
            {"author": "Coordinator", "kind": "agent", "text": "I can keep the RFE and its STRAT aligned while you review the human-owned inputs."},
            {"author": "James Tanner", "kind": "human", "text": "Show me the next decision I need to make."},
        ],
        "decisions": [
            {"text": "Business need remains the authoritative input", "status": "accepted"},
            {"text": "Generated strategy requires SME review", "status": "open" if strat_key else "waiting"},
        ],
    }


FEATURES: dict[str, dict] = {}

JIRA_ISSUE_FIELDS = [
    "summary",
    "description",
    "status",
    "labels",
    "fixVersions",
    "issuelinks",
    "issuetype",
    "priority",
    "customfield_10855",
    "customfield_10665",
    "attachment",
    "created",
    "updated",
]


def _jira_request(path: str, *, payload: dict | None = None, method: str | None = None) -> dict:
    """Read Jira data through the emulator's REST API."""
    server = os.getenv("JIRA_SERVER", "").rstrip("/")
    if not server:
        raise RuntimeError("JIRA_SERVER is not configured")
    user = os.getenv("JIRA_USER", "")
    token = os.getenv("JIRA_TOKEN", "")
    headers = {"Accept": "application/json"}
    if user or token:
        credentials = base64.b64encode(f"{user}:{token}".encode()).decode()
        headers["Authorization"] = f"Basic {credentials}"
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{server}{path}", data=body, headers=headers, method=method or ("POST" if body else "GET"))
    with urllib.request.urlopen(request, timeout=3) as response:
        content = response.read().decode()
        return json.loads(content) if content else {}


def _jira_search(jql: str) -> list[dict]:
    result = _jira_request(
        "/rest/api/2/search",
        payload={"jql": jql, "startAt": 0, "maxResults": 100, "fields": JIRA_ISSUE_FIELDS},
    )
    return result.get("issues", [])


def _jira_attach(issue_key: str, path: Path) -> None:
    """Attach a file to a Jira issue (multipart upload)."""
    server = os.getenv("JIRA_SERVER", "").rstrip("/")
    if not server:
        raise RuntimeError("JIRA_SERVER is not configured")
    boundary = uuid.uuid4().hex
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
        "Content-Type: text/markdown\r\n\r\n"
    ).encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    credentials = base64.b64encode(f"{os.getenv('JIRA_USER', '')}:{os.getenv('JIRA_TOKEN', '')}".encode()).decode()
    request = urllib.request.Request(
        f"{server}/rest/api/2/issue/{issue_key}/attachments",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
            "X-Atlassian-Token": "no-check",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()


def _local_strategy_sha256(feature_id: str, strat_key: str) -> str | None:
    """Hash of the local strategy's body (frontmatter excluded), or None."""
    path = LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks" / f"{strat_key}.md"
    if not path.exists():
        return None
    return hashlib.sha256(strip_frontmatter(path.read_text(encoding="utf-8")).strip().encode("utf-8")).hexdigest()


def _plugin_revisions() -> dict:
    """Plugin commits baked into the image, when the deployment provides them."""
    lock = os.getenv("FRONTDOOR_PLUGINS_LOCK")
    if not lock or not Path(lock).is_file():
        return {}
    try:
        data = json.loads(Path(lock).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {entry.get("name"): entry.get("patched_commit") for entry in data.get("plugins", []) if entry.get("name")}


def _carry_sme_review_verdict(item: dict, feature_id: str, strat_key: str) -> tuple[dict | None, str]:
    """Publish the passing SME-round review as the Jira verdict after a push.

    The service ran that review with the same pinned plugins, model and
    rubric that a CI re-evaluation would use, on the content now in Jira, so
    repeating refine and review in CI adds nothing. Carry the verdict only
    when the pushed strategy is byte-for-byte the reviewed one; otherwise
    the caller falls back to the CI re-evaluation.
    Returns (provenance, "") on success or (None, reason).
    """
    strat = item.get("strat") or {}
    review = strat.get("review") or {}
    if not review.get("pass") or review.get("stale") or review.get("execution_mode") != "human/local":
        return None, "the latest review is not a current, passing SME-round review"
    reviewed = review.get("strategy_sha256")
    pushed = _local_strategy_sha256(feature_id, strat_key)
    if not reviewed or reviewed != pushed:
        return None, "the pushed strategy differs from the reviewed one"
    review_path = PROJECT_ROOT / review["artifact_path"] if review.get("artifact_path") else None
    if not review_path or not review_path.is_file():
        return None, "the review file is missing"
    provenance = {
        "source": "sme-review",
        "strategy_sha256": reviewed,
        "review_sha256": hashlib.sha256(review_path.read_bytes()).hexdigest(),
        "review_job_id": review.get("job_id"),
        "score": review.get("score"),
        "model": os.getenv("STRAT_MODEL") or os.getenv("ANTHROPIC_DEFAULT_OPUS_MODEL") or "",
        "plugins": _plugin_revisions(),
        "published_at": now(),
    }
    comment = "\n".join([
        f"[AI SDLC Front Door] Strategy review - APPROVE (score {review.get('score') or '?'}/8)",
        "",
        "Verdict from the Staff Engineer / SME refinement review, published with the pushed strategy.",
        "CI re-evaluation was skipped: the pushed strategy is the reviewed one.",
        f"Strategy SHA-256: {reviewed}",
        f"Review: attached {review_path.name} (SHA-256 {provenance['review_sha256']})",
        f"Model: {provenance['model'] or 'default'}",
        "Plugins: " + (", ".join(f"{name}@{(commit or '')[:12]}" for name, commit in provenance["plugins"].items()) or "unrecorded"),
    ])
    try:
        _jira_attach(strat_key, review_path)
        _jira_request(f"/rest/api/2/issue/{strat_key}/comment", payload={"body": comment})
        _jira_request(
            f"/rest/api/2/issue/{strat_key}",
            payload={"update": {"labels": [{"remove": "strat-creator-needs-attention"}, {"add": "strat-creator-rubric-pass"}]}},
            method="PUT",
        )
        labels = _jira_strategy_labels(strat_key)
    except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
        return None, f"publishing the verdict to Jira failed: {exc}"
    if "strat-creator-rubric-pass" not in labels or "strat-creator-needs-attention" in labels:
        return None, "Jira did not show the rubric-pass label after publication"
    return provenance, ""


def _annotate_workflow(item: dict, steps: list[dict]) -> list[dict]:
    """Show the CI re-evaluation as skipped when the SME review verdict was carried."""
    if ((item.get("strat") or {}).get("verdict") or {}).get("source") != "sme-review":
        return steps
    for step in steps:
        if step.get("label") == "CI re-evaluation: refine → review" and step.get("state") == "done":
            step["state"] = "skipped"
            step["skill_states"] = ["skipped"] * len(step.get("skills") or [])
    return steps


def _jira_epic_snapshot(strat_key: str) -> dict:
    """Read child RHAI Epics through Jira REST for lifecycle reconciliation."""
    issues = _jira_search(f"parent = {strat_key} AND issuetype = Epic ORDER BY created ASC")
    return {
        "status": "submitted" if issues else "not_started",
        "jira_epics": [
            {
                "key": issue.get("key"),
                "summary": (issue.get("fields") or {}).get("summary", ""),
                "status": ((issue.get("fields") or {}).get("status") or {}).get("name", ""),
                "labels": (issue.get("fields") or {}).get("labels") or [],
            }
            for issue in issues
            if issue.get("key")
        ],
    }


EPIC_ELIGIBLE_STATES = {"Feature ready", "STRAT feature-ready", "EPIC decomposition running", "EPIC decomposition failed", "EPIC submission running", "EPIC submission failed", "Epics submitted"}


def _refresh_epic_state(item: dict) -> None:
    """Reconcile the epic stage from Jira without opening the emulator DB."""
    strat = item.get("strat") or {}
    strat_key = strat.get("key")
    if not strat_key:
        return
    # Features created before their STRAT store ``epics: None``; setdefault
    # would return that None once the STRAT key appears.
    epics = item.get("epics") or {"status": "not_started"}
    item["epics"] = epics
    # Migrate output written by older Epic runs, which stored the combined
    # stream under ``submission``.  This keeps interrupted/completed runs
    # inspectable after the live-stream storage fix.
    submission_output = epics.get("submission") or {}
    if not epics.get("stdout") and submission_output.get("stdout"):
        epics["stdout"] = submission_output["stdout"]
    if not epics.get("parsed_stdout") and submission_output.get("parsed_stdout"):
        epics["parsed_stdout"] = submission_output["parsed_stdout"]
    if not _epic_refresh_eligible(item):
        return
    if epics.get("status") == "running":
        try:
            active = epics.get("job_id") in EPIC_TASKS and not EPIC_TASKS[epics.get("job_id")].done()
        except NameError:
            active = False
        if active:
            epics.pop("summary", None)
            item["mode"] = "epic"
        if not active:
            epics.update({"status": "error", "summary": "Epic CI stage was interrupted by a backend restart. Retry it when ready."})
            if strat.get("state") in {"EPIC decomposition running", "EPIC submission running"}:
                strat["state"] = "EPIC decomposition failed"
                item["state"] = "Epic CI stage failed"
                item["next_action"] = "Retry epic creation (CI)"
    # Jira is read by the background sync, never here.
    snapshot = JIRA_STATE["epics"].get(strat_key)
    if snapshot is None or not _jira_state_fresh_for(item.get("id", "")):
        return
    if snapshot.get("status") == "submitted":
        epics.update(snapshot)
        epics["status"] = "submitted"
        if strat.get("state") not in {"EPIC decomposition running", "EPIC submission running"}:
            strat["state"] = "Epics submitted"
            item["state"] = "Epics created"
            item["next_action"] = "Review created epics"
    elif strat.get("state") in {"Feature ready", "STRAT feature-ready"} and epics.get("status") in {"not_started", None}:
        item["next_action"] = "Create epics (CI)"
        item["mode"] = "epic"


def _jira_project_versions(project_key: str) -> list[str]:
    result = _jira_request(f"/rest/api/2/project/{project_key}")
    return [version["name"] for version in result.get("versions", []) if version.get("name")]


def _jira_update_rfe(rfe_key: str, target_version: str, product_documentation_required: str) -> None:
    _jira_request(
        f"/rest/api/2/issue/{rfe_key}",
        method="PUT",
        payload={
            "fields": {
                "fixVersions": [{"name": target_version}],
                "customfield_10855": [{"name": target_version}],
                "customfield_10665": {"value": product_documentation_required},
            }
        },
    )


def _jira_strategy_labels(strat_key: str) -> list[str]:
    issue = _jira_request(f"/rest/api/2/issue/{strat_key}")
    return issue.get("fields", {}).get("labels") or []


def _jira_text(value: object) -> str:
    """Flatten Jira's ADF or plain-text description for the list view."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if isinstance(value.get("text"), str):
            return value["text"]
        return " ".join(filter(None, (_jira_text(child) for child in value.get("content", []))))
    if isinstance(value, list):
        return " ".join(filter(None, (_jira_text(child) for child in value)))
    return ""


def _jira_adf_to_markdown(node: object, list_depth: int = 0) -> str:
    """Translate Jira ADF using the same semantics as strategy-pull."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_jira_adf_to_markdown(item, list_depth) for item in node)
    if not isinstance(node, dict):
        return ""
    node_type = node.get("type", "")
    content = node.get("content", [])
    attrs = node.get("attrs", {})
    if node_type == "doc":
        return _jira_adf_to_markdown(content, list_depth)
    if node_type == "text":
        text = node.get("text", "")
        for mark in node.get("marks", []):
            mark_type = mark.get("type", "")
            if mark_type == "strong":
                text = f"**{text}**"
            elif mark_type == "em":
                text = f"*{text}*"
            elif mark_type == "code":
                text = f"`{text}`"
            elif mark_type == "strike":
                text = f"~~{text}~~"
            elif mark_type == "link":
                text = f"[{text}]({mark.get('attrs', {}).get('href', '')})"
        return text
    if node_type == "paragraph":
        return f"{_jira_adf_to_markdown(content, list_depth)}\n\n"
    if node_type == "heading":
        level = attrs.get("level", 1)
        return f"{'#' * level} {_jira_adf_to_markdown(content, list_depth).strip()}\n\n"
    if node_type == "bulletList":
        result = _jira_adf_to_markdown(content, list_depth)
        return f"{result}\n" if list_depth == 0 else result
    if node_type == "orderedList":
        result = []
        for index, item in enumerate(content, 1):
            text = _jira_adf_to_markdown(item.get("content", []), list_depth + 1).strip()
            result.append(f"{'  ' * list_depth}{index}. {text}\n")
        return "".join(result) + ("\n" if list_depth == 0 else "")
    if node_type == "listItem":
        parts = []
        for child in content:
            child_type = child.get("type", "")
            rendered = _jira_adf_to_markdown(child, list_depth)
            parts.append(rendered if child_type in {"bulletList", "orderedList"} else rendered.strip())
        first, *rest = parts or [""]
        return f"{'  ' * list_depth}- {first}\n{''.join(rest)}"
    if node_type == "codeBlock":
        language = attrs.get("language", "")
        return f"```{language}\n{_jira_adf_to_markdown(content, list_depth)}\n```\n\n"
    if node_type == "blockquote":
        lines = _jira_adf_to_markdown(content, list_depth).strip().splitlines()
        return "\n".join(f"> {line}" for line in lines) + "\n\n"
    if node_type == "rule":
        return "---\n\n"
    return _jira_adf_to_markdown(content, list_depth)


def _restore_strategy_headings(markdown: str) -> str:
    """Recover obvious template headings from legacy flattened Jira text."""
    headings = {
        "Business Need (from RFE)",
        "Strategy (AI Generated by Agentic SDLC Pipeline)",
        "Technical Approach",
        "Affected Components",
        "Impacted Teams",
        "High Level Requirements",
        "Dependencies",
        "Non-Functional Requirements",
        "Out-of-Scope",
        "Acceptance Criteria (Proposed -- requires PM/Engineering validation)",
        "Effort Estimate",
        "Risks",
        "Assumptions",
        "Open Questions",
        "Supporting Documentation",
        "Prerequisites & Process Gates",
        "Staff Engineer / SME Input",
    }
    lines = []
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped in headings and not stripped.startswith("#"):
            line = f"## {stripped}"
        lines.append(line)
    return "\n".join(lines)


def _jira_attachment_bytes(content_url: str) -> bytes:
    server = os.getenv("JIRA_SERVER", "").rstrip("/")
    user = os.getenv("JIRA_USER", "")
    token = os.getenv("JIRA_TOKEN", "")
    headers = {"Accept": "*/*"}
    if user or token:
        credentials = base64.b64encode(f"{user}:{token}".encode()).decode()
        headers["Authorization"] = f"Basic {credentials}"
    request = urllib.request.Request(content_url, headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def _jira_strategy_markdown(strat_key: str, fields: dict) -> str:
    description = _jira_adf_to_markdown(fields.get("description")).strip()
    attachments = fields.get("attachment") or []
    attachment_name = f"{strat_key}-strategy.md"
    attachment = next((item for item in attachments if item.get("filename") == attachment_name), None)
    if attachment and attachment.get("content"):
        try:
            full_strategy = _jira_attachment_bytes(attachment["content"]).decode("utf-8").strip()
        except (OSError, UnicodeError, urllib.error.URLError, urllib.error.HTTPError):
            full_strategy = ""
        if full_strategy:
            heading = "## Strategy (AI Generated by Agentic SDLC Pipeline)"
            if heading in description:
                description = re.sub(
                    r"## Strategy \(AI Generated by Agentic SDLC Pipeline\).*?(?=\n## (?!#)|\Z)",
                    full_strategy + "\n",
                    description,
                    flags=re.DOTALL,
                )
            else:
                description = f"{description}\n\n{full_strategy}".strip()
    return _restore_strategy_headings(description)


def _jira_markdown(value: object) -> str:
    """Preserve headings and list structure when Jira returns ADF."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(_jira_markdown(child) for child in value)
    if not isinstance(value, dict):
        return ""
    if isinstance(value.get("text"), str):
        return value["text"]
    node_type = value.get("type")
    content = "".join(_jira_markdown(child) for child in value.get("content", []))
    if node_type == "heading":
        level = int(value.get("attrs", {}).get("level", 2))
        return f"{'#' * level} {content.strip()}\n\n"
    if node_type == "paragraph":
        return f"{content.strip()}\n\n"
    if node_type == "listItem":
        return f"- {content.strip()}\n"
    return content


def _jira_sme_input(description: str) -> str:
    """Extract actionable SME guidance from a Jira STRAT description."""
    match = re.search(r"^(?:#+\s*)?Staff Engineer / SME Input\s*\n(.*)\Z", description, re.DOTALL | re.MULTILINE | re.IGNORECASE)
    if not match:
        return ""
    content = re.sub(r"<!--.*?-->", "", match.group(1), flags=re.DOTALL).strip()
    normalized = " ".join(content.strip("*").split())
    if not normalized or normalized.lower().startswith("add technical corrections, architectural direction, component preferences, or domain expertise below"):
        return ""
    return content


def _linked_issue_key(issue: dict, project: str) -> str | None:
    for link in issue.get("fields", {}).get("issuelinks", []) or []:
        for side in ("inwardIssue", "outwardIssue"):
            candidate = (link.get(side) or {}).get("key", "")
            if candidate.startswith(f"{project}-"):
                return candidate
    return None


def _jira_feature(issue: dict, strategies: dict[str, dict]) -> dict:
    fields = issue.get("fields", {})
    key = issue.get("key", "")
    strat_key = _linked_issue_key(issue, "RHAISTRAT")
    strat_issue = strategies.get(strat_key or "")
    target_versions = fields.get("fixVersions") or fields.get("customfield_10855") or []
    target_version = (target_versions[0].get("name") if target_versions else None) or None
    labels = fields.get("labels") or []
    product_documentation_required = normalize_product_documentation_required(fields.get("customfield_10665"))
    strat = {"key": strat_key, "state": "Needs SME input", "sme_input": ""} if strat_key else None
    gate_passes = bool(target_version) and product_documentation_required in {"True", "False"} and RFE_RUBRIC_PASS in labels
    state = "STRAT linked" if strat else "Ready for STRAT" if gate_passes else "RFE submitted"
    next_action = (
        "Add Staff Engineer / SME Input"
        if strat
        else "Clone RFE into STRAT"
        if gate_passes
        else "Approve request"
    )
    item = feature(
        f"jira-{key.lower()}",
        fields.get("summary") or key,
        _jira_text(fields.get("description")) or "Jira-backed RFE",
        key,
        "Submitted",
        strat_key,
        state,
        next_action,
        target_version=target_version,
        product_documentation_required=product_documentation_required,
        rfe_labels=labels,
    )
    item["rfe"]["jira_status"] = (fields.get("status") or {}).get("name", "")
    item["rfe"]["jira_updated_at"] = fields.get("updated")
    item["activity"] = [activity(f"Loaded {key} from Jira")]
    item["conversation"] = [{"author": "Jira", "kind": "agent", "text": f"{key} is the system-of-record RFE."}]
    if strat_issue:
        strat_fields = strat_issue.get("fields", {})
        strat_labels = strat_fields.get("labels") or []
        strat_description = _jira_strategy_markdown(strat_key, strat_fields)
        sme_input = _jira_sme_input(strat_description)
        verdict = next((label for label in ("strat-creator-rubric-pass", "strat-creator-needs-attention") if label in strat_labels), None)
        refined = "strat-creator-auto-refined" in strat_labels
        human_signed_off = "strat-creator-human-sign-off" in strat_labels
        if human_signed_off:
            strat_state = "Feature ready"
            strat_next_action = "Feature ready"
        elif verdict == "strat-creator-rubric-pass":
            strat_state = "Ready for sign-off"
            strat_next_action = "Sign off STRAT"
        elif verdict == "strat-creator-needs-attention":
            strat_state = "Needs refinement"
            strat_next_action = "Refine strategy"
        elif sme_input and refined:
            strat_state = "Awaiting Jira review"
            strat_next_action = "Run CI re-evaluation (refine → review)"
        elif sme_input:
            strat_state = "Needs refinement"
            strat_next_action = "Refine strategy"
        else:
            strat_state = "Needs SME input"
            strat_next_action = "Add Staff Engineer / SME Input"
        item["strat"].update({
            "state": strat_state,
            "sme_input": sme_input,
            "jira_status": (strat_fields.get("status") or {}).get("name", ""),
            "jira_labels": strat_labels,
        })
        if human_signed_off:
            try:
                item["epics"] = _jira_epic_snapshot(strat_key)
            except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError):
                item["epics"] = {"status": "unknown", "jira_epics": []}
            if item["epics"].get("status") == "submitted":
                strat_state = "Epics submitted"
                strat_next_action = "Review created epics"
                item["strat"]["state"] = strat_state
                item["state"] = "Epics created"
                item["next_action"] = strat_next_action
                item["mode"] = "epic"
            else:
                item["next_action"] = "Create epics (CI)"
                item["mode"] = "epic"
        if strat_description:
            item["strat"]["strategy_markdown"] = strat_description
        if sme_input and refined or verdict:
            item["strat"]["push"] = {"status": "submitted", "summary": "Recovered from Jira"}
        if verdict:
            review = {
                "status": "passed" if verdict == "strat-creator-rubric-pass" else "needs_revision",
                "pass": verdict == "strat-creator-rubric-pass",
                "execution_mode": "ci-simulation",
                "summary": f"Jira carries the {verdict} verdict.",
            }
            item["strat"]["ci_label"] = verdict
            item["strat"]["review"] = review
            item["strat"]["jira_review"] = review.copy()
        state_labels = {
            "Awaiting Jira review": "STRAT awaiting Jira review",
            "Ready for sign-off": "STRAT ready for sign-off",
            "Feature ready": "STRAT feature-ready",
            "Needs refinement": "STRAT needs refinement",
            "Needs SME input": "STRAT needs SME input",
        }
        item["state"] = state_labels.get(strat_state, f"STRAT {strat_state}")
        item["next_action"] = strat_next_action
        item["workflow"] = workflow(
            item["rfe"]["state"],
            strat_state,
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
    return item


# --- Background Jira reads -------------------------------------------------
#
# Request handlers never call Jira. One background task reads everything the
# feature views need from Jira in a worker thread and applies it on the event
# loop, so a slow or unreachable Jira cannot stall page loads, health checks
# or running jobs. Actions that write to Jira also do so in worker threads.

JIRA_SYNC_SECONDS = float(os.getenv("FRONTDOOR_JIRA_SYNC_SECONDS", "15"))
# What the last completed read saw: labels and epic snapshots per STRAT key.
# "started" is when that read began; data older than a feature's last local
# change is not applied to it (see _jira_state_fresh_for).
JIRA_STATE: dict = {"started": 0.0, "finished_at": None, "error": None, "labels": {}, "fingerprints": {}, "epics": {}}
# time.time() of each feature's last local change (action or finished job).
LOCAL_CHANGES: dict[str, float] = {}
_JIRA_SYNC_WAKE: asyncio.Event | None = None
_JIRA_SYNC_LOCK: asyncio.Lock | None = None


def note_local_change(feature_id: str) -> None:
    """Mark a feature as changed locally and ask for a prompt Jira read."""
    LOCAL_CHANGES[feature_id] = time.time()
    if _JIRA_SYNC_WAKE is not None:
        _JIRA_SYNC_WAKE.set()


def _jira_state_fresh_for(feature_id: str) -> bool:
    """True when the cached Jira data was read after the feature last changed here."""
    return JIRA_STATE["started"] > LOCAL_CHANGES.get(feature_id, 0.0)


# --- Jira sync status ---------------------------------------------------------
#
# Jira stores the strategy in a different form from the local file (the
# description plus a strategy attachment), so the two cannot be compared
# directly. Instead, whenever frontdoor itself writes the strategy to Jira or
# pulls it from Jira, it records a sync baseline: a hash of the local file and
# a fingerprint of the Jira issue. Later reads compare against that baseline:
# a changed Jira fingerprint means someone edited the STRAT outside frontdoor;
# a changed local hash means local edits that are not in Jira yet.


def _jira_strategy_fingerprint(strat_key: str, fields: dict) -> str:
    """Fingerprint of the Jira-side strategy content (no attachment download)."""
    attachment = next(
        (item for item in fields.get("attachment") or [] if item.get("filename") == f"{strat_key}-strategy.md"),
        {},
    )
    content = {
        "summary": fields.get("summary"),
        "description": fields.get("description"),
        "strategy_attachment": [attachment.get("id"), attachment.get("size")],
    }
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode("utf-8")).hexdigest()


def _sync_local_strategy_path(feature_id: str, strat_key: str) -> Path:
    """The strategy file frontdoor would push next: the SME copy once it exists."""
    local = LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks" / f"{strat_key}.md"
    return local if local.exists() else CI_WORKSPACE_ROOT / feature_id / "artifacts" / "strat-tasks" / f"{strat_key}.md"


def _sync_local_sha256(feature_id: str, strat_key: str) -> str | None:
    path = _sync_local_strategy_path(feature_id, strat_key)
    try:
        return hashlib.sha256(strip_frontmatter(path.read_text(encoding="utf-8")).strip().encode("utf-8")).hexdigest()
    except OSError:
        return None


def rebaseline_jira_sync(item: dict, reason: str) -> None:
    """Record a sync point after frontdoor wrote the strategy to Jira or pulled it.

    The local hash is taken now; the Jira fingerprint is filled in by the next
    background read that starts after this point.
    """
    strat = item.get("strat") or {}
    if not strat.get("key"):
        return
    strat["jira_sync_baseline"] = {
        "local_sha256": _sync_local_sha256(item["id"], strat["key"]),
        "jira_fingerprint": None,
        "at": now(),
        "reason": reason,
    }
    note_local_change(item["id"])


def _update_jira_sync(item: dict) -> bool:
    """Recompute strat["jira_sync"] from the last Jira read. Returns True if it changed."""
    strat = item.get("strat") or {}
    strat_key = strat.get("key")
    if not strat_key or not _jira_state_fresh_for(item["id"]):
        return False
    if FEATURE_TASKS.get(item["id"]):
        # A running job may be writing to Jira itself; its end is the next
        # sync point, so hold the last status until then.
        return False
    previous = strat.get("jira_sync")
    fingerprint = JIRA_STATE["fingerprints"].get(strat_key)
    labels = JIRA_STATE["labels"].get(strat_key)
    local_sha = _sync_local_sha256(item["id"], strat_key)
    baseline = strat.get("jira_sync_baseline")
    if fingerprint is None or labels is None:
        sync = {"status": "unknown", "detail": JIRA_STATE.get("error") or f"{strat_key} could not be read from Jira"}
    else:
        if not baseline:
            # Features pushed before sync tracking existed: start tracking
            # from what is there now. Earlier divergence cannot be known.
            baseline = {"local_sha256": local_sha, "jira_fingerprint": fingerprint, "at": now(), "reason": "tracking started", "adopted": True}
            strat["jira_sync_baseline"] = baseline
        elif baseline.get("jira_fingerprint") is None:
            baseline["jira_fingerprint"] = fingerprint
        jira_changed = fingerprint != baseline.get("jira_fingerprint")
        local_changed = local_sha != baseline.get("local_sha256")
        status = (
            "both_changed" if jira_changed and local_changed
            else "jira_changed" if jira_changed
            else "local_changed" if local_changed
            else "in_sync"
        )
        sync = {"status": status, "baseline_at": baseline.get("at"), "baseline_reason": baseline.get("reason"), "adopted": bool(baseline.get("adopted"))}
        claimed = strat.get("ci_label")
        jira_verdicts = [label for label in labels if label in CI_VERDICT_LABELS]
        if claimed and jira_verdicts != [claimed]:
            sync["verdict"] = {"frontdoor": claimed, "jira": jira_verdicts}
    if sync != previous:
        strat["jira_sync"] = sync
        return True
    return False


# States after sign-off: frontdoor no longer pulls Jira edits into the workflow.
SIGNED_OFF_STATES = {"Feature ready", "EPIC decomposition running", "EPIC decomposition failed", "EPIC submission running", "EPIC submission failed", "Epics submitted"}
# Pushed and waiting for, or holding, Jira's verdict.
PUSHED_STATES = {"Awaiting Jira review", "Jira review", "STRAT Jira review failed", "Ready for sign-off"}


def _acknowledge_jira_side(strat: dict, reason: str) -> None:
    """Accept Jira's current content as the baseline without pulling it."""
    baseline = strat.setdefault("jira_sync_baseline", {})
    baseline.update({"jira_fingerprint": JIRA_STATE["fingerprints"].get(strat["key"]), "at": now(), "reason": reason, "adopted": False})


def _set_strat_state(item: dict, strat_state: str, state: str, next_action: str) -> None:
    item["strat"]["state"] = strat_state
    item["state"] = state
    item["next_action"] = next_action


async def _sync_with_jira(item: dict, resolution: str) -> dict:
    """Read Jira now and reconcile the STRAT with it (the Sync button).

    - Jira changed: pull Jira's strategy into the SME workspace (strat-creator's
      pull script, no model run). Reviews no longer cover the text, so the
      verdict is cleared; a pushed STRAT goes back to CI re-evaluation.
      Before SME input there is no SME copy yet: the pull for SME input will
      take Jira's text, so the edits are only acknowledged. After sign-off
      frontdoor does not pull; the edits are acknowledged.
    - Local changed: nothing to do here; the push sends local edits.
    - Both changed: the caller picks keep_jira (pull as above, local edits are
      kept in a snapshot) or keep_local (the next push replaces Jira's edits).
    - Verdict differs: frontdoor takes Jira's label, since later steps check it.
    """
    strat = item.get("strat") or {}
    strat_key = strat.get("key")
    if not strat_key:
        raise HTTPException(status_code=409, detail="This feature has no STRAT to sync")
    if FEATURE_TASKS.get(item["id"]):
        raise HTTPException(status_code=409, detail="Wait for the running step to finish before syncing with Jira")
    await sync_jira_now()
    _update_jira_sync(item)
    sync = strat.get("jira_sync") or {}
    status = sync.get("status")
    if status not in {"in_sync", "jira_changed", "local_changed", "both_changed"}:
        raise HTTPException(status_code=502, detail=sync.get("detail") or f"{strat_key} could not be read from Jira")
    if status == "both_changed" and not resolution:
        raise HTTPException(status_code=409, detail=f"Jira's copy of {strat_key} and the local strategy both changed. Choose which to keep.")
    messages: list[str] = []
    kind = "done"
    local_path = LOCAL_WORKSPACE_ROOT / item["id"] / "local" / "strat-tasks" / f"{strat_key}.md"

    if status == "local_changed":
        messages.append(f"Local strategy changes are not in Jira yet; push the strategy to send them")
    elif status == "both_changed" and resolution == "keep_local":
        _acknowledge_jira_side(strat, "kept local over Jira edits")
        messages.append(f"Kept the local strategy; the next push replaces the Jira edits to {strat_key}")
        kind = "waiting"
    elif status in {"jira_changed", "both_changed"}:
        if strat.get("state") in SIGNED_OFF_STATES:
            _acknowledge_jira_side(strat, "acknowledged after sign-off")
            messages.append(f"{strat_key} was edited in Jira after sign-off; frontdoor does not pull after sign-off")
            kind = "waiting"
        elif not local_path.exists():
            _acknowledge_jira_side(strat, "acknowledged before SME input")
            messages.append(f"{strat_key} was edited in Jira; the edits are pulled with the strategy when SME input is saved")
        else:
            if status == "both_changed":
                capture_strat_snapshot(item, "before_jira_sync", strategy_markdown=strip_frontmatter(local_path.read_text(encoding="utf-8")).strip())
            try:
                await pull_strategy_direct(item["id"], strat_key)
            except (OSError, RuntimeError) as exc:
                raise HTTPException(status_code=502, detail=f"Could not pull {strat_key} from Jira: {exc}") from exc
            strat["strategy_markdown"] = strip_frontmatter(local_path.read_text(encoding="utf-8")).strip()
            if strat.get("review"):
                strat["review"]["stale"] = True
            strat.pop("verdict", None)
            if strat.get("state") in PUSHED_STATES:
                # Jira's verdict judged the text before the edits: clear it
                # so the CI re-evaluation decides again.
                try:
                    await asyncio.to_thread(
                        _jira_request,
                        f"/rest/api/2/issue/{strat_key}",
                        payload={"update": {"labels": [{"remove": label} for label in CI_VERDICT_LABELS]}},
                        method="PUT",
                    )
                except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
                    raise HTTPException(status_code=502, detail=f"Pulled {strat_key}, but could not clear its Jira verdict label: {exc}") from exc
                strat["ci_label"] = None
                strat.pop("jira_review", None)
                _set_strat_state(item, "Awaiting Jira review", "STRAT awaiting Jira review", "Run CI re-evaluation (refine → review)")
                messages.append(f"Pulled the Jira edits to {strat_key}; its verdict was cleared, so CI re-evaluation runs next")
            else:
                _set_strat_state(item, "Needs refinement", "STRAT needs refinement", "Refine strategy")
                messages.append(f"Pulled the Jira edits to {strat_key}; refine and review the strategy again")
            rebaseline_jira_sync(item, "pulled by Jira sync")
            kind = "waiting"

    claimed = strat.get("ci_label")
    if claimed:
        try:
            labels = await asyncio.to_thread(_jira_strategy_labels, strat_key)
        except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
            raise HTTPException(status_code=502, detail=f"Could not read the Jira labels of {strat_key}: {exc}") from exc
        jira_verdicts = [label for label in labels if label in CI_VERDICT_LABELS]
        if jira_verdicts != [claimed]:
            taken = jira_verdicts[0] if len(jira_verdicts) == 1 else None
            strat["ci_label"] = taken
            if taken != "strat-creator-rubric-pass":
                strat.pop("verdict", None)
            if not strat.get("sme_input") and taken is None:
                review = strat.setdefault("review", {})
                review.update({"status": "error", "pass": False, "summary": f"Jira has no verdict label for {strat_key}, so the initial review's result is not in Jira. Run the review again."})
                _set_strat_state(item, "STRAT review failed", "STRAT review failed", "Review strategy")
            elif strat.get("sme_input") and strat.get("state") in PUSHED_STATES and taken != "strat-creator-rubric-pass":
                _set_strat_state(item, "Awaiting Jira review", "STRAT awaiting Jira review", "Run CI re-evaluation (refine → review)")
            messages.append(f"Took Jira's verdict for {strat_key}: {taken or 'no verdict label'} (frontdoor had {claimed})")
            kind = "waiting"

    if not messages:
        messages.append(f"{strat_key} is in sync with Jira")
    item["updated_at"] = now()
    item["activity"].insert(0, activity("Jira sync: " + "; ".join(messages), kind))
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = _annotate_workflow(item, workflow(
        item["rfe"]["state"], strat.get("state"), item["rfe"].get("target_version"), item["rfe"].get("labels", []),
        preview.get("status"), (preview.get("review") or {}).get("status"), item["rfe"].get("product_documentation_required"),
    ))
    persist_feature(item)
    # Read Jira again so the returned status reflects this sync.
    await sync_jira_now()
    return FEATURES.get(item["id"], item)


def _epic_refresh_eligible(item: dict) -> bool:
    strat = item.get("strat") or {}
    epics = item.get("epics") or {}
    return strat.get("state") in EPIC_ELIGIBLE_STATES or epics.get("status") in {"running", "submitted", "error"}


def _collect_jira_state(local_remote_keys: set[str], label_keys: list[str], epic_keys: list[str]) -> dict:
    """Read Jira (blocking; run in a worker thread). Touches no shared state."""
    result: dict = {"jira_items": None, "labels": {}, "fingerprints": {}, "epics": {}, "error": None}
    errors = (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError)
    try:
        rfe_issues = _jira_search("project = RHAIRFE ORDER BY created DESC")
        strat_issues = _jira_search("project = RHAISTRAT ORDER BY created DESC")
        strategies = {issue.get("key", ""): issue for issue in strat_issues}
        result["jira_items"] = [
            _jira_feature(issue, strategies)
            for issue in rfe_issues
            if issue.get("key") and issue.get("key") not in local_remote_keys
        ]
    except errors as exc:
        result["error"] = f"Jira search failed: {exc}"
    for key in label_keys:
        try:
            fields = _jira_request(f"/rest/api/2/issue/{key}").get("fields", {})
            result["labels"][key] = fields.get("labels") or []
            result["fingerprints"][key] = _jira_strategy_fingerprint(key, fields)
        except errors as exc:
            result["error"] = result["error"] or f"Jira issue {key} could not be read: {exc}"
    for key in epic_keys:
        try:
            result["epics"][key] = _jira_epic_snapshot(key)
        except errors as exc:
            result["error"] = result["error"] or f"Jira epics for {key} could not be read: {exc}"
    return result


def _apply_jira_state(started: float, result: dict) -> None:
    """Apply a completed Jira read on the event loop."""
    if result["jira_items"] is not None:
        for feature_id in [key for key in FEATURES if key.startswith("jira-")]:
            FEATURES.pop(feature_id, None)
        for item in result["jira_items"]:
            FEATURES[item["id"]] = item
    JIRA_STATE.update({
        "started": started,
        "finished_at": now(),
        "error": result["error"],
        "labels": result["labels"],
        "fingerprints": result["fingerprints"],
        "epics": result["epics"],
    })
    for feature_id in [key for key in FEATURES if key.startswith("feature-")]:
        _refresh_submitted_feature(feature_id)
        item = FEATURES.get(feature_id)
        if item and _update_jira_sync(item):
            persist_feature(item)


async def sync_jira_now() -> None:
    """Read Jira once and apply it. Concurrent callers share one read."""
    global _JIRA_SYNC_LOCK
    if _JIRA_SYNC_LOCK is None:
        _JIRA_SYNC_LOCK = asyncio.Lock()
    async with _JIRA_SYNC_LOCK:
        local_items = [item for item in FEATURES.values() if item.get("id", "").startswith("feature-")]
        local_remote_keys = {
            key
            for item in local_items
            for key in (item.get("rfe", {}).get("key", ""), item.get("rfe", {}).get("legacy_remote_key", ""))
            if key.startswith("RHAIRFE-")
        }
        label_keys = sorted({(item.get("strat") or {}).get("key") for item in local_items} - {None, ""})
        epic_keys = sorted({(item.get("strat") or {}).get("key") for item in local_items if _epic_refresh_eligible(item)} - {None, ""})
        started = time.time()
        result = await asyncio.to_thread(_collect_jira_state, local_remote_keys, label_keys, epic_keys)
        _apply_jira_state(started, result)


async def _jira_sync_loop() -> None:
    while True:
        try:
            await sync_jira_now()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # keep the loop alive; surface the failure
            JIRA_STATE["error"] = f"Jira sync failed: {exc}"
        _JIRA_SYNC_WAKE.clear()
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(_JIRA_SYNC_WAKE.wait(), timeout=JIRA_SYNC_SECONDS)


@app.on_event("startup")
async def _start_jira_sync() -> None:
    global _JIRA_SYNC_WAKE
    _JIRA_SYNC_WAKE = asyncio.Event()
    asyncio.create_task(_jira_sync_loop())


def _persisted_feature_path(feature_id: str) -> Path:
    return LOCAL_WORKSPACE_ROOT / feature_id / "feature.json"


def _move_workspace_entry(source: Path, destination: Path) -> None:
    """Move an old workspace entry into one of the mode-specific roots."""
    if not source.exists() and not source.is_symlink():
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and source.is_dir() and not source.is_symlink():
        shutil.copytree(source, destination, dirs_exist_ok=True)
        shutil.rmtree(source)
    elif destination.exists():
        source.unlink()
    else:
        shutil.move(str(source), str(destination))


def _migrate_legacy_feature_workspace(feature_id: str) -> None:
    """Ensure legacy feature files no longer sit directly under workspace/."""
    local_dir = LOCAL_WORKSPACE_ROOT / feature_id
    ci_dir = CI_WORKSPACE_ROOT / feature_id
    legacy_shared = WORKSPACE_ROOT / feature_id

    if legacy_shared.exists():
        for entry in list(legacy_shared.iterdir()):
            if entry.name == "artifacts" and entry.is_dir():
                for artifact in list(entry.iterdir()):
                    target_root = ci_dir if artifact.name.startswith("strat-") else local_dir
                    _move_workspace_entry(artifact, target_root / "artifacts" / artifact.name)
                with contextlib.suppress(OSError):
                    entry.rmdir()
            elif entry.name == "local":
                _move_workspace_entry(entry, local_dir / "local")
            else:
                _move_workspace_entry(entry, local_dir / entry.name)
        with contextlib.suppress(OSError):
            legacy_shared.rmdir()

    for legacy_root, destination_root in (
        (LEGACY_LOCAL_WORKSPACE_ROOT / feature_id, local_dir),
        (LEGACY_CI_WORKSPACE_ROOT / feature_id, ci_dir),
    ):
        if not legacy_root.exists():
            continue
        for entry in list(legacy_root.iterdir()):
            _move_workspace_entry(entry, destination_root / entry.name)
        with contextlib.suppress(OSError):
            legacy_root.rmdir()


def strategy_review_artifact_path(item: dict) -> Path | None:
    review = (item.get("strat") or {}).get("review") or {}
    artifact_path = review.get("artifact_path")
    candidates = [PROJECT_ROOT / artifact_path] if artifact_path else []
    strat_key = (item.get("strat") or {}).get("key")
    if strat_key:
        feature_id = item.get("id", "")
        roots = (
            LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-reviews",
            CI_WORKSPACE_ROOT / feature_id / "artifacts" / "strat-reviews",
            LEGACY_LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-reviews",
            LEGACY_CI_WORKSPACE_ROOT / feature_id / "artifacts" / "strat-reviews",
            WORKSPACE_ROOT / feature_id / "local" / "strat-reviews",
            WORKSPACE_ROOT / feature_id / "artifacts" / "strat-reviews",
        )
        for root in roots:
            candidates.extend(sorted(root.glob(f"*{strat_key}*review.md"), key=lambda path: path.stat().st_mtime, reverse=True) if root.exists() else [])
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def strategy_markdown_path(item: dict) -> Path | None:
    strat = item.get("strat") or {}
    strat_key = strat.get("key")
    feature_id = item.get("id")
    if not strat_key or not feature_id:
        return None
    roots = (
        LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks",
        CI_WORKSPACE_ROOT / feature_id / "artifacts" / "strat-tasks",
        LEGACY_LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks",
        LEGACY_CI_WORKSPACE_ROOT / feature_id / "artifacts" / "strat-tasks",
        WORKSPACE_ROOT / feature_id / "local" / "strat-tasks",
        WORKSPACE_ROOT / feature_id / "artifacts" / "strat-tasks",
    )
    for root in roots:
        path = root / f"{strat_key}.md"
        if path.is_file():
            return path
    return None


def hydrate_strategy_markdown(item: dict) -> None:
    path = strategy_markdown_path(item)
    if not path:
        return
    try:
        markdown = strip_frontmatter(path.read_text(encoding="utf-8")).strip()
    except OSError:
        return
    if markdown:
        item.setdefault("strat", {})["strategy_markdown"] = markdown


def _snapshot_markdown(path_value: str | None) -> str:
    if not path_value:
        return ""
    path = Path(path_value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    try:
        return strip_frontmatter(path.read_text(encoding="utf-8")).strip()
    except OSError:
        return ""


def _snapshot_review(review: dict | None) -> dict | None:
    if not review:
        return None
    bounded_keys = (
        "status", "pass", "score", "total", "summary", "recommendation",
        "artifact_path", "review_path", "execution_mode", "model",
    )
    return {key: review[key] for key in bounded_keys if review.get(key) is not None}


def _snapshot_root(item: dict) -> Path:
    return LOCAL_WORKSPACE_ROOT / item["id"] / "snapshots"


# Snapshot manifests are read-modify-written by request handlers and
# background agent tasks. Serialize that, and replace the file atomically so a
# reader never sees a partial write.
SNAPSHOT_LOCK = threading.RLock()


def _write_json_atomic(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def _snapshot_manifest(item: dict) -> dict:
    with SNAPSHOT_LOCK:
        return _load_snapshot_manifest(item)


def _load_snapshot_manifest(item: dict) -> dict:
    path = _snapshot_root(item) / "manifest.json"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        manifest = {"version": 1, "feature_id": item["id"], "snapshots": []}
    else:
        try:
            manifest = json.loads(text)
        except json.JSONDecodeError as exc:
            # Never start a fresh manifest over an unreadable one: that silently
            # drops every recorded snapshot.
            raise RuntimeError(f"Snapshot manifest {path} is not valid JSON; refusing to replace its history") from exc
    manifest.setdefault("snapshots", [])
    changed = False
    for entry in manifest["snapshots"]:
        metadata = entry.get("metadata") or {}
        for evidence_key in ("review", "evidence", "assessment", "quality_gate"):
            evidence = metadata.get(evidence_key)
            if isinstance(evidence, dict):
                for unbounded_key in ("markdown", "stdout", "parsed_stdout", "criteria"):
                    if unbounded_key in evidence:
                        evidence.pop(unbounded_key, None)
                        changed = True
    if changed:
        _write_json_atomic(path, manifest)
    return manifest


def capture_artifact_snapshot(
    item: dict,
    lifecycle: str,
    stage: str,
    content: str | dict | list,
    *,
    media_type: str = "text/markdown",
    metadata: dict | None = None,
) -> dict | None:
    """Write an immutable artifact version and append lightweight metadata."""
    if not item.get("id", "").startswith("feature-") or content in (None, "", {}, []):
        return None
    with SNAPSHOT_LOCK:
        return _capture_artifact_snapshot(item, lifecycle, stage, content, media_type=media_type, metadata=metadata)


def _capture_artifact_snapshot(
    item: dict,
    lifecycle: str,
    stage: str,
    content: str | dict | list,
    *,
    media_type: str,
    metadata: dict | None,
) -> dict | None:
    root = _snapshot_root(item)
    manifest_path = root / "manifest.json"
    manifest = _load_snapshot_manifest(item)
    bounded_metadata = metadata or {}
    serialized = json.dumps(content, indent=2, sort_keys=True) if media_type == "application/json" else str(content).strip() + "\n"
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    existing = next((entry for entry in reversed(manifest["snapshots"]) if entry.get("lifecycle") == lifecycle and entry.get("stage") == stage and entry.get("content_hash") == digest), None)
    if existing:
        return existing
    snapshot_id = f"snapshot-{uuid.uuid4().hex}"
    extension = "json" if media_type == "application/json" else "md"
    artifact_path = root / lifecycle / f"{stage}-{snapshot_id.removeprefix('snapshot-')[:12]}.{extension}"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(serialized, encoding="utf-8")
    predecessor = next((entry["id"] for entry in reversed(manifest["snapshots"]) if entry.get("lifecycle") == lifecycle), None)
    entry = {
        "id": snapshot_id,
        "lifecycle": lifecycle,
        "stage": stage,
        "captured_at": now(),
        "content_hash": digest,
        "media_type": media_type,
        "artifact_path": str(artifact_path.relative_to(PROJECT_ROOT)),
        "metadata": bounded_metadata,
        "source_snapshot_ids": [predecessor] if predecessor else [],
    }
    manifest["snapshots"].append(entry)
    _write_json_atomic(manifest_path, manifest)
    return entry


def _combined_snapshot_markdown(**sections: object) -> str:
    parts = []
    labels = {
        "source_rfe_markdown": "Source RFE",
        "strategy_markdown": "Strategy",
        "sme_input": "Staff Engineer / SME Input",
    }
    for key, label in labels.items():
        value = sections.get(key)
        if value:
            parts.append(f"# {label}\n\n{str(value).strip()}")
    return "\n\n---\n\n".join(parts)


def capture_strat_snapshot(item: dict, name: str, **values: object) -> dict | None:
    metadata = {"recovered": bool(values.get("recovered"))}
    if values.get("artifact_path"):
        metadata["source_artifact_path"] = values["artifact_path"]
    review = values.get("review") or values.get("evidence")
    content = _combined_snapshot_markdown(**values)
    if isinstance(review, dict):
        metadata["review"] = _snapshot_review(review)
        if review.get("markdown"):
            content = f"{content}\n\n---\n\n# Review\n\n{review['markdown'].strip()}"
    return capture_artifact_snapshot(item, "strat", name.replace("_", "-"), content, metadata=metadata)


def _rfe_intent_markdown(item: dict) -> str:
    inputs = (item.get("rfe") or {}).get("input", {})
    return f"""# {item.get('title', 'Untitled feature')}

## Problem Statement

{inputs.get('problem', '')}

## Affected Customers

{inputs.get('customers', '')}

## Business Justification

{inputs.get('justification', '')}

## Success Criteria

{inputs.get('success', '')}

## Priority

{inputs.get('priority', 'Normal')}
"""


def sync_feature_snapshots(item: dict) -> bool:
    """Capture every currently available bounded lifecycle artifact."""
    before = len(_snapshot_manifest(item)["snapshots"]) if item.get("id", "").startswith("feature-") else 0
    rfe = item.get("rfe") or {}
    preview = rfe.get("preview") or {}
    assessment = rfe.get("assessment") or {}
    review = preview.get("review") or {}
    gate = rfe.get("quality_gate") or {}
    intent_markdown = _rfe_intent_markdown(item)
    capture_artifact_snapshot(item, "rfe", "intent", intent_markdown, metadata={"state": rfe.get("state", "Draft")})
    if assessment and assessment.get("status") != "running":
        capture_artifact_snapshot(item, "rfe", "assessed", intent_markdown, metadata={"assessment": _snapshot_review(assessment)})
    if preview.get("markdown"):
        capture_artifact_snapshot(item, "rfe", "prepared", preview["markdown"], metadata={"status": preview.get("status")})
    if review and review.get("status") != "running" and preview.get("markdown"):
        capture_artifact_snapshot(item, "rfe", "reviewed", preview["markdown"], metadata={"review": _snapshot_review(review)})
    if rfe.get("state") == "Submitted" and preview.get("markdown"):
        capture_artifact_snapshot(item, "rfe", "submitted", preview["markdown"], metadata={"jira_key": rfe.get("key")})
    if gate and gate.get("status") != "running" and preview.get("markdown"):
        capture_artifact_snapshot(item, "rfe", "quality-gated", preview["markdown"], metadata={"quality_gate": _snapshot_review(gate)})

    strat = item.get("strat") or {}
    embedded = strat.pop("snapshots", {})
    for name, snapshot in embedded.items():
        capture_strat_snapshot(item, name, **snapshot)
    if strat.get("key"):
        # The clone captures the real initial strategy. Recover only when none
        # was recorded; otherwise this RFE-only copy would become the newest
        # initial-strategy entry and hide the real one.
        if not any(entry.get("lifecycle") == "strat" and entry.get("stage") == "initial-strategy"
                   for entry in _snapshot_manifest(item)["snapshots"]):
            rfe_source = preview.get("markdown", "") or intent_markdown
            capture_strat_snapshot(item, "initial_strategy", source_rfe_markdown=rfe_source, recovered=True)
        if strat.get("sme_input"):
            capture_strat_snapshot(item, "sme_input", sme_input=strat["sme_input"], recovered=True)
        refine = strat.get("refine") or {}
        strat_review = strat.get("review") or {}
        if strat.get("sme_input") and refine.get("execution_mode") == "human/local":
            capture_strat_snapshot(item, "sme_refined_reviewed", strategy_markdown=refine.get("markdown") or strat.get("strategy_markdown", ""), review=strat_review, recovered=True)
        jira_review = strat.get("jira_review") or {}
        if jira_review:
            capture_strat_snapshot(item, "ci_re_evaluation", strategy_markdown=strat.get("strategy_markdown", ""), review=jira_review, recovered=True)
        signoff = strat.get("signoff") or {}
        if signoff.get("status") == "signed_off":
            capture_strat_snapshot(item, "signoff", strategy_markdown=strat.get("strategy_markdown", ""), evidence=signoff, recovered=True)

    epics = item.get("epics") or {}
    signed_off = next((entry for entry in reversed(_snapshot_manifest(item)["snapshots"]) if entry.get("lifecycle") == "strat" and entry.get("stage") == "signoff"), None)
    if epics and signed_off:
        content = _snapshot_markdown(signed_off.get("artifact_path"))
        capture_artifact_snapshot(item, "epics", "source-strategy", content, metadata={"strat_key": strat.get("key")})
    if epics.get("decomposition_markdown"):
        capture_artifact_snapshot(item, "epics", "decomposition", epics["decomposition_markdown"], metadata={"status": epics.get("status")})
    if epics.get("review_markdown"):
        capture_artifact_snapshot(item, "epics", "reviewed-decomposition", epics["review_markdown"], metadata={"status": epics.get("status")})
    if epics.get("jira_epics"):
        capture_artifact_snapshot(item, "epics", "submitted", epics["jira_epics"], media_type="application/json", metadata={"status": epics.get("status")})
    after = len(_snapshot_manifest(item)["snapshots"]) if item.get("id", "").startswith("feature-") else before
    return after != before or bool(embedded)


def backfill_strat_snapshots(item: dict) -> bool:
    return sync_feature_snapshots(item)


def recover_cancelled_strat_refinement(item: dict) -> None:
    """Make a cancelled SME-driven refinement retryable after a restart."""
    strat = item.get("strat") or {}
    if (
        item.get("state") == "STRAT process cancelled"
        and strat.get("sme_input")
        and (strat.get("refine") or {}).get("status") == "cancelled"
    ):
        strat["state"] = "Needs refinement"
        item["state"] = "STRAT refinement cancelled"
        item["next_action"] = "Refine strategy"


def hydrate_strat_review(item: dict) -> None:
    review = (item.get("strat") or {}).get("review") or {}
    if not review or review.get("markdown"):
        return
    path = strategy_review_artifact_path(item)
    if path:
        review["markdown"] = strip_frontmatter(path.read_text(encoding="utf-8")).strip()


def _review_file_since(item: dict, started_at: str | None) -> Path | None:
    """The review file written by the run that started at ``started_at``.

    Older review files stay on disk; one written before the run started is
    an earlier verdict, not this run's result. Without a start time nothing
    can be attributed to the run.
    """
    if not started_at:
        return None
    try:
        since = datetime.fromisoformat(started_at).timestamp()
    except ValueError:
        return None
    path = strategy_review_artifact_path(item)
    try:
        return path if path and path.stat().st_mtime >= since - 1 else None
    except OSError:
        return None


CI_VERDICT_LABELS = ("strat-creator-rubric-pass", "strat-creator-needs-attention")


def _confirm_jira_verdict(strat_key: str, passed: bool) -> tuple[str | None, str]:
    """Check that Jira carries the verdict label a CI-mode review reported.

    Jira is the gate: the label decides whether later steps (pulling the
    STRAT for SME input, sign-off) can proceed. Returns (label, "") when
    Jira agrees, else (None, reason).
    """
    expected = CI_VERDICT_LABELS[0] if passed else CI_VERDICT_LABELS[1]
    other = CI_VERDICT_LABELS[1] if passed else CI_VERDICT_LABELS[0]
    try:
        labels = _jira_strategy_labels(strat_key)
    except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
        return None, f"Jira labels for {strat_key} could not be read: {exc}"
    if expected not in labels or other in labels:
        found = ", ".join(label for label in labels if label in CI_VERDICT_LABELS) or "no verdict label"
        return None, f"the review file says {expected} but Jira has {found}"
    return expected, ""


def _fail_strat_review(item: dict, phase: str, reason: str) -> None:
    """Record a CI-mode review whose verdict did not reach Jira as failed."""
    strat = item["strat"]
    record = strat.setdefault(phase, {})
    record.update({"status": "error", "pass": False, "summary": f"Review verdict not confirmed in Jira: {reason}. Retry the review."})
    strat["state"] = "STRAT Jira review failed" if phase == "jira_review" else "STRAT review failed"
    item["state"] = strat["state"]
    item["next_action"] = "Run CI re-evaluation (refine → review)" if phase == "jira_review" else "Review strategy"
    item["activity"].insert(0, activity(f"STRAT {'Jira ' if phase == 'jira_review' else ''}review failed: verdict not confirmed in Jira ({reason})", "waiting"))
    persist_feature(item)


def recover_orphaned_strat_review(item: dict) -> bool:
    """Recover a review whose worker disappeared during a backend restart.

    A review artifact is the durable completion marker. Do not re-run a costly
    Claude review merely because its in-memory asyncio task was lost.
    """
    strat = item.get("strat") or {}
    review = strat.get("review") or {}
    if review.get("status") != "running" or review.get("job_id") in STRAT_TASKS:
        return False
    path = _review_file_since(item, review.get("started_at"))
    if not path:
        review.update({
            "status": "error",
            "summary": "STRAT review was interrupted by a backend restart. Retry the review when ready.",
        })
        strat["state"] = "STRAT review failed"
        item["state"] = "STRAT review failed"
        item["next_action"] = "Review strategy"
        item["workflow"] = workflow(
            item["rfe"].get("state", "Draft"),
            strat.get("state"),
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
        return True
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return False
    header = re.match(r"^---\s*\n(.*?)\n---\s*\n", content, re.DOTALL)
    if not header:
        return False
    frontmatter = header.group(1)
    recommendation_match = re.search(r"^recommendation:\s*(\S+)", frontmatter, re.MULTILINE)
    attention_match = re.search(r"^needs_attention:\s*(true|false)", frontmatter, re.MULTILINE | re.IGNORECASE)
    total_match = re.search(r"^\s+total:\s*(\d+)", frontmatter, re.MULTILINE)
    if not recommendation_match or not attention_match:
        return False
    recommendation = recommendation_match.group(1).strip('"\'').lower()
    needs_attention = attention_match.group(1).lower() == "true"
    passed = not needs_attention and recommendation not in {"revise", "reject"}
    review.update({
        "status": "passed" if passed else "needs_revision",
        "pass": passed,
        "needs_attention": needs_attention,
        "recommendation": recommendation,
        "artifact_path": str(path.relative_to(PROJECT_ROOT)),
        "markdown": strip_frontmatter(content).strip(),
        "summary": "Recovered the completed STRAT review artifact after a backend restart",
        "execution_mode": "ci-simulation" if not strat.get("sme_input") else "human/local",
    })
    if total_match:
        review["score"] = int(total_match.group(1))
    if not strat.get("sme_input"):
        # The initial review is CI-mode: Jira's label is the verdict.
        label, reason = _confirm_jira_verdict(strat["key"], passed)
        if not label:
            _fail_strat_review(item, "review", reason)
            return True
        strat["ci_label"] = label
    if not strat.get("sme_input"):
        strat["state"] = "Needs SME input"
        item["state"] = "STRAT needs SME input"
        item["next_action"] = "Add Staff Engineer / SME Input"
    elif passed:
        # A local STRAT review is not the Jira gate.  The strategy must be
        # pushed first so Jira can perform its re-evaluation before sign-off.
        strat["state"] = "Ready to push to Jira"
        item["state"] = "STRAT ready to push"
        item["next_action"] = "Push strategy to Jira"
    else:
        strat["state"] = "Needs SME input"
        item["state"] = "STRAT needs SME input"
        item["next_action"] = "Add Staff Engineer / SME Input"
    item["workflow"] = workflow(
        item["rfe"].get("state", "Draft"),
        strat.get("state"),
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        (item["rfe"].get("preview") or {}).get("status"),
        ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    persist_feature(item)
    return True


def load_persisted_features() -> None:
    for root in (WORKSPACE_ROOT, LEGACY_LOCAL_WORKSPACE_ROOT, LEGACY_CI_WORKSPACE_ROOT):
        for feature_dir in root.glob("feature-*"):
            if feature_dir.is_dir():
                _migrate_legacy_feature_workspace(feature_dir.name)
    for metadata_path in LOCAL_WORKSPACE_ROOT.glob("feature-*/feature.json"):
        try:
            item = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        feature_id = item.get("id")
        if not feature_id:
            continue
        if "product_documentation_required" in item.get("rfe", {}):
            item["rfe"]["product_documentation_required"] = normalize_product_documentation_required(item["rfe"].get("product_documentation_required"))
        if item.get("rfe", {}).get("state") != "Submitted":
            rfe = item.setdefault("rfe", {})
            preview = rfe.get("preview") or {}
            legacy_key = rfe.get("key", "")
            local_rfe_id = rfe.get("local_id") or preview.get("local_id")
            if not local_rfe_id:
                feature_number = re.search(r"(\d+)$", feature_id)
                local_rfe_id = f"RFE-{int(feature_number.group(1)):03d}" if feature_number else f"RFE-{len(FEATURES) + 1:03d}"
            rfe["local_id"] = local_rfe_id
            if legacy_key.startswith("RHAIRFE-"):
                rfe["legacy_remote_key"] = legacy_key
                rfe["key"] = local_rfe_id
        assessment = item.get("rfe", {}).get("assessment") or {}
        if assessment.get("status") == "running":
            item["rfe"]["assessment"] = None
            item["rfe"]["state"] = "Draft"
            item["state"] = "RFE draft"
            item["next_action"] = "Assess RFE"
            item["workflow"] = workflow(item["rfe"]["state"], None, item["rfe"].get("target_version"), item["rfe"].get("labels", []), (item["rfe"].get("preview") or {}).get("status"), product_documentation_required=item["rfe"].get("product_documentation_required"))
        if (item.get("rfe", {}).get("preview") or {}).get("status") == "running":
            item["rfe"]["preview"] = None
            item["state"] = "RFE approved"
            item["next_action"] = "Create RFE"
            item["workflow"] = workflow(item["rfe"].get("state", "Approved"), None, item["rfe"].get("target_version"), item["rfe"].get("labels", []), (item["rfe"].get("preview") or {}).get("status"), product_documentation_required=item["rfe"].get("product_documentation_required"))
        review = (item.get("rfe", {}).get("preview") or {}).get("review") or {}
        if review.get("status") == "running":
            item["rfe"]["preview"]["review"] = None
            item["state"] = "RFE ready for review"
            item["next_action"] = "Review RFE"
        submission = (item.get("rfe", {}).get("preview") or {}).get("submission") or {}
        if submission.get("status") == "running":
            item["rfe"]["preview"]["submission"] = None
            item["state"] = "RFE ready for submission"
            item["next_action"] = "Create & submit RFE"
        quality_gate = item.get("rfe", {}).get("quality_gate") or {}
        if quality_gate.get("status") == "running":
            quality_gate.update({
                "status": "error",
                "summary": "The CI RFE quality gate was interrupted by a backend restart. Retry it when ready.",
            })
            item["state"] = "RFE quality gate failed"
            item["next_action"] = "Run RFE quality gate (CI)"
            item["activity"].insert(0, activity("RFE quality gate interrupted by a backend restart", "waiting"))
        epics = item.get("epics") or {}
        if epics.get("status") == "running":
            epics.update({
                "status": "error",
                "summary": "The CI epic stage was interrupted by a backend restart. Retry it when ready.",
            })
            if (item.get("strat") or {}).get("state") in {"EPIC decomposition running", "EPIC submission running"}:
                item["strat"]["state"] = "EPIC decomposition failed"
                item["state"] = "Epic CI stage failed"
                item["next_action"] = "Retry epic creation (CI)"
                item["activity"].insert(0, activity("Epic CI stage interrupted by a backend restart", "waiting"))
        recover_cancelled_strat_refinement(item)
        preview = item["rfe"].get("preview") or {}
        item["workflow"] = workflow(
            item["rfe"].get("state", "Draft"),
            item["strat"].get("state") if item.get("strat") else None,
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            preview.get("status"),
            (preview.get("review") or {}).get("status"),
            product_documentation_required=item["rfe"].get("product_documentation_required"),
        )
        hydrate_strategy_markdown(item)
        hydrate_strat_review(item)
        snapshots_added = backfill_strat_snapshots(item)
        FEATURES[feature_id] = item
        if snapshots_added:
            try:
                metadata_path.write_text(json.dumps(item, indent=2), encoding="utf-8")
            except OSError:
                pass


load_persisted_features()
ASSESSMENT_TASKS: dict[str, asyncio.Task] = {}
PREPARE_TASKS: dict[str, asyncio.Task] = {}
REVIEW_TASKS: dict[str, asyncio.Task] = {}
SUBMIT_TASKS: dict[str, asyncio.Task] = {}
RFE_CI_TASKS: dict[str, asyncio.Task] = {}
STRAT_TASKS: dict[str, asyncio.Task] = {}
EPIC_TASKS: dict[str, asyncio.Task] = {}
FEATURE_TASKS: dict[str, set[asyncio.Task]] = {}


class RFEInput(BaseModel):
    problem: str = ""
    customers: str = ""
    justification: str = ""
    success: str = ""
    priority: str = "Normal"
    labels: str = ""


class CreateFeatureRequest(RFEInput):
    title: str = Field(min_length=3, max_length=120)


class ActionRequest(BaseModel):
    action: Literal[
        "confirm_intent",
        "run_review",
        "submit_rfe",
        "set_target_version",
        "clone_strat",
        "save_sme_input",
        "refine_strat",
        "review_strat",
        "jira_review",
        "push_strat",
        "signoff_strat",
        "regenerate_strategy",
        "push_ci",
        "prepare_rfe",
        "save_rfe_markdown",
        "review_rfe",
        "run_rfe_quality_gate",
        "run_epic_decomposition",
        "cancel_process",
        "sync_jira",
    ]
    rfe_input: RFEInput | None = None
    # sync_jira only: how to resolve "both changed".
    resolution: Literal["", "keep_jira", "keep_local"] = ""
    title: str = ""
    target_version: str = ""
    product_documentation_required: str = ""
    sme_input: str = ""
    markdown: str = ""


class AssessRequest(BaseModel):
    rfe_input: RFEInput | None = None


def get_feature(feature_id: str) -> dict:
    _refresh_submitted_feature(feature_id)
    item = FEATURES.get(feature_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Feature {feature_id} was not found")
    hydrate_strategy_markdown(item)
    hydrate_strat_review(item)
    backfill_strat_snapshots(item)
    return item


def _refresh_submitted_feature(feature_id: str) -> None:
    """Expose a completed submission written by another backend process.

    Submission reconciliation can finish in a worker or after the original
    request has already returned.  The landing page must not continue to
    classify the older in-memory local record as WIP in that case.
    """
    current = FEATURES.get(feature_id)
    if not current:
        return
    # Migrate state text from the earlier, misleading CI terminology. The
    # push operation submits to Jira; Jira then performs the review.
    strat = current.get("strat") or {}
    state_migrations = {
        "Ready to push to CI": "Ready to push to Jira",
        "Awaiting CI re-evaluation": "Awaiting Jira review",
        "STRAT awaiting CI re-evaluation": "STRAT awaiting Jira review",
    }
    if strat.get("state") in state_migrations:
        strat["state"] = state_migrations[strat["state"]]
    if current.get("state") in state_migrations:
        current["state"] = state_migrations[current["state"]]
    next_action_migrations = {
        "Push strategy to CI": "Push strategy to Jira",
        "Await CI re-evaluation": "Await Jira review",
        "Await CI review": "Await Jira review",
    }
    if current.get("next_action") in next_action_migrations:
        current["next_action"] = next_action_migrations[current["next_action"]]
    # Older builds created a synthetic STRAT key without running Claude. Make
    # those placeholders retryable through the real strategy-create workflow.
    if (
        current.get("id", "").startswith("feature-")
        and current.get("rfe", {}).get("state") == "Submitted"
        and current.get("strat")
        and not current["strat"].get("creation")
    ):
        current["strat"] = None
        current["mode"] = "rfe"
        current["state"] = "Ready for STRAT" if strat_gate_passes(current) else "RFE submitted"
        current["next_action"] = "Clone RFE into STRAT" if strat_gate_passes(current) else "Approve request"
        current["workflow"] = workflow(
            current["rfe"]["state"],
            None,
            current["rfe"].get("target_version"),
            current["rfe"].get("labels", []),
            (current["rfe"].get("preview") or {}).get("status"),
            ((current["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            current["rfe"].get("product_documentation_required"),
        )
        persist_feature(current)
    metadata_path = _persisted_feature_path(feature_id)
    try:
        persisted = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    current_state = current.get("rfe", {}).get("state")
    persisted_state = persisted.get("rfe", {}).get("state")
    persisted_is_newer = persisted.get("updated_at", "") > current.get("updated_at", "")
    if (persisted_state == "Submitted" and current_state != "Submitted") or persisted_is_newer:
        FEATURES[feature_id] = persisted
        current = persisted
    recover_cancelled_strat_refinement(current)
    strat = current.get("strat") or {}
    if strat.get("state") in state_migrations:
        strat["state"] = state_migrations[strat["state"]]
    if current.get("state") in state_migrations:
        current["state"] = state_migrations[current["state"]]
    if current.get("next_action") in next_action_migrations:
        current["next_action"] = next_action_migrations[current["next_action"]]
    if (
        current.get("id", "").startswith("feature-")
        and current.get("rfe", {}).get("state") == "Submitted"
        and strat.get("key")
        and strat.get("state") == "Awaiting Jira review"
        and not strat.get("ci_label")
    ):
        # Jira is read by the background sync, never here.
        labels = JIRA_STATE["labels"].get(strat["key"]) if _jira_state_fresh_for(feature_id) else None
        if labels is not None:
            verdict = next((label for label in ("strat-creator-rubric-pass", "strat-creator-needs-attention") if label in labels), None)
            if verdict:
                strat["ci_label"] = verdict
                if verdict == "strat-creator-rubric-pass":
                    strat["state"] = "Ready for sign-off"
                    current["state"] = "STRAT ready for sign-off"
                    current["next_action"] = "Sign off STRAT"
                    message = f"Jira approved {strat['key']}; STRAT is ready for sign-off"
                else:
                    strat["state"] = "Ready to push to Jira"
                    current["state"] = "STRAT ready to push"
                    current["next_action"] = "Push strategy to Jira"
                    message = f"Jira requested changes on {strat['key']}; push the revised strategy when ready"
                current["updated_at"] = now()
                current["activity"].insert(0, activity(message, "done" if verdict.endswith("rubric-pass") else "waiting"))
                persist_feature(current)
    if strat.get("state") == "Awaiting Jira review" and not strat.get("ci_label") and current.get("next_action") != "Run CI re-evaluation (refine → review)":
        current["next_action"] = "Run CI re-evaluation (refine → review)"
        persist_feature(current)
    _refresh_epic_state(current)
    preview = current["rfe"].get("preview") or {}
    refreshed_workflow = _annotate_workflow(current, workflow(
        current["rfe"]["state"],
        (current.get("strat") or {}).get("state") if current.get("strat") else None,
        current["rfe"].get("target_version"),
        current["rfe"].get("labels", []),
        preview.get("status"),
        (preview.get("review") or {}).get("status"),
        current["rfe"].get("product_documentation_required"),
    ))
    if current.get("workflow") != refreshed_workflow:
        current["workflow"] = refreshed_workflow
        persist_feature(current)
    hydrate_strategy_markdown(current)


def persist_feature(item: dict) -> None:
    if not item.get("id", "").startswith("feature-"):
        return
    sync_feature_snapshots(item)
    feature_dir = LOCAL_WORKSPACE_ROOT / item["id"]
    feature_dir.mkdir(parents=True, exist_ok=True)
    (feature_dir / f"RFE-{item['id']}.md").write_text(rfe_markdown(item), encoding="utf-8")
    (feature_dir / "feature.json").write_text(json.dumps(item, indent=2), encoding="utf-8")


def prepared_task_path(item: dict) -> Path:
    preview = item["rfe"].get("preview") or {}
    local_rfe_id = str(preview.get("local_id", ""))
    if not re.fullmatch(r"(?:RFE|RHAIRFE)-\d+", local_rfe_id):
        raise HTTPException(status_code=409, detail="The prepared RFE has no valid local artifact ID")
    local_path = LOCAL_WORKSPACE_ROOT / item["id"] / "artifacts" / "rfe-tasks" / f"{local_rfe_id}.md"
    if not local_path.exists():
        legacy_paths = (
            LEGACY_LOCAL_WORKSPACE_ROOT / item["id"] / "artifacts" / "rfe-tasks" / f"{local_rfe_id}.md",
            WORKSPACE_ROOT / item["id"] / "artifacts" / "rfe-tasks" / f"{local_rfe_id}.md",
        )
        legacy_path = next((path for path in legacy_paths if path.exists()), None)
        if legacy_path:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(legacy_path, local_path)
    return local_path


def save_prepared_markdown(item: dict, markdown: str) -> Path:
    task_path = prepared_task_path(item)
    task_path.parent.mkdir(parents=True, exist_ok=True)
    existing = task_path.read_text(encoding="utf-8") if task_path.exists() else ""
    frontmatter = re.match(r"^---\s*\n.*?\n---\s*\n", existing, re.DOTALL)
    if frontmatter:
        header = frontmatter.group(0)
    else:
        preview = item["rfe"].get("preview") or {}
        priority = item["rfe"].get("input", {}).get("priority", "Normal")
        local_rfe_id = preview["local_id"]
        header = f"---\nrfe_id: {local_rfe_id}\ntitle: {json.dumps(item['title'])}\npriority: {priority}\nstatus: Draft\n---\n"
    task_path.write_text(header + markdown.strip() + "\n", encoding="utf-8")
    return task_path


def update_feature(item: dict, *, state: str, next_action: str, message: str, kind: str = "done") -> dict:
    item["state"] = state
    item["next_action"] = next_action
    item["updated_at"] = now()
    item["activity"].insert(0, activity(message, kind))
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = workflow(item["rfe"]["state"], item["strat"]["state"] if item["strat"] else None, item["rfe"].get("target_version"), item["rfe"].get("labels", []), preview.get("status"), (preview.get("review") or {}).get("status"), item["rfe"].get("product_documentation_required"))
    persist_feature(item)
    return item


def strat_gate_passes(item: dict) -> bool:
    return bool(item["rfe"].get("target_version")) and item["rfe"].get("product_documentation_required") in {"True", "False"} and RFE_RUBRIC_PASS in item["rfe"].get("labels", [])


def _strategy_local_path(item: dict) -> Path:
    strat_key = item.get("strat", {}).get("key")
    if not strat_key:
        raise HTTPException(status_code=409, detail="The STRAT has not been created yet")
    local_path = LOCAL_WORKSPACE_ROOT / item["id"] / "local" / "strat-tasks" / f"{strat_key}.md"
    if local_path.exists():
        return local_path
    raise HTTPException(status_code=409, detail=f"The strategy artifact for {strat_key} is not in the local workspace; pull it from Jira first")


def _materialize_ci_strategy(item: dict) -> Path:
    """Freshly pull the current Jira strategy into the CI artifact workspace."""
    strat = item.get("strat") or {}
    strat_key = strat.get("key")
    if not strat_key:
        raise HTTPException(status_code=409, detail="The STRAT has no Jira key")
    try:
        issue = _jira_request(f"/rest/api/2/issue/{strat_key}")
        fields = issue.get("fields", {})
        markdown = _jira_strategy_markdown(strat_key, fields).strip()
        if markdown:
            strat["strategy_markdown"] = markdown
    except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not pull {strat_key} from Jira: {exc}") from exc
    if not strat_key or not markdown:
        raise HTTPException(status_code=409, detail="The Jira STRAT has no strategy description to review")
    path = CI_WORKSPACE_ROOT / item["id"] / "artifacts" / "strat-tasks" / f"{strat_key}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    title = fields.get("summary") or item.get("title") or strat_key
    priority = (fields.get("priority") or {}).get("name") or item.get("rfe", {}).get("input", {}).get("priority", "Major")
    source_rfe = item.get("rfe", {}).get("key") or "RHAIRFE-0"
    path.write_text(
        "---\n"
        f"strat_id: {strat_key}\n"
        f"title: {json.dumps(title)}\n"
        f"source_rfe: {source_rfe}\n"
        f"jira_key: {strat_key}\n"
        f"priority: {priority}\n"
        "status: Refined\n"
        "---\n"
        f"{markdown}\n",
        encoding="utf-8",
    )
    return path


# STRAT states in which SME input is closed: the pushed strategy is under CI
# review, signed off, or decomposed into epics. A failed CI re-evaluation
# returns the STRAT to "Needs refinement", which reopens it. The frontend keeps
# a copy of this set (SME_INPUT_CLOSED_STATES in App.jsx).
SME_INPUT_CLOSED_STATES = frozenset({
    "Awaiting Jira review",
    "Jira review",
    "STRAT awaiting Jira review",
    "Ready for sign-off",
    "STRAT ready for sign-off",
    "Feature ready",
    "STRAT feature-ready",
    "EPIC decomposition running",
    "EPIC decomposition failed",
    "Epics submitted",
})


def _save_strategy_sme_input(item: dict, sme_input: str) -> Path:
    path = _strategy_local_path(item)
    content = path.read_text(encoding="utf-8")
    heading = "## Staff Engineer / SME Input"
    start = content.find(heading)
    if start < 0:
        raise HTTPException(status_code=409, detail="The strategy has no SME Input section")
    body_start = start + len(heading)
    next_heading = re.search(r"\n## ", content[body_start:])
    end = body_start + next_heading.start() if next_heading else len(content)
    replacement = f"\n\n{sme_input.strip()}\n"
    path.write_text(content[:body_start] + replacement + content[end:], encoding="utf-8")
    return path


def _start_strat_phase(item: dict, feature_id: str, phase: str) -> dict:
    strat = item.setdefault("strat", {})
    initial_stage = not strat.get("sme_input")
    phase_labels = {
        "refine": (
            "STRAT initial refinement running" if initial_stage else "STRAT refinement running",
            "Await STRAT refinement",
        ),
        "review": (
            "STRAT initial review running" if initial_stage else "STRAT review running",
            "Await STRAT review",
        ),
        "push": ("STRAT push running", "Run CI re-evaluation (refine → review)"),
        "jira_review": ("STRAT Jira review running", "Await CI re-evaluation"),
        "signoff": ("STRAT sign-off running", "Await STRAT sign-off"),
    }
    state, next_action = phase_labels[phase]
    job_id = uuid.uuid4().hex[:12]
    strat.setdefault(phase, {})
    strat[phase] = {"status": "running", "job_id": job_id, "started_at": now(), "stdout": [], "parsed_stdout": []}
    strat["state"] = state
    item["state"] = state
    item["next_action"] = next_action
    item["updated_at"] = now()
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = workflow(
        item["rfe"]["state"],
        strat.get("state") if strat.get("key") else None,
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        preview.get("status"),
        (preview.get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    persist_feature(item)
    task = asyncio.create_task(_run_strategy_phase_job(feature_id, job_id, phase, strat["key"]))
    STRAT_TASKS[job_id] = task
    track_feature_task(feature_id, task)
    task.add_done_callback(lambda completed: finish_feature_task(STRAT_TASKS, job_id, feature_id, completed))
    return item


def _resume_initial_strat_refinement(item: dict) -> None:
    """Recover a clone that finished strategy-create before refinement started."""
    strat = item.get("strat") or {}
    creation = strat.get("creation") or {}
    refine = strat.get("refine") or {}
    if refine.get("status") == "running" and refine.get("job_id") not in STRAT_TASKS:
        if strat.get("sme_input"):
            refine.update({
                "status": "error",
                "summary": "STRAT refinement was interrupted by a backend restart. Retry the refinement when ready.",
            })
            strat["state"] = "STRAT refinement failed"
            item["state"] = "STRAT refinement failed"
            item["next_action"] = "Refine strategy"
            persist_feature(item)
            return
        strat.pop("refine", None)
        item["state"] = "Needs SME input"
        item["next_action"] = "Await STRAT refinement"
    review = strat.get("review") or {}
    stale_runner_signature_error = (
        review.get("status") == "error"
        and "_run_strat_cli() missing 1 required positional argument: 'prompt'" in str(review.get("summary", ""))
        and not strat.get("sme_input")
    )
    if stale_runner_signature_error:
        # A short-lived runner signature mismatch from before the retry fix
        # can remain persisted after a backend restart. Keep it retryable;
        # startup recovery must not silently launch another Claude session.
        review["summary"] = "The previous STRAT review used an obsolete runner signature. Retry the review."
        strat["state"] = "STRAT review failed"
        item["state"] = "STRAT review failed"
        item["next_action"] = "Review strategy"
        persist_feature(item)
        return
    if (
        review.get("status") in {"passed", "needs_revision"}
        and not strat.get("sme_input")
        and strat.get("state") in {
            "STRAT initial review running",
            "Ready for sign-off",
            "Ready to push to Jira",
        }
    ):
        strat["state"] = "Needs SME input"
        current_state = item.get("state")
        item["state"] = "STRAT needs SME input"
        item["next_action"] = "Add Staff Engineer / SME Input"
        if current_state != item["state"]:
            item["activity"].insert(
                0,
                activity(
                    "Initial STRAT review completed with changes requested; SME input is now required",
                    "waiting",
                ),
            )
        item["workflow"] = workflow(
            item["rfe"].get("state", "Draft"),
            strat.get("state"),
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
    if (
        review.get("status") in {"passed", "needs_revision"}
        and strat.get("sme_input")
        and strat.get("state") == "STRAT review running"
    ):
        current_state = item.get("state")
        if review.get("pass"):
            strat["state"] = "Ready to push to Jira"
            item["state"] = "STRAT ready to push"
            item["next_action"] = "Push strategy to Jira"
            message = "Local STRAT review passed; strategy is ready to push to Jira"
            kind = "done"
        else:
            strat["state"] = "Needs SME input"
            item["state"] = "STRAT needs SME input"
            item["next_action"] = "Add Staff Engineer / SME Input"
            message = "Local STRAT review needs revision; update SME input and refine again"
            kind = "waiting"
        if current_state != item["state"]:
            item["activity"].insert(0, activity(message, kind))
        item["workflow"] = workflow(
            item["rfe"].get("state", "Draft"),
            strat.get("state"),
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
    jira_review = strat.get("jira_review") or {}
    if (
        jira_review.get("status") in {"passed", "needs_revision"}
        and strat.get("state") == "STRAT Jira review running"
    ):
        current_state = item.get("state")
        if jira_review.get("pass"):
            strat["state"] = "Ready for sign-off"
            item["state"] = "STRAT ready for sign-off"
            item["next_action"] = "Sign off STRAT"
            message = "Jira STRAT review passed; strategy is ready for sign-off"
            kind = "done"
        else:
            strat["state"] = "Needs refinement"
            item["state"] = "STRAT needs refinement"
            item["next_action"] = "Refine strategy"
            if strat.get("review"):
                strat["review"]["stale"] = True
            message = "Jira STRAT review needs revision; refine the strategy again"
            kind = "waiting"
        if current_state != item["state"]:
            item["activity"].insert(0, activity(message, kind))
        item["workflow"] = workflow(
            item["rfe"].get("state", "Draft"),
            strat.get("state"),
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
    if review.get("status") == "running" and review.get("job_id") not in STRAT_TASKS:
        recover_orphaned_strat_review(item)
        return
    if (
        item.get("id", "").startswith("feature-")
        and item.get("rfe", {}).get("state") == "Submitted"
        and strat.get("key")
        and creation.get("status") == "ready"
        and not strat.get("refine")
        and not strat.get("review")
    ):
        _start_strat_phase(item, item["id"], "refine")


async def cancel_feature_jobs(feature_id: str) -> None:
    tasks = [task for task in FEATURE_TASKS.get(feature_id, set()) if not task.done()]
    for task in tasks:
        task.cancel()
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)
    await cancel_active_process(feature_id)


def track_feature_task(feature_id: str, task: asyncio.Task) -> None:
    FEATURE_TASKS.setdefault(feature_id, set()).add(task)


def untrack_feature_task(feature_id: str, task: asyncio.Task) -> None:
    tasks = FEATURE_TASKS.get(feature_id)
    if not tasks:
        return
    tasks.discard(task)
    if not tasks:
        FEATURE_TASKS.pop(feature_id, None)


def finish_feature_task(registry: dict[str, asyncio.Task], job_id: str, feature_id: str, task: asyncio.Task) -> None:
    registry.pop(job_id, None)
    untrack_feature_task(feature_id, task)
    note_local_change(feature_id)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/jira/versions")
def jira_versions(project: str = Query(default="RHAIRFE")) -> list[str]:
    try:
        return _jira_project_versions(project)
    except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
        raise HTTPException(status_code=503, detail=f"Jira versions are unavailable: {exc}") from exc


@app.get("/api/features")
async def list_features(search: str = Query(default="")) -> list[dict]:
    for feature_id in list(FEATURES):
        _refresh_submitted_feature(feature_id)
        _resume_initial_strat_refinement(FEATURES[feature_id])
    needle = search.strip().lower()
    items = list(FEATURES.values())
    if needle:
        items = [item for item in items if needle in str(item).lower()]
    return items


@app.get("/api/features/{feature_id}")
async def read_feature(feature_id: str) -> dict:
    item = get_feature(feature_id)
    _resume_initial_strat_refinement(item)
    return item


@app.get("/api/features/{feature_id}/snapshots")
def list_feature_snapshots(feature_id: str, lifecycle: str | None = None) -> list[dict]:
    item = get_feature(feature_id)
    sync_feature_snapshots(item)
    entries = _snapshot_manifest(item)["snapshots"]
    if lifecycle:
        entries = [entry for entry in entries if entry.get("lifecycle") == lifecycle]
    return entries


@app.get("/api/features/{feature_id}/snapshots/{snapshot_id}")
def read_feature_snapshot(feature_id: str, snapshot_id: str) -> dict:
    item = get_feature(feature_id)
    manifest = _snapshot_manifest(item)
    entry = next((candidate for candidate in manifest["snapshots"] if candidate.get("id") == snapshot_id), None)
    if not entry:
        raise HTTPException(status_code=404, detail=f"Snapshot {snapshot_id} was not found")
    path = (PROJECT_ROOT / entry["artifact_path"]).resolve()
    root = _snapshot_root(item).resolve()
    if not path.is_relative_to(root):
        raise HTTPException(status_code=409, detail="Snapshot artifact path is outside the feature workspace")
    try:
        raw_content = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Snapshot artifact is unavailable") from exc
    content: object = json.loads(raw_content) if entry.get("media_type") == "application/json" else raw_content
    return {**entry, "content": content}


@app.get("/api/features/{feature_id}/jira-strategy")
async def read_jira_strategy(feature_id: str) -> dict:
    """The local strategy and Jira's copy, for comparing them before a sync."""
    item = get_feature(feature_id)
    strat_key = (item.get("strat") or {}).get("key")
    if not strat_key:
        raise HTTPException(status_code=409, detail="This feature has no STRAT")

    def jira_markdown() -> str:
        return _jira_strategy_markdown(strat_key, _jira_request(f"/rest/api/2/issue/{strat_key}").get("fields", {})).strip()

    try:
        jira = await asyncio.to_thread(jira_markdown)
    except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
        raise HTTPException(status_code=502, detail=f"Could not read {strat_key} from Jira: {exc}") from exc
    path = _sync_local_strategy_path(feature_id, strat_key)
    local = strip_frontmatter(path.read_text(encoding="utf-8")).strip() if path.exists() else ""
    return {"key": strat_key, "local": local, "jira": jira}


@app.get("/api/strats/{strat_key}")
def read_strat(strat_key: str) -> dict:
    normalized = strat_key.strip().upper()
    for item in FEATURES.values():
        if item["strat"] and item["strat"]["key"] == normalized:
            return item
    raise HTTPException(status_code=404, detail=f"STRAT {normalized} was not found")


@app.post("/api/features")
def create_feature(request: CreateFeatureRequest) -> dict:
    feature_numbers = [
        int(match.group(1))
        for key in FEATURES
        if (match := re.fullmatch(r"feature-(\d+)", key))
    ]
    feature_id = f"feature-{max(feature_numbers, default=0) + 1}"
    local_numbers = []
    for item in FEATURES.values():
        local_id = item.get("rfe", {}).get("local_id") or ""
        if match := re.fullmatch(r"RFE-(\d+)", local_id):
            local_numbers.append(int(match.group(1)))
    local_rfe_id = f"RFE-{max(local_numbers, default=0) + 1:03d}"
    item = feature(
        feature_id,
        request.title,
        request.problem or "New product intent awaiting clarification",
        local_rfe_id,
        "Draft",
        None,
        "RFE draft",
        "Assess RFE",
        rfe_input=request.model_dump(exclude={"title"}),
        local_rfe_id=local_rfe_id,
    )
    item["activity"] = [activity("Feature created by James Tanner")]
    item["conversation"] = [{"author": "Coordinator", "kind": "agent", "text": "The local RFE is ready for assessment. I’ll keep implementation details out of the RFE."}]
    FEATURES[feature_id] = item
    persist_feature(item)
    return item


@app.post("/api/features/{feature_id}/actions")
async def perform_action(feature_id: str, request: ActionRequest) -> dict:
    item = get_feature(feature_id)
    action = request.action
    note_local_change(feature_id)

    if action == "confirm_intent":
        if request.rfe_input:
            item["rfe"]["input"] = request.rfe_input.model_dump()
        if request.title.strip():
            item["title"] = request.title.strip()
        item["rfe"]["state"] = "Draft"
        if item["rfe"].get("assessment"):
            item["rfe"]["assessment"]["stale"] = True
        if item["rfe"].get("preview"):
            item["rfe"]["preview"]["status"] = "stale"
            item["rfe"]["preview"]["stale"] = True
        item["rfe"]["labels"] = [label for label in item["rfe"].get("labels", []) if label != RFE_RUBRIC_PASS]
        return update_feature(item, state="RFE draft", next_action="Assess RFE", message="Business intent saved; local RFE draft is ready for assessment")

    if action == "run_review":
        item["rfe"]["state"] = "Approved"
        return update_feature(item, state="RFE approved", next_action="Create RFE", message="PM review and feasibility checks passed")

    if action == "prepare_rfe":
        assessment = item["rfe"].get("assessment") or {}
        if not assessment.get("pass") or assessment.get("stale"):
            raise HTTPException(status_code=409, detail="Run a current passing assessment before preparing the RFE")
        preview = item["rfe"].get("preview") or {}
        if preview.get("status") == "running":
            return item
        local_rfe_id = item["rfe"].get("local_id") or item["rfe"].get("key")
        if not local_rfe_id or not re.fullmatch(r"RFE-\d+", local_rfe_id):
            raise HTTPException(status_code=409, detail="The WIP feature has no valid local RFE ID")
        job_id = uuid.uuid4().hex[:12]
        item["rfe"]["preview"] = {
            "status": "running",
            "job_id": job_id,
            "local_id": local_rfe_id,
            "stdout": [],
            "parsed_stdout": [],
            "stale": False,
        }
        item["state"] = "RFE preparation running"
        item["next_action"] = "Await RFE preparation"
        item["updated_at"] = now()
        persist_feature(item)
        task = asyncio.create_task(_run_prepare_job(feature_id, job_id, rfe_markdown(item), local_rfe_id))
        PREPARE_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(PREPARE_TASKS, job_id, feature_id, completed))
        return item

    if action == "save_rfe_markdown":
        preview = item["rfe"].get("preview") or {}
        if preview.get("status") not in {"ready", "stale"} or not preview.get("markdown"):
            raise HTTPException(status_code=409, detail="Prepare the RFE before editing its Markdown artifact")
        markdown = request.markdown.strip()
        if len(markdown) < 20:
            raise HTTPException(status_code=422, detail="The RFE Markdown cannot be empty")
        save_prepared_markdown(item, markdown)
        preview["markdown"] = markdown
        preview["stale"] = False
        review = preview.get("review")
        if review:
            review["stale"] = True
        return update_feature(
            item,
            state="RFE edits saved",
            next_action="Review RFE",
            message="The prepared RFE Markdown was saved; final review is required again",
            kind="human",
        )

    if action == "review_rfe":
        preview = item["rfe"].get("preview") or {}
        if preview.get("status") not in {"ready", "stale"} or not preview.get("markdown"):
            raise HTTPException(status_code=409, detail="Prepare the RFE before running its final review")
        review = preview.get("review") or {}
        if review.get("status") == "running":
            return item
        if request.markdown.strip():
            markdown = request.markdown.strip()
            if len(markdown) < 20:
                raise HTTPException(status_code=422, detail="The RFE Markdown cannot be empty")
            save_prepared_markdown(item, markdown)
            preview["markdown"] = markdown
            preview["stale"] = False
            review["stale"] = False
        elif review.get("stale"):
            raise HTTPException(status_code=409, detail="Save the edited RFE Markdown before reviewing it")
        local_rfe_id = preview.get("local_id")
        if not local_rfe_id:
            raise HTTPException(status_code=409, detail="The prepared RFE has no local artifact ID")
        job_id = uuid.uuid4().hex[:12]
        preview["review"] = {
            "status": "running",
            "job_id": job_id,
            "stdout": [],
            "parsed_stdout": [],
            "stale": False,
        }
        item["state"] = "RFE review running"
        item["next_action"] = "Await RFE review"
        item["updated_at"] = now()
        persist_feature(item)
        task = asyncio.create_task(_run_review_job(feature_id, job_id, local_rfe_id))
        REVIEW_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(REVIEW_TASKS, job_id, feature_id, completed))
        return item

    if action == "run_rfe_quality_gate":
        if item["rfe"].get("state") != "Submitted" or not item["rfe"].get("key", "").startswith("RHAIRFE-"):
            raise HTTPException(status_code=409, detail="Submit the RFE to Jira before running its CI quality gate")
        quality_gate = item["rfe"].get("quality_gate") or {}
        if quality_gate.get("status") == "running":
            return item
        job_id = uuid.uuid4().hex[:12]
        item["rfe"]["quality_gate"] = {
            "status": "running",
            "job_id": job_id,
            "stdout": [],
            "parsed_stdout": [],
            "execution_mode": "ci-simulation",
        }
        item["state"] = "RFE quality gate running"
        item["next_action"] = "Await RFE quality gate"
        item["updated_at"] = now()
        item["activity"].insert(0, activity("RFE quality gate started in CI simulation", "active"))
        item["workflow"] = workflow(
            item["rfe"]["state"],
            item["strat"]["state"] if item.get("strat") else None,
            item["rfe"].get("target_version"),
            item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"),
            ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
        task = asyncio.create_task(_run_rfe_quality_gate_job(feature_id, job_id, item["rfe"]["key"]))
        RFE_CI_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(RFE_CI_TASKS, job_id, feature_id, completed))
        return item

    if action == "run_epic_decomposition":
        strat = item.get("strat") or {}
        if not strat.get("key") or strat.get("state") not in {"Feature ready", "STRAT feature-ready", "EPIC decomposition failed", "EPIC submission failed"}:
            raise HTTPException(status_code=409, detail="Sign off the STRAT before running CI epic creation")
        epics = item.get("epics") or {}
        if epics.get("status") == "submitted":
            return item
        job_id = uuid.uuid4().hex[:12]
        item["epics"] = {
            "status": "running",
            "job_id": job_id,
            "execution_mode": "ci-simulation",
            "stdout": [],
            "parsed_stdout": [],
            "submission": {"stdout": [], "parsed_stdout": []},
        }
        strat["state"] = "EPIC decomposition running"
        item["state"] = "Epic CI stage running"
        item["next_action"] = "Await epic creation"
        item["mode"] = "epic"
        item["updated_at"] = now()
        item["activity"].insert(0, activity("Epic decomposition and Jira submission started in CI simulation", "active"))
        item["workflow"] = workflow(
            item["rfe"]["state"], strat["state"], item["rfe"].get("target_version"), item["rfe"].get("labels", []),
            (item["rfe"].get("preview") or {}).get("status"), ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
            item["rfe"].get("product_documentation_required"),
        )
        persist_feature(item)
        task = asyncio.create_task(_run_epic_decomposition_job(feature_id, job_id, strat["key"]))
        EPIC_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(EPIC_TASKS, job_id, feature_id, completed))
        return item

    if action == "sync_jira":
        return await _sync_with_jira(item, request.resolution)

    if action == "cancel_process":
        preview = item["rfe"].get("preview") or {}
        assessment_running = (item["rfe"].get("assessment") or {}).get("status") == "running"
        preparation_running = preview.get("status") == "running"
        review_running = (preview.get("review") or {}).get("status") == "running"
        submission_running = (preview.get("submission") or {}).get("status") == "running"
        quality_gate_running = (item["rfe"].get("quality_gate") or {}).get("status") == "running"
        strat_creation_running = ((item.get("strat") or {}).get("creation") or {}).get("status") == "running"
        strat_refine_running = ((item.get("strat") or {}).get("refine") or {}).get("status") == "running"
        strat_review_running = ((item.get("strat") or {}).get("review") or {}).get("status") == "running"
        strat_jira_review_running = ((item.get("strat") or {}).get("jira_review") or {}).get("status") == "running"
        strat_push_running = ((item.get("strat") or {}).get("push") or {}).get("status") == "running"
        strat_signoff_running = ((item.get("strat") or {}).get("signoff") or {}).get("status") == "running"
        epic_running = (item.get("epics") or {}).get("status") == "running"
        if not any((assessment_running, preparation_running, review_running, submission_running, quality_gate_running, strat_creation_running, strat_refine_running, strat_review_running, strat_jira_review_running, strat_push_running, strat_signoff_running, epic_running)):
            raise HTTPException(status_code=409, detail="There is no active RFE process to cancel")
        await cancel_feature_jobs(feature_id)
        if assessment_running:
            item["rfe"]["assessment"]["status"] = "cancelled"
            item["rfe"]["state"] = "Draft"
        if preparation_running:
            preview["status"] = "cancelled"
        if review_running:
            preview.setdefault("review", {})["status"] = "cancelled"
        if submission_running:
            preview.setdefault("submission", {})["status"] = "cancelled"
        if quality_gate_running:
            item["rfe"].setdefault("quality_gate", {})["status"] = "cancelled"
        if strat_creation_running:
            item["strat"].setdefault("creation", {})["status"] = "cancelled"
        for phase in ("refine", "review", "jira_review", "push", "signoff"):
            if ((item.get("strat") or {}).get(phase) or {}).get("status") == "running":
                item["strat"][phase]["status"] = "cancelled"
        if epic_running:
            item.setdefault("epics", {})["status"] = "cancelled"
        if quality_gate_running:
            item["state"] = "RFE quality gate cancelled"
            item["next_action"] = "Run RFE quality gate (CI)"
        elif preparation_running or review_running or submission_running:
            item["state"] = "RFE process cancelled"
            item["next_action"] = "Create RFE" if preparation_running else "Create & submit RFE" if submission_running else "Review RFE"
        elif strat_creation_running:
            item["state"] = "STRAT creation cancelled"
            item["next_action"] = "Clone RFE into STRAT"
        elif epic_running:
            item["strat"]["state"] = "EPIC decomposition failed"
            item["state"] = "Epic CI stage cancelled"
            item["next_action"] = "Retry epic creation (CI)"
        elif any((strat_refine_running, strat_review_running, strat_jira_review_running, strat_push_running, strat_signoff_running)):
            if strat_refine_running:
                item["strat"]["state"] = "Needs refinement"
                item["state"] = "STRAT refinement cancelled"
                item["next_action"] = "Refine strategy"
            elif strat_jira_review_running:
                item["strat"]["state"] = "Awaiting Jira review"
                item["state"] = "STRAT awaiting Jira review"
                item["next_action"] = "Run CI re-evaluation (refine → review)"
            elif strat_push_running:
                item["strat"]["state"] = "Ready to push to Jira"
                item["state"] = "STRAT ready to push"
                item["next_action"] = "Push strategy to Jira"
            else:
                item["state"] = "STRAT process cancelled"
                item["next_action"] = "Add Staff Engineer / SME Input" if item.get("strat", {}).get("review") else "Clone RFE into STRAT"
        else:
            item["state"] = "RFE assessment cancelled"
            item["next_action"] = "Assess RFE"
        return update_feature(item, state=item["state"], next_action=item["next_action"], message="The active RFE process was cancelled", kind="waiting")

    if action == "submit_rfe":
        preview = item["rfe"].get("preview") or {}
        review = preview.get("review") or {}
        if preview.get("status") != "ready" or preview.get("stale") or review.get("status") != "passed" or not review.get("pass") or review.get("stale"):
            raise HTTPException(status_code=409, detail="Run a passing final RFE review before creating it")
        submission = preview.get("submission") or {}
        if submission.get("status") == "running":
            return item
        local_rfe_id = preview.get("local_id")
        if not local_rfe_id:
            raise HTTPException(status_code=409, detail="The prepared RFE has no local artifact ID")
        job_id = uuid.uuid4().hex[:12]
        preview["submission"] = {
            "status": "running",
            "job_id": job_id,
            "stdout": [],
            "parsed_stdout": [],
        }
        item["state"] = "RFE submission running"
        item["next_action"] = "Await RFE submission"
        item["updated_at"] = now()
        persist_feature(item)
        task = asyncio.create_task(_run_submit_job(feature_id, job_id, local_rfe_id))
        SUBMIT_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(SUBMIT_TASKS, job_id, feature_id, completed))
        return item

    if action == "set_target_version":
        target_version = request.target_version.strip()
        product_documentation_required = request.product_documentation_required.strip()
        if product_documentation_required not in {"True", "False"}:
            raise HTTPException(status_code=422, detail="Choose Product Documentation Required: True or False")
        try:
            target_versions = await asyncio.to_thread(_jira_project_versions, "RHAIRFE")
        except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
            raise HTTPException(status_code=503, detail=f"Jira versions are unavailable: {exc}") from exc
        if target_version not in target_versions:
            raise HTTPException(status_code=422, detail="Choose a supported Target Version")
        if item["rfe"]["state"] != "Submitted":
            raise HTTPException(status_code=409, detail="Submit the RFE before setting its Target Version")
        try:
            await asyncio.to_thread(_jira_update_rfe, item["rfe"]["key"], target_version, product_documentation_required)
        except (OSError, RuntimeError, ValueError, urllib.error.HTTPError, urllib.error.URLError) as exc:
            raise HTTPException(status_code=502, detail=f"Could not update the Jira RFE gate fields: {exc}") from exc
        item["rfe"]["target_version"] = target_version
        item["rfe"]["product_documentation_required"] = product_documentation_required
        if strat_gate_passes(item):
            return update_feature(item, state="Ready for STRAT", next_action="Clone RFE into STRAT", message=f"Target Version set to {target_version}; RFE rubric-pass gate is satisfied")
        return update_feature(item, state="Waiting for STRAT gate", next_action="Resolve RFE rubric gate", message=f"Target Version set to {target_version}; waiting for {RFE_RUBRIC_PASS}", kind="waiting")

    if action == "clone_strat":
        if not strat_gate_passes(item):
            raise HTTPException(status_code=409, detail=f"STRAT clone is gated by Target Version and {RFE_RUBRIC_PASS}")
        creation = (item.get("strat") or {}).get("creation") or {}
        if creation.get("status") == "running":
            return item
        job_id = uuid.uuid4().hex[:12]
        item["strat"] = {
            "key": None,
            "state": "STRAT creation running",
            "sme_input": "",
            "creation": {
                "status": "running",
                "job_id": job_id,
                "stdout": [],
                "parsed_stdout": [],
            },
        }
        item["state"] = "STRAT creation running"
        item["next_action"] = "Await STRAT creation"
        item["updated_at"] = now()
        persist_feature(item)
        task = asyncio.create_task(_run_strategy_create_job(feature_id, job_id, item["rfe"]["key"]))
        STRAT_TASKS[job_id] = task
        track_feature_task(feature_id, task)
        task.add_done_callback(lambda completed: finish_feature_task(STRAT_TASKS, job_id, feature_id, completed))
        return item

    if action == "save_sme_input":
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before adding SME input")
        if any((item["strat"].get(phase) or {}).get("status") == "running" for phase in ("creation", "refine", "review", "jira_review")):
            raise HTTPException(status_code=409, detail="Wait for the current STRAT workflow step to finish before adding SME input")
        if not item["strat"].get("review") or item["strat"]["review"].get("status") == "running":
            raise HTTPException(status_code=409, detail="Wait for the initial STRAT review before adding SME input")
        if item["strat"].get("state") in SME_INPUT_CLOSED_STATES:
            raise HTTPException(status_code=409, detail="SME input is closed: the strategy has been pushed to Jira for review, signed off or decomposed")
        if not request.sme_input.strip():
            raise HTTPException(status_code=422, detail="SME input cannot be empty")
        local_strategy_path = LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks" / f"{item['strat']['key']}.md"
        if not local_strategy_path.exists():
            pull = {"status": "running", "stdout": [], "parsed_stdout": []}
            item["strat"]["pull"] = pull
            persist_feature(item)

            def on_pull_event(raw_line: str, parsed_line: str) -> None:
                append_strategy_phase_output(item, "pull", raw_line, parsed_line)
                item["updated_at"] = now()
                persist_feature(item)

            try:
                result = await pull_local_strategy(
                    feature_id,
                    item["strat"]["key"],
                    on_event=on_pull_event,
                )
            except Exception as exc:
                pull.update({"status": "error", "summary": str(exc)})
                persist_feature(item)
                raise HTTPException(status_code=502, detail=f"Could not pull the STRAT for SME input: {exc}") from exc
            result["stdout"] = pull.get("stdout", [])
            result["parsed_stdout"] = pull.get("parsed_stdout", [])
            item["strat"]["pull"] = result
            # The pulled file is Jira's strategy: a sync point. The SME input
            # saved next is then a local change until it is pushed.
            rebaseline_jira_sync(item, "pulled for SME input")
            persist_feature(item)
        try:
            _save_strategy_sme_input(item, request.sme_input)
        except OSError as exc:
            raise HTTPException(status_code=500, detail=f"Could not save SME input: {exc}") from exc
        item["strat"]["sme_input"] = request.sme_input.strip()
        capture_strat_snapshot(item, "sme_input", sme_input=item["strat"]["sme_input"])
        hydrate_strategy_markdown(item)
        if item["strat"].get("review"):
            item["strat"]["review"]["stale"] = True
        item["strat"]["state"] = "Needs refinement"
        return update_feature(item, state="STRAT input saved", next_action="Refine strategy", message="Staff Engineer / SME Input saved; refinement is next", kind="human")

    if action in {"refine_strat", "regenerate_strategy"}:
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before refining it")
        initial_refine_retry = (
            (item["strat"].get("refine") or {}).get("status") == "error"
            and not item["strat"].get("sme_input")
            and not item["strat"].get("review")
        )
        if not item["strat"].get("sme_input") and not initial_refine_retry:
            raise HTTPException(status_code=409, detail="Save SME input before refining the strategy")
        if any((item["strat"].get(phase) or {}).get("status") == "running" for phase in ("creation", "refine", "review", "jira_review", "push", "signoff")):
            return item
        return _start_strat_phase(item, feature_id, "refine")

    if action == "review_strat":
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before reviewing it")
        if (item["strat"].get("refine") or {}).get("status") == "running":
            raise HTTPException(status_code=409, detail="Wait for STRAT refinement to finish before reviewing it")
        if item["strat"].get("state") not in {"STRAT initial refinement complete", "STRAT refinement complete", "STRAT refined", "STRAT review failed"}:
            raise HTTPException(status_code=409, detail="Refine the strategy before reviewing it")
        if any((item["strat"].get(phase) or {}).get("status") == "running" for phase in ("review", "push", "jira_review", "signoff")):
            return item
        return _start_strat_phase(item, feature_id, "review")

    if action == "jira_review":
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before running Jira review")
        if (item["strat"].get("push") or {}).get("status") != "submitted":
            raise HTTPException(status_code=409, detail="Push the strategy to Jira before running Jira review")
        if item["strat"].get("state") not in {"Awaiting Jira review", "Jira review", "STRAT awaiting Jira review", "STRAT Jira review failed"}:
            raise HTTPException(status_code=409, detail="The STRAT is not awaiting Jira review")
        if any((item["strat"].get(phase) or {}).get("status") == "running" for phase in ("creation", "refine", "review", "jira_review", "push", "signoff")):
            return item
        await asyncio.to_thread(_materialize_ci_strategy, item)
        return _start_strat_phase(item, feature_id, "jira_review")

    if action in {"push_strat", "push_ci"}:
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before pushing it")
        if item["strat"].get("state") != "Ready to push to Jira":
            raise HTTPException(status_code=409, detail="The STRAT must be ready to push to Jira")
        if item["strat"].get("ci_label") not in {"strat-creator-needs-attention", "strat-creator-rubric-pass"}:
            raise HTTPException(status_code=409, detail="The STRAT must have a Jira review verdict before it can be pushed")
        if not (item["strat"].get("review") or {}).get("pass") or (item["strat"].get("review") or {}).get("stale"):
            raise HTTPException(status_code=409, detail="Run a passing local STRAT review before pushing it")
        return _start_strat_phase(item, feature_id, "push")

    if action == "signoff_strat":
        if not item.get("strat") or not item["strat"].get("key"):
            raise HTTPException(status_code=409, detail="Clone the RFE into a STRAT before signing it off")
        if item["strat"].get("ci_label") != "strat-creator-rubric-pass":
            raise HTTPException(status_code=409, detail="The STRAT must have a Jira rubric pass before sign-off")
        if (item["strat"].get("push") or {}).get("status") != "submitted" or item["strat"].get("state") not in {"Ready for sign-off", "STRAT ready for sign-off"}:
            raise HTTPException(status_code=409, detail="Push the strategy to Jira and wait for Jira approval before sign-off")
        final_review = item["strat"].get("jira_review") or item["strat"].get("review") or {}
        if not final_review.get("pass") or final_review.get("stale"):
            raise HTTPException(status_code=409, detail="Run a passing STRAT review before sign-off")
        return _start_strat_phase(item, feature_id, "signoff")

    raise HTTPException(status_code=400, detail=f"Unsupported action: {action}")


@app.delete("/api/features/{feature_id}")
async def delete_feature(feature_id: str) -> dict:
    item = get_feature(feature_id)
    if not feature_id.startswith("feature-") or item["rfe"].get("state") == "Submitted":
        raise HTTPException(status_code=409, detail="Only local, unsubmitted WIP features can be deleted")
    await cancel_feature_jobs(feature_id)
    FEATURES.pop(feature_id, None)
    for feature_dir in (
        WORKSPACE_ROOT / feature_id,
        LOCAL_WORKSPACE_ROOT / feature_id,
        CI_WORKSPACE_ROOT / feature_id,
        LEGACY_LOCAL_WORKSPACE_ROOT / feature_id,
        LEGACY_CI_WORKSPACE_ROOT / feature_id,
    ):
        if feature_dir.exists():
            shutil.rmtree(feature_dir)
    return {"deleted": True, "id": feature_id}


def rfe_markdown(item: dict) -> str:
    return _rfe_intent_markdown(item)


def append_prepare_output(item: dict, raw_line: str, parsed_line: str) -> None:
    preview = item["rfe"].setdefault("preview", {})
    if raw_line:
        preview.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        preview.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_prepare_job(feature_id: str, job_id: str, markdown: str, local_rfe_id: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_prepare_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await prepare_local_rfe(
            feature_id,
            local_rfe_id,
            item["title"],
            item["rfe"].get("input", {}).get("priority", "Normal"),
            markdown,
            on_event=on_agent_event,
        )
    except Exception as exc:
        preview = item["rfe"].get("preview", {})
        preview.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["state"] = "RFE preparation failed"
        item["next_action"] = "Create RFE"
        item["activity"].insert(0, activity(f"RFE preparation failed: {exc}", "waiting"))
        persist_feature(item)
        return

    preview = item["rfe"].setdefault("preview", {})
    preview.update(result)
    preview["status"] = "ready"
    preview["job_id"] = job_id
    item["state"] = "RFE ready for review"
    item["next_action"] = "Review RFE"
    item["workflow"] = workflow(item["rfe"]["state"], None, item["rfe"].get("target_version"), item["rfe"].get("labels", []), "ready", product_documentation_required=item["rfe"].get("product_documentation_required"))
    item["activity"].insert(0, activity("Final RFE prepared for James Tanner to review"))
    persist_feature(item)


def append_review_output(item: dict, raw_line: str, parsed_line: str = "") -> None:
    review = item["rfe"].setdefault("preview", {}).setdefault("review", {})
    if raw_line:
        review.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        review.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_review_job(feature_id: str, job_id: str, local_rfe_id: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_review_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await review_local_rfe(feature_id, local_rfe_id, on_event=on_agent_event)
    except Exception as exc:
        review = item["rfe"].setdefault("preview", {}).setdefault("review", {})
        review.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["state"] = "RFE review failed"
        item["next_action"] = "Review RFE"
        item["activity"].insert(0, activity(f"RFE final review failed: {exc}", "waiting"))
        persist_feature(item)
        return

    review = item["rfe"].setdefault("preview", {}).setdefault("review", {})
    result["stdout"] = review.get("stdout", [])
    result["parsed_stdout"] = review.get("parsed_stdout", [])
    result["job_id"] = job_id
    item["rfe"]["preview"]["review"] = result
    item["rfe"]["preview"]["stale"] = False
    item["rfe"]["preview"]["markdown"] = result["markdown"]
    item["workflow"] = workflow(
        item["rfe"]["state"],
        item["strat"]["state"] if item["strat"] else None,
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        "ready",
        result.get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    if result.get("pass"):
        item["state"] = "RFE ready for submission"
        item["next_action"] = "Create & submit RFE"
        message = "Final RFE review passed; the Markdown artifact is ready to create in Jira"
        kind = "done"
    else:
        item["state"] = "RFE review needs revision"
        item["next_action"] = "Edit RFE"
        message = "Final RFE review found issues; edit the Markdown artifact and review again"
        kind = "waiting"
    item["activity"].insert(0, activity(message, kind))
    persist_feature(item)


def append_submission_output(item: dict, raw_line: str, parsed_line: str = "") -> None:
    submission = item["rfe"].setdefault("preview", {}).setdefault("submission", {})
    if raw_line:
        submission.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        submission.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_submit_job(feature_id: str, job_id: str, local_rfe_id: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_submission_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await submit_local_rfe(feature_id, local_rfe_id, on_event=on_agent_event)
    except Exception as exc:
        submission = item["rfe"].setdefault("preview", {}).setdefault("submission", {})
        submission.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["state"] = "RFE submission failed"
        item["next_action"] = "Create & submit RFE"
        item["activity"].insert(0, activity(f"RFE submission failed: {exc}", "waiting"))
        persist_feature(item)
        return

    submission = item["rfe"].setdefault("preview", {}).setdefault("submission", {})
    result["stdout"] = submission.get("stdout", [])
    result["parsed_stdout"] = submission.get("parsed_stdout", [])
    result["job_id"] = job_id
    item["rfe"]["local_id"] = item["rfe"].get("local_id") or local_rfe_id
    item["rfe"]["key"] = result["jira_key"]
    item["rfe"]["state"] = "Submitted"
    item["rfe"]["preview"]["submission"] = result
    item["state"] = "RFE submitted"
    item["next_action"] = "Approve request"
    item["activity"].insert(0, activity(f"RFE submitted to Jira as {result['jira_key']}", "done"))
    persist_feature(item)


def append_rfe_quality_gate_output(item: dict, raw_line: str, parsed_line: str = "") -> None:
    gate = item["rfe"].setdefault("quality_gate", {})
    if raw_line:
        gate.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        gate.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_rfe_quality_gate_job(feature_id: str, job_id: str, rfe_key: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_rfe_quality_gate_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await run_rfe_quality_gate(feature_id, rfe_key, on_event=on_agent_event)
        issue = await asyncio.to_thread(_jira_request, f"/rest/api/2/issue/{rfe_key}")
        fields = issue.get("fields", {})
        labels = fields.get("labels") or []
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        gate = item["rfe"].setdefault("quality_gate", {})
        gate.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["state"] = "RFE quality gate failed"
        item["next_action"] = "Run RFE quality gate (CI)"
        item["activity"].insert(0, activity(f"RFE quality gate failed: {exc}", "waiting"))
        persist_feature(item)
        return

    gate = item["rfe"].setdefault("quality_gate", {})
    gate.update(result)
    gate["job_id"] = job_id
    gate["labels"] = labels
    item["rfe"]["labels"] = labels
    item["rfe"]["jira_status"] = (fields.get("status") or {}).get("name", "")
    verdict = next((label for label in (RFE_RUBRIC_PASS, "rfe-creator-needs-attention") if label in labels), None)
    if verdict == RFE_RUBRIC_PASS:
        gate.update({"status": "passed", "verdict": verdict})
        item["state"] = "RFE quality gate passed"
        item["next_action"] = "Approve request"
        item["activity"].insert(0, activity(f"RFE quality gate passed with {verdict}", "done"))
    else:
        gate.update({"status": "needs_attention", "verdict": verdict})
        item["state"] = "RFE quality gate needs attention"
        item["next_action"] = "Run RFE quality gate (CI)"
        item["activity"].insert(0, activity("RFE quality gate completed without a rubric pass", "waiting"))
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = workflow(
        item["rfe"]["state"],
        item["strat"]["state"] if item.get("strat") else None,
        item["rfe"].get("target_version"),
        labels,
        preview.get("status"),
        (preview.get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    persist_feature(item)


def append_strategy_creation_output(item: dict, raw_line: str, parsed_line: str = "") -> None:
    creation = item.setdefault("strat", {}).setdefault("creation", {})
    if raw_line:
        creation.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        creation.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_strategy_create_job(feature_id: str, job_id: str, rfe_key: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_strategy_creation_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await create_local_strategy(feature_id, rfe_key, on_event=on_agent_event)
    except Exception as exc:
        creation = item.setdefault("strat", {}).setdefault("creation", {})
        creation.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["strat"]["state"] = "STRAT creation failed"
        item["state"] = "STRAT creation failed"
        item["next_action"] = "Clone RFE into STRAT"
        item["activity"].insert(0, activity(f"STRAT creation failed: {exc}", "waiting"))
        persist_feature(item)
        return

    creation = item.setdefault("strat", {}).setdefault("creation", {})
    result["stdout"] = creation.get("stdout", [])
    result["parsed_stdout"] = creation.get("parsed_stdout", [])
    result["job_id"] = job_id
    item["strat"] = {
        "key": result["jira_key"],
        "state": "Needs SME input",
        "sme_input": "",
        "creation": result,
    }
    item["mode"] = "strat"
    item["state"] = "Needs SME input"
    item["next_action"] = "Add Staff Engineer / SME Input"
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = workflow(
        item["rfe"]["state"],
        item["strat"]["state"],
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        preview.get("status"),
        (preview.get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    item["activity"].insert(0, activity(f"{item['rfe']['key']} cloned into {result['jira_key']}", "done"))
    capture_strat_snapshot(
        item,
        "initial_strategy",
        source_rfe_markdown=((item.get("rfe") or {}).get("preview") or {}).get("markdown", ""),
        strategy_markdown=_snapshot_markdown(result.get("artifact_path")),
        artifact_path=result.get("artifact_path"),
    )
    persist_feature(item)
    _start_strat_phase(item, feature_id, "refine")


def append_strategy_phase_output(item: dict, phase: str, raw_line: str, parsed_line: str = "") -> None:
    phase_data = item.setdefault("strat", {}).setdefault(phase, {})
    if raw_line:
        phase_data.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        phase_data.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_strategy_phase_job(feature_id: str, job_id: str, phase: str, strat_key: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_strategy_phase_output(item, phase, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    runners = {
        "refine": refine_local_strategy,
        "review": review_local_strategy,
        "push": push_local_strategy,
        "signoff": signoff_local_strategy,
        "jira_review": re_evaluate_ci_strategy,
    }
    if phase == "review" and not item.get("strat", {}).get("sme_input"):
        runners[phase] = initial_ci_review_strategy
    try:
        # Strategy creation and the first refinement are CI-owned artifacts.
        # SME-driven refinement deliberately remains local, so select the
        # workspace explicitly instead of letting the runner default to the
        # local workspace for both cases.
        if phase == "refine" and not item.get("strat", {}).get("sme_input"):
            result = await refine_local_strategy(feature_id, strat_key, on_event=on_agent_event, mode="ci")
        else:
            result = await runners[phase](feature_id, strat_key, on_event=on_agent_event)
    except Exception as exc:
        phase_data = item.setdefault("strat", {}).setdefault(phase, {})
        phase_data.update({"status": "error", "summary": str(exc), "job_id": job_id})
        failure_state = "STRAT Jira review failed" if phase == "jira_review" else f"STRAT {phase} failed"
        item["strat"]["state"] = failure_state
        item["state"] = failure_state
        item["next_action"] = (
            "Review strategy" if phase == "review"
            else "Refine strategy" if phase == "refine"
            else "Push strategy to Jira" if phase == "push"
            else "Run CI re-evaluation (refine → review)" if phase == "jira_review"
            else "Sign off STRAT"
        )
        item["activity"].insert(0, activity(f"STRAT {phase} failed: {exc}", "waiting"))
        persist_feature(item)
        return

    phase_data = item.setdefault("strat", {}).setdefault(phase, {})
    result["stdout"] = phase_data.get("stdout", [])
    result["parsed_stdout"] = phase_data.get("parsed_stdout", [])
    result["job_id"] = job_id
    item["strat"][phase] = result
    # Phases that write the strategy to Jira or pull it from Jira are sync
    # points: the initial review (pushes first), push, CI re-evaluation
    # (refine and push) and sign-off (pulls).
    if phase in {"push", "jira_review", "signoff"} or (phase == "review" and not item["strat"].get("sme_input")):
        rebaseline_jira_sync(item, {"review": "initial CI push", "push": "pushed", "jira_review": "CI re-evaluation push", "signoff": "sign-off pull"}[phase])

    if phase == "refine":
        item["strat"]["strategy_markdown"] = result.get("markdown", "")
        initial_refinement = not item["strat"].get("sme_input")
        item["strat"]["refine"]["execution_mode"] = "ci-simulation" if initial_refinement else "human/local"
        item["strat"]["state"] = "STRAT initial refinement complete" if initial_refinement else "STRAT refinement complete"
        item["state"] = item["strat"]["state"]
        item["next_action"] = "Review strategy"
        if item["strat"].get("review"):
            item["strat"]["review"]["stale"] = True
        mode_label = "CI simulation" if initial_refinement else "human/local"
        item["activity"].insert(0, activity(f"STRAT strategy refined ({mode_label}) with architecture context", "done"))
        persist_feature(item)
        return

    if phase == "review":
        # SME input is the boundary between the automatic initial pass and
        # the human-guided refinement/review loop. The phase record itself is
        # already present by the time this job completes, so checking for a
        # missing review record cannot identify an initial review.
        initial_review = not item["strat"].get("sme_input")
        item["strat"]["review"]["execution_mode"] = "ci-simulation" if initial_review else "human/local"
        if initial_review:
            # A CI-mode review publishes its verdict as a Jira label, and
            # the next step (pulling the STRAT for SME input) requires it.
            label, reason = await asyncio.to_thread(_confirm_jira_verdict, strat_key, bool(result.get("pass")))
            if not label:
                _fail_strat_review(item, "review", reason)
                return
            item["strat"]["ci_label"] = label
        # The initial CI review must finish by handing control to the SME.  A
        # strategy-pull belongs to that next human/local stage and is launched
        # when SME input is saved, so an interrupted pull cannot strand the
        # completed CI review in a running state.
        local_path = LOCAL_WORKSPACE_ROOT / feature_id / "local" / "strat-tasks" / f"{strat_key}.md"
        if local_path.exists() and not initial_review:
            item["strat"]["strategy_markdown"] = strip_frontmatter(local_path.read_text(encoding="utf-8")).strip()
        if initial_review:
            capture_strat_snapshot(
                item,
                "initial_refined_reviewed",
                strategy_markdown=item["strat"].get("strategy_markdown", ""),
                review=result,
            )
            item["strat"]["state"] = "Needs SME input"
            item["state"] = "STRAT needs SME input"
            item["next_action"] = "Add Staff Engineer / SME Input"
        elif result.get("pass"):
            # Bind the verdict to the exact strategy text it reviewed, so the
            # push can carry it to Jira instead of re-running CI.
            item["strat"]["review"]["strategy_sha256"] = _local_strategy_sha256(feature_id, strat_key)
            capture_strat_snapshot(
                item,
                "sme_refined_reviewed",
                strategy_markdown=item["strat"].get("strategy_markdown", ""),
                review=result,
            )
            # A passing SME-round review is published with the push; CI
            # re-evaluation runs only if the pushed strategy differs.
            item["strat"]["state"] = "Ready to push to Jira"
            item["state"] = "STRAT ready to push"
            item["next_action"] = "Push strategy to Jira"
        else:
            item["strat"]["state"] = "Needs SME input"
            item["state"] = "STRAT needs SME input"
            item["next_action"] = "Add Staff Engineer / SME Input"
        mode_label = "CI simulation" if initial_review else "human/local"
        item["activity"].insert(0, activity(f"STRAT review ({mode_label}) {'passed' if result.get('pass') else 'needs revision'}", "done" if result.get("pass") else "waiting"))
        persist_feature(item)
        return

    if phase == "push":
        provenance, reason = await asyncio.to_thread(_carry_sme_review_verdict, item, feature_id, strat_key)
        if provenance:
            item["strat"]["ci_label"] = "strat-creator-rubric-pass"
            item["strat"]["verdict"] = provenance
            # An earlier CI re-evaluation judged older content; it no longer applies.
            item["strat"].pop("jira_review", None)
            item["strat"]["state"] = "Ready for sign-off"
            item["state"] = "STRAT ready for sign-off"
            item["next_action"] = "Sign off STRAT"
            item["activity"].insert(0, activity("Strategy pushed to Jira with its SME review verdict (rubric pass); CI re-evaluation skipped because Jira holds the reviewed strategy", "done"))
            persist_feature(item)
            return
        item["strat"]["ci_label"] = None
        item["strat"].pop("verdict", None)
        item["strat"]["state"] = "Awaiting Jira review"
        item["state"] = "STRAT awaiting Jira review"
        item["next_action"] = "Run CI re-evaluation (refine → review)"
        item["activity"].insert(0, activity(f"Strategy pushed to Jira; CI re-evaluation required because {reason}", "waiting"))
        persist_feature(item)
        return

    if phase == "jira_review":
        item["strat"]["jira_review"] = result
        item["strat"].pop("verdict", None)
        label, reason = await asyncio.to_thread(_confirm_jira_verdict, strat_key, bool(result.get("pass")))
        if not label:
            _fail_strat_review(item, "jira_review", reason)
            return
        capture_strat_snapshot(
            item,
            "ci_re_evaluation",
            strategy_markdown=item["strat"].get("strategy_markdown", ""),
            review=result,
        )
        item["strat"]["ci_label"] = "strat-creator-rubric-pass" if result.get("pass") else "strat-creator-needs-attention"
        # CI is isolated from the human workspace. The signoff skill performs
        # the pull when the human is ready to sign off; do not block Jira
        # review completion on a local Claude pull.
        if result.get("pass"):
            item["strat"]["state"] = "Ready for sign-off"
            item["state"] = "STRAT ready for sign-off"
            item["next_action"] = "Sign off STRAT"
            message = "Jira review (CI simulation) passed; STRAT is ready for sign-off"
            kind = "done"
        else:
            item["strat"]["state"] = "Needs refinement"
            item["state"] = "STRAT needs refinement"
            item["next_action"] = "Refine strategy"
            if item["strat"].get("review"):
                item["strat"]["review"]["stale"] = True
            message = "Jira review (CI simulation) found issues; refine and push the STRAT again"
            kind = "waiting"
        item["activity"].insert(0, activity(message, kind))
        persist_feature(item)
        return

    capture_strat_snapshot(
        item,
        "signoff",
        strategy_markdown=_snapshot_markdown(result.get("artifact_path")) or item["strat"].get("strategy_markdown", ""),
        evidence=result,
    )
    item["strat"]["state"] = "Feature ready"
    item["state"] = "STRAT feature-ready"
    item["next_action"] = "Create epics (CI)"
    item["mode"] = "epic"
    item["activity"].insert(0, activity("STRAT signed off and marked feature-ready", "done"))
    preview = item["rfe"].get("preview") or {}
    item["workflow"] = workflow(
        item["rfe"]["state"],
        item["strat"]["state"],
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        preview.get("status"),
        (preview.get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    persist_feature(item)


def append_epic_output(item: dict, raw_line: str, parsed_line: str = "") -> None:
    # The frontend's live inspector reads the current Epic stage directly
    # from ``epics.stdout`` and ``epics.parsed_stdout``.  Keep submission
    # details separate only for the final result; decomposition and submission
    # events must remain visible while either subprocess is running.
    epic_data = item.setdefault("epics", {})
    if raw_line:
        epic_data.setdefault("stdout", []).append(raw_line)
    if parsed_line:
        epic_data.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_epic_decomposition_job(feature_id: str, job_id: str, strat_key: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_epic_output(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await run_epic_decomposition(feature_id, strat_key, on_event=on_agent_event)
        snapshot = await asyncio.to_thread(_jira_epic_snapshot, strat_key)
        if snapshot.get("status") != "submitted":
            raise RuntimeError("Epic submission completed without child RHAI Epics visible through Jira REST")
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        epic_data = item.setdefault("epics", {})
        epic_data.update({"status": "error", "summary": str(exc), "job_id": job_id})
        item["strat"]["state"] = "EPIC decomposition failed"
        item["state"] = "Epic CI stage failed"
        item["next_action"] = "Retry epic creation (CI)"
        item["activity"].insert(0, activity(f"Epic CI stage failed: {exc}", "waiting"))
        persist_feature(item)
        return

    epic_data = item.setdefault("epics", {})
    existing_stdout = epic_data.get("stdout", [])
    existing_parsed_stdout = epic_data.get("parsed_stdout", [])
    existing_submission = epic_data.get("submission", {})
    result["submission"] = {
        **result.get("submission", {}),
        "stdout": existing_submission.get("stdout", []),
        "parsed_stdout": existing_submission.get("parsed_stdout", []),
    }
    result["stdout"] = existing_stdout
    result["parsed_stdout"] = existing_parsed_stdout
    result["job_id"] = job_id
    result.update(snapshot)
    result["status"] = "submitted"
    item["epics"] = result
    item["strat"]["state"] = "Epics submitted"
    item["state"] = "Epics created"
    item["next_action"] = "Review created epics"
    item["mode"] = "epic"
    item["activity"].insert(0, activity(f"Epic decomposition submitted {len(snapshot.get('jira_epics', []))} RHAI Epics", "done"))
    item["workflow"] = workflow(
        item["rfe"]["state"],
        item["strat"]["state"],
        item["rfe"].get("target_version"),
        item["rfe"].get("labels", []),
        (item["rfe"].get("preview") or {}).get("status"),
        ((item["rfe"].get("preview") or {}).get("review") or {}).get("status"),
        item["rfe"].get("product_documentation_required"),
    )
    persist_feature(item)


@app.post("/api/features/{feature_id}/assess")
async def assess_feature(feature_id: str, request: AssessRequest | None = None) -> dict:
    item = get_feature(feature_id)
    if (item["rfe"].get("assessment") or {}).get("status") == "running":
        return item
    if request and request.rfe_input:
        item["rfe"]["input"] = request.rfe_input.model_dump()
    job_id = uuid.uuid4().hex[:12]
    item["rfe"]["assessment"] = {
        "status": "running",
        "job_id": job_id,
        "stdout": [],
        "parsed_stdout": [],
        "events": [
            {"text": "Preparing the local RFE artifact", "kind": "coordinator", "at": "just now"},
            {"text": "Loading the assess-rfe rubric", "kind": "coordinator", "at": "just now"},
            {"text": "Starting Claude CLI with Vertex and assess-rfe plugin", "kind": "agent", "at": "just now"},
        ],
    }
    item["state"] = "RFE assessment running"
    item["next_action"] = "Await assessment"
    item["updated_at"] = now()
    persist_feature(item)
    task = asyncio.create_task(_run_assessment_job(feature_id, job_id, rfe_markdown(item)))
    ASSESSMENT_TASKS[job_id] = task
    track_feature_task(feature_id, task)
    task.add_done_callback(lambda completed: finish_feature_task(ASSESSMENT_TASKS, job_id, feature_id, completed))
    return item


def append_assessment_stdout(item: dict, line: str, parsed_line: str = "") -> None:
    assessment = item["rfe"].setdefault("assessment", {})
    if line:
        assessment.setdefault("stdout", []).append(line)
    if parsed_line:
        assessment.setdefault("parsed_stdout", []).append(parsed_line)


async def _run_assessment_job(feature_id: str, job_id: str, markdown: str) -> None:
    item = get_feature(feature_id)

    def on_agent_event(raw_line: str, parsed_line: str) -> None:
        append_assessment_stdout(item, raw_line, parsed_line)
        item["updated_at"] = now()
        persist_feature(item)

    try:
        result = await run_local_rfe_assessment(feature_id, markdown, on_event=on_agent_event)
    except Exception as exc:
        assessment = item["rfe"].get("assessment", {})
        item["rfe"]["assessment"] = {
            "status": "error",
            "summary": str(exc),
            "stdout": assessment.get("stdout", []),
            "parsed_stdout": assessment.get("parsed_stdout", []),
        }
        item["state"] = "RFE assessment failed"
        item["next_action"] = "Retry RFE assessment"
        item["activity"].insert(0, activity(f"RFE assessment failed: {exc}", "waiting"))
        persist_feature(item)
        return

    result["stdout"] = item["rfe"]["assessment"].get("stdout", [])
    result["parsed_stdout"] = item["rfe"]["assessment"].get("parsed_stdout", [])
    item["rfe"]["assessment"] = result
    if result["pass"]:
        item["rfe"]["state"] = "Approved"
        return update_feature(item, state="RFE review passed", next_action="Create RFE", message="Local assess-rfe rubric passed")
    item["rfe"]["state"] = "Review"
    update_feature(item, state="RFE needs revision", next_action="Correct RFE and reassess", message="Local assess-rfe found issues that need correction", kind="waiting")
