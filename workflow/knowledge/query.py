"""Progressive hybrid retrieval, FTS5 sanitization, and cross-game asset queries."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Callable

from workflow.knowledge.policy import ScopeContext, compile_scope_sql
from workflow.knowledge.vector_backend import Embedder, NoopVectorBackend, VectorBackend

_SQLITE_IN_BATCH_SIZE = 500
_RRF_K = 60
_DEFAULT_W_FTS = 0.55
_DEFAULT_W_VEC = 0.45
_AUTHORITY_MULTIPLIER: dict[str, float] = {
    "canonical": 1.0,
    "episodic": 0.85,
}
_EPISODIC_BADGE = "[EPISODIC — unverified]"
_ADAPTATION_WARNING = "game-specific adaptation of shared universe canon; verify style/rig fit"
_FTS5_KEYWORDS = frozenset({"AND", "OR", "NOT", "NEAR"})
_VALID_MODES = frozenset({"hybrid", "lexical", "fts", "vector"})
_VALID_REUSE_DIRECTIONS = frozenset({"auto", "inbound", "outbound"})
_INBOUND_SOURCE_STATUSES = frozenset({"missing", "tier0_placeholder", "candidate_found"})
_OUTBOUND_SOURCE_STATUSES = frozenset({"ready", "in_production"})

_STRING_FILTER_COLUMNS: dict[str, str] = {
    "doc_type": "doc_type",
    "kb_level": "kb_level",
    "project_id": "project_id",
    "universe": "universe",
    "module_id": "module_id",
    "feature_id": "feature_id",
    "authority": "authority",
    "engine": "engine",
    "medium": "medium",
    "asset_class": "asset_class",
    "milestone_tier": "milestone_tier",
    "asset_status": "asset_status",
    "status": "asset_status",
    "permanence_scope": "permanence_scope",
    "permanence_ref": "permanence_ref",
    "selected_lane": "selected_lane",
    "license": "license",
}


def _tokenize_fts_terms(raw_query: str) -> list[str]:
    """Extract safely quoted FTS5 terms from an arbitrary user query string."""
    if not isinstance(raw_query, str):
        return []
    cleaned = raw_query.replace("\x00", " ").replace('"', " ").strip()
    if not cleaned:
        return []

    terms: list[str] = []
    for tok in cleaned.split():
        if not any(ch.isalnum() for ch in tok):
            continue
        if tok.upper() in _FTS5_KEYWORDS or not tok.isalnum():
            terms.append(f'"{tok}"')
        else:
            terms.append(tok)
    return terms


def sanitize_fts_query(raw_query: str) -> str:
    """Convert an arbitrary query string into a syntax-safe SQLite FTS5 MATCH expression."""
    return " ".join(_tokenize_fts_terms(raw_query))


def _normalize_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        cleaned = value.strip()
        return [cleaned] if cleaned else []
    if isinstance(value, (list, tuple, set)):
        out: list[str] = []
        seen: set[str] = set()
        for item in value:
            cleaned = str(item).strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                out.append(cleaned)
        return out
    cleaned = str(value).strip()
    return [cleaned] if cleaned else []


def _compile_filters_sql(
    filters: dict[str, Any] | None,
    *,
    table_alias: str = "c",
) -> tuple[str, dict[str, Any]]:
    """Compile explicit metadata and asset filters into parameterized SQL clauses."""
    if not filters:
        return "1 = 1", {}

    clauses: list[str] = []
    params: dict[str, Any] = {}
    bind_idx = 0

    for key, col in _STRING_FILTER_COLUMNS.items():
        if key not in filters or filters[key] is None:
            continue
        raw_val = filters[key]
        if isinstance(raw_val, (list, tuple, set)):
            vals = _normalize_str_list(raw_val)
            if not vals:
                clauses.append("1 = 0")
            else:
                binds: list[str] = []
                for v in vals:
                    bname = f"flt_{bind_idx}"
                    bind_idx += 1
                    binds.append(f":{bname}")
                    params[bname] = v
                clauses.append(f"{table_alias}.{col} IN ({', '.join(binds)})")
        else:
            val_str = str(raw_val).strip()
            if val_str:
                bname = f"flt_{bind_idx}"
                bind_idx += 1
                clauses.append(f"{table_alias}.{col} = :{bname}")
                params[bname] = val_str

    for bool_key in ("has_repo_files", "attribution_required"):
        if bool_key in filters and filters[bool_key] is not None:
            bname = f"flt_{bind_idx}"
            bind_idx += 1
            clauses.append(f"{table_alias}.{bool_key} = :{bname}")
            params[bname] = 1 if bool(filters[bool_key]) else 0

    for tag_key, tag_kind in (("tags", None), ("style_tags", "style")):
        if tag_key not in filters or filters[tag_key] is None:
            continue
        tag_vals = _normalize_str_list(filters[tag_key])
        for tval in tag_vals:
            bname = f"flt_{bind_idx}"
            bind_idx += 1
            params[bname] = tval
            if tag_kind is None:
                clauses.append(
                    f"EXISTS (SELECT 1 FROM chunk_tags ct WHERE ct.chunk_id = {table_alias}.chunk_id AND ct.tag = :{bname})"
                )
            else:
                clauses.append(
                    f"EXISTS (SELECT 1 FROM chunk_tags ct WHERE ct.chunk_id = {table_alias}.chunk_id "
                    f"AND ct.tag_kind = '{tag_kind}' AND ct.tag = :{bname})"
                )

    where_sql = " AND ".join(clauses) if clauses else "1 = 1"
    return where_sql, params


def _select_candidates(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    *,
    filters: dict[str, Any] | None = None,
    extra_where: str = "",
    extra_params: dict[str, Any] | None = None,
    allow_cross_project_episodic: bool = False,
) -> dict[str, sqlite3.Row]:
    scope_sql, scope_params = compile_scope_sql(
        scope,
        allow_cross_project_episodic=allow_cross_project_episodic,
        table_alias="c",
    )
    filter_sql, filter_params = _compile_filters_sql(filters, table_alias="c")

    parts = [scope_sql, filter_sql]
    if extra_where:
        parts.append(extra_where)
    where_sql = " AND ".join(f"({p})" for p in parts if p)

    params: dict[str, Any] = {}
    params.update(scope_params)
    params.update(filter_params)
    if extra_params:
        params.update(extra_params)

    rows = conn.execute(
        f"SELECT c.* FROM chunks c WHERE {where_sql} ORDER BY c.chunk_id ASC",
        params,
    ).fetchall()
    return {str(r["chunk_id"]): r for r in rows}


def _fts_search_candidates(
    conn: sqlite3.Connection,
    candidate_ids: set[str],
    candidate_authority: dict[str, str],
    raw_query: str,
    top_k: int,
) -> tuple[list[tuple[str, float]], str]:
    terms = _tokenize_fts_terms(raw_query)
    if not terms or not candidate_ids or top_k <= 0:
        return [], ""

    def run_match(fts_expr: str) -> list[tuple[str, float]]:
        rows = conn.execute(
            "SELECT chunk_id, bm25(chunks_fts, 0.0, 2.0, 1.2, 1.5, 1.0, 1.5) AS bm25_score "
            "FROM chunks_fts WHERE chunks_fts MATCH ?",
            (fts_expr,),
        ).fetchall()
        matched: list[tuple[str, float]] = [
            (str(r["chunk_id"]), float(r["bm25_score"]))
            for r in rows
            if str(r["chunk_id"]) in candidate_ids
        ]
        matched.sort(
            key=lambda item: (
                round(item[1], 9),
                0 if candidate_authority.get(item[0]) == "canonical" else 1,
                item[0],
            )
        )
        return matched[:top_k]

    strict_expr = " ".join(terms)
    hits = run_match(strict_expr)
    if hits or len(terms) < 2:
        return hits, strict_expr

    or_expr = " OR ".join(terms)
    return run_match(or_expr), or_expr


def _load_tags_and_edge_counts(
    conn: sqlite3.Connection,
    chunk_ids: list[str],
) -> tuple[dict[str, list[str]], dict[str, list[str]], dict[str, int]]:
    tags_by_id: dict[str, list[str]] = {cid: [] for cid in chunk_ids}
    style_tags_by_id: dict[str, list[str]] = {cid: [] for cid in chunk_ids}
    edge_counts: dict[str, int] = {cid: 0 for cid in chunk_ids}
    if not chunk_ids:
        return tags_by_id, style_tags_by_id, edge_counts

    for idx in range(0, len(chunk_ids), _SQLITE_IN_BATCH_SIZE):
        batch = chunk_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
        ph = ",".join("?" for _ in batch)

        tag_rows = conn.execute(
            f"SELECT chunk_id, tag, tag_kind FROM chunk_tags WHERE chunk_id IN ({ph}) ORDER BY tag ASC",
            batch,
        ).fetchall()
        for tr in tag_rows:
            cid = str(tr["chunk_id"])
            tag = str(tr["tag"])
            kind = str(tr["tag_kind"])
            if kind == "style":
                if tag not in style_tags_by_id[cid]:
                    style_tags_by_id[cid].append(tag)
            elif tag not in tags_by_id[cid]:
                tags_by_id[cid].append(tag)

        edge_rows = conn.execute(
            f"SELECT src_chunk_id, COUNT(*) AS cnt FROM chunk_edges WHERE src_chunk_id IN ({ph}) GROUP BY src_chunk_id",
            batch,
        ).fetchall()
        for er in edge_rows:
            edge_counts[str(er["src_chunk_id"])] = int(er["cnt"])

    return tags_by_id, style_tags_by_id, edge_counts


def _build_compact_cards(
    conn: sqlite3.Connection,
    scored_rows: list[tuple[sqlite3.Row, float]],
    *,
    extra_fields_fn: Callable[[sqlite3.Row], dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if not scored_rows:
        return []
    ordered_ids = [str(row["chunk_id"]) for row, _ in scored_rows]
    tags_by_id, style_tags_by_id, edge_counts = _load_tags_and_edge_counts(conn, ordered_ids)

    cards: list[dict[str, Any]] = []
    for row, score in scored_rows:
        cid = str(row["chunk_id"])
        authority = str(row["authority"])
        badge = _EPISODIC_BADGE if authority == "episodic" else ""
        card: dict[str, Any] = {
            "chunk_id": cid,
            "authority": authority,
            "badge": badge,
            "doc_type": str(row["doc_type"]),
            "kb_level": str(row["kb_level"]),
            "project_id": str(row["project_id"]),
            "universe": row["universe"],
            "module_id": row["module_id"],
            "feature_id": row["feature_id"],
            "rel_path": row["rel_path"],
            "heading_path": row["heading_path"],
            "title": str(row["title"]),
            "summary": str(row["summary"]),
            "est_tokens": int(row["est_tokens"]),
            "score": round(float(score), 6),
            "tags": tags_by_id.get(cid, []),
            "edge_count": edge_counts.get(cid, 0),
        }
        if str(row["doc_type"]) == "game_asset":
            attr_req = row["attribution_required"]
            card.update(
                {
                    "engine": row["engine"],
                    "medium": row["medium"],
                    "asset_class": row["asset_class"],
                    "milestone_tier": row["milestone_tier"],
                    "asset_status": row["asset_status"],
                    "permanence_scope": row["permanence_scope"],
                    "permanence_ref": row["permanence_ref"],
                    "selected_lane": row["selected_lane"],
                    "license": row["license"],
                    "attribution_required": (None if attr_req is None else bool(attr_req)),
                    "has_repo_files": bool(row["has_repo_files"]),
                    "style_tags": style_tags_by_id.get(cid, []),
                }
            )
        if extra_fields_fn is not None:
            card.update(extra_fields_fn(row))
        cards.append(card)
    return cards


def _hybrid_score_candidates(
    conn: sqlite3.Connection,
    candidates: dict[str, sqlite3.Row],
    query: str,
    *,
    limit: int,
    mode: str = "hybrid",
    space_id: str = "text_default",
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
    w_fts: float = _DEFAULT_W_FTS,
    w_vec: float = _DEFAULT_W_VEC,
    rrf_k: int = _RRF_K,
    boost_fn: Callable[[sqlite3.Row], float] | None = None,
    include_unmatched: bool = False,
) -> tuple[list[tuple[sqlite3.Row, float]], str]:
    if mode not in _VALID_MODES:
        raise ValueError(f"Unsupported query mode {mode!r}; expected one of {sorted(_VALID_MODES)}")
    if limit <= 0 or not candidates:
        return [], sanitize_fts_query(query)

    candidate_ids = set(candidates.keys())
    candidate_authority = {cid: str(row["authority"]) for cid, row in candidates.items()}
    top_k = max(limit * 4, 40)
    query_stripped = query.strip() if isinstance(query, str) else ""

    fts_hits: list[tuple[str, float]] = []
    effective_fts_query = ""
    if mode in ("hybrid", "lexical", "fts") and query_stripped:
        fts_hits, effective_fts_query = _fts_search_candidates(
            conn, candidate_ids, candidate_authority, query_stripped, top_k
        )

    vec_hits: list[tuple[str, float]] = []
    backend = vector_backend if vector_backend is not None else NoopVectorBackend()
    if mode in ("hybrid", "vector") and query_stripped and embedder is not None and backend.backend_name != "none":
        q_vecs = embedder.embed_texts([query_stripped])
        if q_vecs and q_vecs[0]:
            raw_vec = backend.search_filtered(space_id, q_vecs[0], candidate_ids, top_k)
            vec_hits = sorted(
                raw_vec,
                key=lambda item: (
                    round(-float(item[1]), 9),
                    0 if candidate_authority.get(item[0]) == "canonical" else 1,
                    item[0],
                ),
            )

    fts_ranks = {cid: rank for rank, (cid, _) in enumerate(fts_hits, start=1)}
    vec_ranks = {cid: rank for rank, (cid, _) in enumerate(vec_hits, start=1)}
    matched_ids = set(fts_ranks.keys()) | set(vec_ranks.keys())

    target_ids = candidate_ids if include_unmatched else matched_ids
    scored: list[tuple[sqlite3.Row, float]] = []
    for cid in target_ids:
        row = candidates[cid]
        auth = str(row["authority"])
        mult = _AUTHORITY_MULTIPLIER.get(auth, 1.0)
        rrf = (
            (w_fts / (rrf_k + fts_ranks[cid]) if cid in fts_ranks else 0.0)
            + (w_vec / (rrf_k + vec_ranks[cid]) if cid in vec_ranks else 0.0)
        )
        score = mult * rrf + (boost_fn(row) if boost_fn is not None else 0.0)
        scored.append((row, score))

    scored.sort(
        key=lambda item: (
            -item[1],
            0 if str(item[0]["authority"]) == "canonical" else 1,
            str(item[0]["chunk_id"]),
        )
    )
    return scored[:limit], effective_fts_query


def kb_toc(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    *,
    project_id: str | None = None,
) -> dict[str, Any]:
    """Stage 1 retrieval: compact structural map of accessible projects, counts, and L0/L1 pointers."""
    scope_sql, params = compile_scope_sql(scope, table_alias="c")
    where_parts = [scope_sql]
    if project_id is not None and project_id.strip():
        where_parts.append("c.project_id = :toc_project_id")
        params["toc_project_id"] = project_id.strip()
    where_sql = " AND ".join(f"({p})" for p in where_parts)

    agg_rows = conn.execute(
        f"""
        SELECT c.project_id, c.project_name, c.project_type, c.universe, c.doc_type,
               c.authority, COUNT(*) AS cnt
        FROM chunks c
        WHERE {where_sql}
        GROUP BY c.project_id, c.project_name, c.project_type, c.universe, c.doc_type, c.authority
        ORDER BY c.project_id ASC, c.doc_type ASC
        """,
        params,
    ).fetchall()

    projects_map: dict[str, dict[str, Any]] = {}
    doc_type_counts: dict[str, int] = {}
    episodic_by_project: dict[str, int] = {}
    total_chunks = 0
    total_episodic = 0

    for row in agg_rows:
        pid = str(row["project_id"])
        dt = str(row["doc_type"])
        auth = str(row["authority"])
        cnt = int(row["cnt"])

        total_chunks += cnt
        doc_type_counts[dt] = doc_type_counts.get(dt, 0) + cnt
        proj = projects_map.setdefault(
            pid,
            {
                "project_id": pid,
                "project_name": str(row["project_name"]),
                "project_type": str(row["project_type"]),
                "universe": row["universe"],
                "total_chunks": 0,
                "doc_types": {},
                "episodic_count": 0,
            },
        )
        proj["total_chunks"] += cnt
        proj["doc_types"][dt] = proj["doc_types"].get(dt, 0) + cnt
        if auth == "episodic":
            proj["episodic_count"] += cnt
            episodic_by_project[pid] = episodic_by_project.get(pid, 0) + cnt
            total_episodic += cnt

    l0_l1_rows = conn.execute(
        f"""
        SELECT c.chunk_id, c.project_id, c.kb_level, c.doc_type, c.rel_path,
               c.title, c.summary, c.est_tokens
        FROM chunks c
        WHERE ({where_sql}) AND c.kb_level IN ('L0', 'L1')
        ORDER BY c.project_id ASC, c.kb_level ASC, c.rel_path ASC, c.chunk_id ASC
        LIMIT 50
        """,
        params,
    ).fetchall()

    l0_l1_docs = [
        {
            "chunk_id": str(r["chunk_id"]),
            "project_id": str(r["project_id"]),
            "kb_level": str(r["kb_level"]),
            "doc_type": str(r["doc_type"]),
            "rel_path": r["rel_path"],
            "title": str(r["title"]),
            "summary": str(r["summary"]),
            "est_tokens": int(r["est_tokens"]),
        }
        for r in l0_l1_rows
    ]

    return {
        "projects": list(projects_map.values()),
        "doc_type_counts": doc_type_counts,
        "l0_l1_docs": l0_l1_docs,
        "episodic_counts": {
            "total": total_episodic,
            "by_project": episodic_by_project,
        },
        "total_chunks": total_chunks,
        "scope": {
            "role": scope.role,
            "project_id": scope.project_id,
            "cross_project_read": scope.cross_project_read,
            "token_bound": scope.token_bound,
        },
    }


def kb_query(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    query: str,
    *,
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    mode: str = "hybrid",
    space_id: str = "text_default",
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Stage 2 retrieval: scoped SQL pre-filter + FTS5 + VectorBackend + RRF compact cards."""
    clean_filters = dict(filters) if filters else {}
    allow_cross_ep = bool(clean_filters.pop("allow_cross_project_episodic", False))

    candidates = _select_candidates(
        conn,
        scope,
        filters=clean_filters,
        allow_cross_project_episodic=allow_cross_ep,
    )
    query_text = query if isinstance(query, str) else ""
    if not query_text.strip():
        if clean_filters and limit > 0:
            ordered = sorted(
                candidates.values(),
                key=lambda r: (
                    0 if str(r["authority"]) == "canonical" else 1,
                    str(r["chunk_id"]),
                ),
            )[:limit]
            scored_rows = [(r, _AUTHORITY_MULTIPLIER.get(str(r["authority"]), 1.0)) for r in ordered]
        else:
            scored_rows = []
        return {
            "query": query_text,
            "fts_query": "",
            "mode": mode,
            "space_id": space_id,
            "total_candidates": len(candidates),
            "results": _build_compact_cards(conn, scored_rows),
        }

    scored_rows, effective_fts_query = _hybrid_score_candidates(
        conn,
        candidates,
        query_text,
        limit=limit,
        mode=mode,
        space_id=space_id,
        vector_backend=vector_backend,
        embedder=embedder,
    )
    return {
        "query": query_text,
        "fts_query": effective_fts_query,
        "mode": mode,
        "space_id": space_id,
        "total_candidates": len(candidates),
        "results": _build_compact_cards(conn, scored_rows),
    }


