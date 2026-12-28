"""Append-only episodic staging log, SQLite folding, citations, retraction, and TTL GC."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None  # type: ignore[assignment]

from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.sync import (
    active_episodic_write_path,
    compute_episodic_fingerprint,
    is_sync_active,
    list_episodic_log_paths,
    load_sync_config,
    pull_sync_repo,
    push_sync_repo,
    resolve_writer_id,
)
from workflow.knowledge.vector_backend import (
    Embedder,
    SqliteBlobVectorBackend,
    VectorBackend,
)
from workflow.tools.validate_handoff import ROLE_IDS

VALID_NOTE_KINDS: frozenset[str] = frozenset(
    {
        "gotcha",
        "debugging_lesson",
        "decision_candidate",
        "interface_note",
        "asset_note",
        "failure_postmortem",
    }
)
RETRACT_STEWARD_ROLES: frozenset[str] = frozenset(
    {"coordinator", "designer", "workflow-architect", "loremaster", "director-proxy"}
)
_DEFAULT_60D_KINDS: frozenset[str] = frozenset({"failure_postmortem", "decision_candidate"})
_EPISODIC_BADGE = "[EPISODIC — unverified]"
_SQLITE_IN_BATCH_SIZE = 500
_MAX_SUMMARY_CHARS = 200
_EVENT_PHASE_ORDER: dict[str, int] = {
    "create": 0,
    "cite": 1,
    "extend_ttl": 1,
    "retract": 2,
    "promote": 2,
}


def _utc_now(now_utc: datetime | None = None) -> datetime:
    if now_utc is None:
        return datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=timezone.utc)
    return now_utc.astimezone(timezone.utc)


def _format_iso_utc(dt: datetime) -> str:
    return _utc_now(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(raw: str) -> datetime:
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _normalize_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _dedupe_tags(tags: list[str] | None) -> list[str]:
    if not tags:
        return []
    seen: set[str] = set()
    out: list[str] = []
    for raw in tags:
        t = str(raw).strip()
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _truncate_summary(text: str, limit: int = _MAX_SUMMARY_CHARS) -> str:
    cleaned = " ".join(text.split()).strip()
    if len(cleaned) <= limit:
        return cleaned
    if limit <= 3:
        return cleaned[:limit]
    return cleaned[: limit - 3].rstrip() + "..."


def _compute_note_content_hash(note: dict[str, Any]) -> str:
    payload = {
        "note_id": note["note_id"],
        "project_id": note["project_id"],
        "kind": note["kind"],
        "title": note["title"],
        "body": note["body"],
        "evidence": note.get("evidence") or "",
        "module_id": note.get("module_id"),
        "feature_id": note.get("feature_id"),
        "tags": note.get("tags") or [],
    }
    serialized = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def _build_embed_text(note: dict[str, Any]) -> str:
    parts = [f"[{note['kind']}] {note['title']}", note["body"]]
    evidence = (note.get("evidence") or "").strip()
    if evidence:
        parts.append(f"Evidence: {evidence}")
    tags = note.get("tags") or []
    if tags:
        parts.append(f"Tags: {', '.join(tags)}")
    return "\n".join(parts)


def _append_episodic_events(kb_dir: Path, events: list[dict[str, Any]]) -> Path:
    episodic_path = active_episodic_write_path(kb_dir)
    episodic_path.parent.mkdir(parents=True, exist_ok=True)
    sync_on = is_sync_active(kb_dir)
    wid: str | None = None
    if sync_on or os.environ.get("AGENT_WORKFLOW_KB_WRITER_ID", "").strip():
        wid = resolve_writer_id(kb_dir)

    stamped: list[dict[str, Any]] = []
    for raw_ev in events:
        ev = dict(raw_ev)
        if wid is not None:
            ev.setdefault("writer_id", wid)
            ev.setdefault("event_id", f"{wid}:{secrets.token_hex(6)}")
        else:
            ev.setdefault("event_id", f"ev-{secrets.token_hex(6)}")
        stamped.append(ev)

    with episodic_path.open("a", encoding="utf-8") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            for ev in stamped:
                fh.write(json.dumps(ev, ensure_ascii=False, separators=(",", ":")) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    return episodic_path


def _store_episodic_fingerprint(kb_dir: Path, conn: sqlite3.Connection) -> None:
    fp = compute_episodic_fingerprint(kb_dir)
    conn.execute(
        "INSERT OR REPLACE INTO kb_meta(key, value) VALUES ('episodic_fingerprint', ?)",
        (fp,),
    )


def _maybe_auto_push(kb_dir: Path, *, message: str) -> dict[str, Any] | None:
    if not is_sync_active(kb_dir):
        return None
    cfg = load_sync_config(kb_dir)
    if not bool(cfg.get("auto_push", True)):
        return None
    return push_sync_repo(kb_dir, message=message)


def _read_episodic_events(episodic_path: Path) -> list[dict[str, Any]]:
    if not episodic_path.is_file():
        return []
    events: list[dict[str, Any]] = []
    with episodic_path.open("r", encoding="utf-8") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_SH)
        try:
            for line_no, raw_line in enumerate(fh, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    obj = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Corrupt JSONL line {line_no} in {episodic_path}: {exc}") from exc
                if not isinstance(obj, dict):
                    raise ValueError(f"Expected JSON object at line {line_no} in {episodic_path}")
                events.append(obj)
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    return events


def _delete_active_chunks(
    conn: sqlite3.Connection,
    chunk_ids: list[str],
) -> list[str]:
    """Delete active chunks and FTS rows inside ``conn`` (cascading ``chunk_vectors``)."""
    if not chunk_ids:
        return []
    unique_ids = list(dict.fromkeys(chunk_ids))
    for idx in range(0, len(unique_ids), _SQLITE_IN_BATCH_SIZE):
        batch = unique_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
        ph = ",".join("?" for _ in batch)
        conn.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({ph})", batch)
        conn.execute(f"DELETE FROM chunks WHERE chunk_id IN ({ph})", batch)
    return unique_ids


def _delete_backend_vectors(
    chunk_ids: list[str],
    vector_backend: VectorBackend | None,
) -> None:
    """Purge deleted chunk IDs from vector backends strictly after SQLite commit."""
    if not chunk_ids or vector_backend is None or vector_backend.backend_name == "none":
        return
    unique_ids = list(dict.fromkeys(chunk_ids))
    for sp in vector_backend.list_spaces():
        vector_backend.delete(str(sp["space_id"]), unique_ids)


def _insert_episodic_chunk(conn: sqlite3.Connection, note: dict[str, Any]) -> tuple[str, str, str]:
    """Insert an active episodic note into chunks, chunks_fts, chunk_tags, and chunk_edges."""
    note_id = str(note["note_id"])
    body = str(note["body"])
    title = str(note["title"])
    summary = _truncate_summary(body or title)
    heading_path = f"{note['kind']} > {title}"
    embed_text = _build_embed_text(note)
    content_hash = _compute_note_content_hash(note)
    est_tokens = max(1, len(body) // 4)
    tags = list(note.get("tags") or [])
    metadata = {
        "note_id": note_id,
        "kind": note["kind"],
        "author_role": note["author_role"],
        "evidence": note.get("evidence") or "",
        "run_id": note.get("run_id"),
        "promotion_candidate": bool(note.get("promotion_candidate", False)),
        "suggested_target": note.get("suggested_target") or "",
        "ttl_days": int(note["ttl_days"]),
        "created_at": note["created_at"],
        "expires_at": note["expires_at"],
        "reuse_count": int(note.get("reuse_count", 0)),
        "status": note["status"],
    }

    conn.execute(
        """
        INSERT INTO chunks (
            chunk_id, project_id, project_name, project_type, universe, authority,
            doc_type, kb_level, rel_path, heading_path, parent_chunk_id, module_id,
            feature_id, title, summary, body, embed_text, est_tokens, content_hash,
            modality, media_refs_json, metadata_json, updated_at
        ) VALUES (?, ?, ?, ?, ?, 'episodic', 'episodic_note', 'episodic', NULL, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 'text', '[]', ?, ?)
        ON CONFLICT(chunk_id) DO UPDATE SET
            project_id = excluded.project_id,
            project_name = excluded.project_name,
            project_type = excluded.project_type,
            universe = excluded.universe,
            heading_path = excluded.heading_path,
            module_id = excluded.module_id,
            feature_id = excluded.feature_id,
            title = excluded.title,
            summary = excluded.summary,
            body = excluded.body,
            embed_text = excluded.embed_text,
            est_tokens = excluded.est_tokens,
            content_hash = excluded.content_hash,
            metadata_json = excluded.metadata_json,
            updated_at = excluded.updated_at
        """,
        (
            note_id,
            note["project_id"],
            note["project_name"],
            note["project_type"],
            note.get("universe"),
            heading_path,
            note.get("module_id"),
            note.get("feature_id"),
            title,
            summary,
            body,
            embed_text,
            est_tokens,
            content_hash,
            json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            note["updated_at"],
        ),
    )

    conn.execute("DELETE FROM chunks_fts WHERE chunk_id = ?", (note_id,))
    conn.execute(
        "INSERT INTO chunks_fts (chunk_id, title, heading_path, summary, body, tags_text) VALUES (?, ?, ?, ?, ?, ?)",
        (note_id, title, heading_path, summary, body, " ".join(tags)),
    )

    conn.execute("DELETE FROM chunk_tags WHERE chunk_id = ?", (note_id,))
    if tags:
        conn.executemany(
            "INSERT OR IGNORE INTO chunk_tags (chunk_id, tag, tag_kind) VALUES (?, ?, 'tag')",
            [(note_id, t) for t in tags],
        )

    conn.execute("DELETE FROM chunk_edges WHERE src_chunk_id = ?", (note_id,))
    feature_id = note.get("feature_id")
    if feature_id:
        conn.execute(
            "INSERT OR IGNORE INTO chunk_edges (src_chunk_id, edge_type, dst_ref, dst_chunk_id) VALUES (?, 'USED_BY_FEATURE', ?, NULL)",
            (note_id, feature_id),
        )

    return note_id, content_hash, embed_text


def _upsert_episodic_vectors(
    conn: sqlite3.Connection,
    items: list[tuple[str, str, str]],
    *,
    vector_backend: VectorBackend | None,
    embedder: Embedder | None,
) -> int:
    if not items or embedder is None:
        return 0
    backend = vector_backend if vector_backend is not None else SqliteBlobVectorBackend(conn)
    if backend.backend_name == "none":
        return 0
    backend.ensure_space(embedder.space_id, embedder.modality, embedder.model_id, embedder.dims)
    vectors = embedder.embed_texts([embed_text for _, _, embed_text in items])
    records = [(cid, chash, vec) for (cid, chash, _), vec in zip(items, vectors)]
    return backend.upsert(embedder.space_id, records)


def _insert_episodic_note_row(conn: sqlite3.Connection, note: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO episodic_notes (
            note_id, project_id, author_role, kind, title, body, evidence,
            module_id, feature_id, run_id, tags_json, status,
            promotion_candidate, suggested_target, reuse_count, ttl_days,
            created_at, updated_at, expires_at, promoted_to_path, retract_reason
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(note_id) DO UPDATE SET
            project_id = excluded.project_id,
            author_role = excluded.author_role,
            kind = excluded.kind,
            title = excluded.title,
            body = excluded.body,
            evidence = excluded.evidence,
            module_id = excluded.module_id,
            feature_id = excluded.feature_id,
            run_id = excluded.run_id,
            tags_json = excluded.tags_json,
            status = excluded.status,
            promotion_candidate = excluded.promotion_candidate,
            suggested_target = excluded.suggested_target,
            reuse_count = excluded.reuse_count,
            ttl_days = excluded.ttl_days,
            created_at = excluded.created_at,
            updated_at = excluded.updated_at,
            expires_at = excluded.expires_at,
            promoted_to_path = excluded.promoted_to_path,
            retract_reason = excluded.retract_reason
        """,
        (
            note["note_id"],
            note["project_id"],
            note["author_role"],
            note["kind"],
            note["title"],
            note["body"],
            note.get("evidence") or "",
            note.get("module_id"),
            note.get("feature_id"),
            note.get("run_id"),
            json.dumps(note.get("tags") or [], ensure_ascii=False),
            note["status"],
            1 if note.get("promotion_candidate") else 0,
            note.get("suggested_target") or "",
            int(note.get("reuse_count", 0)),
            int(note["ttl_days"]),
            note["created_at"],
            note["updated_at"],
            note["expires_at"],
            note.get("promoted_to_path"),
            note.get("retract_reason"),
        ),
    )


