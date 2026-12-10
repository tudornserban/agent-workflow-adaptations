from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from workflow.knowledge import (
    Embedder,
    NoopVectorBackend,
    SqliteBlobVectorBackend,
    VectorBackend,
    kb_paths,
    normalize_vector,
    open_kb_connection,
    resolve_kb_dir,
)

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestResolveKbDir(unittest.TestCase):
    def test_resolve_kb_dir_precedence_and_tmp_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            explicit_dir = root / "explicit-kb"
            env_kb_dir = root / "env-kb"
            ws_root = root / "Separate"
            sibling_wf = ws_root / "AgentWorkflowAdaptations"
            sibling_wf.mkdir(parents=True)
            sibling_repo = ws_root / "GameSeeds" / "Demo"
            sibling_repo.mkdir(parents=True)

            sub_repo = root / "StandaloneRepo"
            sub_wf = sub_repo / "external" / "AgentWorkflowAdaptations"
            sub_wf.mkdir(parents=True)

            isolated_repo = root / "isolated"
            isolated_repo.mkdir(parents=True)

            # 1. explicit_kb_dir beats AGENT_WORKFLOW_KB_DIR, workspace_root, and auto-discovery
            resolved = resolve_kb_dir(
                sibling_repo,
                workspace_root=ws_root,
                workflow_root=sibling_wf,
                explicit_kb_dir=explicit_dir,
                env={
                    "AGENT_WORKFLOW_KB_DIR": str(env_kb_dir),
                    "SEPARATE_WORKSPACE_ROOT": str(ws_root),
                },
            )
            self.assertEqual(resolved, explicit_dir.resolve())

            # 2. AGENT_WORKFLOW_KB_DIR beats SEPARATE_WORKSPACE_ROOT, workspace_root, and auto-discovery
            resolved = resolve_kb_dir(
                sibling_repo,
                workspace_root=ws_root,
                workflow_root=sibling_wf,
                env={
                    "AGENT_WORKFLOW_KB_DIR": str(env_kb_dir),
                    "SEPARATE_WORKSPACE_ROOT": str(ws_root),
                },
            )
            self.assertEqual(resolved, env_kb_dir.resolve())

            # 3a. workspace_root / SEPARATE_WORKSPACE_ROOT applies when repo_root is None
            self.assertEqual(
                resolve_kb_dir(None, workspace_root=ws_root, env={}),
                (ws_root / ".workflow-kb").resolve(),
            )
            self.assertEqual(
                resolve_kb_dir(None, env={"SEPARATE_WORKSPACE_ROOT": str(ws_root)}),
                (ws_root / ".workflow-kb").resolve(),
            )

            # 3b. workspace_root / SEPARATE_WORKSPACE_ROOT applies when repo_root is inside workspace_root
            self.assertEqual(
                resolve_kb_dir(sibling_repo, env={"SEPARATE_WORKSPACE_ROOT": str(ws_root)}),
                (ws_root / ".workflow-kb").resolve(),
            )

            # 3c. workspace_root / SEPARATE_WORKSPACE_ROOT is IGNORED when repo_root is outside
            self.assertEqual(
                resolve_kb_dir(
                    isolated_repo,
                    workspace_root=ws_root,
                    workflow_root=WORKFLOW_ROOT,
                    env={"SEPARATE_WORKSPACE_ROOT": str(ws_root)},
                ),
                (isolated_repo / ".workflow-kb").resolve(),
            )

            # 4. Sibling repo <ws>/GameSeeds/Demo with non-submodule <ws>/AgentWorkflowAdaptations
            #    auto-discovers <ws>/.workflow-kb
            self.assertEqual(
                resolve_kb_dir(sibling_repo, workflow_root=sibling_wf, env={}),
                (ws_root / ".workflow-kb").resolve(),
            )

            # 5. Submodule repo <repo>/external/AgentWorkflowAdaptations resolves strictly to <repo>/.workflow-kb
            self.assertEqual(
                resolve_kb_dir(sub_repo, workflow_root=sub_wf, env={}),
                (sub_repo / ".workflow-kb").resolve(),
            )

            # 6. Temp test repo using real WORKFLOW_ROOT resolves strictly to <tmp_repo>/.workflow-kb
            self.assertEqual(
                resolve_kb_dir(isolated_repo, workflow_root=WORKFLOW_ROOT, env={}),
                (isolated_repo / ".workflow-kb").resolve(),
            )

            # 7. Empty env strings are ignored; missing all roots raises ValueError
            with self.assertRaises(ValueError):
                resolve_kb_dir(None, env={"AGENT_WORKFLOW_KB_DIR": "  ", "SEPARATE_WORKSPACE_ROOT": ""})

    def test_kb_paths_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            kb_dir = Path(tmp) / ".workflow-kb"
            paths = kb_paths(kb_dir)
            self.assertEqual(
                set(paths.keys()),
                {"kb_dir", "db_path", "episodic_path", "scope_key_path"},
            )
            self.assertEqual(paths["kb_dir"], kb_dir.resolve())
            self.assertEqual(paths["db_path"], kb_dir.resolve() / "knowledge.db")
            self.assertEqual(paths["episodic_path"], kb_dir.resolve() / "episodic.jsonl")
            self.assertEqual(paths["scope_key_path"], kb_dir.resolve() / ".scope_key")


