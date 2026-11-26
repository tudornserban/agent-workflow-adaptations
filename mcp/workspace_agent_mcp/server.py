#!/usr/bin/env python3
"""V2 workspace-agent MCP server delegating directly to workflow/ modules."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from workflow.config_loader import load_project_config
from workflow.orchestrator import state_machine
from workflow.tools import build_knowledge_index, evaluate_runs, validate_handoff

_AUDIT_ROLES = frozenset({"coordinator", "designer", "workflow-architect", "reviewer"})
_KB_REBUILD_ROLES = frozenset({"designer", "coordinator", "workflow-architect"})
_PROFILER_WRITE_ROLES = frozenset({"designer", "coordinator"})
_TRANSITION_ROLES = frozenset({"coordinator"})


class WorkspaceAgentHandlers:
    """Pure, stdlib-testable V2 MCP tool handlers with strict path containment and role gating."""

    def __init__(
        self,
        workspace_root: Path,
        workflow_root: Path | None = None,
        audit_log_path: Path | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.workflow_root = (workflow_root or _REPO_ROOT).resolve()
        self.audit_log = (audit_log_path or (self.workflow_root / "logs" / "agent-audit" / "events.jsonl")).resolve()

    def _safe_under_workspace(self, rel_path: str) -> Path | None:
        cleaned = rel_path.strip().lstrip("/")
        if not cleaned or ".." in Path(cleaned).parts:
            return None
        resolved = (self.workspace_root / cleaned).resolve()
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError:
            return None
        return resolved

    def _project_root(self, project_relative: str) -> Path | None:
        p = self._safe_under_workspace(project_relative)
        if p is None or not p.is_dir():
            return None
        return p

    # --- Read-only tools ---

    def workflow_project_info(self, project_relative: str) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        return json.dumps(
            {
                "project_id": cfg["project_id"],
                "project_name": cfg["project_name"],
                "project_type": cfg["project_type"],
                "maturity_tier": cfg["maturity_tier"],
                "stack": cfg["stack"],
                "specs_dir": cfg["specs_dir"],
                "review_invariants": cfg["review_invariants"],
                "creative_gates": cfg["creative_gates"],
                "knowledge_index_enabled": cfg["knowledge_index"]["enabled"],
                "module_workflow": cfg["module_workflow"],
                "preference_memory": cfg["preference_memory"],
            },
            indent=2,
        )

    def workflow_status(self, project_relative: str, feature_id: str) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        try:
            st = state_machine.get_status(repo, feature_id, config=cfg)
            return json.dumps(st, indent=2)
        except (FileNotFoundError, ValueError) as exc:
            return json.dumps({"error": str(exc)})

    def handoff_validate(self, json_payload: str, project_relative: str = "") -> str:
        try:
            data = json.loads(json_payload)
        except json.JSONDecodeError as exc:
            return json.dumps({"valid": False, "errors": [str(exc)]})
        cfg: dict[str, Any] | None = None
        if project_relative.strip():
            repo = self._project_root(project_relative)
            if repo is None:
                return json.dumps({"valid": False, "errors": [f"invalid project_relative: {project_relative}"]})
            cfg = load_project_config(repo, workflow_root=self.workflow_root)
        errs = validate_handoff.validate_payload(data, config=cfg)
        return json.dumps({"valid": len(errs) == 0, "errors": errs}, indent=2)

    def telemetry_evaluate(self, project_relative: str = "") -> str:
        if not project_relative.strip():
            rep = evaluate_runs.evaluate_workspace(self.workspace_root, workflow_root=self.workflow_root)
            return json.dumps(rep, indent=2)
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        rep = evaluate_runs.evaluate_repo(repo, config=cfg)
        return json.dumps(rep, indent=2)

    def kb_search(self, project_relative: str, query: str) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        kb_cfg = cfg.get("knowledge_index") or {}
        if not bool(kb_cfg.get("enabled", True)):
            return json.dumps({"skipped": True, "hits": [], "count": 0})
        manifest_path = (repo / str(kb_cfg.get("output_path", "docs/strategic/_index/manifest.json"))).resolve()
        try:
            manifest_path.relative_to(repo)
        except ValueError:
            return json.dumps({"error": "manifest path escapes repo"})
        if not manifest_path.is_file():
            return json.dumps({"error": "manifest not found", "path": str(manifest_path)})
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        q = query.lower()
        hits = [
            e
            for e in data.get("entries", [])
            if q in str(e.get("path", "")).lower() or q in str(e.get("title", "")).lower()
        ]
        return json.dumps({"hits": hits[:50], "count": len(hits)}, indent=2)

    def kb_get(self, path_relative_to_workspace: str) -> str:
        p = self._safe_under_workspace(path_relative_to_workspace)
        if p is None or not p.is_file():
            return json.dumps({"error": "forbidden or not found", "path": path_relative_to_workspace})
        rel_posix = p.relative_to(self.workspace_root).as_posix()
        if "/docs/strategic/" not in f"/{rel_posix}/":
            return json.dumps({"error": "path must reside under docs/strategic/", "path": path_relative_to_workspace})
        return p.read_text(encoding="utf-8", errors="replace")

    def _profiler_path(self, project_relative: str, project_slug: str) -> Path | None:
        repo = self._project_root(project_relative)
        if repo is None:
            return None
        slug = re.sub(r"[^a-z0-9_-]", "", project_slug.lower())
        if not slug:
            return None
        target = (repo / "docs" / "strategic" / "user-profile" / "projects" / slug / "summary.json").resolve()
        try:
            target.relative_to(repo)
        except ValueError:
            return None
        return target

    def profiler_get(self, project_relative: str, project_slug: str) -> str:
        p = self._profiler_path(project_relative, project_slug)
        if p is None or not p.is_file():
            return json.dumps({"error": "not found or forbidden"})
        return p.read_text(encoding="utf-8")

    # --- Role-gated mutating tools ---

    def workflow_transition(
        self,
        agent_role: str,
        project_relative: str,
        action: str,
        feature_id: str = "",
        difficulty: str = "medium",
        module_id: str | None = None,
        cross_cutting: bool = False,
        reason: str = "",
        handoff_relative: str | None = None,
    ) -> str:
        if agent_role not in _TRANSITION_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for workflow_transition: {agent_role}"})
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        handoff_path: Path | None = None
        if handoff_relative:
            handoff_path = self._safe_under_workspace(handoff_relative)
            if handoff_path is None or not handoff_path.is_file():
                return json.dumps({"ok": False, "error": f"invalid handoff_relative: {handoff_relative}"})
        try:
            if action == "dry_run":
                res = state_machine.run_dry_run(repo, config=cfg)
            elif action == "init":
                res = state_machine.init_feature(
                    repo,
                    feature_id,
                    difficulty=difficulty,
                    module_id=module_id,
                    cross_cutting=cross_cutting,
                    config=cfg,
                )
            elif action == "advance":
                res = state_machine.advance_feature(repo, feature_id, handoff_path=handoff_path, config=cfg)
            elif action == "fail":
                res = state_machine.fail_feature(
                    repo, feature_id, reason=reason or "unspecified", handoff_path=handoff_path, config=cfg
                )
            else:
                return json.dumps({"ok": False, "error": f"unknown action: {action}"})
            return json.dumps({"ok": True, "result": res}, indent=2)
        except (ValueError, FileNotFoundError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def kb_rebuild_index(self, agent_role: str, project_relative: str, dry_run: bool = False) -> str:
        if agent_role not in _KB_REBUILD_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for kb_rebuild_index: {agent_role}"})
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        res = build_knowledge_index.build_index(repo, dry_run=dry_run, config=cfg)
        return json.dumps({"ok": True, "result": res}, indent=2)

    def audit_append(self, agent_role: str, event_json: str) -> str:
        if agent_role not in _AUDIT_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for audit_append: {agent_role}"})
        try:
            ev = json.loads(event_json)
        except json.JSONDecodeError as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        if not isinstance(ev, dict):
            return json.dumps({"ok": False, "error": "event must be a JSON object"})
        ev.setdefault("logged_at_utc", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        ev.setdefault("agent_role", agent_role)
        self.audit_log.parent.mkdir(parents=True, exist_ok=True)
        with self.audit_log.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return json.dumps({"ok": True, "path": str(self.audit_log)})

    def profiler_update(
        self, agent_role: str, project_relative: str, project_slug: str, summary_json: str
    ) -> str:
        if agent_role not in _PROFILER_WRITE_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for profiler_update: {agent_role}"})
        p = self._profiler_path(project_relative, project_slug)
        if p is None:
            return json.dumps({"ok": False, "error": "invalid project_relative or project_slug"})
        try:
            data = json.loads(summary_json)
        except json.JSONDecodeError as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        if not isinstance(data, dict):
            return json.dumps({"ok": False, "error": "summary must be a JSON object"})
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return json.dumps({"ok": True, "path": str(p)})


def create_mcp_server() -> Any:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "Install optional MCP dependency first: pip install -r mcp/workspace_agent_mcp/requirements.txt"
        ) from exc

    ws_root = Path(os.environ.get("SEPARATE_WORKSPACE_ROOT", "") or Path(__file__).resolve().parents[3]).resolve()
    handlers = WorkspaceAgentHandlers(workspace_root=ws_root, workflow_root=_REPO_ROOT)
    server = FastMCP("workspace-agent")

    server.tool()(handlers.workflow_project_info)
    server.tool()(handlers.workflow_status)
    server.tool()(handlers.handoff_validate)
    server.tool()(handlers.telemetry_evaluate)
    server.tool()(handlers.kb_search)
    server.tool()(handlers.kb_get)
    server.tool()(handlers.profiler_get)
    server.tool()(handlers.workflow_transition)
    server.tool()(handlers.kb_rebuild_index)
    server.tool()(handlers.audit_append)
    server.tool()(handlers.profiler_update)
    return server


def main() -> None:
    create_mcp_server().run()


if __name__ == "__main__":
    main()
