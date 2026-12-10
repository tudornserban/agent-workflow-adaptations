"""Hybrid episodic-to-Git promotion queue, policy-gated drafting, and verification."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from workflow.knowledge.episodic import (
    _append_episodic_events,
    _delete_active_chunks,
    _delete_backend_vectors,
    _format_iso_utc,
    _maybe_auto_push,
    _parse_iso_utc,
    _row_to_note_dict,
    _store_episodic_fingerprint,
    _utc_now,
    ensure_episodic_replayed,
    maybe_pull_and_replay,
    sync_promoted_edges,
)
from workflow.knowledge.policy import ScopeContext, compile_scope_sql
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.sync import is_sync_active, list_episodic_log_paths
from workflow.knowledge.vector_backend import VectorBackend
from workflow.tools.validate_handoff import _matches_prefix_ci, normalize_repo_path

PROMOTE_MARK_ALLOWED_ROLES: frozenset[str] = frozenset(
    {
        "coordinator",
        "designer",
        "planner",
        "asset-planner",
        "infra",
        "workflow-architect",
    }
)
_VALID_WRITE_MODES = frozenset({"append", "new_version"})
_VERSION_STEM_RE = re.compile(r"^(?P<base>.+)-v(?P<major>\d+)\.(?P<minor>\d+)$")
_SQLITE_IN_BATCH_SIZE = 500


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")
    return slug or "note"


def _compute_priority_score(row: sqlite3.Row | dict[str, Any], now_dt: datetime) -> float:
    promo = bool(row["promotion_candidate"])
    kind = str(row["kind"])
    reuse_count = int(row["reuse_count"])
    expires_dt = _parse_iso_utc(str(row["expires_at"]))
    days_to_expiry = (expires_dt - now_dt).total_seconds() / 86400.0
    score = (
        (3.0 if promo else 0.0)
        + (2.5 if kind == "failure_postmortem" else 0.0)
        + (1.0 * reuse_count)
        + (1.5 if days_to_expiry <= 7.0 else 0.0)
    )
    return round(score, 4)


def _recommend_target(
    row: sqlite3.Row | dict[str, Any],
    *,
    specs_dir: str = "specs",
) -> tuple[str | None, list[str], str | None]:
    raw_target = str(row["suggested_target"] or "").strip()
    kind = str(row["kind"])
    title = str(row["title"])
    feature_id = row["feature_id"]
    created_at = str(row["created_at"])
    date_ymd = created_at[:10] if len(created_at) >= 10 else _format_iso_utc(_utc_now())[:10]
    slug = _slugify(title)[:48]

    tags_raw = row["tags_json"] if "tags_json" in row.keys() else "[]"
    try:
        tags = [str(t).lower() for t in (json.loads(tags_raw or "[]") if isinstance(tags_raw, str) else tags_raw)]
    except (TypeError, json.JSONDecodeError):
        tags = []

    target_key = raw_target.lower()
    if not target_key:
        if kind == "decision_candidate":
            target_key = "adr"
        elif kind == "asset_note":
            target_key = "asset_manifest"
        elif kind == "failure_postmortem":
            target_key = "runbook"
        elif feature_id:
            target_key = "spec"
        else:
            target_key = "runbook"

    if target_key == "adr":
        return f"docs/adr/{date_ymd}-{slug}.md", ["planner", "workflow-architect"], None
    if target_key == "strategic":
        return f"docs/strategic/topics/{slug}.md", ["designer"], None
    if target_key == "spec":
        fid = str(feature_id).strip() if feature_id else slug
        return f"{specs_dir}/{fid}/notes.md", ["planner", "coordinator"], None
    if target_key == "asset_manifest":
        return (
            "docs/art/asset-manifest.yaml",
            ["asset-planner"],
            "Draft YAML candidate via promote_draft(..., apply=False) and integrate manually; run check-project",
        )
    if target_key == "runbook":
        subdir = "ci" if "ci" in tags else "qa"
        return f"docs/{subdir}/{slug}.md", ["infra", "workflow-architect"], None
    if target_key == "personal_memory":
        return None, [], "Use personal memory MCP memory_propose(...)"

    norm, err = normalize_repo_path(raw_target)
    if not err and norm:
        return norm, ["coordinator", "planner"], None
    fid = str(feature_id).strip() if feature_id else slug
    return f"{specs_dir}/{fid}/notes.md", ["planner", "coordinator"], None


def _resolve_contained_target(repo_root: Path, raw_relative: str) -> tuple[str, Path]:
    norm_rel, err = normalize_repo_path(raw_relative)
    if err or not norm_rel:
        raise ValueError(f"Invalid repo-relative target path {raw_relative!r}: {err}")

    repo = repo_root.resolve()
    cur = repo
    for part in Path(norm_rel).parts:
        cur = cur / part
        if cur.is_symlink() or cur.exists():
            try:
                cur.resolve().relative_to(repo)
            except (ValueError, OSError) as exc:
                raise ValueError(f"Target path {raw_relative!r} escapes repo_root via symlink: {exc}") from exc

    target_abs = repo / norm_rel
    try:
        target_abs.resolve().relative_to(repo)
    except (ValueError, OSError) as exc:
        raise ValueError(f"Target path {raw_relative!r} escapes repo_root: {exc}") from exc

    return norm_rel, target_abs


def _enforce_promote_write_policy(
    agent_role: str,
    norm_rel: str,
    config: dict[str, Any],
) -> None:
    roles = config.get("roles") or {}
    if not isinstance(roles, dict) or agent_role not in roles:
        raise ValueError(f"Unknown role {agent_role!r} in workflow config")

    protected = list(config.get("protected_write_prefixes") or [".env", ".env.local"])
    for pref in protected:
        if _matches_prefix_ci(norm_rel, pref):
            raise PermissionError(f"Target path {norm_rel!r} touches protected write prefix {pref!r}")

    role_cfg = roles[agent_role] or {}
    for pref in list(role_cfg.get("forbidden_write") or []):
        if _matches_prefix_ci(norm_rel, pref):
            raise PermissionError(
                f"Target path {norm_rel!r} violates role {agent_role!r} forbidden_write {pref!r}"
            )

    role_can_write = list(role_cfg.get("can_write") or [])
    if "*" not in role_can_write:
        if not role_can_write or not any(_matches_prefix_ci(norm_rel, allow) for allow in role_can_write):
            raise PermissionError(
                f"Role {agent_role!r} is not permitted to write to {norm_rel!r} "
                f"(allowed can_write={role_can_write})"
            )


def _format_markdown_section(notes: list[dict[str, Any]], *, generated_at: str) -> str:
    lines: list[str] = [f"## Promoted Episodic Notes ({generated_at})", ""]
    for note in notes:
        lines.append(f"### {note['title']} (`{note['note_id']}`)")
        meta_bits = [
            f"kind: `{note['kind']}`",
            f"author: `{note['author_role']}`",
            f"reuse_count: `{note['reuse_count']}`",
            f"created_at: `{note['created_at']}`",
        ]
        if note.get("feature_id"):
            meta_bits.append(f"feature_id: `{note['feature_id']}`")
        if note.get("module_id"):
            meta_bits.append(f"module_id: `{note['module_id']}`")
        lines.append("- " + " | ".join(meta_bits))
        if note.get("tags"):
            lines.append("- tags: " + ", ".join(f"`{t}`" for t in note["tags"]))
        lines.append("")
        lines.append(note["body"])
        if note.get("evidence"):
            lines.append("")
            lines.append(f"> Evidence: {note['evidence']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _format_yaml_snippet(notes: list[dict[str, Any]], *, target_relative: str) -> str:
    lines: list[str] = [
        f"# Draft-only YAML candidate snippet for {target_relative}",
        "# Integrate manually into the schema-validated manifest and run `check-project`.",
        "candidates:",
    ]
    for note in notes:
        slug = _slugify(note["title"])[:40]
        lines.append(f"  - id: \"{note['project_id']}:asset:{slug}\"")
        lines.append(f"    source_note_id: {json.dumps(note['note_id'])}")
        lines.append(f"    title: {json.dumps(note['title'])}")
        lines.append(f"    kind: {json.dumps(note['kind'])}")
        if note.get("feature_id"):
            lines.append(f"    feature_id: {json.dumps(note['feature_id'])}")
        lines.append(f"    notes: {json.dumps(note['body'])}")
        if note.get("evidence"):
            lines.append(f"    evidence: {json.dumps(note['evidence'])}")
        if note.get("tags"):
            lines.append(f"    tags: {json.dumps(note['tags'])}")
    return "\n".join(lines) + "\n"


def _next_version_path(repo_root: Path, norm_rel: str) -> tuple[str, Path]:
    rel_path = Path(norm_rel)
    stem = rel_path.stem
    suffix = rel_path.suffix or ".md"
    match = _VERSION_STEM_RE.match(stem)
    if match:
        base = match.group("base")
        major = int(match.group("major"))
        minor = int(match.group("minor")) + 1
    else:
        base = stem
        major = 1
        minor = 1

    repo = repo_root.resolve()
    while True:
        cand_name = f"{base}-v{major}.{minor}{suffix}"
        cand_rel = (rel_path.parent / cand_name).as_posix() if str(rel_path.parent) != "." else cand_name
        _, cand_abs = _resolve_contained_target(repo, cand_rel)
        if not cand_abs.exists() and not cand_abs.is_symlink():
            return cand_rel, cand_abs
        minor += 1


def _with_supersedes_frontmatter(existing_text: str, original_rel: str) -> str:
    if existing_text.startswith("---\n"):
        end_idx = existing_text.find("\n---\n", 4)
        if end_idx != -1:
            fm_body = existing_text[4:end_idx]
            rest = existing_text[end_idx + 5 :]
            fm_lines = [ln for ln in fm_body.splitlines() if not ln.lstrip().startswith("supersedes:")]
            fm_lines.append(f'supersedes: "{original_rel}"')
            return "---\n" + "\n".join(fm_lines) + "\n---\n" + rest
    return f'---\nsupersedes: "{original_rel}"\n---\n\n' + existing_text


def build_feature_promotion_summary(
    kb_dir: Path,
    project_id: str,
    feature_id: str,
    *,
    specs_dir: str = "specs",
    require_candidate_or_postmortem: bool = False,
) -> dict[str, Any] | None:
    """Return a non-blocking promotion summary for active feature episodic notes, or ``None``."""
    paths = kb_paths(kb_dir)
    if not paths["db_path"].is_file() and not list_episodic_log_paths(kb_dir):
        return None

    clean_project_id = str(project_id or "").strip()
    clean_feature_id = str(feature_id or "").strip()
    if not clean_project_id or not clean_feature_id:
        return None

    now_dt = _utc_now()
    conn = open_kb_connection(paths["db_path"])
    try:
        ensure_episodic_replayed(kb_dir, conn, now_utc=now_dt)
        rows = conn.execute(
            """
            SELECT * FROM episodic_notes
            WHERE project_id = ? AND feature_id = ? AND status = 'active'
            ORDER BY created_at ASC, note_id ASC
            """,
            (clean_project_id, clean_feature_id),
        ).fetchall()
    finally:
        conn.close()

    active_rows = [r for r in rows if _parse_iso_utc(str(r["expires_at"])) > now_dt]
    if not active_rows:
        return None

    if require_candidate_or_postmortem and not any(
        bool(r["promotion_candidate"]) or str(r["kind"]) == "failure_postmortem"
        for r in active_rows
    ):
        return None

    scored: list[tuple[float, sqlite3.Row]] = [
        (_compute_priority_score(r, now_dt), r) for r in active_rows
    ]
    scored.sort(key=lambda item: (-item[0], str(item[1]["created_at"]), str(item[1]["note_id"])))

    candidates: list[dict[str, Any]] = []
    for score, row in scored[:10]:
        rec_path, rec_roles, advisory = _recommend_target(row, specs_dir=specs_dir)
        candidates.append(
            {
                "note_id": str(row["note_id"]),
                "kind": str(row["kind"]),
                "title": str(row["title"]),
                "reuse_count": int(row["reuse_count"]),
                "promotion_candidate": bool(row["promotion_candidate"]),
                "suggested_target": str(row["suggested_target"] or ""),
                "recommended_target_relative": rec_path,
                "recommended_roles": rec_roles,
                "advisory_action": advisory,
                "priority_score": score,
            }
        )

    return {
        "project_id": clean_project_id,
        "feature_id": clean_feature_id,
        "count": len(active_rows),
        "candidates": candidates,
        "recommended_command": (
            f"python3 -m workflow.cli kb promote list "
            f"--project-id {clean_project_id} --feature-id {clean_feature_id}"
        ),
    }


def promote_queue(
    kb_dir: Path,
    scope: ScopeContext,
    *,
    project_id: str | None = None,
    feature_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """List scored active unpromoted episodic notes filtered strictly by ``scope``."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")

    paths = kb_paths(kb_dir)
    if not paths["db_path"].is_file() and not list_episodic_log_paths(kb_dir) and not is_sync_active(kb_dir):
        return {"total_active": 0, "items": [], "truncated": False}

    if (
        not scope.include_episodic
        or ("*" not in scope.allowed_doc_types and "episodic_note" not in scope.allowed_doc_types)
        or ("*" not in scope.allowed_kb_levels and "episodic" not in scope.allowed_kb_levels)
    ):
        return {"total_active": 0, "items": [], "truncated": False}

    now_dt = _utc_now()
    allow_cross = scope.cross_project_read == "portfolio"
    scope_sql, params = compile_scope_sql(
        scope,
        allow_cross_project_episodic=allow_cross,
        table_alias="c",
    )

    where_clauses = ["e.status = 'active'", f"({scope_sql})"]
    if project_id is not None and str(project_id).strip():
        where_clauses.append("e.project_id = :filter_project_id")
        params["filter_project_id"] = str(project_id).strip()
    if feature_id is not None and str(feature_id).strip():
        where_clauses.append("e.feature_id = :filter_feature_id")
        params["filter_feature_id"] = str(feature_id).strip()

    sql = (
        "SELECT e.* FROM episodic_notes e "
        "JOIN chunks c ON c.chunk_id = e.note_id "
        f"WHERE {' AND '.join(where_clauses)}"
    )

    conn = open_kb_connection(paths["db_path"])
    try:
        maybe_pull_and_replay(kb_dir, conn, now_utc=now_dt)
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    active_rows = [r for r in rows if _parse_iso_utc(str(r["expires_at"])) > now_dt]
    scored: list[tuple[float, sqlite3.Row]] = [
        (_compute_priority_score(r, now_dt), r) for r in active_rows
    ]
    scored.sort(key=lambda item: (-item[0], str(item[1]["created_at"]), str(item[1]["note_id"])))

    items: list[dict[str, Any]] = []
    for score, row in scored[:limit]:
        note_dict = _row_to_note_dict(row)
        rec_path, rec_roles, advisory = _recommend_target(row)
        days_left = (_parse_iso_utc(str(row["expires_at"])) - now_dt).total_seconds() / 86400.0
        items.append(
            {
                **note_dict,
                "priority_score": score,
                "days_to_expiry": round(days_left, 2),
                "recommended_target_relative": rec_path,
                "recommended_roles": rec_roles,
                "advisory_action": advisory,
            }
        )

    return {
        "total_active": len(active_rows),
        "items": items,
        "truncated": len(active_rows) > limit,
    }