class TestSqliteSchemaAndWal(unittest.TestCase):
    def test_open_kb_connection_initializes_wal_schema_and_fts5(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "nested" / ".workflow-kb" / "knowledge.db"
            conn = open_kb_connection(db_path)
            try:
                self.assertTrue(db_path.is_file())
                self.assertIs(conn.row_factory, sqlite3.Row)

                journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
                self.assertEqual(str(journal_mode).lower(), "wal")

                fk_enabled = conn.execute("PRAGMA foreign_keys").fetchone()[0]
                self.assertEqual(fk_enabled, 1)

                busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
                self.assertEqual(busy_timeout, 5000)

                tables = {
                    row["name"]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                expected_tables = {
                    "kb_meta",
                    "indexed_files",
                    "chunks",
                    "chunks_fts",
                    "chunk_tags",
                    "chunk_edges",
                    "episodic_notes",
                    "embedding_spaces",
                    "chunk_vectors",
                }
                self.assertTrue(
                    expected_tables.issubset(tables),
                    f"Missing tables: {expected_tables - tables}",
                )

                indexes = {
                    row["name"]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='index'"
                    ).fetchall()
                }
                expected_indexes = {
                    "idx_chunks_project_type_level",
                    "idx_chunks_universe",
                    "idx_chunks_module",
                    "idx_chunks_feature",
                    "idx_chunks_asset_status_medium",
                    "idx_chunk_edges_dst_chunk",
                }
                self.assertTrue(
                    expected_indexes.issubset(indexes),
                    f"Missing indexes: {expected_indexes - indexes}",
                )

                schema_ver = conn.execute(
                    "SELECT value FROM kb_meta WHERE key = 'schema_version'"
                ).fetchone()
                self.assertIsNotNone(schema_ver)
                self.assertEqual(schema_ver["value"], "1")

                # Verify FTS5 queries with special punctuation (quoted token pattern) do not error
                conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, project_id, project_name, project_type, universe,
                        authority, doc_type, kb_level, rel_path, heading_path,
                        parent_chunk_id, module_id, feature_id, title, summary,
                        body, embed_text, est_tokens, content_hash, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "coreengine:iface:rng.hpp#DeterministicRNG",
                        "coreengine",
                        "CoreEngine",
                        "library",
                        "shared",
                        "canonical",
                        "interface_contract",
                        "interface",
                        "core/interfaces/rng.hpp",
                        "DeterministicRNG",
                        None,
                        "rng",
                        None,
                        "CoreEngine::DeterministicRNG",
                        "Deterministic PRNG interface",
                        "Provides CoreEngine::DeterministicRNG seedable stream.",
                        "CoreEngine::DeterministicRNG seedable stream",
                        10,
                        "hash1",
                        "2026-12-10T00:00:00Z",
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO chunks_fts (chunk_id, title, heading_path, summary, body, tags_text)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "coreengine:iface:rng.hpp#DeterministicRNG",
                        "CoreEngine::DeterministicRNG",
                        "DeterministicRNG",
                        "Deterministic PRNG interface",
                        "Provides CoreEngine::DeterministicRNG seedable stream.",
                        "rng interface",
                    ),
                )
                fts_rows = conn.execute(
                    'SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH \'"CoreEngine::DeterministicRNG"\''
                ).fetchall()
                self.assertEqual(
                    [r["chunk_id"] for r in fts_rows],
                    ["coreengine:iface:rng.hpp#DeterministicRNG"],
                )

                # Verify cascade delete on chunk_tags, chunk_edges, and chunk_vectors
                cid = "coreengine:iface:rng.hpp#DeterministicRNG"
                conn.execute(
                    "INSERT INTO chunk_tags (chunk_id, tag, tag_kind) VALUES (?, ?, ?)",
                    (cid, "rng", "tag"),
                )
                conn.execute(
                    "INSERT INTO chunk_edges (src_chunk_id, edge_type, dst_ref, dst_chunk_id) VALUES (?, ?, ?, ?)",
                    (cid, "BELONGS_TO_MODULE", "rng", None),
                )
                conn.execute(
                    "INSERT INTO chunk_vectors (chunk_id, space_id, content_hash, dims, vector_blob) VALUES (?, ?, ?, ?, ?)",
                    (cid, "text_default", "hash1", 3, b"\x00" * 12),
                )
                conn.commit()

                conn.execute("DELETE FROM chunks WHERE chunk_id = ?", (cid,))
                conn.commit()

                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM chunk_tags WHERE chunk_id = ?", (cid,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM chunk_edges WHERE src_chunk_id = ?", (cid,)).fetchone()[0],
                    0,
                )
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM chunk_vectors WHERE chunk_id = ?", (cid,)).fetchone()[0],
                    0,
                )
            finally:
                conn.close()


