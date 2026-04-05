#!/usr/bin/env python3
"""MCP server: KB search/get, handoff validation, audit append, profiler read/update."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    print("Install dependencies: pip install -r requirements.txt (Python 3.10+)", file=sys.stderr)
    raise

_WORKSPACE = Path(
    os.environ.get("SEPARATE_WORKSPACE_ROOT", "")
    or Path(__file__).resolve().parents[3]
).resolve()
_ADA = _WORKSPACE / "AgentWorkflowAdaptations"
_HANDOFFS = _ADA / "schemas" / "handoffs"
_AUDIT_LOG = _ADA / "logs" / "agent-audit" / "events.jsonl"

mcp = FastMCP("workspace-agent")

_WRITE_ROLES = frozenset(
    {"coordinator", "user_profiler_agent", "game_dev_workflow_architect", "game_dev_strategic_agent"}
)


def _safe_under_strategic(rel_path: str) -> Path | None:
    p = (_WORKSPACE / rel_path).resolve()
    try:
        p.relative_to(_WORKSPACE)
    except ValueError:
        return None
    rel_posix = str(p.relative_to(_WORKSPACE)).replace("\\", "/")
    if "/docs/strategic/" not in f"/{rel_posix}/":
        return None
    if not p.is_file():
        return None
    return p


def _manifest_for_project(project_relative: str) -> Path:
    return _WORKSPACE / project_relative / "docs" / "strategic" / "_index" / "manifest.json"


@mcp.tool()
def kb_search(project_relative: str, query: str) -> str:
    """Search titles/paths in docs/strategic/_index/manifest.json for a game (e.g. GameSeeds/DynamicGO)."""
    man = _manifest_for_project(project_relative.strip("/"))
    if not man.is_file():
        return json.dumps({"error": "manifest not found", "path": str(man)})
    data = json.loads(man.read_text(encoding="utf-8"))
    q = query.lower()
    hits = []
    for e in data.get("entries", []):
        path = e.get("path", "")
        title = e.get("title", "")
        if q in path.lower() or q in title.lower():
            hits.append(e)
    return json.dumps({"hits": hits[:50], "count": len(hits)}, indent=2)


@mcp.tool()
def kb_get(path_relative_to_workspace: str) -> str:
    """Read a file under docs/strategic/ (must be a real path under workspace)."""
    rel = path_relative_to_workspace.lstrip("/")
    p = _safe_under_strategic(rel)
    if p is None:
        return json.dumps({"error": "forbidden or not found", "path": rel})
    return p.read_text(encoding="utf-8", errors="replace")


def _validate_handoff_payload(data: dict) -> list[str]:
    errors: list[str] = []
    kind = data.get("handoff_schema")
    if not kind:
        return ["missing handoff_schema"]

    if kind == "FeatureHandoff":
        for k in (
            "feature_id",
            "epic_id",
            "state",
            "from_agent",
            "to_agent",
            "created_at",
            "context_pack",
            "task_difficulty",
            "pointers",
        ):
            if k not in data:
                errors.append(f"missing {k}")
        ptr = data.get("pointers") or {}
        if not isinstance(ptr, dict):
            errors.append("pointers must be object")
        elif "mechanic_spec_paths" not in ptr or "knowledge_index_path" not in ptr:
            errors.append("pointers.mechanic_spec_paths and knowledge_index_path required")

    elif kind == "ReviewHandoff":
        for k in ("feature_id", "gate", "verdict", "from_agent", "to_agent", "created_at", "pointers"):
            if k not in data:
                errors.append(f"missing {k}")
        if data.get("verdict") == "conditional" and not data.get("conditions"):
            errors.append("conditional verdict should include conditions")

    elif kind == "StrategicQuery":
        for k in ("query_id", "from_agent", "question", "created_at", "auto"):
            if k not in data:
                errors.append(f"missing {k}")

    elif kind == "ProfilerSignal":
        for k in ("signal_id", "source", "domain", "created_at", "payload"):
            if k not in data:
                errors.append(f"missing {k}")

    else:
        errors.append(f"unknown handoff_schema: {kind}")

    return errors


@mcp.tool()
def handoff_validate(json_payload: str) -> str:
    """Validate a handoff JSON string against workspace DTO rules (FeatureHandoff, ReviewHandoff, ...)."""
    try:
        data = json.loads(json_payload)
    except json.JSONDecodeError as e:
        return json.dumps({"valid": False, "errors": [str(e)]})
    if not isinstance(data, dict):
        return json.dumps({"valid": False, "errors": ["root must be object"]})
    errs = _validate_handoff_payload(data)
    return json.dumps({"valid": len(errs) == 0, "errors": errs}, indent=2)


@mcp.tool()
def audit_append(
    agent_role: str,
    event_json: str,
) -> str:
    """Append one JSON audit event to logs (agent_role must be allowed for writes)."""
    if agent_role not in _WRITE_ROLES:
        return json.dumps(
            {"ok": False, "error": f"role not allowed for audit_append: {agent_role}"}
        )
    try:
        ev = json.loads(event_json)
    except json.JSONDecodeError as e:
        return json.dumps({"ok": False, "error": str(e)})
    if not isinstance(ev, dict):
        return json.dumps({"ok": False, "error": "event must be object"})
    ev.setdefault("logged_at_utc", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ev.setdefault("agent_role", agent_role)
    _AUDIT_LOG.parent.mkdir(parents=True, exist_ok=True)
    with _AUDIT_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    return json.dumps({"ok": True, "path": str(_AUDIT_LOG)})


def _profiler_summary_path(project_root_relative: str, project_slug: str) -> Path:
    slug = re.sub(r"[^a-z0-9_-]", "", project_slug.lower())
    root = (_WORKSPACE / project_root_relative.strip("/")).resolve()
    try:
        root.relative_to(_WORKSPACE)
    except ValueError:
        return _WORKSPACE  # invalid; caller checks is_file
    return root / "docs" / "strategic" / "user-profile" / "projects" / slug / "summary.json"


@mcp.tool()
def profiler_get(project_root_relative: str, project_slug: str) -> str:
    """Read <project_root>/docs/strategic/user-profile/projects/<slug>/summary.json."""
    p = _profiler_summary_path(project_root_relative, project_slug)
    if not p.is_file():
        return json.dumps({"error": "not found", "path": str(p)})
    return p.read_text(encoding="utf-8")


@mcp.tool()
def profiler_update(agent_role: str, project_root_relative: str, project_slug: str, summary_json: str) -> str:
    """Replace profiler summary.json (user_profiler_agent or coordinator only)."""
    if agent_role not in frozenset({"user_profiler_agent", "coordinator"}):
        return json.dumps({"ok": False, "error": "role not allowed for profiler_update"})
    p = _profiler_summary_path(project_root_relative, project_slug)
    try:
        data = json.loads(summary_json)
    except json.JSONDecodeError as e:
        return json.dumps({"ok": False, "error": str(e)})
    if not isinstance(data, dict):
        return json.dumps({"ok": False, "error": "summary must be object"})
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return json.dumps({"ok": True, "path": str(p)})


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
