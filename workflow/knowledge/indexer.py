"""Incremental single-repo and portfolio knowledge indexer (Python 3.10+ stdlib)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from workflow.config_loader import discover_workflow_root, load_project_config
from workflow.knowledge.chunkers import (
    INTERFACE_EXTENSIONS,
    ChunkRecord,
    chunk_asset_manifest,
    chunk_interface_file,
    chunk_markdown_file,
)
from workflow.knowledge.episodic import maybe_pull_and_replay, sync_promoted_edges
from workflow.knowledge.schema import kb_paths, open_kb_connection, resolve_kb_dir
from workflow.knowledge.vector_backend import (
    Embedder,
    NoopVectorBackend,
    SqliteBlobVectorBackend,
    VectorBackend,
)
from workflow.tools.validate_handoff import normalize_repo_path

_SQLITE_IN_BATCH_SIZE = 500


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_hidden_or_cache(rel_path: Path) -> bool:
    return any(part.startswith(".") or part == "__pycache__" for part in rel_path.parts)


def _check_contained(repo: Path, candidate: Path) -> tuple[Path | None, str | None]:
    """Verify ``candidate`` resolves inside ``repo``; return (resolved, error)."""
    try:
        resolved = candidate.resolve()
        resolved.relative_to(repo)
    except (ValueError, OSError) as exc:
        return None, f"Path escapes repository root ({candidate}): {exc}"
    if not resolved.exists():
        return None, f"Broken symlink or missing file ({candidate})"
    return resolved, None


def _discover_interface_files(
    repo: Path,
    cfg: dict[str, Any],
    errors: list[str],
) -> dict[str, Path]:
    km_cfg = cfg.get("knowledge_memory") or {}
    if not bool(km_cfg.get("index_interfaces", True)):
        return {}

    found: dict[str, Path] = {}

    def add_candidate(path: Path) -> None:
        resolved, err = _check_contained(repo, path)
        if err or resolved is None:
            errors.append(err or f"Invalid interface path: {path}")
            return
        if not resolved.is_file():
            return
        if resolved.suffix.lower() not in INTERFACE_EXTENSIONS:
            return
        rel = resolved.relative_to(repo)
        if _is_hidden_or_cache(rel):
            return
        rel_posix = rel.as_posix()
        found.setdefault(rel_posix, resolved)

    for raw_root in km_cfg.get("interface_roots") or []:
        norm_root, perr = normalize_repo_path(str(raw_root))
        if perr or not norm_root:
            continue
        root_path = repo / norm_root
        if root_path.is_symlink():
            _, err = _check_contained(repo, root_path)
            if err:
                errors.append(err)
                continue
        if root_path.is_file():
            add_candidate(root_path)
        elif root_path.is_dir():
            for p in sorted(root_path.rglob("*")):
                if p.is_symlink() or p.is_file():
                    if p.is_dir() and not p.is_symlink():
                        continue
                    add_candidate(p)

    mod_cfg = cfg.get("module_workflow") or {}
    if bool(mod_cfg.get("enabled", False)):
        for key in ("registry_path", "interfaces_changelog"):
            raw_p = str(mod_cfg.get(key) or "").strip()
            if not raw_p:
                continue
            norm_p, perr = normalize_repo_path(raw_p)
            if not perr and norm_p:
                cand = repo / norm_p
                if cand.exists() or cand.is_symlink():
                    add_candidate(cand)
        raw_glob = str(mod_cfg.get("manifests_glob") or "").strip()
        if raw_glob and ".." not in raw_glob and not raw_glob.startswith("/"):
            for cand in sorted(repo.glob(raw_glob)):
                if cand.is_file() or cand.is_symlink():
                    add_candidate(cand)

    return found


def _discover_markdown_files(
    repo: Path,
    cfg: dict[str, Any],
    interface_rels: set[str],
    errors: list[str],
) -> dict[str, tuple[Path, str]]:
    kb_cfg = cfg.get("knowledge_index") or {}
    scan_roots = list(kb_cfg.get("scan_roots") or [])
    found: dict[str, tuple[Path, str]] = {}

    for root_spec in scan_roots:
        if isinstance(root_spec, str):
            rel_root, tag = root_spec.strip(), root_spec.strip()
        elif isinstance(root_spec, dict):
            rel_root = str(root_spec.get("path", "")).strip()
            tag = str(root_spec.get("tag", rel_root)).strip()
        else:
            continue
        if not rel_root:
            continue
        norm_root, perr = normalize_repo_path(rel_root)
        if perr or not norm_root:
            continue
        root_dir = repo / norm_root
        if root_dir.is_symlink():
            _, err = _check_contained(repo, root_dir)
            if err:
                errors.append(err)
                continue
        if not root_dir.is_dir():
            continue
        for p in sorted(root_dir.rglob("*")):
            if p.is_dir() and not p.is_symlink():
                continue
            if p.suffix.lower() != ".md" and not p.is_symlink():
                continue
            resolved, err = _check_contained(repo, p)
            if err or resolved is None:
                if p.suffix.lower() == ".md" or p.is_symlink():
                    errors.append(err or f"Invalid markdown path: {p}")
                continue
            if not resolved.is_file() or resolved.suffix.lower() != ".md":
                continue
            rel = resolved.relative_to(repo)
            if _is_hidden_or_cache(rel):
                continue
            rel_posix = rel.as_posix()
            if rel_posix in interface_rels or rel_posix in found:
                continue
            found[rel_posix] = (resolved, tag)

    return found


def _delete_canonical_chunks(
    conn: sqlite3.Connection,
    chunk_ids: list[str],
    backend: VectorBackend,
    active_space_id: str | None,
) -> tuple[int, int]:
    """Delete canonical chunks (and FTS/vectors), never touching episodic rows."""
    if not chunk_ids:
        return 0, 0
    unique_ids = list(dict.fromkeys(chunk_ids))

    # Filter strictly to canonical chunk IDs for safety
    canonical_ids: list[str] = []
    for i in range(0, len(unique_ids), _SQLITE_IN_BATCH_SIZE):
        batch = unique_ids[i : i + _SQLITE_IN_BATCH_SIZE]
        ph = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"SELECT chunk_id FROM chunks WHERE authority = 'canonical' AND chunk_id IN ({ph})",
            batch,
        ).fetchall()
        canonical_ids.extend(str(r["chunk_id"]) for r in rows)

    if not canonical_ids:
        return 0, 0

    vec_deleted = 0
    if active_space_id:
        vec_deleted = backend.delete(active_space_id, canonical_ids)

    chunks_deleted = 0
    with conn:
        for i in range(0, len(canonical_ids), _SQLITE_IN_BATCH_SIZE):
            batch = canonical_ids[i : i + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            conn.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({ph})", batch)
            cur = conn.execute(
                f"DELETE FROM chunks WHERE authority = 'canonical' AND chunk_id IN ({ph})",
                batch,
            )
            if cur.rowcount > 0:
                chunks_deleted += cur.rowcount

    return chunks_deleted, vec_deleted


def _upsert_chunks(conn: sqlite3.Connection, chunks: list[ChunkRecord]) -> None:
    if not chunks:
        return
    chunk_rows = [
        (
            c.chunk_id,
            c.project_id,
            c.project_name,
            c.project_type,
            c.universe,
            c.authority,
            c.doc_type,
            c.kb_level,
            c.rel_path,
            c.heading_path,
            c.parent_chunk_id,
            c.module_id,
            c.feature_id,
            c.title,
            c.summary,
            c.body,
            c.embed_text,
            c.est_tokens,
            c.content_hash,
            c.modality,
            c.media_refs_json,
            c.metadata_json,
            c.engine,
            c.medium,
            c.asset_class,
            c.milestone_tier,
            c.asset_status,
            c.permanence_scope,
            c.permanence_ref,
            c.selected_lane,
            c.license,
            c.attribution_required,
            c.has_repo_files,
            c.updated_at,
        )
        for c in chunks
    ]
    conn.executemany(
        """
        INSERT INTO chunks (
            chunk_id, project_id, project_name, project_type, universe, authority,
            doc_type, kb_level, rel_path, heading_path, parent_chunk_id, module_id,
            feature_id, title, summary, body, embed_text, est_tokens, content_hash,
            modality, media_refs_json, metadata_json, engine, medium, asset_class,
            milestone_tier, asset_status, permanence_scope, permanence_ref,
            selected_lane, license, attribution_required, has_repo_files, updated_at
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        ON CONFLICT(chunk_id) DO UPDATE SET
            project_id = excluded.project_id,
            project_name = excluded.project_name,
            project_type = excluded.project_type,
            universe = excluded.universe,
            authority = excluded.authority,
            doc_type = excluded.doc_type,
            kb_level = excluded.kb_level,
            rel_path = excluded.rel_path,
            heading_path = excluded.heading_path,
            parent_chunk_id = excluded.parent_chunk_id,
            module_id = excluded.module_id,
            feature_id = excluded.feature_id,
            title = excluded.title,
            summary = excluded.summary,
            body = excluded.body,
            embed_text = excluded.embed_text,
            est_tokens = excluded.est_tokens,
            content_hash = excluded.content_hash,
            modality = excluded.modality,
            media_refs_json = excluded.media_refs_json,
            metadata_json = excluded.metadata_json,
            engine = excluded.engine,
            medium = excluded.medium,
            asset_class = excluded.asset_class,
            milestone_tier = excluded.milestone_tier,
            asset_status = excluded.asset_status,
            permanence_scope = excluded.permanence_scope,
            permanence_ref = excluded.permanence_ref,
            selected_lane = excluded.selected_lane,
            license = excluded.license,
            attribution_required = excluded.attribution_required,
            has_repo_files = excluded.has_repo_files,
            updated_at = excluded.updated_at
        """,
        chunk_rows,
    )

    changed_ids = [c.chunk_id for c in chunks]
    for i in range(0, len(changed_ids), _SQLITE_IN_BATCH_SIZE):
        batch = changed_ids[i : i + _SQLITE_IN_BATCH_SIZE]
        ph = ",".join("?" for _ in batch)
        conn.execute(f"DELETE FROM chunks_fts WHERE chunk_id IN ({ph})", batch)
        conn.execute(f"DELETE FROM chunk_tags WHERE chunk_id IN ({ph})", batch)
        conn.execute(f"DELETE FROM chunk_edges WHERE src_chunk_id IN ({ph})", batch)

    fts_rows = [
        (
            c.chunk_id,
            c.title,
            c.heading_path or "",
            c.summary,
            c.body,
            " ".join(t for t, _ in c.tags),
        )
        for c in chunks
    ]
    conn.executemany(
        "INSERT INTO chunks_fts (chunk_id, title, heading_path, summary, body, tags_text) VALUES (?, ?, ?, ?, ?, ?)",
        fts_rows,
    )

    tag_rows = [(c.chunk_id, tag, kind) for c in chunks for tag, kind in c.tags]
    if tag_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO chunk_tags (chunk_id, tag, tag_kind) VALUES (?, ?, ?)",
            tag_rows,
        )

    edge_rows = [(c.chunk_id, etype, dst_ref) for c in chunks for etype, dst_ref in c.edges]
    if edge_rows:
        conn.executemany(
            "INSERT OR IGNORE INTO chunk_edges (src_chunk_id, edge_type, dst_ref, dst_chunk_id) VALUES (?, ?, ?, NULL)",
            edge_rows,
        )


def _sync_file_chunks(
    conn: sqlite3.Connection,
    *,
    project_id: str,
    rel_posix: str,
    file_sha256: str,
    doc_type: str,
    mtime_ns: int,
    new_chunks: list[ChunkRecord],
    backend: VectorBackend,
    embedder: Embedder | None,
    full: bool,
) -> tuple[int, int, int, int]:
    """Diff and sync a single file's chunks + vectors. Returns (upserted, deleted, vec_upserted, vec_deleted)."""
    existing_rows = conn.execute(
        "SELECT chunk_id, content_hash FROM chunks WHERE project_id = ? AND rel_path = ? AND authority = 'canonical'",
        (project_id, rel_posix),
    ).fetchall()
    old_hashes = {str(r["chunk_id"]): str(r["content_hash"]) for r in existing_rows}

    new_ids = {c.chunk_id for c in new_chunks}
    removed_ids = [cid for cid in old_hashes if cid not in new_ids]
    changed_chunks = [c for c in new_chunks if old_hashes.get(c.chunk_id) != c.content_hash]

    space_id = embedder.space_id if embedder is not None else None
    vec_upserted = 0
    to_embed: list[ChunkRecord] = []
    vectors: list[list[float]] = []
    if embedder is not None and backend.backend_name != "none":
        to_embed = list(changed_chunks)
        if len(to_embed) < len(new_chunks):
            existing_vec_rows = conn.execute(
                "SELECT chunk_id, content_hash FROM chunk_vectors WHERE space_id = ?",
                (embedder.space_id,),
            ).fetchall()
            vec_hashes = {str(r["chunk_id"]): str(r["content_hash"]) for r in existing_vec_rows}
            changed_id_set = {c.chunk_id for c in to_embed}
            for c in new_chunks:
                if c.chunk_id not in changed_id_set and vec_hashes.get(c.chunk_id) != c.content_hash:
                    to_embed.append(c)

        if to_embed:
            vectors = embedder.embed_texts([c.embed_text for c in to_embed])
            if len(vectors) != len(to_embed):
                raise ValueError(
                    f"Embedder returned {len(vectors)} vector(s) for {len(to_embed)} chunk(s)"
                )

    chunks_deleted, vec_deleted = _delete_canonical_chunks(conn, removed_ids, backend, space_id)

    if changed_chunks:
        with conn:
            _upsert_chunks(conn, changed_chunks)

    if to_embed and embedder is not None:
        records = [(c.chunk_id, c.content_hash, vec) for c, vec in zip(to_embed, vectors)]
        vec_upserted = backend.upsert(embedder.space_id, records)

    now_iso = _utc_now_iso()
    with conn:
        conn.execute(
            """
            INSERT INTO indexed_files (project_id, rel_path, file_sha256, doc_type, mtime_ns, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, rel_path) DO UPDATE SET
                file_sha256 = excluded.file_sha256,
                doc_type = excluded.doc_type,
                mtime_ns = excluded.mtime_ns,
                indexed_at = excluded.indexed_at
            """,
            (project_id, rel_posix, file_sha256, doc_type, mtime_ns, now_iso),
        )

    return len(changed_chunks), chunks_deleted, vec_upserted, vec_deleted


def _resolve_chunk_edges(conn: sqlite3.Connection) -> int:
    """Resolve ``chunk_edges.dst_chunk_id`` deterministically where target chunks exist."""
    with conn:
        conn.execute(
            """
            UPDATE chunk_edges
            SET dst_chunk_id = NULL
            WHERE dst_chunk_id IS NOT NULL
              AND dst_chunk_id NOT IN (SELECT chunk_id FROM chunks)
            """
        )

    unresolved = conn.execute(
        """
        SELECT e.src_chunk_id, e.edge_type, e.dst_ref, c.project_id
        FROM chunk_edges e
        JOIN chunks c ON c.chunk_id = e.src_chunk_id
        WHERE e.dst_chunk_id IS NULL
        """
    ).fetchall()

    updates: list[tuple[str, str, str, str]] = []
    for row in unresolved:
        src_id = str(row["src_chunk_id"])
        etype = str(row["edge_type"])
        dst_ref = str(row["dst_ref"])
        proj_id = str(row["project_id"])
        resolved_id: str | None = None

        direct = conn.execute("SELECT chunk_id FROM chunks WHERE chunk_id = ?", (dst_ref,)).fetchone()
        if direct is not None:
            resolved_id = str(direct["chunk_id"])
        elif etype in ("LINKS_TO", "SUPERSEDES", "DEPENDS_ON"):
            ref_path, _, ref_frag = dst_ref.partition("#")
            if ref_frag:
                for ns in ("md", "iface"):
                    cand_id = f"{proj_id}:{ns}:{ref_path}#{ref_frag}"
                    hit = conn.execute("SELECT chunk_id FROM chunks WHERE chunk_id = ?", (cand_id,)).fetchone()
                    if hit is not None:
                        resolved_id = str(hit["chunk_id"])
                        break
            if resolved_id is None:
                hit = conn.execute(
                    """
                    SELECT chunk_id FROM chunks
                    WHERE project_id = ? AND rel_path = ? AND authority = 'canonical'
                    ORDER BY length(chunk_id) ASC, chunk_id ASC
                    LIMIT 1
                    """,
                    (proj_id, ref_path),
                ).fetchone()
                if hit is not None:
                    resolved_id = str(hit["chunk_id"])

        if resolved_id is None and etype in ("USED_BY_FEATURE", "DEPENDS_ON"):
            hit = conn.execute(
                """
                SELECT chunk_id FROM chunks
                WHERE project_id = ? AND doc_type = 'spec' AND feature_id = ? AND authority = 'canonical'
                ORDER BY length(chunk_id) ASC, chunk_id ASC
                LIMIT 1
                """,
                (proj_id, dst_ref),
            ).fetchone()
            if hit is not None:
                resolved_id = str(hit["chunk_id"])

        if resolved_id is not None:
            updates.append((resolved_id, src_id, etype, dst_ref))

    if updates:
        with conn:
            conn.executemany(
                """
                UPDATE chunk_edges
                SET dst_chunk_id = ?
                WHERE src_chunk_id = ? AND edge_type = ? AND dst_ref = ?
                """,
                updates,
            )
    with conn:
        sync_promoted_edges(conn)
    return len(updates)


def _resolve_repo_kb_dir(
    repo: Path,
    cfg: dict[str, Any],
    kb_dir: Path | None,
    workflow_root: Path | None,
) -> Path:
    if kb_dir is not None:
        return Path(kb_dir).expanduser().resolve()
    wf_meta = (cfg.get("_meta") or {}).get("workflow_root")
    wf_arg = Path(wf_meta) if wf_meta else workflow_root
    return resolve_kb_dir(repo_root=repo, workflow_root=wf_arg)


def _index_single_repo_with_conn(
    conn: sqlite3.Connection,
    repo: Path,
    cfg: dict[str, Any],
    *,
    full: bool,
    vector_backend: VectorBackend,
    embedder: Embedder | None,
) -> dict[str, Any]:
    project_id = str(cfg.get("project_id") or repo.name.lower())
    km_cfg = cfg.get("knowledge_memory") or {}
    warnings: list[str] = []
    errors: list[str] = []

    if not bool(km_cfg.get("enabled", True)):
        return {
            "skipped": True,
            "reason": "knowledge_memory.enabled is false",
            "project_id": project_id,
            "repo_root": str(repo),
            "files_indexed": 0,
            "files_skipped": 0,
            "files_deleted": 0,
            "chunks_upserted": 0,
            "chunks_deleted": 0,
            "vectors_upserted": 0,
            "vectors_deleted": 0,
            "errors": [],
            "warnings": [],
        }

    if km_cfg.get("vector_backend") == "lancedb":
        warnings.append(
            "knowledge_memory.vector_backend is 'lancedb' (not installed in v1; using fallback backend)"
        )
    raw_modalities = km_cfg.get("modalities")
    if raw_modalities is not None and not isinstance(raw_modalities, list):
        raise ValueError(
            f"knowledge_memory.modalities must be a list, got {type(raw_modalities).__name__}"
        )
    extra_modalities = [m for m in (raw_modalities or []) if m != "text"]
    if extra_modalities:
        warnings.append(
            f"knowledge_memory.modalities includes {extra_modalities}; v1 runtime indexes 'text' only"
        )

    active_embedder = embedder if (embedder is not None and vector_backend.backend_name != "none") else None
    if active_embedder is not None:
        vector_backend.ensure_space(
            active_embedder.space_id,
            active_embedder.modality,
            active_embedder.model_id,
            active_embedder.dims,
        )

    existing_files = {
        str(r["rel_path"]): str(r["file_sha256"])
        for r in conn.execute(
            "SELECT rel_path, file_sha256 FROM indexed_files WHERE project_id = ?",
            (project_id,),
        ).fetchall()
    }

    seen_files: set[str] = set()
    files_indexed = 0
    files_skipped = 0
    files_deleted = 0
    chunks_upserted = 0
    chunks_deleted = 0
    vectors_upserted = 0
    vectors_deleted = 0

    interface_files = _discover_interface_files(repo, cfg, errors)
    markdown_files = _discover_markdown_files(repo, cfg, set(interface_files.keys()), errors)

    # 1. Markdown files
    for rel_posix, (fpath, scan_tag) in sorted(markdown_files.items()):
        seen_files.add(rel_posix)
        try:
            raw_bytes = fpath.read_bytes()
            file_sha = _sha256_bytes(raw_bytes)
            mtime_ns = fpath.stat().st_mtime_ns
        except OSError as exc:
            errors.append(f"{rel_posix}: failed to read file: {exc}")
            continue

        if not full and existing_files.get(rel_posix) == file_sha:
            files_skipped += 1
            continue

        try:
            new_chunks = chunk_markdown_file(repo, fpath, cfg, scan_tag=scan_tag)
        except Exception as exc:
            errors.append(f"{rel_posix}: markdown chunker error: {exc}")
            continue

        doc_type = new_chunks[0].doc_type if new_chunks else "workflow_doc"
        up, dl, vup, vdl = _sync_file_chunks(
            conn,
            project_id=project_id,
            rel_posix=rel_posix,
            file_sha256=file_sha,
            doc_type=doc_type,
            mtime_ns=mtime_ns,
            new_chunks=new_chunks,
            backend=vector_backend,
            embedder=active_embedder,
            full=full,
        )
        files_indexed += 1
        chunks_upserted += up
        chunks_deleted += dl
        vectors_upserted += vup
        vectors_deleted += vdl

    # 2. Interface contract files
    for rel_posix, fpath in sorted(interface_files.items()):
        seen_files.add(rel_posix)
        try:
            raw_bytes = fpath.read_bytes()
            file_sha = _sha256_bytes(raw_bytes)
            mtime_ns = fpath.stat().st_mtime_ns
        except OSError as exc:
            errors.append(f"{rel_posix}: failed to read interface file: {exc}")
            continue

        if not full and existing_files.get(rel_posix) == file_sha:
            files_skipped += 1
            continue

        try:
            new_chunks = chunk_interface_file(repo, fpath, cfg)
        except Exception as exc:
            errors.append(f"{rel_posix}: interface chunker error: {exc}")
            continue

        up, dl, vup, vdl = _sync_file_chunks(
            conn,
            project_id=project_id,
            rel_posix=rel_posix,
            file_sha256=file_sha,
            doc_type="interface_contract",
            mtime_ns=mtime_ns,
            new_chunks=new_chunks,
            backend=vector_backend,
            embedder=active_embedder,
            full=full,
        )
        files_indexed += 1
        chunks_upserted += up
        chunks_deleted += dl
        vectors_upserted += vup
        vectors_deleted += vdl

    # 3. Asset manifest & asset profile
    asset_cfg = cfg.get("asset_profile") or {}
    manifest_rel_raw = str(asset_cfg.get("manifest_path") or "docs/art/asset-manifest.yaml")
    norm_manifest_rel, manifest_path_err = normalize_repo_path(manifest_rel_raw)
    manifest_candidate = (repo / norm_manifest_rel) if norm_manifest_rel and not manifest_path_err else None
    has_manifest = manifest_candidate is not None and (manifest_candidate.exists() or manifest_candidate.is_symlink())

    if manifest_path_err:
        errors.append(f"asset_profile.manifest_path invalid: {manifest_path_err}")
    elif has_manifest and manifest_candidate is not None and norm_manifest_rel is not None:
        resolved_m, m_err = _check_contained(repo, manifest_candidate)
        if m_err or resolved_m is None:
            errors.append(m_err or f"Invalid asset manifest path: {norm_manifest_rel}")
        else:
            seen_files.add(norm_manifest_rel)
            hash_parts = [
                resolved_m.read_bytes(),
                json.dumps(asset_cfg, sort_keys=True).encode("utf-8"),
            ]
            art_bible_rel = asset_cfg.get("art_bible_path")
            if isinstance(art_bible_rel, str) and art_bible_rel.strip():
                norm_ab, ab_err = normalize_repo_path(art_bible_rel)
                if not ab_err and norm_ab:
                    ab_res, _ = _check_contained(repo, repo / norm_ab)
                    if ab_res and ab_res.is_file():
                        hash_parts.append(ab_res.read_bytes())
            composite_sha = _sha256_bytes(b"\x00".join(hash_parts))

            asset_chunks, asset_errs = chunk_asset_manifest(repo, cfg)
            if asset_errs:
                errors.extend(asset_errs)
            elif not full and existing_files.get(norm_manifest_rel) == composite_sha:
                files_skipped += 1
            else:
                up, dl, vup, vdl = _sync_file_chunks(
                    conn,
                    project_id=project_id,
                    rel_posix=norm_manifest_rel,
                    file_sha256=composite_sha,
                    doc_type="game_asset",
                    mtime_ns=resolved_m.stat().st_mtime_ns,
                    new_chunks=asset_chunks,
                    backend=vector_backend,
                    embedder=active_embedder,
                    full=full,
                )
                files_indexed += 1
                chunks_upserted += up
                chunks_deleted += dl
                vectors_upserted += vup
                vectors_deleted += vdl
    else:
        # Optional game_asset_profile synthesized from project.yaml without manifest
        asset_chunks, asset_errs = chunk_asset_manifest(repo, cfg)
        if asset_errs:
            errors.extend(asset_errs)
        elif asset_chunks:
            profile_rel = asset_chunks[0].rel_path or "workflow/project.yaml"
            seen_files.add(profile_rel)
            profile_sha = _sha256_bytes(json.dumps(asset_cfg, sort_keys=True).encode("utf-8"))
            if not full and existing_files.get(profile_rel) == profile_sha:
                files_skipped += 1
            else:
                mtime_ns = (
                    (repo / profile_rel).stat().st_mtime_ns
                    if (repo / profile_rel).is_file()
                    else 0
                )
                up, dl, vup, vdl = _sync_file_chunks(
                    conn,
                    project_id=project_id,
                    rel_posix=profile_rel,
                    file_sha256=profile_sha,
                    doc_type="game_asset_profile",
                    mtime_ns=mtime_ns,
                    new_chunks=asset_chunks,
                    backend=vector_backend,
                    embedder=active_embedder,
                    full=full,
                )
                files_indexed += 1
                chunks_upserted += up
                chunks_deleted += dl
                vectors_upserted += vup
                vectors_deleted += vdl

    # 4. Tombstone deleted files (never touching authority='episodic')
    deleted_rels = [rel for rel in existing_files if rel not in seen_files]
    space_id = active_embedder.space_id if active_embedder is not None else None
    for del_rel in deleted_rels:
        del_rows = conn.execute(
            "SELECT chunk_id FROM chunks WHERE project_id = ? AND rel_path = ? AND authority = 'canonical'",
            (project_id, del_rel),
        ).fetchall()
        del_cids = [str(r["chunk_id"]) for r in del_rows]
        dl, vdl = _delete_canonical_chunks(conn, del_cids, vector_backend, space_id)
        with conn:
            conn.execute(
                "DELETE FROM indexed_files WHERE project_id = ? AND rel_path = ?",
                (project_id, del_rel),
            )
        files_deleted += 1
        chunks_deleted += dl
        vectors_deleted += vdl

    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO kb_meta(key, value) VALUES ('last_sync_at', ?)",
            (_utc_now_iso(),),
        )

    return {
        "skipped": False,
        "project_id": project_id,
        "repo_root": str(repo),
        "files_indexed": files_indexed,
        "files_skipped": files_skipped,
        "files_deleted": files_deleted,
        "chunks_upserted": chunks_upserted,
        "chunks_deleted": chunks_deleted,
        "vectors_upserted": vectors_upserted,
        "vectors_deleted": vectors_deleted,
        "errors": errors,
        "warnings": warnings,
    }