class TestVectorBackendCore(unittest.TestCase):
    def _insert_dummy_chunk(self, conn: sqlite3.Connection, chunk_id: str) -> None:
        conn.execute(
            """
            INSERT INTO chunks (
                chunk_id, project_id, project_name, project_type, authority,
                doc_type, kb_level, title, summary, body, embed_text,
                est_tokens, content_hash, updated_at
            ) VALUES (?, 'demo', 'Demo', 'game', 'canonical', 'spec', 'L3', ?, 'sum', 'body', 'embed', 1, ?, '2026-12-10T00:00:00Z')
            """,
            (chunk_id, chunk_id, f"hash-{chunk_id}"),
        )

    def test_sqlite_blob_vector_backend_multi_space_and_candidate_filtering(self) -> None:
        norm = normalize_vector([3.0, 4.0])
        self.assertAlmostEqual(norm[0], 0.6, places=6)
        self.assertAlmostEqual(norm[1], 0.8, places=6)
        self.assertEqual(normalize_vector([0.0, 0.0]), [0.0, 0.0])

        noop = NoopVectorBackend()
        self.assertIsInstance(noop, VectorBackend)
        noop.ensure_space("text_default", "text", "mock-text", 3)
        self.assertEqual(noop.upsert("text_default", [("c1", "h1", [1.0, 0.0, 0.0])]), 0)
        self.assertEqual(noop.search_filtered("text_default", [1.0, 0.0, 0.0], {"c1"}, 5), [])
        self.assertEqual(noop.delete("text_default", ["c1"]), 0)
        self.assertEqual(noop.list_spaces(), [])

        with tempfile.TemporaryDirectory() as tmp:
            conn = open_kb_connection(Path(tmp) / "kb" / "knowledge.db")
            try:
                for cid in ("c1", "c2", "c3"):
                    self._insert_dummy_chunk(conn, cid)
                conn.commit()

                backend = SqliteBlobVectorBackend(conn)
                self.assertIsInstance(backend, VectorBackend)

                backend.ensure_space("text_default", "text", "mock-text", 3)
                backend.ensure_space("image_siglip", "image", "mock-img", 4)

                spaces = backend.list_spaces()
                self.assertEqual(len(spaces), 2)
                self.assertEqual({s["space_id"] for s in spaces}, {"text_default", "image_siglip"})

                # Upsert unnormalized vectors; backend should L2-normalize
                up_text = backend.upsert(
                    "text_default",
                    [
                        ("c1", "h1", [2.0, 0.0, 0.0]),
                        ("c2", "h2", [1.0, 1.0, 0.0]),
                        ("c3", "h3", [0.0, 2.0, 0.0]),
                    ],
                )
                self.assertEqual(up_text, 3)

                up_img = backend.upsert(
                    "image_siglip",
                    [
                        ("c1", "h1", [1.0, 0.0, 0.0, 0.0]),
                        ("c2", "h2", [0.0, 1.0, 0.0, 0.0]),
                    ],
                )
                self.assertEqual(up_img, 2)

                # Candidate filtering restricts strictly to candidate_chunk_ids
                hits = backend.search_filtered(
                    "text_default",
                    [1.0, 0.1, 0.0],
                    {"c2", "c3"},
                    top_k=5,
                )
                self.assertEqual([h[0] for h in hits], ["c2", "c3"])
                self.assertGreater(hits[0][1], hits[1][1])

                # Identical vector direction yields cosine ~1.0
                exact_hits = backend.search_filtered(
                    "text_default",
                    [5.0, 0.0, 0.0],
                    {"c1", "c2", "c3"},
                    top_k=2,
                )
                self.assertEqual(exact_hits[0][0], "c1")
                self.assertAlmostEqual(exact_hits[0][1], 1.0, places=5)

                # Delete removes only target space_id vectors
                deleted = backend.delete("text_default", ["c1"])
                self.assertEqual(deleted, 1)
                remaining_text = backend.search_filtered(
                    "text_default",
                    [1.0, 0.0, 0.0],
                    {"c1", "c2", "c3"},
                    top_k=5,
                )
                self.assertNotIn("c1", [cid for cid, _ in remaining_text])

                # image_siglip still retains c1
                img_hits = backend.search_filtered(
                    "image_siglip",
                    [1.0, 0.0, 0.0, 0.0],
                    {"c1", "c2"},
                    top_k=5,
                )
                self.assertEqual(img_hits[0][0], "c1")
                self.assertAlmostEqual(img_hits[0][1], 1.0, places=5)

                # Switching model_id/dims on an existing space purges stale vectors cleanly
                backend.ensure_space("text_default", "text", "mock-text-v2", 2)
                self.assertEqual(
                    backend.search_filtered("text_default", [1.0, 0.0], {"c1", "c2", "c3"}, top_k=5),
                    [],
                )
                self.assertEqual(backend.search_filtered("text_default", [0.0, 0.0], {"c1"}, top_k=5), [])
            finally:
                conn.close()

    def test_embedder_protocol_runtime_check(self) -> None:
        class DummyEmbedder:
            space_id = "text_default"
            modality = "text"
            model_id = "dummy"
            dims = 3

            def embed_texts(self, texts: list[str]) -> list[list[float]]:
                return [[1.0, 0.0, 0.0] for _ in texts]

        self.assertIsInstance(DummyEmbedder(), Embedder)


if __name__ == "__main__":
    unittest.main()