def _row_to_note_dict(row: sqlite3.Row) -> dict[str, Any]:
    try:
        tags = json.loads(row["tags_json"] or "[]")
        if not isinstance(tags, list):
            tags = []
    except json.JSONDecodeError:
        tags = []
    return {
        "note_id": str(row["note_id"]),
        "project_id": str(row["project_id"]),
        "author_role": str(row["author_role"]),
        "kind": str(row["kind"]),
        "title": str(row["title"]),
        "body": str(row["body"]),
        "evidence": str(row["evidence"] or ""),
        "module_id": row["module_id"],
        "feature_id": row["feature_id"],
        "run_id": row["run_id"],
        "tags": [str(t) for t in tags],
        "status": str(row["status"]),
        "promotion_candidate": bool(row["promotion_candidate"]),
        "suggested_target": str(row["suggested_target"] or ""),
        "reuse_count": int(row["reuse_count"]),
        "ttl_days": int(row["ttl_days"]),
        "created_at": str(row["created_at"]),
        "updated_at": str(row["updated_at"]),
        "expires_at": str(row["expires_at"]),
        "promoted_to_path": row["promoted_to_path"],
        "retract_reason": row["retract_reason"],
        "badge": _EPISODIC_BADGE,
    }


def ensure_episodic_replayed(
    kb_dir: Path,
    conn: sqlite3.Connection,
    *,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    now_utc: datetime | None = None,
) -> dict[str, int] | None:
    """Replay all episodic JSONL logs when DB is empty or shard fingerprints changed."""
    log_paths = list_episodic_log_paths(kb_dir)
    if not log_paths:
        return None
    fp = compute_episodic_fingerprint(kb_dir)
    fp_row = conn.execute("SELECT value FROM kb_meta WHERE key = 'episodic_fingerprint'").fetchone()
    stored_fp = str(fp_row["value"]) if fp_row is not None else None
    count = int(conn.execute("SELECT COUNT(*) FROM episodic_notes").fetchone()[0])
    if count > 0 and stored_fp == fp:
        return None
    return replay_episodic_log(
        kb_dir,
        conn,
        vector_backend=vector_backend,
        embedder=embedder,
        now_utc=now_utc,
    )


