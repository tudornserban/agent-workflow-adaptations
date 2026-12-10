"""Pluggable vector backend and embedder protocols with stdlib implementations."""

from __future__ import annotations

import math
import sqlite3
import sys
from array import array
from datetime import datetime, timezone
from typing import Any, Protocol, Sequence, runtime_checkable

_SQLITE_IN_BATCH_SIZE = 500


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_vector(vec: Sequence[float]) -> list[float]:
    """Return L2-normalized vector as floats (or zero vector if norm <= 0)."""
    floats = [float(x) for x in vec]
    norm_sq = sum(x * x for x in floats)
    if norm_sq <= 0.0:
        return [0.0 for _ in floats]
    norm = math.sqrt(norm_sq)
    return [x / norm for x in floats]


def _pack_float32_le(vec: Sequence[float]) -> bytes:
    arr = array("f", vec)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _unpack_float32_le(blob: bytes) -> array:
    arr = array("f")
    arr.frombytes(blob)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr


@runtime_checkable
class Embedder(Protocol):
    """Protocol for text or multimodal embedding providers."""

    space_id: str
    modality: str
    model_id: str
    dims: int

    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


@runtime_checkable
class VectorBackend(Protocol):
    """Protocol for pluggable vector storage and filtered similarity search."""

    backend_name: str

    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None: ...

    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int: ...

    def delete(self, space_id: str, chunk_ids: list[str]) -> int: ...

    def search_filtered(
        self,
        space_id: str,
        query_vector: list[float],
        candidate_chunk_ids: set[str],
        top_k: int,
    ) -> list[tuple[str, float]]: ...

    def list_spaces(self) -> list[dict[str, Any]]: ...


class NoopVectorBackend:
    """Zero-op VectorBackend fallback for lexical/relational-only environments."""

    backend_name: str = "none"

    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None:
        return None

    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int:
        return 0

    def delete(self, space_id: str, chunk_ids: list[str]) -> int:
        return 0

    def search_filtered(
        self,
        space_id: str,
        query_vector: list[float],
        candidate_chunk_ids: set[str],
        top_k: int,
    ) -> list[tuple[str, float]]:
        return []

    def list_spaces(self) -> list[dict[str, Any]]:
        return []


class SqliteBlobVectorBackend:
    """Stdlib float32 BLOB vector backend backed by ``chunk_vectors``."""

    backend_name: str = "sqlite_blob"

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None:
        if dims <= 0:
            raise ValueError(f"Embedding space dims must be positive, got {dims}")
        now = _utc_now_iso()
        with self.conn:
            existing = self.conn.execute(
                "SELECT model_id, dims FROM embedding_spaces WHERE space_id = ?",
                (space_id,),
            ).fetchone()
            if existing is not None and (
                existing["model_id"] != model_id or int(existing["dims"]) != dims
            ):
                # Purge vectors produced by an incompatible model or dimension count.
                self.conn.execute(
                    "DELETE FROM chunk_vectors WHERE space_id = ?",
                    (space_id,),
                )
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

        rows_to_write: list[tuple[str, str, str, int, bytes]] = []
        for chunk_id, content_hash, vector in records:
            if len(vector) != expected_dims:
                raise ValueError(
                    f"Vector for {chunk_id!r} in space {space_id!r} has {len(vector)} dims; "
                    f"expected {expected_dims}"
                )
            normed = normalize_vector(vector)
            rows_to_write.append(
                (chunk_id, space_id, content_hash, expected_dims, _pack_float32_le(normed))
            )

        with self.conn:
            self.conn.executemany(
                """
                INSERT INTO chunk_vectors (chunk_id, space_id, content_hash, dims, vector_blob)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(chunk_id, space_id) DO UPDATE SET
                    content_hash = excluded.content_hash,
                    dims = excluded.dims,
                    vector_blob = excluded.vector_blob
                """,
                rows_to_write,
            )
        return len(rows_to_write)

    def delete(self, space_id: str, chunk_ids: list[str]) -> int:
        if not chunk_ids:
            return 0
        unique_ids = list(dict.fromkeys(chunk_ids))
        deleted = 0
        with self.conn:
            for idx in range(0, len(unique_ids), _SQLITE_IN_BATCH_SIZE):
                batch = unique_ids[idx : idx + _SQLITE_IN_BATCH_SIZE]
                placeholders = ",".join("?" for _ in batch)
                cur = self.conn.execute(
                    f"DELETE FROM chunk_vectors WHERE space_id = ? AND chunk_id IN ({placeholders})",
                    [space_id, *batch],
                )
                if cur.rowcount > 0:
                    deleted += cur.rowcount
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
        ordered_candidates = sorted(candidate_chunk_ids)
        scored: list[tuple[str, float]] = []

        for idx in range(0, len(ordered_candidates), _SQLITE_IN_BATCH_SIZE):
            batch = ordered_candidates[idx : idx + _SQLITE_IN_BATCH_SIZE]
            placeholders = ",".join("?" for _ in batch)
            rows = self.conn.execute(
                f"""
                SELECT chunk_id, dims, vector_blob
                FROM chunk_vectors
                WHERE space_id = ? AND chunk_id IN ({placeholders})
                """,
                [space_id, *batch],
            ).fetchall()
            for row in rows:
                if int(row["dims"]) != q_dims:
                    continue
                vec = _unpack_float32_le(row["vector_blob"])
                if len(vec) != q_dims:
                    continue
                score = float(sum(a * b for a, b in zip(q_norm, vec)))
                scored.append((str(row["chunk_id"]), score))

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
