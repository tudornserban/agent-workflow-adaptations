"""Hybrid knowledge memory engine core package (100% Python 3.10+ stdlib)."""

from __future__ import annotations

from workflow.knowledge.schema import kb_paths, open_kb_connection, resolve_kb_dir
from workflow.knowledge.vector_backend import (
    Embedder,
    NoopVectorBackend,
    SqliteBlobVectorBackend,
    VectorBackend,
    normalize_vector,
)

__all__ = [
    "Embedder",
    "NoopVectorBackend",
    "SqliteBlobVectorBackend",
    "VectorBackend",
    "kb_paths",
    "normalize_vector",
    "open_kb_connection",
    "resolve_kb_dir",
]