def maybe_pull_and_replay(
    kb_dir: Path,
    conn: sqlite3.Connection,
    *,
    force: bool = False,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Pull remote episodic shards (TTL-gated unless ``force=True``) and replay if changed."""
    pull_res: dict[str, Any] | None = None
    if is_sync_active(kb_dir):
        pull_res = pull_sync_repo(kb_dir, force=force)
    replayed = ensure_episodic_replayed(
        kb_dir,
        conn,
        vector_backend=vector_backend,
        embedder=embedder,
        now_utc=now_utc,
    )
    return {"pull": pull_res, "replayed": replayed}


def sync_promoted_edges(conn: sqlite3.Connection) -> int:
    """Materialize ``PROMOTED_TO`` audit edges onto indexed canonical target chunks."""
    promoted_rows = conn.execute(
        """
        SELECT note_id, project_id, promoted_to_path
        FROM episodic_notes
        WHERE status = 'promoted' AND promoted_to_path IS NOT NULL
        """
    ).fetchall()
    inserted = 0
    for pr in promoted_rows:
        target = conn.execute(
            """
            SELECT chunk_id FROM chunks
            WHERE project_id = ? AND rel_path = ? AND authority = 'canonical'
            ORDER BY length(chunk_id) ASC, chunk_id ASC
            LIMIT 1
            """,
            (str(pr["project_id"]), str(pr["promoted_to_path"])),
        ).fetchone()
        if target is not None:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO chunk_edges (src_chunk_id, edge_type, dst_ref, dst_chunk_id)
                VALUES (?, 'PROMOTED_TO', ?, NULL)
                """,
                (str(target["chunk_id"]), str(pr["note_id"])),
            )
            if cur.rowcount > 0:
                inserted += cur.rowcount
    return inserted


