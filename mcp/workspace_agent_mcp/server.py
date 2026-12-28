#!/usr/bin/env python3
"""V2 workspace-agent MCP server delegating directly to workflow/ modules."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from mcp.workspace_agent_mcp.vector_runtime import (
    DEFAULT_MODEL_ID,
    SqliteVecBackend,
    build_vector_runtime,
)
from workflow.config_loader import load_project_config
from workflow.knowledge import query as kb_query_mod
from workflow.knowledge.anomalies import harvest_repo_anomalies, harvest_workspace_anomalies
from workflow.knowledge.episodic import (
    maybe_pull_and_replay,
    record_citations,
    retract_note,
    write_note,
)
from workflow.knowledge.indexer import _discover_workspace_repos, index_repo, index_workspace
from workflow.knowledge.policy import (
    ScopeContext,
    compile_scope_sql,
    mint_scope_token,
    resolve_scope,
)
from workflow.knowledge.promotion import promote_draft, promote_mark, promote_queue
from workflow.knowledge.schema import kb_paths, open_kb_connection, resolve_kb_dir
from workflow.knowledge.sync import is_sync_active, list_episodic_log_paths, pull_sync_repo, sync_status
from workflow.knowledge.vector_backend import (
    Embedder,
    NoopVectorBackend,
    SqliteBlobVectorBackend,
    VectorBackend,
)
from workflow.feedback.ledger import ingest_adapters
from workflow.orchestrator import feedback_cli
from workflow.orchestrator import lifecycle_machine
from workflow.orchestrator import state_machine
from workflow.routing.local_offload import inspect_local_offload, record_local_failure
from workflow.routing.registry import get_qualification_status, sync_telemetry_to_eval_store
from workflow.routing.router import select_model
from workflow.tools import build_knowledge_index, evaluate_runs, validate_handoff

_AUDIT_ROLES = frozenset({"coordinator", "designer", "asset-planner", "workflow-architect", "reviewer"})
_KB_REBUILD_ROLES = frozenset({"designer", "coordinator", "asset-planner", "workflow-architect", "loremaster", "art-director"})
_PROFILER_WRITE_ROLES = frozenset({"designer", "coordinator"})
_TRANSITION_ROLES = frozenset({"coordinator"})
_KB_SYNC_ROLES = frozenset(
    {
        "coordinator",
        "designer",
        "asset-planner",
        "creative-producer",
        "workflow-architect",
        "director-proxy",
        "loremaster",
        "art-director",
    }
)
_KB_PROMOTE_MARK_ROLES = frozenset(
    {
        "coordinator",
        "designer",
        "planner",
        "asset-planner",
        "infra",
        "workflow-architect",
        "director-proxy",
        "loremaster",
    }
)
_KB_HARVEST_ROLES = frozenset(
    {
        "coordinator",
        "designer",
        "planner",
        "reviewer",
        "infra",
        "workflow-architect",
        "playtest-lead",
    }
)
_SCOPE_TOKEN_ROLES = frozenset({"coordinator"})
_ROUTE_SYNC_ROLES = frozenset({"coordinator", "workflow-architect", "planner"})
_FEEDBACK_INGEST_ROLES = frozenset({"playtest-lead", "coordinator", "director-proxy"})
_DEFAULT_60D_KINDS = frozenset({"failure_postmortem", "decision_candidate"})


class WorkspaceAgentHandlers:
    """Pure, stdlib-testable V2 MCP tool handlers with strict path containment and role gating."""

    def __init__(
        self,
        workspace_root: Path,
        workflow_root: Path | None = None,
        audit_log_path: Path | None = None,
        kb_dir: Path | None = None,
        vector_backend: VectorBackend | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        self.workspace_root = workspace_root.resolve()
        self.workflow_root = (workflow_root or _REPO_ROOT).resolve()
        self.audit_log = (audit_log_path or (self.workflow_root / "logs" / "agent-audit" / "events.jsonl")).resolve()
        self.kb_dir = (
            Path(kb_dir).expanduser().resolve()
            if kb_dir is not None
            else resolve_kb_dir(workspace_root=self.workspace_root, workflow_root=self.workflow_root)
        )
        self._injected_vector_backend = vector_backend
        self._injected_embedder = embedder
        self._sqlite_vec_probed = False
        self._sqlite_vec_available = False
        self._sqlite_vec_warning: str | None = None
        self._embedder_probed = False
        self._probed_embedder: Embedder | None = None
        self._fastembed_available = False
        self._embedder_warning: str | None = None
        self._embedder_model_id = DEFAULT_MODEL_ID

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

    def _resolve_project_and_config(
        self,
        project_relative: str = "",
        project_id: str = "",
    ) -> tuple[Path | None, dict[str, Any], str | None]:
        rel = str(project_relative or "").strip()
        pid = str(project_id or "").strip()
        if rel:
            repo = self._project_root(rel)
            if repo is None:
                raise ValueError(f"invalid project_relative: {project_relative}")
            cfg = load_project_config(repo, workflow_root=self.workflow_root)
            eff_pid = pid or str(cfg.get("project_id") or repo.name.lower())
            return repo, cfg, eff_pid

        if pid:
            for repo in _discover_workspace_repos(self.workspace_root):
                if not (repo / "workflow" / "project.yaml").is_file():
                    continue
                try:
                    cfg = load_project_config(repo, workflow_root=self.workflow_root)
                except Exception:
                    continue
                if str(cfg.get("project_id") or "").strip() == pid:
                    return repo, cfg, pid

        cfg = load_project_config(self.workflow_root, workflow_root=self.workflow_root)
        return None, cfg, (pid or None)

    def _resolve_caller_scope(
        self,
        *,
        agent_role: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        scope_token: str = "",
    ) -> tuple[ScopeContext, dict[str, Any]]:
        _, cfg, eff_pid = self._resolve_project_and_config(project_relative, project_id)
        scope = resolve_scope(
            agent_role,
            cfg,
            kb_dir=self.kb_dir,
            project_id=eff_pid,
            universe=(universe.strip() or None),
            module_id=(module_id.strip() or None),
            feature_id=(feature_id.strip() or None),
            scope_token=(scope_token.strip() or None),
        )
        return scope, cfg

    def _resolve_backend_for_conn(
        self,
        conn: sqlite3.Connection,
        preferred: str,
    ) -> tuple[VectorBackend, bool, bool, list[str]]:
        if preferred == "none":
            return NoopVectorBackend(), False, False, []
        if preferred == "sqlite_blob":
            sqlite_vec_avail = self._sqlite_vec_available if self._sqlite_vec_probed else False
            return SqliteBlobVectorBackend(conn), sqlite_vec_avail, False, []
        if preferred == "sqlite_vec":
            if not self._sqlite_vec_probed or self._sqlite_vec_available:
                try:
                    backend: VectorBackend = SqliteVecBackend(conn)
                    self._sqlite_vec_probed = True
                    self._sqlite_vec_available = True
                    self._sqlite_vec_warning = None
                    return backend, True, False, []
                except Exception as exc:
                    warn = f"sqlite_vec unavailable ({exc}); falling back to sqlite_blob"
                    self._sqlite_vec_probed = True
                    self._sqlite_vec_available = False
                    self._sqlite_vec_warning = warn
                    return SqliteBlobVectorBackend(conn), False, True, [warn]
            warns = [self._sqlite_vec_warning] if self._sqlite_vec_warning else []
            return SqliteBlobVectorBackend(conn), False, True, warns

        sqlite_vec_avail = self._sqlite_vec_available if self._sqlite_vec_probed else False
        return (
            SqliteBlobVectorBackend(conn),
            sqlite_vec_avail,
            True,
            [f"Unsupported/uninstalled backend {preferred!r}; falling back to sqlite_blob"],
        )

    def _resolve_vector_runtime(
        self,
        conn: sqlite3.Connection,
        preferred_backend: str = "sqlite_vec",
    ) -> tuple[VectorBackend, Embedder | None, dict[str, Any]]:
        preferred = str(preferred_backend or "sqlite_vec").strip().lower()
        if self._injected_vector_backend is not None:
            return (
                self._injected_vector_backend,
                self._injected_embedder,
                {
                    "preferred_backend": preferred,
                    "active_backend": self._injected_vector_backend.backend_name,
                    "embedder_available": self._injected_embedder is not None,
                    "embedder_class": (
                        type(self._injected_embedder).__name__ if self._injected_embedder is not None else None
                    ),
                    "injected": True,
                },
            )

        if self._injected_embedder is not None:
            backend, sqlite_vec_available, fallback_used, warnings = self._resolve_backend_for_conn(conn, preferred)
            return (
                backend,
                (None if preferred == "none" else self._injected_embedder),
                {
                    "preferred_backend": preferred,
                    "active_backend": backend.backend_name,
                    "sqlite_vec_available": sqlite_vec_available,
                    "fastembed_available": False,
                    "embedder_available": preferred != "none",
                    "embedder_class": (None if preferred == "none" else type(self._injected_embedder).__name__),
                    "fallback_used": fallback_used,
                    "warnings": warnings,
                    "injected": True,
                },
            )

        if preferred == "none":
            return build_vector_runtime(conn, preferred_backend="none")

        if not self._embedder_probed:
            backend, embedder, status = build_vector_runtime(conn, preferred_backend=preferred)
            self._embedder_probed = True
            self._probed_embedder = embedder
            self._fastembed_available = bool(status.get("fastembed_available"))
            self._embedder_model_id = str(status.get("model_id") or DEFAULT_MODEL_ID)
            raw_warnings = [str(w) for w in (status.get("warnings") or [])]
            self._embedder_warning = next((w for w in raw_warnings if "fastembed" in w), None)
            if preferred == "sqlite_vec":
                self._sqlite_vec_probed = True
                self._sqlite_vec_available = bool(status.get("sqlite_vec_available"))
                self._sqlite_vec_warning = next((w for w in raw_warnings if "sqlite_vec" in w), None)
            return backend, embedder, status

        backend, sqlite_vec_available, fallback_used, warnings = self._resolve_backend_for_conn(conn, preferred)
        if self._embedder_warning:
            warnings = [*warnings, self._embedder_warning]
        status = {
            "preferred_backend": preferred,
            "active_backend": backend.backend_name,
            "model_id": self._embedder_model_id,
            "sqlite_vec_available": sqlite_vec_available,
            "fastembed_available": self._fastembed_available,
            "embedder_available": self._probed_embedder is not None,
            "embedder_class": (type(self._probed_embedder).__name__ if self._probed_embedder is not None else None),
            "fallback_used": fallback_used,
            "warnings": warnings,
        }
        return backend, self._probed_embedder, status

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
                "knowledge_memory": cfg["knowledge_memory"],
                "asset_profile": cfg["asset_profile"],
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
                res = state_machine.advance_feature(
                    repo, feature_id, handoff_path=handoff_path, config=cfg, kb_dir=self.kb_dir
                )
            elif action == "fail":
                res = state_machine.fail_feature(
                    repo,
                    feature_id,
                    reason=reason or "unspecified",
                    handoff_path=handoff_path,
                    config=cfg,
                    kb_dir=self.kb_dir,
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

    # --- Hybrid Knowledge Memory Read Tools (Scope + Optional Scope-Token Enforced) ---

    def kb_toc(
        self,
        agent_role: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                module_id=module_id,
                feature_id=feature_id,
                scope_token=scope_token,
            )
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            maybe_pull_and_replay(self.kb_dir, conn)
            res = kb_query_mod.kb_toc(conn, scope, project_id=(scope.project_id if (project_relative.strip() or project_id.strip()) else None))
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_query(
        self,
        agent_role: str,
        query: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        doc_type: str = "",
        kb_level: str = "",
        authority: str = "",
        filter_project_id: str = "",
        tags: list[str] | None = None,
        allow_cross_project_episodic: bool = False,
        limit: int = 10,
        mode: str = "hybrid",
        space_id: str = "text_default",
        filters_json: str = "",
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                module_id=module_id,
                feature_id=feature_id,
                scope_token=scope_token,
            )
            filters: dict[str, Any] = {}
            if filters_json.strip():
                parsed = json.loads(filters_json)
                if not isinstance(parsed, dict):
                    return json.dumps({"ok": False, "error": "filters_json must be a JSON object"})
                filters.update(parsed)
            if doc_type.strip():
                filters["doc_type"] = doc_type.strip()
            if kb_level.strip():
                filters["kb_level"] = kb_level.strip()
            if authority.strip():
                filters["authority"] = authority.strip()
            if filter_project_id.strip():
                filters["project_id"] = filter_project_id.strip()
            if tags:
                filters["tags"] = list(tags)
            if allow_cross_project_episodic:
                filters["allow_cross_project_episodic"] = True
        except (ValueError, PermissionError, json.JSONDecodeError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn)
            maybe_pull_and_replay(self.kb_dir, conn, vector_backend=backend, embedder=embedder)
            res = kb_query_mod.kb_query(
                conn,
                scope,
                query,
                filters=filters or None,
                limit=limit,
                mode=mode,
                space_id=space_id,
                vector_backend=backend,
                embedder=embedder,
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_fetch(
        self,
        agent_role: str,
        chunk_ids: list[str],
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        token_budget: int | None = None,
        include_neighbors: str = "",
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                module_id=module_id,
                feature_id=feature_id,
                scope_token=scope_token,
            )
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            maybe_pull_and_replay(self.kb_dir, conn)
            res = kb_query_mod.kb_fetch(
                conn,
                scope,
                list(chunk_ids),
                token_budget=token_budget,
                include_neighbors=include_neighbors,
                on_episodic_fetch=lambda ids: record_citations(self.kb_dir, ids),
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_asset_search(
        self,
        agent_role: str,
        query: str = "",
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        medium: str = "",
        asset_class: str = "",
        milestone_tier: str = "",
        asset_status: str = "",
        license_name: str = "",
        engine: str = "",
        permanence_scope: str = "",
        selected_lane: str = "",
        filter_project_id: str = "",
        has_repo_files: bool | None = None,
        tags: list[str] | None = None,
        style_tags: list[str] | None = None,
        limit: int = 10,
        filters_json: str = "",
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                scope_token=scope_token,
            )
            filters: dict[str, Any] = {}
            if filters_json.strip():
                parsed = json.loads(filters_json)
                if not isinstance(parsed, dict):
                    return json.dumps({"ok": False, "error": "filters_json must be a JSON object"})
                filters.update(parsed)
            for key, val in (
                ("medium", medium),
                ("asset_class", asset_class),
                ("milestone_tier", milestone_tier),
                ("asset_status", asset_status),
                ("license", license_name),
                ("engine", engine),
                ("permanence_scope", permanence_scope),
                ("selected_lane", selected_lane),
                ("project_id", filter_project_id),
            ):
                if str(val or "").strip():
                    filters[key] = str(val).strip()
            if has_repo_files is not None:
                filters["has_repo_files"] = has_repo_files
            if tags:
                filters["tags"] = list(tags)
            if style_tags:
                filters["style_tags"] = list(style_tags)
        except (ValueError, PermissionError, json.JSONDecodeError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn)
            maybe_pull_and_replay(self.kb_dir, conn, vector_backend=backend, embedder=embedder)
            res = kb_query_mod.kb_asset_search(
                conn,
                scope,
                query,
                filters=filters or None,
                limit=limit,
                vector_backend=backend,
                embedder=embedder,
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_match_bundle(
        self,
        agent_role: str,
        bundle_summary: str,
        license_name: str = "",
        engine: str = "",
        project_relative: str = "",
        project_id: str = "",
        target_tiers: list[str] | None = None,
        limit: int = 15,
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                scope_token=scope_token,
            )
            filter_pid = scope.project_id if (project_relative.strip() or project_id.strip()) else None
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn)
            maybe_pull_and_replay(self.kb_dir, conn, vector_backend=backend, embedder=embedder)
            res = kb_query_mod.kb_match_bundle(
                conn,
                scope,
                bundle_summary,
                license_name=(license_name.strip() or None),
                engine=(engine.strip() or None),
                project_id=filter_pid,
                target_tiers=list(target_tiers) if target_tiers else None,
                limit=limit,
                vector_backend=backend,
                embedder=embedder,
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_check_reuse(
        self,
        agent_role: str,
        asset_id: str,
        direction: str = "auto",
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        limit: int = 10,
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                scope_token=scope_token,
            )
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn)
            maybe_pull_and_replay(self.kb_dir, conn, vector_backend=backend, embedder=embedder)
            res = kb_query_mod.kb_check_reuse(
                conn,
                scope,
                asset_id,
                direction=direction,
                limit=limit,
                vector_backend=backend,
                embedder=embedder,
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_promote_queue(
        self,
        agent_role: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        limit: int = 20,
        scope_token: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                universe=universe,
                module_id=module_id,
                feature_id=feature_id,
                scope_token=scope_token,
            )
            filter_pid = scope.project_id if (project_relative.strip() or project_id.strip()) else None
            res = promote_queue(
                self.kb_dir,
                scope,
                project_id=filter_pid,
                feature_id=(feature_id.strip() or None),
                limit=limit,
            )
            return json.dumps(res, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def kb_status(
        self,
        agent_role: str = "coordinator",
        project_relative: str = "",
        project_id: str = "",
        scope_token: str = "",
        module_id: str = "",
        feature_id: str = "",
    ) -> str:
        try:
            scope, _ = self._resolve_caller_scope(
                agent_role=agent_role,
                project_relative=project_relative,
                project_id=project_id,
                module_id=module_id,
                feature_id=feature_id,
                scope_token=scope_token,
            )
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        paths = kb_paths(self.kb_dir)
        db_path = paths["db_path"]
        if not db_path.is_file():
            return json.dumps(
                {
                    "kb_dir": str(paths["kb_dir"]),
                    "db_path": str(db_path),
                    "db_exists": False,
                    "episodic_log_exists": bool(list_episodic_log_paths(self.kb_dir)),
                    "scope_key_exists": paths["scope_key_path"].is_file(),
                    "total_chunks": 0,
                    "indexed_files": 0,
                    "projects": {},
                    "doc_types": {},
                    "episodic_counts": {},
                    "embedding_spaces": [],
                    "vector_count": 0,
                    "sync": sync_status(self.kb_dir),
                    "scope": {
                        "role": scope.role,
                        "project_id": scope.project_id,
                        "cross_project_read": scope.cross_project_read,
                        "token_bound": scope.token_bound,
                    },
                },
                indent=2,
            )

        conn = open_kb_connection(db_path)
        try:
            backend, embedder, rt_status = self._resolve_vector_runtime(conn)
            maybe_pull_and_replay(self.kb_dir, conn, vector_backend=backend, embedder=embedder)
            scope_sql, scope_params = compile_scope_sql(
                scope,
                allow_cross_project_episodic=(scope.cross_project_read == "portfolio"),
                table_alias="c",
            )
            meta_rows = conn.execute("SELECT key, value FROM kb_meta").fetchall()
            meta = {str(r["key"]): str(r["value"]) for r in meta_rows}
            total_chunks = int(
                conn.execute(f"SELECT COUNT(*) FROM chunks c WHERE {scope_sql}", scope_params).fetchone()[0]
            )
            if scope.cross_project_read == "portfolio":
                indexed_files = int(conn.execute("SELECT COUNT(*) FROM indexed_files").fetchone()[0])
            else:
                indexed_files = int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT COALESCE(c.rel_path, '')) FROM chunks c WHERE "
                        f"({scope_sql}) AND c.rel_path IS NOT NULL",
                        scope_params,
                    ).fetchone()[0]
                )

            proj_rows = conn.execute(
                f"SELECT c.project_id, COUNT(*) AS cnt FROM chunks c WHERE {scope_sql} "
                "GROUP BY c.project_id ORDER BY c.project_id ASC",
                scope_params,
            ).fetchall()
            dt_rows = conn.execute(
                f"SELECT c.doc_type, COUNT(*) AS cnt FROM chunks c WHERE {scope_sql} "
                "GROUP BY c.doc_type ORDER BY c.doc_type ASC",
                scope_params,
            ).fetchall()
            ep_allowed = (
                scope.include_episodic
                and ("*" in scope.allowed_doc_types or "episodic_note" in scope.allowed_doc_types)
                and ("*" in scope.allowed_kb_levels or "episodic" in scope.allowed_kb_levels)
            )
            explicit_project_id = (
                scope.project_id if (project_relative.strip() or project_id.strip()) else None
            )
            if not ep_allowed or (scope.cross_project_read != "portfolio" and not scope.project_id):
                ep_rows = []
            else:
                ep_where: list[str] = []
                ep_params: dict[str, Any] = {}
                if scope.cross_project_read != "portfolio":
                    ep_where.append("project_id = :ep_project_id")
                    ep_params["ep_project_id"] = scope.project_id
                elif explicit_project_id:
                    ep_where.append("project_id = :ep_project_id")
                    ep_params["ep_project_id"] = explicit_project_id
                if scope.module_id:
                    ep_where.append("(module_id = :ep_module_id OR module_id IS NULL)")
                    ep_params["ep_module_id"] = scope.module_id
                if scope.feature_id:
                    ep_where.append("(feature_id = :ep_feature_id OR feature_id IS NULL)")
                    ep_params["ep_feature_id"] = scope.feature_id
                ep_sql = "SELECT status, COUNT(*) AS cnt FROM episodic_notes"
                if ep_where:
                    ep_sql += " WHERE " + " AND ".join(ep_where)
                ep_sql += " GROUP BY status ORDER BY status ASC"
                ep_rows = conn.execute(ep_sql, ep_params).fetchall()
            sp_rows = conn.execute(
                "SELECT space_id, modality, model_id, dims, backend, updated_at "
                "FROM embedding_spaces ORDER BY space_id ASC"
            ).fetchall()
            vector_count = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM chunk_vectors cv JOIN chunks c ON c.chunk_id = cv.chunk_id WHERE {scope_sql}",
                    scope_params,
                ).fetchone()[0]
            )
        finally:
            conn.close()

        return json.dumps(
            {
                "kb_dir": str(paths["kb_dir"]),
                "db_path": str(db_path),
                "db_exists": True,
                "episodic_log_exists": bool(list_episodic_log_paths(self.kb_dir)),
                "scope_key_exists": paths["scope_key_path"].is_file(),
                "schema_version": meta.get("schema_version"),
                "created_at": meta.get("created_at"),
                "last_sync_at": meta.get("last_sync_at"),
                "total_chunks": total_chunks,
                "indexed_files": indexed_files,
                "projects": {str(r["project_id"]): int(r["cnt"]) for r in proj_rows},
                "doc_types": {str(r["doc_type"]): int(r["cnt"]) for r in dt_rows},
                "episodic_counts": {str(r["status"]): int(r["cnt"]) for r in ep_rows},
                "embedding_spaces": [dict(r) for r in sp_rows],
                "vector_count": vector_count,
                "vector_runtime": rt_status,
                "sync": sync_status(self.kb_dir),
                "scope": {
                    "role": scope.role,
                    "project_id": scope.project_id,
                    "cross_project_read": scope.cross_project_read,
                    "token_bound": scope.token_bound,
                },
            },
            indent=2,
        )

    # --- Hybrid Knowledge Memory Write / Role-Gated Tools ---

    def kb_sync(
        self,
        agent_role: str,
        project_relative: str = "",
        full: bool = False,
    ) -> str:
        if agent_role not in _KB_SYNC_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for kb_sync: {agent_role}"})

        if is_sync_active(self.kb_dir):
            pull_sync_repo(self.kb_dir, force=True)

        if project_relative.strip():
            repo = self._project_root(project_relative)
            if repo is None:
                return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
            cfg = load_project_config(repo, workflow_root=self.workflow_root)
            km_cfg = cfg.get("knowledge_memory") or {}
            if not bool(km_cfg.get("enabled", True)):
                res = index_repo(
                    repo,
                    kb_dir=self.kb_dir,
                    workflow_root=self.workflow_root,
                    config=cfg,
                    full=full,
                )
                return json.dumps({"ok": True, "result": res}, indent=2)
            preferred = str(km_cfg.get("vector_backend") or "sqlite_vec")
            conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
            try:
                backend, embedder, _ = self._resolve_vector_runtime(conn, preferred_backend=preferred)
                res = index_repo(
                    repo,
                    kb_dir=self.kb_dir,
                    workflow_root=self.workflow_root,
                    config=cfg,
                    full=full,
                    vector_backend=backend,
                    embedder=embedder,
                    conn=conn,
                )
            except ValueError as exc:
                return json.dumps({"ok": False, "error": str(exc)})
            finally:
                conn.close()
            return json.dumps({"ok": True, "result": res}, indent=2)

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn)
            res = index_workspace(
                self.workspace_root,
                kb_dir=self.kb_dir,
                workflow_root=self.workflow_root,
                full=full,
                vector_backend=backend,
                embedder=embedder,
                conn=conn,
            )
        except ValueError as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()
        return json.dumps({"ok": True, "result": res}, indent=2)

    def kb_note_write(
        self,
        agent_role: str,
        kind: str,
        title: str,
        body: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        module_id: str = "",
        feature_id: str = "",
        run_id: str = "",
        evidence: str = "",
        tags: list[str] | None = None,
        ttl_days: int | None = None,
        promotion_candidate: bool = False,
        suggested_target: str = "",
        scope_token: str = "",
    ) -> str:
        try:
            repo, cfg, eff_pid = self._resolve_project_and_config(project_relative, project_id)
            if scope_token.strip():
                scope = resolve_scope(
                    agent_role,
                    cfg,
                    kb_dir=self.kb_dir,
                    project_id=eff_pid,
                    universe=(universe.strip() or None),
                    module_id=(module_id.strip() or None),
                    feature_id=(feature_id.strip() or None),
                    scope_token=scope_token.strip(),
                )
                eff_pid = scope.project_id
                if repo is None and eff_pid:
                    _, cfg, _ = self._resolve_project_and_config("", eff_pid)
                eff_universe = scope.universe
                eff_module_id = scope.module_id
                eff_feature_id = scope.feature_id
            else:
                roles = cfg.get("roles") or {}
                if agent_role not in roles:
                    return json.dumps({"ok": False, "error": f"Unknown role {agent_role!r} in workflow config"})
                eff_universe = universe.strip() or (cfg.get("asset_profile") or {}).get("universe_canon_ref")
                eff_module_id = module_id.strip() or None
                eff_feature_id = feature_id.strip() or None

            if not eff_pid:
                return json.dumps({"ok": False, "error": "project_relative or project_id is required"})

            if ttl_days is not None:
                eff_ttl_days: int | None = ttl_days
            elif str(kind).strip() in _DEFAULT_60D_KINDS:
                eff_ttl_days = None
            else:
                eff_ttl_days = (cfg.get("knowledge_memory") or {}).get("episodic_ttl_days")
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

        preferred = str((cfg.get("knowledge_memory") or {}).get("vector_backend") or "sqlite_vec")
        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, embedder, _ = self._resolve_vector_runtime(conn, preferred_backend=preferred)
            note = write_note(
                self.kb_dir,
                author_role=agent_role,
                project_id=str(eff_pid),
                project_name=str(cfg.get("project_name") or eff_pid),
                project_type=str(cfg.get("project_type") or "game"),
                universe=eff_universe,
                kind=kind,
                title=title,
                body=body,
                module_id=eff_module_id,
                feature_id=eff_feature_id,
                run_id=(run_id.strip() or None),
                evidence=evidence,
                tags=tags,
                ttl_days=eff_ttl_days,
                promotion_candidate=promotion_candidate,
                suggested_target=suggested_target,
                vector_backend=backend,
                embedder=embedder,
                conn=conn,
            )
            return json.dumps({"ok": True, "result": note}, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_note_retract(self, agent_role: str, note_id: str, reason: str) -> str:
        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, _, _ = self._resolve_vector_runtime(conn)
            note = retract_note(
                self.kb_dir,
                agent_role=agent_role,
                note_id=note_id,
                reason=reason,
                vector_backend=backend,
                conn=conn,
            )
            return json.dumps({"ok": True, "result": note}, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_promote_draft(
        self,
        agent_role: str,
        project_relative: str,
        note_ids: list[str],
        target_relative: str,
        apply: bool = False,
        write_mode: str = "append",
    ) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        try:
            res = promote_draft(
                self.kb_dir,
                agent_role=agent_role,
                repo_root=repo,
                note_ids=list(note_ids),
                target_relative=target_relative,
                config=cfg,
                apply=apply,
                write_mode=write_mode,
            )
            return json.dumps({"ok": True, "result": res}, indent=2)
        except (ValueError, PermissionError, FileNotFoundError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def kb_promote_mark(
        self,
        agent_role: str,
        project_relative: str,
        note_ids: list[str],
        promoted_to_relative: str,
    ) -> str:
        if agent_role not in _KB_PROMOTE_MARK_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for kb_promote_mark: {agent_role}"})
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})

        conn = open_kb_connection(kb_paths(self.kb_dir)["db_path"])
        try:
            backend, _, _ = self._resolve_vector_runtime(conn)
            res = promote_mark(
                self.kb_dir,
                agent_role=agent_role,
                repo_root=repo,
                note_ids=list(note_ids),
                promoted_to_relative=promoted_to_relative,
                vector_backend=backend,
                conn=conn,
            )
            return json.dumps({"ok": True, "result": res}, indent=2)
        except (ValueError, PermissionError, FileNotFoundError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        finally:
            conn.close()

    def kb_mint_scope_token(
        self,
        agent_role: str,
        target_role: str,
        project_relative: str = "",
        project_id: str = "",
        universe: str = "",
        cross_project_read: str | None = None,
        module_id: str = "",
        feature_id: str = "",
        allowed_doc_types: list[str] | None = None,
        allowed_kb_levels: list[str] | None = None,
        max_fetch_tokens: int | None = None,
        ttl_minutes: int = 120,
    ) -> str:
        if agent_role not in _SCOPE_TOKEN_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for kb_mint_scope_token: {agent_role}"})
        try:
            _, cfg, eff_pid = self._resolve_project_and_config(project_relative, project_id)
            if not eff_pid:
                return json.dumps({"ok": False, "error": "project_relative or project_id is required"})
            res = mint_scope_token(
                self.kb_dir,
                minter_role=agent_role,
                target_role=target_role,
                project_id=eff_pid,
                config=cfg,
                universe=(universe.strip() or None),
                cross_project_read=cross_project_read,
                module_id=(module_id.strip() or None),
                feature_id=(feature_id.strip() or None),
                allowed_doc_types=allowed_doc_types,
                allowed_kb_levels=allowed_kb_levels,
                max_fetch_tokens=max_fetch_tokens,
                ttl_minutes=ttl_minutes,
            )
            return json.dumps({"ok": True, "result": res}, indent=2)
        except (ValueError, PermissionError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def kb_harvest_anomalies(
        self,
        agent_role: str,
        project_relative: str = "",
        workspace_wide: bool = False,
        dry_run: bool = False,
    ) -> str:
        if agent_role not in _KB_HARVEST_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for kb_harvest_anomalies: {agent_role}"})
        try:
            if workspace_wide or not project_relative.strip():
                res = harvest_workspace_anomalies(
                    self.workspace_root,
                    self.kb_dir,
                    workflow_root=self.workflow_root,
                    dry_run=bool(dry_run),
                )
            else:
                repo = self._project_root(project_relative)
                if repo is None:
                    return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
                cfg = load_project_config(repo, workflow_root=self.workflow_root)
                res = harvest_repo_anomalies(repo, self.kb_dir, config=cfg, dry_run=bool(dry_run))
            return json.dumps({"ok": True, "result": res}, indent=2)
        except (ValueError, PermissionError, OSError) as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def route_select_model(
        self,
        agent_role: str,
        origin: str,
        objective: str,
        available_models: list[str] | None = None,
        excluded_models: list[str] | None = None,
        task_type: str = "",
        difficulty: str = "",
        state: str = "",
        files_count: int = 0,
        module_count: int = 0,
        cross_cutting: bool = False,
        high_confirmation_zone: bool = False,
        acceptance_criteria_count: int = 0,
        review_fail_count: int = 0,
        debug_retry_count: int = 0,
        wrong_assumptions_total: int = 0,
        allow_unqualified_fallback: bool = False,
        allow_local_offload: bool = True,
        project_relative: str = "",
    ) -> str:
        try:
            _, cfg, _ = self._resolve_project_and_config(project_relative)
            eval_store = self.kb_dir / "model-evals.json"
            res = select_model(
                origin=origin,
                role=agent_role,
                objective=objective,
                config=cfg,
                available_models=available_models,
                excluded_models=excluded_models,
                task_type=(task_type.strip() or None),
                difficulty=(difficulty.strip() or None),
                state=state,
                files_count=files_count,
                module_count=module_count,
                cross_cutting=cross_cutting,
                high_confirmation_zone=high_confirmation_zone,
                acceptance_criteria_count=acceptance_criteria_count,
                review_fail_count=review_fail_count,
                debug_retry_count=debug_retry_count,
                wrong_assumptions_total=wrong_assumptions_total,
                allow_unqualified_fallback=allow_unqualified_fallback,
                allow_local_offload=allow_local_offload,
                eval_store_path=eval_store,
            )
            return json.dumps(res, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def route_eval_status(
        self,
        origin: str = "",
        task_type: str = "",
        project_relative: str = "",
    ) -> str:
        try:
            _, cfg, _ = self._resolve_project_and_config(project_relative)
            eval_store = self.kb_dir / "model-evals.json"
            res = get_qualification_status(
                cfg,
                origin=(origin.strip() or None),
                task_type=(task_type.strip() or None),
                eval_store_path=eval_store,
            )
            return json.dumps(res, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def route_sync_telemetry(
        self,
        agent_role: str,
        workspace_wide: bool = False,
        project_relative: str = "",
    ) -> str:
        if agent_role not in _ROUTE_SYNC_ROLES:
            return json.dumps({"ok": False, "error": f"role not allowed for route_sync_telemetry: {agent_role}"})
        try:
            repo, cfg, _ = self._resolve_project_and_config(project_relative)
            target_repo = repo or self.workflow_root
            eval_store = self.kb_dir / "model-evals.json"
            res = sync_telemetry_to_eval_store(
                target_repo,
                config=cfg,
                workspace_root=(self.workspace_root if workspace_wide else None),
                eval_store_path=eval_store,
                update_registry=False,
            )
            return json.dumps(res, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})


    def route_local_status(
        self,
        project_relative: str = "",
    ) -> str:
        try:
            _, cfg, _ = self._resolve_project_and_config(project_relative)
            eval_store = self.kb_dir / "model-evals.json"
            res = inspect_local_offload(cfg, eval_store_path=eval_store)
            return json.dumps(res, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def route_report_local_failure(
        self,
        agent_role: str,
        model_id: str,
        reason: str,
        kind: str = "runtime_error",
        project_relative: str = "",
    ) -> str:
        if agent_role not in validate_handoff.ROLE_IDS:
            return json.dumps({"ok": False, "error": f"invalid agent_role: {agent_role}"})
        try:
            _, cfg, _ = self._resolve_project_and_config(project_relative)
            eval_store = self.kb_dir / "model-evals.json"
            res = record_local_failure(
                cfg,
                model_id=model_id,
                reason=reason,
                kind=kind,
                eval_store_path=eval_store,
            )
            return json.dumps(res, indent=2)
        except Exception as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def lifecycle_status(self, project_relative: str) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        lc = cfg.get("lifecycle") or {}
        if not lc.get("enabled", False):
            return json.dumps({"ok": True, "enabled": False, "note": "lifecycle.enabled is false"})
        try:
            st = lifecycle_machine.get_lifecycle_status(repo, config=cfg)
            return json.dumps({"ok": True, "enabled": True, "status": st}, indent=2)
        except FileNotFoundError as exc:
            return json.dumps({"ok": False, "error": str(exc)})
        except ValueError as exc:
            return json.dumps({"ok": False, "error": str(exc)})

    def feedback_status(self, project_relative: str) -> str:
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"error": "invalid or missing project_relative", "path": project_relative})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        return json.dumps({"ok": True, "result": feedback_cli.feedback_status(repo, config=cfg)}, indent=2)

    def feedback_ingest(
        self,
        agent_role: str,
        project_relative: str,
        adapter_id: str = "",
    ) -> str:
        if agent_role not in _FEEDBACK_INGEST_ROLES:
            return json.dumps(
                {
                    "ok": False,
                    "error": f"role {agent_role!r} is not allowed to ingest feedback",
                }
            )
        repo = self._project_root(project_relative)
        if repo is None:
            return json.dumps({"ok": False, "error": f"invalid project_relative: {project_relative}"})
        cfg = load_project_config(repo, workflow_root=self.workflow_root)
        try:
            result = ingest_adapters(
                repo,
                adapter_id=adapter_id.strip() or None,
                config=cfg,
            )
            return json.dumps({"ok": True, "result": result}, indent=2)
        except ValueError as exc:
            return json.dumps({"ok": False, "error": str(exc)})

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

    # Hybrid Knowledge Memory Read Tools (8)
    server.tool()(handlers.kb_toc)
    server.tool()(handlers.kb_query)
    server.tool()(handlers.kb_fetch)
    server.tool()(handlers.kb_asset_search)
    server.tool()(handlers.kb_match_bundle)
    server.tool()(handlers.kb_check_reuse)
    server.tool()(handlers.kb_promote_queue)
    server.tool()(handlers.kb_status)

    # Hybrid Knowledge Memory Write / Role-Gated Tools (6)
    server.tool()(handlers.kb_sync)
    server.tool()(handlers.kb_note_write)
    server.tool()(handlers.kb_note_retract)
    server.tool()(handlers.kb_promote_draft)
    server.tool()(handlers.kb_promote_mark)
    server.tool()(handlers.kb_mint_scope_token)
    server.tool()(handlers.kb_harvest_anomalies)

    # Model Routing & Periodic Eval Tools (5)
    server.tool()(handlers.route_select_model)
    server.tool()(handlers.route_eval_status)
    server.tool()(handlers.route_sync_telemetry)
    server.tool()(handlers.route_local_status)
    server.tool()(handlers.route_report_local_failure)

    # Lifecycle & feedback hub (3)
    server.tool()(handlers.lifecycle_status)
    server.tool()(handlers.feedback_status)
    server.tool()(handlers.feedback_ingest)
    return server


def main() -> None:
    create_mcp_server().run()


if __name__ == "__main__":
    main()