def _safe_json_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _truncate_body_for_budget(body: str, budget_tokens: int) -> str:
    max_chars = max(40, budget_tokens * 4)
    marker = "\n...[truncated]"
    if len(body) <= max_chars:
        return body
    keep = max(16, max_chars - len(marker))
    return body[:keep].rstrip() + marker


def _parse_neighbor_modes(include_neighbors: str) -> set[str]:
    if not include_neighbors:
        return set()
    tokens = {part.strip().lower() for part in include_neighbors.split(",") if part.strip()}
    if "both" in tokens:
        return {"parent", "edges_1hop"}
    return tokens & {"parent", "edges_1hop"}


def kb_fetch(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    chunk_ids: list[str],
    *,
    token_budget: int | None = None,
    include_neighbors: str = "",
    on_episodic_fetch: Callable[[list[str]], None] | None = None,
) -> dict[str, Any]:
    """Stage 3 retrieval: IDOR-verified full chunk fetch with token budget and neighbor context."""
    if token_budget is not None:
        if isinstance(token_budget, bool) or not isinstance(token_budget, int) or token_budget <= 0:
            raise ValueError("token_budget must be a positive integer")
        effective_budget = min(int(token_budget), int(scope.max_fetch_tokens))
    else:
        effective_budget = int(scope.max_fetch_tokens)

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in chunk_ids:
        cid = str(raw_id).strip()
        if cid and cid not in seen:
            seen.add(cid)
            ordered_ids.append(cid)

    if not ordered_ids:
        return {
            "chunks": [],
            "denied_ids": [],
            "omitted_ids": [],
            "neighbors": [],
            "token_budget": effective_budget,
            "tokens_used": 0,
            "episodic_ids_fetched": [],
        }

    scope_sql, scope_params = compile_scope_sql(scope, table_alias="c")
    authorized_rows: dict[str, sqlite3.Row] = {}
    for idx in range(0, len(ordered_ids), _SQLITE_IN_BATCH_SIZE):
        batch = ordered_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
        ph_binds: list[str] = []
        batch_params = dict(scope_params)
        for j, cid in enumerate(batch):
            bname = f"fetch_id_{j}"
            ph_binds.append(f":{bname}")
            batch_params[bname] = cid
        rows = conn.execute(
            f"SELECT c.* FROM chunks c WHERE ({scope_sql}) AND c.chunk_id IN ({', '.join(ph_binds)})",
            batch_params,
        ).fetchall()
        for r in rows:
            authorized_rows[str(r["chunk_id"])] = r

    denied_ids = [cid for cid in ordered_ids if cid not in authorized_rows]
    allowed_ordered = [cid for cid in ordered_ids if cid in authorized_rows]

    packed_rows: list[sqlite3.Row] = []
    truncated_flags: dict[str, bool] = {}
    omitted_ids: list[str] = []
    tokens_used = 0

    for idx, cid in enumerate(allowed_ordered):
        row = authorized_rows[cid]
        chunk_tokens = max(1, int(row["est_tokens"]))
        if not packed_rows:
            packed_rows.append(row)
            if chunk_tokens > effective_budget:
                truncated_flags[cid] = True
                tokens_used = effective_budget
            else:
                truncated_flags[cid] = False
                tokens_used += chunk_tokens
        else:
            if tokens_used + chunk_tokens > effective_budget:
                omitted_ids.extend(allowed_ordered[idx:])
                break
            packed_rows.append(row)
            truncated_flags[cid] = False
            tokens_used += chunk_tokens

    packed_ids = [str(r["chunk_id"]) for r in packed_rows]
    tags_by_id, style_tags_by_id, _ = _load_tags_and_edge_counts(conn, packed_ids)

    edges_by_id: dict[str, list[dict[str, Any]]] = {cid: [] for cid in packed_ids}
    if packed_ids:
        for idx in range(0, len(packed_ids), _SQLITE_IN_BATCH_SIZE):
            batch = packed_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            edge_rows = conn.execute(
                f"""
                SELECT src_chunk_id, edge_type, dst_ref, dst_chunk_id
                FROM chunk_edges
                WHERE src_chunk_id IN ({ph})
                ORDER BY src_chunk_id ASC, edge_type ASC, dst_ref ASC
                """,
                batch,
            ).fetchall()
            for er in edge_rows:
                edges_by_id[str(er["src_chunk_id"])].append(
                    {
                        "edge_type": str(er["edge_type"]),
                        "dst_ref": str(er["dst_ref"]),
                        "dst_chunk_id": er["dst_chunk_id"],
                    }
                )

    neighbor_modes = _parse_neighbor_modes(include_neighbors)
    parents_by_id: dict[str, dict[str, Any]] = {}
    if "parent" in neighbor_modes:
        parent_ids = list(
            dict.fromkeys(
                str(r["parent_chunk_id"]) for r in packed_rows if r["parent_chunk_id"]
            )
        )
        if parent_ids:
            for idx in range(0, len(parent_ids), _SQLITE_IN_BATCH_SIZE):
                batch = parent_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
                ph_binds = []
                p_params = dict(scope_params)
                for j, pid in enumerate(batch):
                    bname = f"parent_id_{j}"
                    ph_binds.append(f":{bname}")
                    p_params[bname] = pid
                p_rows = conn.execute(
                    f"""
                    SELECT c.chunk_id, c.heading_path, c.title, c.summary, c.rel_path, c.est_tokens
                    FROM chunks c
                    WHERE ({scope_sql}) AND c.chunk_id IN ({', '.join(ph_binds)})
                    """,
                    p_params,
                ).fetchall()
                for pr in p_rows:
                    parents_by_id[str(pr["chunk_id"])] = {
                        "chunk_id": str(pr["chunk_id"]),
                        "heading_path": pr["heading_path"],
                        "title": str(pr["title"]),
                        "summary": str(pr["summary"]),
                        "rel_path": pr["rel_path"],
                        "est_tokens": int(pr["est_tokens"]),
                    }

    remaining_budget = max(0, effective_budget - tokens_used)
    all_neighbors: list[dict[str, Any]] = []
    seen_neighbor_ids: set[str] = set()
    chunk_neighbors_map: dict[str, list[dict[str, Any]]] = {cid: [] for cid in packed_ids}

    if "edges_1hop" in neighbor_modes and packed_ids:
        for cid in packed_ids:
            if remaining_budget <= 0:
                break
            n_params = dict(scope_params)
            n_params["src_cid"] = cid
            n_rows = conn.execute(
                f"""
                SELECT e.edge_type, c.*
                FROM chunk_edges e
                JOIN chunks c ON c.chunk_id = e.dst_chunk_id
                WHERE e.src_chunk_id = :src_cid
                  AND e.dst_chunk_id IS NOT NULL
                  AND e.dst_chunk_id != :src_cid
                  AND ({scope_sql})
                ORDER BY e.edge_type ASC, c.chunk_id ASC
                LIMIT 5
                """,
                n_params,
            ).fetchall()
            if not n_rows:
                continue
            cand_cards = _build_compact_cards(conn, [(nr, 1.0) for nr in n_rows])
            for nr, card in zip(n_rows, cand_cards):
                card_cost = max(15, min(60, len(card["summary"]) // 4 + 25))
                if card_cost > remaining_budget:
                    break
                card["edge_type"] = str(nr["edge_type"])
                remaining_budget -= card_cost
                chunk_neighbors_map[cid].append(card)
                if card["chunk_id"] not in seen_neighbor_ids:
                    seen_neighbor_ids.add(card["chunk_id"])
                    all_neighbors.append(card)

    chunks_out: list[dict[str, Any]] = []
    episodic_ids_fetched: list[str] = []

    for row in packed_rows:
        cid = str(row["chunk_id"])
        authority = str(row["authority"])
        is_truncated = truncated_flags[cid]
        body_text = str(row["body"])
        if is_truncated:
            body_text = _truncate_body_for_budget(body_text, effective_budget)

        item: dict[str, Any] = {
            "chunk_id": cid,
            "project_id": str(row["project_id"]),
            "project_name": str(row["project_name"]),
            "project_type": str(row["project_type"]),
            "universe": row["universe"],
            "authority": authority,
            "badge": _EPISODIC_BADGE if authority == "episodic" else "",
            "doc_type": str(row["doc_type"]),
            "kb_level": str(row["kb_level"]),
            "rel_path": row["rel_path"],
            "heading_path": row["heading_path"],
            "parent_chunk_id": row["parent_chunk_id"],
            "module_id": row["module_id"],
            "feature_id": row["feature_id"],
            "title": str(row["title"]),
            "summary": str(row["summary"]),
            "body": body_text,
            "est_tokens": int(row["est_tokens"]),
            "content_hash": str(row["content_hash"]),
            "modality": str(row["modality"]),
            "media_refs": _safe_json_loads(row["media_refs_json"], []),
            "metadata": _safe_json_loads(row["metadata_json"], {}),
            "tags": tags_by_id.get(cid, []),
            "edges": edges_by_id.get(cid, []),
            "truncated": is_truncated,
            "updated_at": str(row["updated_at"]),
        }
        if str(row["doc_type"]) == "game_asset":
            attr_req = row["attribution_required"]
            item.update(
                {
                    "engine": row["engine"],
                    "medium": row["medium"],
                    "asset_class": row["asset_class"],
                    "milestone_tier": row["milestone_tier"],
                    "asset_status": row["asset_status"],
                    "permanence_scope": row["permanence_scope"],
                    "permanence_ref": row["permanence_ref"],
                    "selected_lane": row["selected_lane"],
                    "license": row["license"],
                    "attribution_required": (None if attr_req is None else bool(attr_req)),
                    "has_repo_files": bool(row["has_repo_files"]),
                    "style_tags": style_tags_by_id.get(cid, []),
                }
            )
        if "parent" in neighbor_modes:
            p_id = row["parent_chunk_id"]
            item["parent"] = parents_by_id.get(str(p_id)) if p_id else None
        if "edges_1hop" in neighbor_modes:
            item["neighbors"] = chunk_neighbors_map.get(cid, [])

        chunks_out.append(item)
        if authority == "episodic":
            episodic_ids_fetched.append(cid)

    if episodic_ids_fetched and on_episodic_fetch is not None:
        on_episodic_fetch(list(episodic_ids_fetched))

    return {
        "chunks": chunks_out,
        "denied_ids": denied_ids,
        "omitted_ids": omitted_ids,
        "neighbors": all_neighbors,
        "token_budget": effective_budget,
        "tokens_used": tokens_used,
        "episodic_ids_fetched": episodic_ids_fetched,
    }


def _load_asset_profiles(
    conn: sqlite3.Connection,
    project_ids: set[str],
) -> dict[str, dict[str, Any]]:
    """Load parsed ``game_asset_profile`` metadata keyed by ``project_id``."""
    profiles: dict[str, dict[str, Any]] = {}
    ordered_pids = sorted(project_ids)
    for idx in range(0, len(ordered_pids), _SQLITE_IN_BATCH_SIZE):
        batch = ordered_pids[idx : idx + _SQLITE_IN_BATCH_SIZE]
        ph = ",".join("?" for _ in batch)
        rows = conn.execute(
            f"""
            SELECT project_id, engine, metadata_json
            FROM chunks
            WHERE doc_type = 'game_asset_profile' AND project_id IN ({ph})
            """,
            batch,
        ).fetchall()
        for r in rows:
            meta = _safe_json_loads(r["metadata_json"], {})
            if not isinstance(meta, dict):
                meta = {}
            profiles[str(r["project_id"])] = {
                "engine": r["engine"] or meta.get("engine"),
                "allowed_licenses": [
                    str(x).strip().lower() for x in (meta.get("allowed_licenses") or []) if str(x).strip()
                ],
                "disallowed_licenses": [
                    str(x).strip().lower() for x in (meta.get("disallowed_licenses") or []) if str(x).strip()
                ],
            }
    return profiles


def kb_asset_search(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    query: str,
    *,
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Cross-game semantic + metadata search over ``game_asset`` chunks."""
    asset_filters = dict(filters) if filters else {}
    asset_filters["doc_type"] = "game_asset"

    candidates = _select_candidates(conn, scope, filters=asset_filters)
    query_text = query if isinstance(query, str) else ""

    if not query_text.strip():
        ordered = sorted(candidates.values(), key=lambda r: str(r["chunk_id"]))
        ordered = sorted(ordered, key=lambda r: str(r["updated_at"]), reverse=True)[: max(0, limit)]
        scored_rows = [(r, 1.0) for r in ordered]
        fts_query = ""
    else:
        scored_rows, fts_query = _hybrid_score_candidates(
            conn,
            candidates,
            query_text,
            limit=limit,
            mode="hybrid",
            space_id="text_default",
            vector_backend=vector_backend,
            embedder=embedder,
        )

    return {
        "query": query_text,
        "fts_query": fts_query,
        "total_candidates": len(candidates),
        "results": _build_compact_cards(conn, scored_rows),
    }


def kb_match_bundle(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    bundle_summary: str,
    *,
    license_name: str | None = None,
    engine: str | None = None,
    project_id: str | None = None,
    target_tiers: list[str] | None = None,
    limit: int = 15,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Match an external asset bundle against ``missing``/``tier0_placeholder`` game assets."""
    bundle_filters: dict[str, Any] = {
        "doc_type": "game_asset",
        "asset_status": ["missing", "tier0_placeholder"],
    }
    if project_id is not None and project_id.strip():
        bundle_filters["project_id"] = project_id.strip()
    if target_tiers:
        bundle_filters["milestone_tier"] = list(target_tiers)

    raw_candidates = _select_candidates(conn, scope, filters=bundle_filters)
    candidate_pids = {str(r["project_id"]) for r in raw_candidates.values()}
    profiles = _load_asset_profiles(conn, candidate_pids)

    norm_license = license_name.strip().lower() if isinstance(license_name, str) and license_name.strip() else None
    norm_engine = engine.strip().lower() if isinstance(engine, str) and engine.strip() else None
    engine_agnostic = norm_engine in {None, "any", "agnostic", "universal"}

    rejected_map: dict[str, str] = {}
    eligible: dict[str, sqlite3.Row] = {}

    for cid, row in raw_candidates.items():
        pid = str(row["project_id"])
        prof = profiles.get(pid, {})

        if norm_license is not None and norm_license in prof.get("disallowed_licenses", []):
            rejected_map.setdefault(
                pid, f"license {license_name!r} is listed in asset_profile.disallowed_licenses"
            )
            continue

        row_engine = str(row["engine"] or prof.get("engine") or "").strip().lower()
        if not engine_agnostic and row_engine and row_engine != norm_engine:
            rejected_map.setdefault(
                pid, f"engine mismatch (bundle={engine!r}, project={row['engine'] or prof.get('engine')!r})"
            )
            continue

        eligible[cid] = row

    def bundle_boost(row: sqlite3.Row) -> float:
        if norm_license is None:
            return 0.0
        prof = profiles.get(str(row["project_id"]), {})
        if norm_license in prof.get("allowed_licenses", []):
            return 0.002
        return 0.0

    def extra_bundle_fields(row: sqlite3.Row) -> dict[str, Any]:
        prof = profiles.get(str(row["project_id"]), {})
        allowed = prof.get("allowed_licenses", [])
        if norm_license is None:
            lic_status = "unspecified"
        elif norm_license in allowed:
            lic_status = "allowed"
        elif allowed:
            lic_status = "unlisted"
        else:
            lic_status = "unspecified"
        return {
            "license_status": lic_status,
            "target_status": row["asset_status"],
        }

    scored_rows, fts_query = _hybrid_score_candidates(
        conn,
        eligible,
        bundle_summary,
        limit=limit,
        mode="hybrid",
        space_id="text_default",
        vector_backend=vector_backend,
        embedder=embedder,
        boost_fn=bundle_boost,
    )

    rejected_projects = [
        {"project_id": pid, "reason": reason}
        for pid, reason in sorted(rejected_map.items())
    ]

    return {
        "bundle_summary": bundle_summary,
        "fts_query": fts_query,
        "license_name": license_name,
        "engine": engine,
        "rejected_projects": rejected_projects,
        "total_candidates": len(eligible),
        "results": _build_compact_cards(conn, scored_rows, extra_fields_fn=extra_bundle_fields),
    }


def _evaluate_permanence_and_license(
    *,
    src_row: sqlite3.Row,
    cand_row: sqlite3.Row,
    direction: str,
    profiles: dict[str, dict[str, Any]],
) -> tuple[bool, str | None]:
    """Enforce Dual-Level Permanence and target-repo ``disallowed_licenses`` rules."""
    src_pscope = str(src_row["permanence_scope"] or "none").strip() or "none"
    src_pref = str(src_row["permanence_ref"]).strip() if src_row["permanence_ref"] else None
    src_universe = str(src_row["universe"]).strip() if src_row["universe"] else None

    cand_pscope = str(cand_row["permanence_scope"] or "none").strip() or "none"
    cand_pref = str(cand_row["permanence_ref"]).strip() if cand_row["permanence_ref"] else None
    cand_universe = str(cand_row["universe"]).strip() if cand_row["universe"] else None

    # 1. Universe permanence hard-isolation (no cross-universe canon pollution)
    if src_pscope == "universe" or cand_pscope == "universe":
        if not src_universe or cand_universe != src_universe:
            return False, None

    # 2. Game-level permanence hard-exclusion unless exact shared (universe + permanence_ref)
    adaptation_warning: str | None = None
    if cand_pscope == "game" or (direction == "outbound" and src_pscope == "game"):
        same_canon = bool(
            src_universe
            and cand_universe == src_universe
            and src_pref
            and cand_pref == src_pref
        )
        if not same_canon:
            return False, None
        adaptation_warning = _ADAPTATION_WARNING

    # 3. License compatibility against target game's disallowed_licenses
    if direction == "inbound":
        target_pid = str(src_row["project_id"])
        offered_lic = cand_row["license"]
    else:
        target_pid = str(cand_row["project_id"])
        offered_lic = src_row["license"]

    if offered_lic:
        norm_lic = str(offered_lic).strip().lower()
        disallowed = profiles.get(target_pid, {}).get("disallowed_licenses", [])
        if norm_lic in disallowed:
            return False, None

    return True, adaptation_warning


def kb_check_reuse(
    conn: sqlite3.Connection,
    scope: ScopeContext,
    asset_id: str,
    *,
    direction: str = "auto",
    limit: int = 10,
    vector_backend: VectorBackend | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    """Bidirectional cross-game asset reuse check with Dual-Level Permanence enforcement."""
    if direction not in _VALID_REUSE_DIRECTIONS:
        raise ValueError(
            f"Invalid reuse direction {direction!r}; expected one of {sorted(_VALID_REUSE_DIRECTIONS)}"
        )

    scope_sql, scope_params = compile_scope_sql(scope, table_alias="c")
    src_params = dict(scope_params)
    src_params["reuse_src_id"] = asset_id
    src_row = conn.execute(
        f"SELECT c.* FROM chunks c WHERE ({scope_sql}) AND c.chunk_id = :reuse_src_id AND c.doc_type = 'game_asset'",
        src_params,
    ).fetchone()

    if src_row is None:
        return {
            "asset_id": asset_id,
            "direction": direction,
            "error": f"Asset {asset_id!r} not found or not accessible within scope",
            "results": [],
        }

    src_status = str(src_row["asset_status"] or "").strip()
    if direction == "auto":
        if src_status in _INBOUND_SOURCE_STATUSES:
            resolved_direction = "inbound"
        elif src_status in _OUTBOUND_SOURCE_STATUSES:
            resolved_direction = "outbound"
        else:
            resolved_direction = "inbound"
    else:
        resolved_direction = direction

    extra_clauses = [
        "c.doc_type = 'game_asset'",
        "c.project_id != :reuse_src_project_id",
    ]
    extra_params: dict[str, Any] = {
        "reuse_src_project_id": str(src_row["project_id"]),
    }
    if src_row["medium"]:
        extra_clauses.append("c.medium = :reuse_src_medium")
        extra_params["reuse_src_medium"] = str(src_row["medium"])

    if resolved_direction == "inbound":
        extra_clauses.append("(c.asset_status IN ('ready', 'in_production') OR c.has_repo_files = 1)")
    else:
        extra_clauses.append("c.asset_status IN ('missing', 'tier0_placeholder')")

    raw_candidates = _select_candidates(
        conn,
        scope,
        extra_where=" AND ".join(extra_clauses),
        extra_params=extra_params,
    )

    all_pids = {str(src_row["project_id"])} | {str(r["project_id"]) for r in raw_candidates.values()}
    profiles = _load_asset_profiles(conn, all_pids)

    eligible: dict[str, sqlite3.Row] = {}
    warnings_by_id: dict[str, str | None] = {}
    for cid, cand_row in raw_candidates.items():
        allowed, adapt_warn = _evaluate_permanence_and_license(
            src_row=src_row,
            cand_row=cand_row,
            direction=resolved_direction,
            profiles=profiles,
        )
        if allowed:
            eligible[cid] = cand_row
            warnings_by_id[cid] = adapt_warn

    src_pref = str(src_row["permanence_ref"]).strip() if src_row["permanence_ref"] else None

    def reuse_boost(row: sqlite3.Row) -> float:
        cand_pref = str(row["permanence_ref"]).strip() if row["permanence_ref"] else None
        if src_pref and cand_pref == src_pref:
            return 0.02
        return 0.0

    def extra_reuse_fields(row: sqlite3.Row) -> dict[str, Any]:
        cid = str(row["chunk_id"])
        warn = warnings_by_id.get(cid)
        cand_pref = str(row["permanence_ref"]).strip() if row["permanence_ref"] else None
        fields: dict[str, Any] = {
            "exact_permanence_ref_match": bool(src_pref and cand_pref == src_pref),
        }
        if warn:
            fields["adaptation_warning"] = warn
        return fields

    query_text = str(src_row["embed_text"] or f"{src_row['title']} {src_row['summary']}")
    scored_rows, _ = _hybrid_score_candidates(
        conn,
        eligible,
        query_text,
        limit=limit,
        mode="hybrid",
        space_id="text_default",
        vector_backend=vector_backend,
        embedder=embedder,
        boost_fn=reuse_boost,
        include_unmatched=True,
    )

    return {
        "asset_id": asset_id,
        "direction": resolved_direction,
        "source_project_id": str(src_row["project_id"]),
        "source_status": src_status,
        "source_permanence_scope": src_row["permanence_scope"] or "none",
        "source_permanence_ref": src_row["permanence_ref"],
        "total_candidates": len(eligible),
        "results": _build_compact_cards(conn, scored_rows, extra_fields_fn=extra_reuse_fields),
    }