def write_note(
    kb_dir: Path,
    *,
    author_role: str,
    project_id: str,
    kind: str,
    title: str,
    body: str,
    project_name: str = "",
    project_type: str = "game",
    universe: str | None = None,
    module_id: str | None = None,
    feature_id: str | None = None,
    run_id: str | None = None,
    evidence: str = "",
    tags: list[str] | None = None,
    ttl_days: int | None = None,
    promotion_candidate: bool = False,
    suggested_target: str = "",
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Append an episodic note to ``episodic.jsonl`` and index it immediately into SQLite."""
    clean_role = str(author_role).strip()
    if clean_role not in ROLE_IDS:
        raise ValueError(f"Unknown author_role {author_role!r}; expected one of {sorted(ROLE_IDS)}")

    clean_project_id = _normalize_optional_str(project_id)
    if clean_project_id is None:
        raise ValueError("project_id must be a non-empty string")

    clean_kind = str(kind).strip()
    if clean_kind not in VALID_NOTE_KINDS:
        raise ValueError(f"Invalid episodic note kind {kind!r}; expected one of {sorted(VALID_NOTE_KINDS)}")

    clean_title = str(title).strip()
    if not clean_title:
        raise ValueError("title must be a non-empty string")

    clean_body = str(body).strip()
    if not clean_body:
        raise ValueError("body must be a non-empty string")

    if ttl_days is not None:
        if isinstance(ttl_days, bool) or not isinstance(ttl_days, int) or ttl_days <= 0:
            raise ValueError("ttl_days must be a positive integer")
        eff_ttl_days = int(ttl_days)
    else:
        eff_ttl_days = 60 if clean_kind in _DEFAULT_60D_KINDS else 30

    clean_project_name = (project_name or "").strip() or clean_project_id
    clean_project_type = (project_type or "").strip() or "game"
    clean_universe = _normalize_optional_str(universe)
    clean_module_id = _normalize_optional_str(module_id)
    clean_feature_id = _normalize_optional_str(feature_id)
    clean_run_id = _normalize_optional_str(run_id)
    clean_evidence = str(evidence or "").strip()
    clean_tags = _dedupe_tags(tags)
    clean_suggested_target = str(suggested_target or "").strip()

    now_dt = _utc_now()
    created_at = _format_iso_utc(now_dt)
    expires_at = _format_iso_utc(now_dt + timedelta(days=eff_ttl_days))
    note_id = f"ep:{clean_project_id}:{now_dt.strftime('%Y%m%d')}-{secrets.token_hex(4)}"

    note: dict[str, Any] = {
        "note_id": note_id,
        "project_id": clean_project_id,
        "project_name": clean_project_name,
        "project_type": clean_project_type,
        "universe": clean_universe,
        "author_role": clean_role,
        "kind": clean_kind,
        "title": clean_title,
        "body": clean_body,
        "evidence": clean_evidence,
        "module_id": clean_module_id,
        "feature_id": clean_feature_id,
        "run_id": clean_run_id,
        "tags": clean_tags,
        "status": "active",
        "promotion_candidate": bool(promotion_candidate),
        "suggested_target": clean_suggested_target,
        "reuse_count": 0,
        "ttl_days": eff_ttl_days,
        "created_at": created_at,
        "updated_at": created_at,
        "expires_at": expires_at,
        "promoted_to_path": None,
        "retract_reason": None,
        "badge": _EPISODIC_BADGE,
    }

    paths = kb_paths(kb_dir)
    owns_conn = conn is None
    active_conn = open_kb_connection(paths["db_path"]) if conn is None else conn
    try:
        ensure_episodic_replayed(kb_dir, active_conn, vector_backend=vector_backend, embedder=embedder, now_utc=now_dt)
        event = {
            "event": "create",
            "at": created_at,
            "note_id": note_id,
            "project_id": clean_project_id,
            "project_name": clean_project_name,
            "project_type": clean_project_type,
            "universe": clean_universe,
            "author_role": clean_role,
            "kind": clean_kind,
            "title": clean_title,
            "body": clean_body,
            "evidence": clean_evidence,
            "module_id": clean_module_id,
            "feature_id": clean_feature_id,
            "run_id": clean_run_id,
            "tags": clean_tags,
            "promotion_candidate": bool(promotion_candidate),
            "suggested_target": clean_suggested_target,
            "ttl_days": eff_ttl_days,
            "expires_at": expires_at,
        }
        _append_episodic_events(kb_dir, [event])

        with active_conn:
            _insert_episodic_note_row(active_conn, note)
            vec_item = _insert_episodic_chunk(active_conn, note)
            _store_episodic_fingerprint(kb_dir, active_conn)
        _upsert_episodic_vectors(active_conn, [vec_item], vector_backend=vector_backend, embedder=embedder)
    finally:
        if owns_conn:
            active_conn.close()

    sync_res = _maybe_auto_push(kb_dir, message=f"kb: add episodic note {note_id}")
    if sync_res is not None:
        note["sync"] = sync_res
    return note


def record_citations(kb_dir: Path, note_ids: list[str]) -> int:
    """Append ``cite`` events for fetched episodic note IDs and increment ``reuse_count``."""
    ordered_ids: list[str] = []
    seen: set[str] = set()
    for raw in note_ids:
        nid = str(raw).strip()
        if nid and nid not in seen:
            seen.add(nid)
            ordered_ids.append(nid)
    if not ordered_ids:
        return 0

    paths = kb_paths(kb_dir)
    conn = open_kb_connection(paths["db_path"])
    try:
        ensure_episodic_replayed(kb_dir, conn)
        existing: list[str] = []
        for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
            batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"SELECT note_id FROM episodic_notes WHERE note_id IN ({ph})",
                batch,
            ).fetchall()
            found = {str(r["note_id"]) for r in rows}
            existing.extend(nid for nid in batch if nid in found)

        if not existing:
            return 0

        now_iso = _format_iso_utc(_utc_now())
        _append_episodic_events(
            kb_dir,
            [{"event": "cite", "note_id": nid, "at": now_iso} for nid in existing],
        )
        with conn:
            conn.executemany(
                "UPDATE episodic_notes SET reuse_count = reuse_count + 1, updated_at = ? WHERE note_id = ?",
                [(now_iso, nid) for nid in existing],
            )
            _store_episodic_fingerprint(kb_dir, conn)
        _maybe_auto_push(kb_dir, message=f"kb: cite {len(existing)} episodic note(s)")
        return len(existing)
    finally:
        conn.close()


def retract_note(
    kb_dir: Path,
    *,
    agent_role: str,
    note_id: str,
    reason: str,
    vector_backend: VectorBackend | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Retract an episodic note (original author or steward role only) and remove it from active search."""
    clean_role = str(agent_role).strip()
    clean_note_id = str(note_id).strip()
    clean_reason = str(reason).strip()
    if not clean_role:
        raise ValueError("agent_role must be a non-empty string")
    if not clean_note_id:
        raise ValueError("note_id must be a non-empty string")
    if not clean_reason:
        raise ValueError("reason must be a non-empty string")

    paths = kb_paths(kb_dir)
    owns_conn = conn is None
    active_conn = open_kb_connection(paths["db_path"]) if conn is None else conn
    try:
        maybe_pull_and_replay(kb_dir, active_conn, vector_backend=vector_backend)
        row = active_conn.execute(
            "SELECT * FROM episodic_notes WHERE note_id = ?",
            (clean_note_id,),
        ).fetchone()
        if row is None and is_sync_active(kb_dir):
            maybe_pull_and_replay(kb_dir, active_conn, force=True, vector_backend=vector_backend)
            row = active_conn.execute(
                "SELECT * FROM episodic_notes WHERE note_id = ?",
                (clean_note_id,),
            ).fetchone()
        if row is None:
            raise ValueError(f"Episodic note not found: {clean_note_id!r}")

        author_role = str(row["author_role"])
        if clean_role != author_role and clean_role not in RETRACT_STEWARD_ROLES:
            raise PermissionError(
                f"Role {clean_role!r} cannot retract note {clean_note_id!r} authored by {author_role!r}; "
                f"requires original author or steward {sorted(RETRACT_STEWARD_ROLES)}"
            )

        status = str(row["status"])
        if status == "promoted":
            raise ValueError(f"Cannot retract already promoted episodic note {clean_note_id!r}")
        if status == "retracted":
            raise ValueError(f"Episodic note {clean_note_id!r} is already retracted")

        now_iso = _format_iso_utc(_utc_now())
        _append_episodic_events(
            kb_dir,
            [
                {
                    "event": "retract",
                    "note_id": clean_note_id,
                    "agent_role": clean_role,
                    "reason": clean_reason,
                    "at": now_iso,
                }
            ],
        )

        with active_conn:
            deleted_ids = _delete_active_chunks(active_conn, [clean_note_id])
            active_conn.execute(
                """
                UPDATE episodic_notes
                SET status = 'retracted', retract_reason = ?, updated_at = ?
                WHERE note_id = ?
                """,
                (clean_reason, now_iso, clean_note_id),
            )
            _store_episodic_fingerprint(kb_dir, active_conn)
        _delete_backend_vectors(deleted_ids, vector_backend)

        updated = active_conn.execute(
            "SELECT * FROM episodic_notes WHERE note_id = ?",
            (clean_note_id,),
        ).fetchone()
        assert updated is not None
        out = _row_to_note_dict(updated)
    finally:
        if owns_conn:
            active_conn.close()

    sync_res = _maybe_auto_push(kb_dir, message=f"kb: retract episodic note {clean_note_id}")
    if sync_res is not None:
        out["sync"] = sync_res
    return out


def gc_expired(
    kb_dir: Path,
    *,
    now_utc: datetime | None = None,
    vector_backend: VectorBackend | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Mark active episodic notes past ``expires_at`` as ``expired`` and purge active search tables."""
    now_dt = _utc_now(now_utc)
    now_iso = _format_iso_utc(now_dt)

    paths = kb_paths(kb_dir)
    owns_conn = conn is None
    active_conn = open_kb_connection(paths["db_path"]) if conn is None else conn
    try:
        ensure_episodic_replayed(kb_dir, active_conn, vector_backend=vector_backend, now_utc=now_dt)
        active_rows = active_conn.execute(
            "SELECT note_id, expires_at FROM episodic_notes WHERE status = 'active' ORDER BY created_at ASC, note_id ASC"
        ).fetchall()
        expired_ids = [
            str(r["note_id"])
            for r in active_rows
            if _parse_iso_utc(str(r["expires_at"])) <= now_dt
        ]

        if expired_ids:
            with active_conn:
                deleted_ids = _delete_active_chunks(active_conn, expired_ids)
                active_conn.executemany(
                    "UPDATE episodic_notes SET status = 'expired', updated_at = ? WHERE note_id = ?",
                    [(now_iso, nid) for nid in expired_ids],
                )
            _delete_backend_vectors(deleted_ids, vector_backend)

        return {
            "expired_count": len(expired_ids),
            "expired_note_ids": expired_ids,
            "checked_at": now_iso,
        }
    finally:
        if owns_conn:
            active_conn.close()


def replay_episodic_log(
    kb_dir: Path,
    conn: sqlite3.Connection,
    *,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    now_utc: datetime | None = None,
) -> dict[str, int]:
    """Deterministically fold all episodic JSONL shards into SQLite tables, FTS5, and vectors."""
    now_dt = _utc_now(now_utc)
    raw_events: list[tuple[datetime, int, str, str, int, dict[str, Any]]] = []
    seen_event_ids: set[str] = set()
    seq_idx = 0
    for log_path in list_episodic_log_paths(kb_dir):
        for ev in _read_episodic_events(log_path):
            ev_id = str(ev.get("event_id") or "").strip()
            if ev_id:
                if ev_id in seen_event_ids:
                    continue
                seen_event_ids.add(ev_id)
            etype = str(ev.get("event") or "").strip()
            ev_at_str = str(ev.get("at") or _format_iso_utc(now_dt))
            try:
                ev_at_dt = _parse_iso_utc(ev_at_str)
            except ValueError:
                ev_at_dt = now_dt
            phase = _EVENT_PHASE_ORDER.get(etype, 1)
            writer = str(ev.get("writer_id") or "")
            raw_events.append((ev_at_dt, phase, writer, ev_id, seq_idx, ev))
            seq_idx += 1

    raw_events.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4]))
    events = [item[5] for item in raw_events]

    notes_by_id: dict[str, dict[str, Any]] = {}
    for ev in events:
        etype = str(ev.get("event") or "").strip()
        ev_at = str(ev.get("at") or _format_iso_utc(now_dt))
        if etype == "create":
            nid = str(ev["note_id"])
            notes_by_id[nid] = {
                "note_id": nid,
                "project_id": str(ev["project_id"]),
                "project_name": str(ev.get("project_name") or ev["project_id"]),
                "project_type": str(ev.get("project_type") or "game"),
                "universe": ev.get("universe"),
                "author_role": str(ev["author_role"]),
                "kind": str(ev["kind"]),
                "title": str(ev["title"]),
                "body": str(ev["body"]),
                "evidence": str(ev.get("evidence") or ""),
                "module_id": ev.get("module_id"),
                "feature_id": ev.get("feature_id"),
                "run_id": ev.get("run_id"),
                "tags": _dedupe_tags(ev.get("tags") or []),
                "status": "active",
                "promotion_candidate": bool(ev.get("promotion_candidate", False)),
                "suggested_target": str(ev.get("suggested_target") or ""),
                "reuse_count": 0,
                "ttl_days": int(ev["ttl_days"]),
                "created_at": str(ev.get("created_at") or ev_at),
                "updated_at": ev_at,
                "expires_at": str(ev["expires_at"]),
                "promoted_to_path": None,
                "retract_reason": None,
            }
        elif etype == "cite":
            raw_ids = ev.get("note_ids")
            ids = list(raw_ids) if isinstance(raw_ids, list) else ([ev.get("note_id")] if ev.get("note_id") else [])
            for raw_id in ids:
                nid = str(raw_id)
                if nid in notes_by_id:
                    notes_by_id[nid]["reuse_count"] += 1
                    notes_by_id[nid]["updated_at"] = ev_at
        elif etype == "retract":
            nid = str(ev.get("note_id") or "")
            if nid in notes_by_id:
                notes_by_id[nid]["status"] = "retracted"
                notes_by_id[nid]["retract_reason"] = str(ev.get("reason") or "")
                notes_by_id[nid]["updated_at"] = ev_at
        elif etype == "promote":
            raw_ids = ev.get("note_ids")
            ids = list(raw_ids) if isinstance(raw_ids, list) else ([ev.get("note_id")] if ev.get("note_id") else [])
            target_path = str(ev.get("promoted_to_path") or "")
            for raw_id in ids:
                nid = str(raw_id)
                if nid in notes_by_id:
                    notes_by_id[nid]["status"] = "promoted"
                    notes_by_id[nid]["promoted_to_path"] = target_path
                    notes_by_id[nid]["updated_at"] = ev_at
        elif etype == "extend_ttl":
            nid = str(ev.get("note_id") or "")
            if nid in notes_by_id:
                if ev.get("ttl_days") is not None:
                    notes_by_id[nid]["ttl_days"] = int(ev["ttl_days"])
                if ev.get("expires_at"):
                    notes_by_id[nid]["expires_at"] = str(ev["expires_at"])
                if notes_by_id[nid]["status"] == "expired" and _parse_iso_utc(notes_by_id[nid]["expires_at"]) > now_dt:
                    notes_by_id[nid]["status"] = "active"
                notes_by_id[nid]["updated_at"] = ev_at

    for note in notes_by_id.values():
        if note["status"] == "active" and _parse_iso_utc(note["expires_at"]) <= now_dt:
            note["status"] = "expired"

    existing_ep_ids = [
        str(r["chunk_id"])
        for r in conn.execute("SELECT chunk_id FROM chunks WHERE authority = 'episodic'").fetchall()
    ]

    vec_items: list[tuple[str, str, str]] = []
    active_count = 0
    promoted_count = 0
    retracted_count = 0
    expired_count = 0

    with conn:
        deleted_ids = _delete_active_chunks(conn, existing_ep_ids)
        conn.execute("DELETE FROM episodic_notes")
        for note in notes_by_id.values():
            _insert_episodic_note_row(conn, note)
            status = note["status"]
            if status == "active":
                active_count += 1
                vec_items.append(_insert_episodic_chunk(conn, note))
            elif status == "promoted":
                promoted_count += 1
            elif status == "retracted":
                retracted_count += 1
            elif status == "expired":
                expired_count += 1
        sync_promoted_edges(conn)
        _store_episodic_fingerprint(kb_dir, conn)

    _delete_backend_vectors(deleted_ids, vector_backend)
    vec_upserted = _upsert_episodic_vectors(
        conn,
        vec_items,
        vector_backend=vector_backend,
        embedder=embedder,
    )

    return {
        "events_replayed": len(events),
        "notes_restored": len(notes_by_id),
        "active_notes": active_count,
        "promoted_notes": promoted_count,
        "retracted_notes": retracted_count,
        "expired_notes": expired_count,
        "vectors_upserted": vec_upserted,
    }
