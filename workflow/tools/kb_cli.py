#!/usr/bin/env python3
"""Unified V2 Knowledge Memory CLI (`workflow/cli.py kb ...`, Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import discover_workflow_root, load_project_config
from workflow.knowledge.anomalies import harvest_repo_anomalies, harvest_workspace_anomalies
from workflow.knowledge.episodic import (
    VALID_NOTE_KINDS,
    gc_expired,
    maybe_pull_and_replay,
    record_citations,
    retract_note,
    write_note,
)
from workflow.knowledge.indexer import index_repo, index_workspace
from workflow.knowledge.policy import ScopeContext, resolve_scope
from workflow.knowledge.promotion import promote_draft, promote_mark, promote_queue
from workflow.knowledge.query import (
    kb_asset_search,
    kb_check_reuse,
    kb_fetch,
    kb_match_bundle,
    kb_query,
    kb_toc,
)
from workflow.knowledge.schema import kb_paths, open_kb_connection, resolve_kb_dir
from workflow.knowledge.sync import (
    init_sync_repo,
    list_episodic_log_paths,
    pull_sync_repo,
    push_sync_repo,
    sync_status,
)

_DEFAULT_60D_KINDS = frozenset({"failure_postmortem", "decision_candidate"})


def _parse_optional_bool(raw: str) -> bool:
    val = str(raw).strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    raise argparse.ArgumentTypeError(f"Expected boolean value, got {raw!r}")


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.expanduser().resolve().relative_to(parent.expanduser().resolve())
        return True
    except (ValueError, OSError):
        return False


def _split_csv_and_list(single_items: list[str] | None, csv_raw: str | None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in single_items or []:
        cleaned = str(item).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    if csv_raw:
        for part in str(csv_raw).split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                out.append(cleaned)
    return out


def _resolve_runtime_context(args: argparse.Namespace) -> dict[str, Any]:
    raw_repo = str(getattr(args, "repo_root", ".") or ".")
    raw_wf = getattr(args, "workflow_root", None)
    raw_kb = getattr(args, "kb_dir", None)
    raw_ws = getattr(args, "workspace_root", None)

    repo_root = Path(raw_repo).expanduser().resolve()
    ws_root = Path(raw_ws).expanduser().resolve() if raw_ws else None
    explicit_kb_dir = Path(raw_kb).expanduser().resolve() if raw_kb else None

    if raw_wf:
        wf_root = Path(raw_wf).expanduser().resolve()
    elif ws_root is not None:
        wf_root = discover_workflow_root(ws_root, explicit=None)
    else:
        wf_root = discover_workflow_root(repo_root, explicit=None)

    cfg = load_project_config(repo_root, workflow_root=wf_root)

    # When invoked via `workflow/cli.py` without `--repo-root` (default ".") alongside `--workspace-root`,
    # treat repo_root as None for store resolution if CWD is outside ws_root so portfolio store is used.
    locator_repo_root: Path | None = repo_root
    if ws_root is not None and raw_repo == "." and not _is_within(repo_root, ws_root):
        locator_repo_root = None

    kb_dir = resolve_kb_dir(
        locator_repo_root,
        workspace_root=ws_root,
        workflow_root=wf_root,
        explicit_kb_dir=explicit_kb_dir,
    )
    has_project_cfg = bool((cfg.get("_meta") or {}).get("project_config_path"))
    return {
        "raw_repo": raw_repo,
        "repo_root": repo_root,
        "ws_root": ws_root,
        "wf_root": wf_root,
        "kb_dir": kb_dir,
        "explicit_kb_dir": explicit_kb_dir,
        "cfg": cfg,
        "has_project_cfg": has_project_cfg,
    }


def _resolve_caller_scope(
    args: argparse.Namespace,
    ctx: dict[str, Any],
) -> ScopeContext:
    cfg = ctx["cfg"]
    req_project_id = getattr(args, "project_id", None)
    if not req_project_id and ctx["has_project_cfg"] and not getattr(args, "scope_token", None):
        req_project_id = cfg.get("project_id")

    return resolve_scope(
        args.role,
        cfg,
        kb_dir=ctx["kb_dir"],
        project_id=req_project_id,
        universe=getattr(args, "universe", None),
        module_id=getattr(args, "module_id", None),
        feature_id=getattr(args, "feature_id", None),
        scope_token=getattr(args, "scope_token", None),
    )


def _cmd_index(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    use_workspace = bool(args.workspace) or (ctx["ws_root"] is not None and ctx["raw_repo"] == ".")
    if use_workspace:
        ws_target = ctx["ws_root"] or ctx["wf_root"].parent
        return index_workspace(
            ws_target,
            kb_dir=ctx["kb_dir"],
            workflow_root=ctx["wf_root"],
            full=bool(args.full),
        )
    return index_repo(
        ctx["repo_root"],
        kb_dir=ctx["kb_dir"],
        workflow_root=ctx["wf_root"],
        config=ctx["cfg"],
        full=bool(args.full),
    )


def _cmd_toc(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    conn = open_kb_connection(kb_paths(ctx["kb_dir"])["db_path"])
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        return kb_toc(conn, scope, project_id=args.project_id)
    finally:
        conn.close()


def _cmd_search(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    filters: dict[str, Any] = {}
    if args.doc_type:
        filters["doc_type"] = args.doc_type
    if args.kb_level:
        filters["kb_level"] = args.kb_level
    if args.authority:
        filters["authority"] = args.authority
    if args.filter_project_id:
        filters["project_id"] = args.filter_project_id
    if args.tag:
        filters["tags"] = list(args.tag)

    query_text = " ".join(args.query).strip()
    conn = open_kb_connection(kb_paths(ctx["kb_dir"])["db_path"])
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        return kb_query(
            conn,
            scope,
            query_text,
            filters=filters or None,
            limit=args.limit,
            mode=args.mode,
        )
    finally:
        conn.close()


def _cmd_fetch(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    kb_dir = ctx["kb_dir"]
    conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
    try:
        maybe_pull_and_replay(kb_dir, conn)
        return kb_fetch(
            conn,
            scope,
            list(args.chunk_ids),
            token_budget=args.token_budget,
            include_neighbors=args.include_neighbors or "",
            on_episodic_fetch=lambda ids: record_citations(kb_dir, ids),
        )
    finally:
        conn.close()


def _cmd_note_write(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    cfg = ctx["cfg"]
    kb_dir = ctx["kb_dir"]
    if args.scope_token:
        scope = resolve_scope(
            args.role,
            cfg,
            kb_dir=kb_dir,
            project_id=args.project_id,
            universe=args.universe,
            module_id=args.module_id,
            feature_id=args.feature_id,
            scope_token=args.scope_token,
        )
        project_id = scope.project_id
        universe = scope.universe
        module_id = scope.module_id
        feature_id = scope.feature_id
    else:
        project_id = args.project_id or str(cfg.get("project_id") or ctx["repo_root"].name.lower())
        universe = args.universe or (cfg.get("asset_profile") or {}).get("universe_canon_ref")
        module_id = args.module_id
        feature_id = args.feature_id

    if args.ttl_days is not None:
        ttl_days = args.ttl_days
    elif args.kind in _DEFAULT_60D_KINDS:
        ttl_days = None
    else:
        ttl_days = (cfg.get("knowledge_memory") or {}).get("episodic_ttl_days")

    tags = _split_csv_and_list(args.tag, args.tags)
    return write_note(
        kb_dir,
        author_role=args.role,
        project_id=str(project_id),
        project_name=str(cfg.get("project_name") or project_id),
        project_type=str(cfg.get("project_type") or "game"),
        universe=universe,
        kind=args.kind,
        title=args.title,
        body=args.body,
        module_id=module_id,
        feature_id=feature_id,
        run_id=args.run_id,
        evidence=args.evidence or "",
        tags=tags or None,
        ttl_days=ttl_days,
        promotion_candidate=bool(args.promotion_candidate),
        suggested_target=args.suggested_target or "",
    )


def _cmd_note_retract(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    note_id = args.note_id_opt or args.note_id_pos
    if not note_id:
        raise ValueError("Provide a note ID via positional <note_id> or --note-id")
    return retract_note(
        ctx["kb_dir"],
        agent_role=args.role,
        note_id=note_id,
        reason=args.reason,
    )


def _cmd_note_list(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    if args.limit <= 0:
        raise ValueError("--limit must be a positive integer")
    scope = _resolve_caller_scope(args, ctx)
    if (
        not scope.include_episodic
        or ("*" not in scope.allowed_doc_types and "episodic_note" not in scope.allowed_doc_types)
        or ("*" not in scope.allowed_kb_levels and "episodic" not in scope.allowed_kb_levels)
    ):
        return {"total": 0, "items": [], "truncated": False}

    kb_dir = ctx["kb_dir"]
    conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
    try:
        maybe_pull_and_replay(kb_dir, conn)
        where_clauses: list[str] = []
        params: dict[str, Any] = {}

        if scope.cross_project_read != "portfolio":
            if not scope.project_id:
                return {"total": 0, "items": [], "truncated": False}
            where_clauses.append("project_id = :scope_project_id")
            params["scope_project_id"] = scope.project_id
        elif args.project_id:
            where_clauses.append("project_id = :filter_project_id")
            params["filter_project_id"] = args.project_id

        if scope.module_id:
            where_clauses.append("(module_id = :scope_module_id OR module_id IS NULL)")
            params["scope_module_id"] = scope.module_id
        if scope.feature_id:
            where_clauses.append("(feature_id = :scope_feature_id OR feature_id IS NULL)")
            params["scope_feature_id"] = scope.feature_id

        if args.status != "all":
            where_clauses.append("status = :filter_status")
            params["filter_status"] = args.status
        if args.kind:
            where_clauses.append("kind = :filter_kind")
            params["filter_kind"] = args.kind

        where_sql = " AND ".join(where_clauses) if where_clauses else "1 = 1"
        rows = conn.execute(
            f"SELECT * FROM episodic_notes WHERE {where_sql} ORDER BY created_at DESC, note_id ASC",
            params,
        ).fetchall()
    finally:
        conn.close()

    items: list[dict[str, Any]] = []
    for r in rows[: args.limit]:
        try:
            tags = json.loads(r["tags_json"] or "[]")
        except json.JSONDecodeError:
            tags = []
        items.append(
            {
                "note_id": str(r["note_id"]),
                "project_id": str(r["project_id"]),
                "author_role": str(r["author_role"]),
                "kind": str(r["kind"]),
                "title": str(r["title"]),
                "body": str(r["body"]),
                "evidence": str(r["evidence"] or ""),
                "module_id": r["module_id"],
                "feature_id": r["feature_id"],
                "run_id": r["run_id"],
                "tags": tags if isinstance(tags, list) else [],
                "status": str(r["status"]),
                "promotion_candidate": bool(r["promotion_candidate"]),
                "suggested_target": str(r["suggested_target"] or ""),
                "reuse_count": int(r["reuse_count"]),
                "ttl_days": int(r["ttl_days"]),
                "created_at": str(r["created_at"]),
                "updated_at": str(r["updated_at"]),
                "expires_at": str(r["expires_at"]),
                "promoted_to_path": r["promoted_to_path"],
                "retract_reason": r["retract_reason"],
            }
        )
    return {
        "total": len(rows),
        "items": items,
        "truncated": len(rows) > args.limit,
    }


def _cmd_promote_list(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    return promote_queue(
        ctx["kb_dir"],
        scope,
        project_id=args.project_id,
        feature_id=args.feature_id,
        limit=args.limit,
    )


def _cmd_promote_draft(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    note_ids = _split_csv_and_list(
        list(args.note_ids_pos or []) + list(args.note_id or []),
        args.note_ids_csv,
    )
    return promote_draft(
        ctx["kb_dir"],
        agent_role=args.role,
        repo_root=ctx["repo_root"],
        note_ids=note_ids,
        target_relative=args.target,
        config=ctx["cfg"],
        apply=bool(args.apply),
        write_mode=args.write_mode,
    )


def _cmd_promote_mark(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    note_ids = _split_csv_and_list(
        list(args.note_ids_pos or []) + list(args.note_id or []),
        args.note_ids_csv,
    )
    return promote_mark(
        ctx["kb_dir"],
        agent_role=args.role,
        repo_root=ctx["repo_root"],
        note_ids=note_ids,
        promoted_to_relative=args.promoted_to,
    )


def _cmd_asset_search(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    filters: dict[str, Any] = {}
    for key in (
        "medium",
        "asset_class",
        "milestone_tier",
        "asset_status",
        "license",
        "engine",
        "permanence_scope",
        "selected_lane",
    ):
        val = getattr(args, key, None)
        if val is not None:
            filters[key] = val
    if args.filter_project_id:
        filters["project_id"] = args.filter_project_id
    if args.has_repo_files is not None:
        filters["has_repo_files"] = args.has_repo_files
    if args.tag:
        filters["tags"] = list(args.tag)
    if args.style_tag:
        filters["style_tags"] = list(args.style_tag)

    query_text = " ".join(args.query).strip()
    conn = open_kb_connection(kb_paths(ctx["kb_dir"])["db_path"])
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        return kb_asset_search(conn, scope, query_text, filters=filters or None, limit=args.limit)
    finally:
        conn.close()


def _cmd_match_bundle(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    scope = _resolve_caller_scope(args, ctx)
    summary_text = " ".join(args.bundle_summary).strip() or (args.summary or "").strip()
    if not summary_text:
        raise ValueError("Provide a bundle summary via positional text or --summary")
    conn = open_kb_connection(kb_paths(ctx["kb_dir"])["db_path"])
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        return kb_match_bundle(
            conn,
            scope,
            summary_text,
            license_name=args.license,
            engine=args.engine,
            project_id=args.project_id,
            target_tiers=args.target_tier,
            limit=args.limit,
        )
    finally:
        conn.close()


def _cmd_check_reuse(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    asset_id = args.asset_id_opt or args.asset_id_pos
    if not asset_id:
        raise ValueError("Provide an asset ID via positional <asset_id> or --asset-id")
    scope = _resolve_caller_scope(args, ctx)
    conn = open_kb_connection(kb_paths(ctx["kb_dir"])["db_path"])
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        return kb_check_reuse(conn, scope, asset_id, direction=args.direction, limit=args.limit)
    finally:
        conn.close()


def _cmd_harvest_anomalies(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    if args.workspace:
        ws_root = ctx["ws_root"] or ctx["wf_root"].parent
        return harvest_workspace_anomalies(
            ws_root,
            ctx["kb_dir"],
            workflow_root=ctx["wf_root"],
            dry_run=bool(args.dry_run),
        )
    return harvest_repo_anomalies(
        ctx["repo_root"],
        ctx["kb_dir"],
        config=ctx["cfg"],
        dry_run=bool(args.dry_run),
    )


def _cmd_gc(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    return gc_expired(ctx["kb_dir"])


def _cmd_sync_init(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    return init_sync_repo(
        ctx["kb_dir"],
        args.remote_url,
        branch=args.branch,
        writer_id=args.writer_id,
        pull_ttl_seconds=args.pull_ttl_seconds,
        auto_push=not bool(args.no_auto_push),
    )


def _cmd_sync_pull(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    pull_res = pull_sync_repo(ctx["kb_dir"], force=not bool(args.respect_ttl))
    paths = kb_paths(ctx["kb_dir"])
    replayed: dict[str, int] | None = None
    if paths["db_path"].is_file() or list_episodic_log_paths(ctx["kb_dir"]):
        conn = open_kb_connection(paths["db_path"])
        try:
            replayed = maybe_pull_and_replay(ctx["kb_dir"], conn, force=False).get("replayed")
        finally:
            conn.close()
    return {"pull": pull_res, "replayed": replayed, "status": sync_status(ctx["kb_dir"])}


def _cmd_sync_push(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    return push_sync_repo(ctx["kb_dir"], message=args.message)


def _cmd_sync_status(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    return sync_status(ctx["kb_dir"])


def _cmd_status(args: argparse.Namespace, ctx: dict[str, Any]) -> dict[str, Any]:
    paths = kb_paths(ctx["kb_dir"])
    db_path = paths["db_path"]
    if not db_path.is_file():
        return {
            "kb_dir": str(paths["kb_dir"]),
            "db_path": str(db_path),
            "db_exists": False,
            "episodic_log_exists": bool(list_episodic_log_paths(ctx["kb_dir"])),
            "scope_key_exists": paths["scope_key_path"].is_file(),
            "total_chunks": 0,
            "indexed_files": 0,
            "projects": {},
            "doc_types": {},
            "episodic_counts": {},
            "embedding_spaces": [],
            "vector_count": 0,
            "sync": sync_status(ctx["kb_dir"]),
        }

    conn = open_kb_connection(db_path)
    try:
        maybe_pull_and_replay(ctx["kb_dir"], conn)
        meta_rows = conn.execute("SELECT key, value FROM kb_meta").fetchall()
        meta = {str(r["key"]): str(r["value"]) for r in meta_rows}
        total_chunks = int(conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0])
        indexed_files = int(conn.execute("SELECT COUNT(*) FROM indexed_files").fetchone()[0])
        vector_count = int(conn.execute("SELECT COUNT(*) FROM chunk_vectors").fetchone()[0])

        proj_rows = conn.execute(
            "SELECT project_id, COUNT(*) AS cnt FROM chunks GROUP BY project_id ORDER BY project_id ASC"
        ).fetchall()
        dt_rows = conn.execute(
            "SELECT doc_type, COUNT(*) AS cnt FROM chunks GROUP BY doc_type ORDER BY doc_type ASC"
        ).fetchall()
        ep_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM episodic_notes GROUP BY status ORDER BY status ASC"
        ).fetchall()
        sp_rows = conn.execute(
            "SELECT space_id, modality, model_id, dims, backend, updated_at FROM embedding_spaces ORDER BY space_id ASC"
        ).fetchall()
    finally:
        conn.close()

    return {
        "kb_dir": str(paths["kb_dir"]),
        "db_path": str(db_path),
        "db_exists": True,
        "episodic_log_exists": bool(list_episodic_log_paths(ctx["kb_dir"])),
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
        "sync": sync_status(ctx["kb_dir"]),
    }


def _build_parser() -> argparse.ArgumentParser:
    leaf_common = argparse.ArgumentParser(add_help=False)
    leaf_common.add_argument("--repo-root", default=argparse.SUPPRESS, help="Target consumer repository root")
    leaf_common.add_argument("--workflow-root", default=argparse.SUPPRESS, help="Explicit AgentWorkflowAdaptations root")
    leaf_common.add_argument("--kb-dir", default=argparse.SUPPRESS, help="Explicit .workflow-kb store directory")
    leaf_common.add_argument("--workspace-root", default=argparse.SUPPRESS, help="Portfolio workspace root")

    scope_common = argparse.ArgumentParser(add_help=False)
    scope_common.add_argument("--role", default="coordinator", help="Caller V2 role ID")
    scope_common.add_argument("--project-id", default=None, help="Active or target project_id")
    scope_common.add_argument("--universe", default=None, help="Active universe override")
    scope_common.add_argument("--module-id", default=None, help="Active module_id scope filter")
    scope_common.add_argument("--feature-id", default=None, help="Active feature_id scope filter")
    scope_common.add_argument("--scope-token", default=None, help="Coordinator-minted signed scope_token")

    parser = argparse.ArgumentParser(description="Hybrid Knowledge Memory V2 CLI.")
    parser.add_argument("--repo-root", default=".", help="Target consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("--kb-dir", default=None, help="Explicit .workflow-kb store directory")
    parser.add_argument("--workspace-root", default=None, help="Portfolio workspace root")

    subparsers = parser.add_subparsers(dest="action", required=True, help="KB subcommand")

    # index
    p_index = subparsers.add_parser("index", parents=[leaf_common], help="Index repository or workspace")
    p_index.add_argument("--workspace", action="store_true", help="Index all portfolio repos under workspace_root")
    p_index.add_argument("--full", action="store_true", help="Force full reindex ignoring cached hashes")
    p_index.set_defaults(handler=_cmd_index)

    # toc
    p_toc = subparsers.add_parser("toc", parents=[leaf_common, scope_common], help="Stage 1 KB table of contents")
    p_toc.set_defaults(handler=_cmd_toc)

    # search
    p_search = subparsers.add_parser("search", parents=[leaf_common, scope_common], help="Stage 2 hybrid KB search")
    p_search.add_argument("query", nargs="*", help="Search query text")
    p_search.add_argument("--doc-type", default=None, help="Filter by doc_type")
    p_search.add_argument("--kb-level", default=None, help="Filter by kb_level (L0..L3, asset, interface, episodic)")
    p_search.add_argument("--authority", default=None, choices=["canonical", "episodic"], help="Filter by authority")
    p_search.add_argument("--filter-project-id", default=None, help="Explicit result project_id filter")
    p_search.add_argument("--tag", action="append", default=None, help="Filter by tag (repeatable)")
    p_search.add_argument("--limit", type=int, default=10, help="Maximum result cards")
    p_search.add_argument(
        "--mode",
        default="hybrid",
        choices=["hybrid", "lexical", "fts", "vector"],
        help="Retrieval scoring mode",
    )
    p_search.set_defaults(handler=_cmd_search)

    # fetch
    p_fetch = subparsers.add_parser("fetch", parents=[leaf_common, scope_common], help="Stage 3 IDOR-checked chunk fetch")
    p_fetch.add_argument("chunk_ids", nargs="+", help="Chunk IDs to fetch")
    p_fetch.add_argument("--token-budget", type=int, default=None, help="Requested token budget")
    p_fetch.add_argument(
        "--include-neighbors",
        default="",
        help="Optional neighbor expansion: parent, edges_1hop, or both",
    )
    p_fetch.set_defaults(handler=_cmd_fetch)

    # note {write|retract|list}
    p_note = subparsers.add_parser("note", help="Episodic memory notes")
    note_sub = p_note.add_subparsers(dest="note_action", required=True)

    p_nw = note_sub.add_parser("write", parents=[leaf_common, scope_common], help="Write an episodic note")
    p_nw.add_argument("--kind", required=True, choices=sorted(VALID_NOTE_KINDS), help="Episodic note kind")
    p_nw.add_argument("--title", required=True, help="Concise note title")
    p_nw.add_argument("--body", required=True, help="Note body content")
    p_nw.add_argument("--run-id", default=None, help="Optional run ID")
    p_nw.add_argument("--evidence", default="", help="Supporting evidence")
    p_nw.add_argument("--tag", action="append", default=None, help="Note tag (repeatable)")
    p_nw.add_argument("--tags", default=None, help="Comma-separated note tags")
    p_nw.add_argument("--ttl-days", type=int, default=None, help="Explicit TTL in days")
    p_nw.add_argument("--promotion-candidate", action="store_true", help="Flag note for Git promotion")
    p_nw.add_argument("--suggested-target", default="", help="Suggested target (adr, strategic, spec, asset_manifest, runbook, personal_memory)")
    p_nw.set_defaults(handler=_cmd_note_write)

    p_nr = note_sub.add_parser("retract", parents=[leaf_common], help="Retract an episodic note")
    p_nr.add_argument("note_id_pos", nargs="?", default=None, help="Episodic note ID")
    p_nr.add_argument("--note-id", dest="note_id_opt", default=None, help="Episodic note ID")
    p_nr.add_argument("--role", default="coordinator", help="Caller V2 role ID")
    p_nr.add_argument("--reason", required=True, help="Retraction reason")
    p_nr.set_defaults(handler=_cmd_note_retract)

    p_nl = note_sub.add_parser("list", parents=[leaf_common, scope_common], help="List episodic notes in scope")
    p_nl.add_argument(
        "--status",
        default="active",
        choices=["active", "promoted", "expired", "retracted", "all"],
        help="Note status filter",
    )
    p_nl.add_argument("--kind", default=None, choices=sorted(VALID_NOTE_KINDS), help="Note kind filter")
    p_nl.add_argument("--limit", type=int, default=50, help="Maximum notes returned")
    p_nl.set_defaults(handler=_cmd_note_list)

    # promote {list|draft|mark}
    p_promote = subparsers.add_parser("promote", help="Promote episodic notes to canonical Git docs")
    promote_sub = p_promote.add_subparsers(dest="promote_action", required=True)

    p_pl = promote_sub.add_parser("list", parents=[leaf_common, scope_common], help="List scored promotion queue")
    p_pl.add_argument("--limit", type=int, default=20, help="Maximum queue items")
    p_pl.set_defaults(handler=_cmd_promote_list)

    p_pd = promote_sub.add_parser("draft", parents=[leaf_common], help="Draft or apply promotion section")
    p_pd.add_argument("note_ids_pos", nargs="*", help="Episodic note IDs")
    p_pd.add_argument("--note-id", action="append", default=None, help="Episodic note ID (repeatable)")
    p_pd.add_argument("--note-ids", dest="note_ids_csv", default=None, help="Comma-separated note IDs")
    p_pd.add_argument("--role", default="coordinator", help="Authoring role checked against can_write/forbidden_write")
    p_pd.add_argument("--target", required=True, help="Repo-relative target path")
    p_pd.add_argument("--apply", action="store_true", help="Write drafted Markdown to disk (rejected for .yaml)")
    p_pd.add_argument("--write-mode", default="append", choices=["append", "new_version"], help="Markdown update strategy")
    p_pd.set_defaults(handler=_cmd_promote_draft)

    p_pm = promote_sub.add_parser("mark", parents=[leaf_common], help="Mark episodic notes as promoted")
    p_pm.add_argument("note_ids_pos", nargs="*", help="Episodic note IDs")
    p_pm.add_argument("--note-id", action="append", default=None, help="Episodic note ID (repeatable)")
    p_pm.add_argument("--note-ids", dest="note_ids_csv", default=None, help="Comma-separated note IDs")
    p_pm.add_argument("--role", default="coordinator", help="Steward role marking promotion")
    p_pm.add_argument("--promoted-to", "--target", dest="promoted_to", required=True, help="Existing repo-relative canonical file path")
    p_pm.set_defaults(handler=_cmd_promote_mark)

    # asset-search
    p_as = subparsers.add_parser("asset-search", parents=[leaf_common, scope_common], help="Search cross-game asset chunks")
    p_as.add_argument("query", nargs="*", help="Asset search query")
    p_as.add_argument("--medium", default=None, help="Filter by medium")
    p_as.add_argument("--asset-class", default=None, help="Filter by asset_class")
    p_as.add_argument("--milestone-tier", default=None, help="Filter by milestone_tier")
    p_as.add_argument("--asset-status", default=None, help="Filter by asset_status")
    p_as.add_argument("--license", default=None, help="Filter by license")
    p_as.add_argument("--engine", default=None, help="Filter by engine")
    p_as.add_argument("--permanence-scope", default=None, help="Filter by permanence_scope")
    p_as.add_argument("--selected-lane", default=None, help="Filter by selected_lane")
    p_as.add_argument("--filter-project-id", default=None, help="Explicit result project_id filter")
    p_as.add_argument("--has-repo-files", nargs="?", const=True, default=None, type=_parse_optional_bool, help="Filter by has_repo_files")
    p_as.add_argument("--tag", action="append", default=None, help="Filter by tag (repeatable)")
    p_as.add_argument("--style-tag", action="append", default=None, help="Filter by style_tag (repeatable)")
    p_as.add_argument("--limit", type=int, default=10, help="Maximum result cards")
    p_as.set_defaults(handler=_cmd_asset_search)

    # match-bundle
    p_mb = subparsers.add_parser("match-bundle", parents=[leaf_common, scope_common], help="Match an external bundle to unmet asset needs")
    p_mb.add_argument("bundle_summary", nargs="*", help="Bundle description text")
    p_mb.add_argument("--summary", default=None, help="Bundle summary text alternative")
    p_mb.add_argument("--license", default=None, help="Bundle license name")
    p_mb.add_argument("--engine", default=None, help="Bundle target engine")
    p_mb.add_argument("--target-tier", action="append", default=None, help="Target milestone tier filter (repeatable)")
    p_mb.add_argument("--limit", type=int, default=15, help="Maximum matched asset cards")
    p_mb.set_defaults(handler=_cmd_match_bundle)

    # check-reuse
    p_cr = subparsers.add_parser("check-reuse", parents=[leaf_common, scope_common], help="Check cross-game asset reuse")
    p_cr.add_argument("asset_id_pos", nargs="?", default=None, help="Source asset chunk ID")
    p_cr.add_argument("--asset-id", dest="asset_id_opt", default=None, help="Source asset chunk ID")
    p_cr.add_argument("--direction", default="auto", choices=["auto", "inbound", "outbound"], help="Reuse direction")
    p_cr.add_argument("--limit", type=int, default=10, help="Maximum reuse candidates")
    p_cr.set_defaults(handler=_cmd_check_reuse)

    # sync {init|pull|push|status}
    p_sync = subparsers.add_parser("sync", help="Sharded private Git sync for multi-machine episodic memory")
    sync_sub = p_sync.add_subparsers(dest="sync_action", required=True)

    p_si = sync_sub.add_parser("init", parents=[leaf_common], help="Clone/bind private episodic sync Git repository")
    p_si.add_argument("remote_url", help="Private Git repository URL or bare repo path")
    p_si.add_argument("--branch", default="main", help="Git sync branch name (default: main)")
    p_si.add_argument("--writer-id", default=None, help="Explicit per-machine/agent shard ID")
    p_si.add_argument("--pull-ttl-seconds", type=int, default=300, help="Auto-pull TTL in seconds (default: 300)")
    p_si.add_argument("--no-auto-push", action="store_true", help="Disable automatic commit+push on episodic writes")
    p_si.set_defaults(handler=_cmd_sync_init)

    p_spu = sync_sub.add_parser("pull", parents=[leaf_common], help="Pull remote episodic shards and replay")
    p_spu.add_argument("--respect-ttl", action="store_true", help="Skip pull if within pull_ttl_seconds")
    p_spu.set_defaults(handler=_cmd_sync_pull)

    p_sps = sync_sub.add_parser("push", parents=[leaf_common], help="Commit local episodic shard and push")
    p_sps.add_argument("--message", default="kb: sync episodic shard", help="Git commit message")
    p_sps.set_defaults(handler=_cmd_sync_push)

    p_sst = sync_sub.add_parser("status", parents=[leaf_common], help="Show sharded episodic Git sync status")
    p_sst.set_defaults(handler=_cmd_sync_status)

    # harvest-anomalies
    p_ha = subparsers.add_parser(
        "harvest-anomalies",
        parents=[leaf_common],
        help="Idempotently ingest wrong_assumptions and FSM failures into episodic notes",
    )
    p_ha.add_argument("--workspace", action="store_true", help="Harvest across all portfolio repos under workspace_root")
    p_ha.add_argument("--dry-run", action="store_true", help="Preview anomaly candidates without writing notes")
    p_ha.set_defaults(handler=_cmd_harvest_anomalies)

    # gc
    p_gc = subparsers.add_parser("gc", parents=[leaf_common], help="Expire TTL-lapsed episodic notes")
    p_gc.set_defaults(handler=_cmd_gc)

    # status
    p_st = subparsers.add_parser("status", parents=[leaf_common], help="Report KB index and episodic store status")
    p_st.set_defaults(handler=_cmd_status)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        ctx = _resolve_runtime_context(args)
        result = args.handler(args, ctx)
    except (ValueError, PermissionError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