def promote_draft(
    kb_dir: Path,
    *,
    agent_role: str,
    repo_root: Path,
    note_ids: list[str],
    target_relative: str,
    config: dict[str, Any],
    apply: bool = False,
    write_mode: str = "append",
) -> dict[str, Any]:
    """Synthesize (and optionally write) a promotion draft under strict role & YAML guards."""
    if write_mode not in _VALID_WRITE_MODES:
        raise ValueError(f"Invalid write_mode {write_mode!r}; expected one of {sorted(_VALID_WRITE_MODES)}")

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in note_ids:
        nid = str(raw_id).strip()
        if nid and nid not in seen:
            seen.add(nid)
            ordered_ids.append(nid)
    if not ordered_ids:
        raise ValueError("note_ids must contain at least one episodic note ID")

    norm_rel, target_abs = _resolve_contained_target(repo_root, target_relative)
    _enforce_promote_write_policy(agent_role, norm_rel, config)

    paths = kb_paths(kb_dir)
    conn = open_kb_connection(paths["db_path"])
    try:
        maybe_pull_and_replay(kb_dir, conn)
        notes_by_id: dict[str, dict[str, Any]] = {}
        for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
            batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            rows = conn.execute(
                f"SELECT * FROM episodic_notes WHERE note_id IN ({ph})",
                batch,
            ).fetchall()
            for r in rows:
                notes_by_id[str(r["note_id"])] = _row_to_note_dict(r)
        if any(nid not in notes_by_id for nid in ordered_ids) and is_sync_active(kb_dir):
            maybe_pull_and_replay(kb_dir, conn, force=True)
            for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
                batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
                ph = ",".join("?" for _ in batch)
                rows = conn.execute(
                    f"SELECT * FROM episodic_notes WHERE note_id IN ({ph})",
                    batch,
                ).fetchall()
                for r in rows:
                    notes_by_id[str(r["note_id"])] = _row_to_note_dict(r)
    finally:
        conn.close()

    missing = [nid for nid in ordered_ids if nid not in notes_by_id]
    if missing:
        raise ValueError(f"Episodic note(s) not found: {missing}")

    notes = [notes_by_id[nid] for nid in ordered_ids]
    for n in notes:
        if n["status"] == "retracted":
            raise ValueError(f"Cannot draft promotion for retracted note {n['note_id']!r}")

    if norm_rel.lower().endswith((".yaml", ".yml")):
        guidance = "draft-only for YAML manifests; integrate snippet manually and run check-project"
        if apply:
            raise ValueError(f"Cannot apply promotion directly to {norm_rel!r}: {guidance}")
        snippet = _format_yaml_snippet(notes, target_relative=norm_rel)
        return {
            "applied": False,
            "draft_only": True,
            "write_mode": write_mode,
            "target_relative": norm_rel,
            "effective_target_relative": norm_rel,
            "content": snippet,
            "section": snippet,
            "note_ids": ordered_ids,
            "guidance": guidance,
        }

    now_iso = _format_iso_utc(_utc_now())
    section = _format_markdown_section(notes, generated_at=now_iso)
    effective_rel = norm_rel
    write_abs = target_abs

    if target_abs.exists() and target_abs.is_dir():
        raise ValueError(f"Target path {norm_rel!r} is an existing directory, expected a file path")

    if not target_abs.exists():
        title_line = notes[0]["title"] if len(notes) == 1 else f"Promoted Notes ({len(notes)})"
        full_content = f"# {title_line}\n\n{section}"
    elif write_mode == "append":
        existing = target_abs.read_text(encoding="utf-8")
        sep = "" if not existing else ("\n" if existing.endswith("\n") else "\n\n")
        full_content = f"{existing}{sep}{section}"
    else:
        existing = target_abs.read_text(encoding="utf-8")
        effective_rel, write_abs = _next_version_path(repo_root, norm_rel)
        with_fm = _with_supersedes_frontmatter(existing, norm_rel)
        sep = "" if not with_fm else ("\n" if with_fm.endswith("\n") else "\n\n")
        full_content = f"{with_fm}{sep}{section}"

    if apply:
        write_abs.parent.mkdir(parents=True, exist_ok=True)
        write_abs.write_text(full_content, encoding="utf-8")

    return {
        "applied": bool(apply),
        "draft_only": False,
        "write_mode": write_mode,
        "target_relative": norm_rel,
        "effective_target_relative": effective_rel,
        "content": full_content,
        "section": section,
        "note_ids": ordered_ids,
    }


