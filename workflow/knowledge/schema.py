"""Store locator and SQLite WAL schema for the hybrid knowledge memory engine."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from workflow.config_loader import is_submodule_layout

SCHEMA_VERSION = "1"

_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS kb_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS indexed_files (
        project_id TEXT NOT NULL,
        rel_path TEXT NOT NULL,
        file_sha256 TEXT NOT NULL,
        doc_type TEXT NOT NULL,
        mtime_ns INTEGER NOT NULL,
        indexed_at TEXT NOT NULL,
        PRIMARY KEY (project_id, rel_path)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunks (
        chunk_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        project_name TEXT NOT NULL,
        project_type TEXT NOT NULL,
        universe TEXT,
        authority TEXT NOT NULL,
        doc_type TEXT NOT NULL,
        kb_level TEXT NOT NULL,
        rel_path TEXT,
        heading_path TEXT,
        parent_chunk_id TEXT,
        module_id TEXT,
        feature_id TEXT,
        title TEXT NOT NULL,
        summary TEXT NOT NULL,
        body TEXT NOT NULL,
        embed_text TEXT NOT NULL,
        est_tokens INTEGER NOT NULL,
        content_hash TEXT NOT NULL,
        modality TEXT NOT NULL DEFAULT 'text',
        media_refs_json TEXT NOT NULL DEFAULT '[]',
        metadata_json TEXT NOT NULL DEFAULT '{}',
        engine TEXT,
        medium TEXT,
        asset_class TEXT,
        milestone_tier TEXT,
        asset_status TEXT,
        permanence_scope TEXT,
        permanence_ref TEXT,
        selected_lane TEXT,
        license TEXT,
        attribution_required INTEGER,
        has_repo_files INTEGER,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
        chunk_id UNINDEXED,
        title,
        heading_path,
        summary,
        body,
        tags_text,
        tokenize='porter unicode61'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunk_tags (
        chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE,
        tag TEXT NOT NULL,
        tag_kind TEXT NOT NULL DEFAULT 'tag',
        PRIMARY KEY (chunk_id, tag, tag_kind)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunk_edges (
        src_chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE,
        edge_type TEXT NOT NULL,
        dst_ref TEXT NOT NULL,
        dst_chunk_id TEXT,
        PRIMARY KEY (src_chunk_id, edge_type, dst_ref)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS episodic_notes (
        note_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        author_role TEXT NOT NULL,
        kind TEXT NOT NULL,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        evidence TEXT,
        module_id TEXT,
        feature_id TEXT,
        run_id TEXT,
        tags_json TEXT,
        status TEXT NOT NULL,
        promotion_candidate INTEGER NOT NULL,
        suggested_target TEXT,
        reuse_count INTEGER NOT NULL DEFAULT 0,
        ttl_days INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        promoted_to_path TEXT,
        retract_reason TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS embedding_spaces (
        space_id TEXT PRIMARY KEY,
        modality TEXT NOT NULL,
        model_id TEXT NOT NULL,
        dims INTEGER NOT NULL,
        backend TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS chunk_vectors (
        chunk_id TEXT NOT NULL REFERENCES chunks(chunk_id) ON DELETE CASCADE,
        space_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        dims INTEGER NOT NULL,
        vector_blob BLOB NOT NULL,
        PRIMARY KEY (chunk_id, space_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_chunks_project_type_level ON chunks(project_id, doc_type, kb_level)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_universe ON chunks(universe)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_module ON chunks(module_id)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_feature ON chunks(feature_id)",
    "CREATE INDEX IF NOT EXISTS idx_chunks_asset_status_medium ON chunks(asset_status, medium)",
    "CREATE INDEX IF NOT EXISTS idx_chunk_edges_dst_chunk ON chunk_edges(dst_chunk_id)",
    "CREATE INDEX IF NOT EXISTS idx_chunk_tags_tag ON chunk_tags(tag, tag_kind)",
    "CREATE INDEX IF NOT EXISTS idx_chunk_vectors_space ON chunk_vectors(space_id)",
    "CREATE INDEX IF NOT EXISTS idx_episodic_notes_project_status ON episodic_notes(project_id, status)",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_within(child: Path, parent: Path) -> bool:
    """Return True if ``child`` resolves to ``parent`` or a descendant of ``parent``."""
    try:
        child.expanduser().resolve().relative_to(parent.expanduser().resolve())
        return True
    except (ValueError, OSError):
        return False


def resolve_kb_dir(
    repo_root: Path | None = None,
    *,
    workspace_root: Path | None = None,
    workflow_root: Path | None = None,
    explicit_kb_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Resolve the shared ``.workflow-kb`` directory using canonical 4-tier precedence."""
    environ = os.environ if env is None else env

    # Tier 1: Explicit override (--kb-dir or AGENT_WORKFLOW_KB_DIR)
    if explicit_kb_dir is not None:
        return Path(explicit_kb_dir).expanduser().resolve()

    env_kb_dir = (environ.get("AGENT_WORKFLOW_KB_DIR") or "").strip()
    if env_kb_dir:
        return Path(env_kb_dir).expanduser().resolve()

    # Tier 2: Explicit workspace root (arg or SEPARATE_WORKSPACE_ROOT)
    ws_candidate: Path | None = None
    if workspace_root is not None:
        ws_candidate = Path(workspace_root).expanduser().resolve()
    else:
        env_ws = (environ.get("SEPARATE_WORKSPACE_ROOT") or "").strip()
        if env_ws:
            ws_candidate = Path(env_ws).expanduser().resolve()

    if ws_candidate is not None and (repo_root is None or _is_within(Path(repo_root), ws_candidate)):
        return (ws_candidate / ".workflow-kb").resolve()

    # Tier 3: Safe enclosing-workspace auto-discovery for non-submodule siblings
    if repo_root is not None and workflow_root is not None:
        repo = Path(repo_root).expanduser().resolve()
        wf = Path(workflow_root).expanduser().resolve()
        enclosing = wf.parent
        if not is_submodule_layout(repo, wf) and _is_within(repo, enclosing):
            return (enclosing / ".workflow-kb").resolve()

    # Tier 4: Standalone / isolated fallback
    if repo_root is not None:
        return (Path(repo_root).expanduser().resolve() / ".workflow-kb").resolve()
    if workflow_root is not None:
        return (Path(workflow_root).expanduser().resolve().parent / ".workflow-kb").resolve()

    raise ValueError(
        "Unable to resolve kb_dir: provide repo_root, workspace_root, workflow_root, or explicit_kb_dir"
    )


def kb_paths(kb_dir: Path) -> dict[str, Path]:
    """Return canonical file paths inside ``kb_dir``."""
    base = Path(kb_dir).expanduser().resolve()
    return {
        "kb_dir": base,
        "db_path": base / "knowledge.db",
        "episodic_path": base / "episodic.jsonl",
        "scope_key_path": base / ".scope_key",
    }


def open_kb_connection(db_path: Path) -> sqlite3.Connection:
    """Open the KB SQLite database in WAL mode and ensure all schema tables and indexes exist."""
    raw_path = str(db_path)
    if raw_path != ":memory:":
        target = Path(db_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        connect_target = str(target)
    else:
        connect_target = raw_path

    conn = sqlite3.connect(connect_target, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")

        with conn:
            for stmt in _DDL_STATEMENTS:
                conn.execute(stmt)
            conn.execute(
                "INSERT OR IGNORE INTO kb_meta(key, value) VALUES ('schema_version', ?)",
                (SCHEMA_VERSION,),
            )
            conn.execute(
                "INSERT OR IGNORE INTO kb_meta(key, value) VALUES ('created_at', ?)",
                (_utc_now_iso(),),
            )
    except Exception:
        conn.close()
        raise
    return conn