def index_repo(
    repo_root: Path,
    *,
    kb_dir: Path | None = None,
    workflow_root: Path | None = None,
    config: dict[str, Any] | None = None,
    full: bool = False,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Incrementally index a single repository into the hybrid SQLite knowledge store."""
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo, workflow_root=workflow_root)
    km_cfg = cfg.get("knowledge_memory") or {}
    if not isinstance(km_cfg, dict):
        raise ValueError(f"knowledge_memory must be a mapping, got {type(km_cfg).__name__}")
    if not bool(km_cfg.get("enabled", True)):
        return {
            "skipped": True,
            "reason": "knowledge_memory.enabled is false",
            "project_id": str(cfg.get("project_id") or repo.name.lower()),
            "repo_root": str(repo),
            "files_indexed": 0,
            "files_skipped": 0,
            "files_deleted": 0,
            "chunks_upserted": 0,
            "chunks_deleted": 0,
            "vectors_upserted": 0,
            "vectors_deleted": 0,
            "errors": [],
            "warnings": [],
        }

    resolved_kb_dir = _resolve_repo_kb_dir(repo, cfg, kb_dir, workflow_root)
    db_path = kb_paths(resolved_kb_dir)["db_path"]
    owns_conn = conn is None
    active_conn = open_kb_connection(db_path) if conn is None else conn
    try:
        if vector_backend is not None:
            backend = vector_backend
        elif embedder is not None and km_cfg.get("vector_backend") == "sqlite_blob":
            backend = SqliteBlobVectorBackend(active_conn)
        else:
            backend = NoopVectorBackend()

        maybe_pull_and_replay(
            resolved_kb_dir,
            active_conn,
            force=full,
            vector_backend=backend,
            embedder=embedder,
        )

        report = _index_single_repo_with_conn(
            active_conn,
            repo,
            cfg,
            full=full,
            vector_backend=backend,
            embedder=embedder,
        )
        _resolve_chunk_edges(active_conn)
        report["kb_dir"] = str(resolved_kb_dir)
        report["db_path"] = str(db_path)
        return report
    finally:
        if owns_conn:
            active_conn.close()


def _discover_workspace_repos(ws: Path) -> list[Path]:
    repos: list[Path] = []
    seen: set[Path] = set()

    def add_repo(p: Path) -> None:
        rp = p.resolve()
        if rp not in seen and rp.is_dir():
            seen.add(rp)
            repos.append(rp)

    for group in ("GameSeeds", "Apps"):
        group_dir = ws / group
        if group_dir.is_dir():
            for child in sorted(group_dir.iterdir()):
                if child.is_dir() and not child.name.startswith("."):
                    add_repo(child)

    for standalone in ("CoreEngine", "AgentWorkflowAdaptations"):
        cand = ws / standalone
        if cand.is_dir():
            add_repo(cand)

    return repos


def index_workspace(
    workspace_root: Path,
    *,
    kb_dir: Path | None = None,
    workflow_root: Path | None = None,
    full: bool = False,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Incrementally index all portfolio repositories under ``workspace_root``."""
    ws = workspace_root.resolve()
    wf_root = discover_workflow_root(ws, explicit=workflow_root)
    resolved_kb_dir = (
        Path(kb_dir).expanduser().resolve()
        if kb_dir is not None
        else resolve_kb_dir(workspace_root=ws, workflow_root=wf_root)
    )
    db_path = kb_paths(resolved_kb_dir)["db_path"]

    repos = _discover_workspace_repos(ws)
    repo_reports: list[dict[str, Any]] = []
    all_errors: list[dict[str, str]] = []
    all_warnings: list[str] = []

    owns_conn = conn is None
    active_conn = open_kb_connection(db_path) if conn is None else conn
    try:
        backend: VectorBackend = vector_backend if vector_backend is not None else NoopVectorBackend()
        maybe_pull_and_replay(
            resolved_kb_dir,
            active_conn,
            force=full,
            vector_backend=backend,
            embedder=embedder,
        )
        for repo in repos:
            try:
                cfg = load_project_config(repo, workflow_root=wf_root)
                rep = _index_single_repo_with_conn(
                    active_conn,
                    repo,
                    cfg,
                    full=full,
                    vector_backend=backend,
                    embedder=embedder,
                )
            except Exception as exc:
                err_msg = f"Failed indexing {repo.name}: {exc}"
                rep = {
                    "skipped": False,
                    "project_id": repo.name.lower(),
                    "repo_root": str(repo),
                    "files_indexed": 0,
                    "files_skipped": 0,
                    "files_deleted": 0,
                    "chunks_upserted": 0,
                    "chunks_deleted": 0,
                    "vectors_upserted": 0,
                    "vectors_deleted": 0,
                    "errors": [err_msg],
                    "warnings": [],
                }
            repo_reports.append(rep)
            for err in rep.get("errors") or []:
                all_errors.append({"project_id": str(rep["project_id"]), "error": str(err)})
            all_warnings.extend(str(w) for w in (rep.get("warnings") or []))

        _resolve_chunk_edges(active_conn)
    finally:
        if owns_conn:
            active_conn.close()

    return {
        "workspace_root": str(ws),
        "kb_dir": str(resolved_kb_dir),
        "db_path": str(db_path),
        "repos_scanned": len(repos),
        "repos_indexed": sum(1 for r in repo_reports if not r.get("skipped")),
        "repos_skipped": sum(1 for r in repo_reports if r.get("skipped")),
        "files_indexed": sum(int(r.get("files_indexed", 0)) for r in repo_reports),
        "files_skipped": sum(int(r.get("files_skipped", 0)) for r in repo_reports),
        "files_deleted": sum(int(r.get("files_deleted", 0)) for r in repo_reports),
        "chunks_upserted": sum(int(r.get("chunks_upserted", 0)) for r in repo_reports),
        "chunks_deleted": sum(int(r.get("chunks_deleted", 0)) for r in repo_reports),
        "vectors_upserted": sum(int(r.get("vectors_upserted", 0)) for r in repo_reports),
        "vectors_deleted": sum(int(r.get("vectors_deleted", 0)) for r in repo_reports),
        "errors": all_errors,
        "warnings": all_warnings,
        "repos": repo_reports,
    }
