"""Optional sqlite-vec + fastembed runtime with graceful stdlib fallback.

Important: ``sqlite_vec`` and ``fastembed`` are imported lazily inside class
constructors / runtime builders so importing this module never fails in a
Python 3.10+ stdlib-only environment.
"""

from __future__ import annotations

import hashlib
import re
import sqlite3
import sys
from array import array
from datetime import datetime, timezone
from typing import Any, Sequence

from workflow.knowledge.vector_backend import (
    Embedder,
    NoopVectorBackend,
    SqliteBlobVectorBackend,
    VectorBackend,
    normalize_vector,
)

_SQLITE_IN_BATCH_SIZE = 500
DEFAULT_MODEL_ID = "BAAI/bge-small-en-v1.5"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pack_float32_le(vec: Sequence[float]) -> bytes:
    arr = array("f", vec)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


class SqliteVecBackend:
    """Optional ``sqlite_vec`` C/SIMD backend keeping ``vec0`` and ``chunk_vectors`` in sync."""

    backend_name: str = "sqlite_vec"

    def __init__(self, conn: sqlite3.Connection) -> None:
        import sqlite_vec  # lazy import so module import stays stdlib-safe

        if not hasattr(conn, "enable_load_extension"):
            raise RuntimeError("sqlite3.Connection does not support enable_load_extension")

        conn.enable_load_extension(True)
        try:
            sqlite_vec.load(conn)
        finally:
            conn.enable_load_extension(False)

        self.conn = conn

    @staticmethod
    def _vec_table_name(space_id: str) -> str:
        safe = re.sub(r"[^A-Za-z0-9_]", "_", space_id).strip("_") or "default"
        suffix = hashlib.sha256(space_id.encode("utf-8")).hexdigest()[:8]
        return f"vec_{safe}_{suffix}"

    def _create_vec_table(self, table_name: str, dims: int) -> None:
        self.conn.execute(
            f"CREATE VIRTUAL TABLE IF NOT EXISTS {table_name} "
            f"USING vec0(chunk_id TEXT PRIMARY KEY, embedding float[{int(dims)}] distance_metric=cosine)"
        )

    def _vec_table_exists(self, table_name: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = ? AND type IN ('table', 'virtual table')",
            (table_name,),
        ).fetchone()
        return row is not None

    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None:
        if dims <= 0:
            raise ValueError(f"Embedding space dims must be positive, got {dims}")

        now = _utc_now_iso()
        table_name = self._vec_table_name(space_id)
        with self.conn:
            existing = self.conn.execute(
                "SELECT model_id, dims FROM embedding_spaces WHERE space_id = ?",
                (space_id,),
            ).fetchone()
            if existing is not None and (
                existing["model_id"] != model_id or int(existing["dims"]) != dims
            ):
                self.conn.execute(
                    "DELETE FROM chunk_vectors WHERE space_id = ?",
                    (space_id,),
                )
                self.conn.execute(f"DROP TABLE IF EXISTS {table_name}")

            self.conn.execute(
                """
                INSERT INTO embedding_spaces (space_id, modality, model_id, dims, backend, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(space_id) DO UPDATE SET
                    modality = excluded.modality,
                    model_id = excluded.model_id,
                    dims = excluded.dims,
                    backend = excluded.backend,
                    updated_at = excluded.updated_at
                """,
                (space_id, modality, model_id, dims, self.backend_name, now),
            )
            self._create_vec_table(table_name, dims)

    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int:
        if not records:
            return 0
        space_row = self.conn.execute(
            "SELECT dims FROM embedding_spaces WHERE space_id = ?",
            (space_id,),
        ).fetchone()
        if space_row is None:
            raise ValueError(f"Unknown embedding space: {space_id!r}")
        expected_dims = int(space_row["dims"])

        blob_rows: list[tuple[str, str, str, int, bytes]] = []
        vec_rows: list[tuple[str, bytes]] = []
        for chunk_id, content_hash, vector in records:
            if len(vector) != expected_dims:
                raise ValueError(
                    f"Vector for {chunk_id!r} in space {space_id!r} has {len(vector)} dims; "
                    f"expected {expected_dims}"
                )
            packed = _pack_float32_le(normalize_vector(vector))
            blob_rows.append((chunk_id, space_id, content_hash, expected_dims, packed))
            vec_rows.append((chunk_id, packed))

        table_name = self._vec_table_name(space_id)
        with self.conn:
            self._create_vec_table(table_name, expected_dims)
            self.conn.executemany(
                """
                INSERT INTO chunk_vectors (chunk_id, space_id, content_hash, dims, vector_blob)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chunk_id, space_id) DO UPDATE SET
                    content_hash = excluded.content_hash,
                    dims = excluded.dims,
                    vector_blob = excluded.vector_blob
                """,
                blob_rows,
            )
            self.conn.executemany(
                f"DELETE FROM {table_name} WHERE chunk_id = ?",
                [(cid,) for cid, _ in vec_rows],
            )
            self.conn.executemany(
                f"INSERT INTO {table_name} (chunk_id, embedding) VALUES (?, ?)",
                vec_rows,
            )
        return len(blob_rows)

    def delete(self, space_id: str, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        unique_ids = list(dict.fromkeys(chunk_ids))
        table_name = self._vec_table_name(space_id)
        has_vec_table = self._vec_table_exists(table_name)
        deleted = 0
        with self.conn:
            for idx in range(0, len(unique_ids), _SQLITE_IN_BATCH_SIZE):
                batch = unique_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
                ph = ",".join("?" for _ in batch)
                cur = self.conn.execute(
                    f"DELETE FROM chunk_vectors WHERE space_id = ? AND chunk_id IN ({ph})",
                    [space_id, *batch],
                )
                if cur.rowcount > 0:
                    deleted += cur.rowcount
                if has_vec_table:
                    self.conn.execute(
                        f"DELETE FROM {table_name} WHERE chunk_id IN ({ph})",
                        batch,
                    )
        return deleted

    def search_filtered(
        self,
        space_id: str,
        query_vector: list[float],
        candidate_chunk_ids: set[str],
        top_k: int,
    ) -> list[tuple[str, float]]:
        if top_k <= 0 or not candidate_chunk_ids or not query_vector:
            return []

        q_norm = normalize_vector(query_vector)
        if not any(q_norm):
            return []

        q_dims = len(q_norm)
        q_blob = _pack_float32_le(q_norm)
        ordered_candidates = sorted(candidate_chunk_ids)
        scored: list[tuple[str, float]] = []

        for idx in range(0, len(ordered_candidates), _SQLITE_IN_BATCH_SIZE):
            batch = ordered_candidates[idx : idx + _SQLITE_IN_BATCH_SIZE]
            ph = ",".join("?" for _ in batch)
            rows = self.conn.execute(
                f"""
                SELECT chunk_id, (1.0 - vec_distance_cosine(vector_blob, ?)) AS sim
                FROM chunk_vectors
                WHERE space_id = ? AND dims = ? AND chunk_id IN ({ph})
                """,
                [q_blob, space_id, q_dims, *batch],
            ).fetchall()
            for row in rows:
                sim = row["sim"]
                if sim is not None:
                    scored.append((str(row["chunk_id"]), float(sim)))

        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[:top_k]

    def list_spaces(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT space_id, modality, model_id, dims, backend, updated_at
            FROM embedding_spaces
            ORDER BY space_id ASC
            """
        ).fetchall()
        return [dict(row) for row in rows]


class FastEmbedTextEmbedder:
    """Optional local ONNX text embedder powered by ``fastembed``."""

    space_id: str
    modality: str = "text"
    model_id: str
    dims: int

    def __init__(
        self,
        model_id: str = DEFAULT_MODEL_ID,
        *,
        space_id: str = "text_default",
        cache_dir: str | None = None,
        local_files_only: bool = False,
    ) -> None:
        from fastembed import TextEmbedding  # lazy import so module import stays stdlib-safe

        kwargs: dict[str, Any] = {"model_name": model_id}
        if cache_dir:
            kwargs["cache_dir"] = cache_dir
        if local_files_only:
            kwargs["local_files_only"] = True

        self.space_id = space_id
        self.model_id = model_id
        self._model = TextEmbedding(**kwargs)
        self.dims = self._probe_dims()

    def _probe_dims(self) -> int:
        probe = list(self._model.embed(["dimension probe"]))
        if not probe:
            raise RuntimeError(f"FastEmbed model {self.model_id!r} returned no embeddings on probe")
        first = probe[0]
        return len(first.tolist() if hasattr(first, "tolist") else list(first))

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors: list[list[float]] = []
        for raw in self._model.embed(texts):
            vec = raw.tolist() if hasattr(raw, "tolist") else [float(x) for x in raw]
            vectors.append(normalize_vector(vec))
        return vectors


def build_vector_runtime(
    conn: sqlite3.Connection,
    preferred_backend: str = "sqlite_vec",
    model_id: str = DEFAULT_MODEL_ID,
) -> tuple[VectorBackend, Embedder | None, dict[str, Any]]:
    """Build ``(VectorBackend, Embedder | None, status)`` with graceful fallback when optional deps are absent."""
    preferred = str(preferred_backend or "sqlite_vec").strip().lower()
    warnings: list[str] = []
    sqlite_vec_available = False
    fastembed_available = False
    fallback_used = False

    if preferred == "none":
        backend: VectorBackend = NoopVectorBackend()
        return backend, None, {
            "preferred_backend": preferred,
            "active_backend": backend.backend_name,
            "model_id": model_id,
            "sqlite_vec_available": False,
            "fastembed_available": False,
            "embedder_available": False,
            "embedder_class": None,
            "fallback_used": False,
            "warnings": warnings,
        }

    if preferred == "sqlite_vec":
        try:
            backend = SqliteVecBackend(conn)
            sqlite_vec_available = True
        except Exception as exc:
            fallback_used = True
            warnings.append(f"sqlite_vec unavailable ({exc}); falling back to sqlite_blob")
            backend = SqliteBlobVectorBackend(conn)
    elif preferred == "sqlite_blob":
        backend = SqliteBlobVectorBackend(conn)
    else:
        fallback_used = True
        warnings.append(f"Unsupported/uninstalled backend {preferred!r}; falling back to sqlite_blob")
        backend = SqliteBlobVectorBackend(conn)

    embedder: Embedder | None = None
    try:
        embedder = FastEmbedTextEmbedder(model_id=model_id)
        fastembed_available = True
    except Exception as exc:
        warnings.append(f"fastembed unavailable ({exc}); running without local text embeddings")

    status = {
        "preferred_backend": preferred,
        "active_backend": backend.backend_name,
        "model_id": model_id,
        "sqlite_vec_available": sqlite_vec_available,
        "fastembed_available": fastembed_available,
        "embedder_available": embedder is not None,
        "embedder_class": type(embedder).__name__ if embedder is not None else None,
        "fallback_used": fallback_used,
        "warnings": warnings,
    }
    return backend, embedder, status