def promote_mark(
    kb_dir: Path,
    *,
    agent_role: str,
    repo_root: Path,
    note_ids: list[str],
    promoted_to_relative: str,
    vector_backend: VectorBackend | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Verify target exists on disk, mark episodic notes promoted, purge active chunks, and record edge."""
    clean_role = str(agent_role).strip()
    if clean_role not in PROMOTE_MARK_ALLOWED_ROLES:
        raise PermissionError(
            f"Role {clean_role!r} is not permitted to mark promotions; "
            f"allowed roles: {sorted(PROMOTE_MARK_ALLOWED_ROLES)}"
        )

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in note_ids:
        nid = str(raw_id).strip()
        if nid and nid not in seen:
            seen.add(nid)
            ordered_ids.append(nid)
    if not ordered_ids:
        raise ValueError("note_ids must contain at least one episodic note ID")

    norm_rel, target_abs = _resolve_contained_target(repo_root, promoted_to_relative)
    if not target_abs.is_file():
        raise FileNotFoundError(
            f"Cannot mark promoted: target file {norm_rel!r} does not exist on disk at {target_abs}"
        )

    paths = kb_paths(kb_dir)
    owns_conn = conn is None
    active_conn = open_kb_connection(paths["db_path"]) if conn is None else conn
    try:
        maybe_pull_and_replay(kb_dir, active_conn, vector_backend=vector_backend)
        rows_by_id: dict[str, sqlite3.Row] = {}
        for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
            batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            rows = active_conn.execute(
                f"SELECT * FROM episodic_notes WHERE note_id IN ({ph})",
                batch,
            ).fetchall()
            for r in rows:
                rows_by_id[str(r["note_id"])] = r
        if any(nid not in rows_by_id for nid in ordered_ids) and is_sync_active(kb_dir):
            maybe_pull_and_replay(kb_dir, active_conn, force=True, vector_backend=vector_backend)
            for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
                batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
                ph = ",".join("?" for _ in batch)
                rows = active_conn.execute(
                    f"SELECT * FROM episodic_notes WHERE note_id IN ({ph})",
                    batch,
                ).fetchall()
                for r in rows:
                    rows_by_id[str(r["note_id"])] = r

        missing = [nid for nid in ordered_ids if nid not in rows_by_id]
        if missing:
            raise ValueError(f"Episodic note(s) not found: {missing}")

        for nid in ordered_ids:
            if str(rows_by_id[nid]["status"]) == "retracted":
                raise ValueError(f"Cannot mark retracted episodic note {nid!r} as promoted")

        now_iso = _format_iso_utc(_utc_now())
        _append_episodic_events(
            kb_dir,
            [
                {
                    "event": "promote",
                    "note_id": nid,
                    "agent_role": clean_role,
                    "promoted_to_path": norm_rel,
                    "at": now_iso,
                }
                for nid in ordered_ids
            ],
        )

        with active_conn:
            deleted_ids = _delete_active_chunks(active_conn, ordered_ids)
            active_conn.executemany(
                """
                UPDATE episodic_notes
                SET status = 'promoted', promoted_to_path = ?, updated_at = ?
                WHERE note_id = ?
                """,
                [(norm_rel, now_iso, nid) for nid in ordered_ids],
            )
            edges_inserted = sync_promoted_edges(active_conn)
            _store_episodic_fingerprint(kb_dir, active_conn)
        _delete_backend_vectors(deleted_ids, vector_backend)

        out: dict[str, Any] = {
            "promoted_count": len(ordered_ids),
            "note_ids": ordered_ids,
            "promoted_to_relative": norm_rel,
            "edges_recorded": edges_inserted,
            "updated_at": now_iso,
        }
    finally:
        if owns_conn:
            active_conn.close()

    sync_res = _maybe_auto_push(kb_dir, message=f"kb: promote {len(ordered_ids)} note(s) to {norm_rel}")
    if sync_res is not None:
        out["sync"] = sync_res
    return out
