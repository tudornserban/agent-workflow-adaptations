from __future__ import annotations

import builtins
import json
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.vector_backend import Embedder, VectorBackend

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]
CLI_PATH = WORKFLOW_ROOT / "workflow" / "cli.py"


def _run_cli(args: list[str], *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI_PATH), *args],
        cwd=str(cwd or WORKFLOW_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )


class TestKbCliAndVectorRuntime(unittest.TestCase):
    def _create_sample_repo(self, root: Path, project_id: str = "cli-game", project_name: str = "CliGame") -> Path:
        repo = root / project_name
        (repo / "workflow").mkdir(parents=True, exist_ok=True)
        (repo / "workflow" / "project.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 2",
                    f"project_id: {project_id}",
                    f"project_name: {project_name}",
                    "project_type: game",
                    "knowledge_index:",
                    "  enabled: true",
                    "knowledge_memory:",
                    "  enabled: true",
                    '  vector_backend: "none"',
                    "  episodic_ttl_days: 30",
                    "asset_profile:",
                    '  universe_canon_ref: "eldoria"',
                    '  engine: "godot4"',
                    '  allowed_licenses: ["CC0", "CC-BY-4.0"]',
                    '  disallowed_licenses: ["GPL-3.0"]',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")

        (repo / "docs" / "strategic").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "strategic" / "INDEX.md").write_text(
            "# Strategic Index\n\nOverview of CliGame architecture and pillars.\n",
            encoding="utf-8",
        )
        (repo / "specs" / "feat-rng").mkdir(parents=True, exist_ok=True)
        (repo / "specs" / "feat-rng" / "spec.md").write_text(
            "# Deterministic RNG Spec\n\n## Seed Initialization\n\nAlways seed DeterministicRNG before tick 0.\n",
            encoding="utf-8",
        )
        (repo / "docs" / "adr").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "adr" / "001-lockstep.md").write_text(
            "# ADR 001: Lockstep Simulation\n\nUse fixed 60Hz ticks.\n",
            encoding="utf-8",
        )
        (repo / "docs" / "art").mkdir(parents=True, exist_ok=True)
        (repo / "docs" / "art" / "asset-manifest.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 1",
                    f"project_id: {project_id}",
                    f'project_name: "{project_name}"',
                    'universe: "eldoria"',
                    'updated_at: "2026-12-10T00:00:00Z"',
                    "target_milestone: M1",
                    "assets:",
                    f'  - id: "{project_id}:sfx:spell-cast"',
                    '    name: "Arcane Spell Cast Whoosh"',
                    '    asset_class: "combat_sfx"',
                    '    medium: "sfx"',
                    '    milestone_tier: "M1"',
                    '    status: "missing"',
                    "    quantity: 1",
                    '    summary: "Crisp arcane spell cast whoosh with subtle chime tail."',
                    '    tier0_fallback: "Procedural sine-sweep whoosh SFX"',
                    "    style:",
                    '      palette_mood: "Warm acoustic arcane"',
                    '      style_tags: ["arcane", "crisp"]',
                    '      permanence_scope: "none"',
                    '    tags: ["spell", "cast", "combat"]',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        return repo

    def test_cli_kb_end_to_end_index_toc_search_fetch_note_promote_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._create_sample_repo(root)
            kb_dir = root / "isolated-kb"

            # 1. kb index
            p_idx = _run_cli(["--repo-root", str(repo), "kb", "index", "--kb-dir", str(kb_dir)])
            self.assertEqual(p_idx.returncode, 0, p_idx.stderr)
            idx_out = json.loads(p_idx.stdout)
            self.assertFalse(idx_out["skipped"])
            self.assertEqual(idx_out["errors"], [])
            self.assertGreaterEqual(idx_out["chunks_upserted"], 4)

            # 2. kb toc --role implementer (L3/interface/episodic only -> L0 strategic hidden)
            p_toc = _run_cli(["--repo-root", str(repo), "kb", "toc", "--kb-dir", str(kb_dir), "--role", "implementer"])
            self.assertEqual(p_toc.returncode, 0, p_toc.stderr)
            toc_out = json.loads(p_toc.stdout)
            self.assertEqual(toc_out["scope"]["role"], "implementer")
            self.assertEqual(toc_out["l0_l1_docs"], [])

            # 3. kb search --role implementer
            p_search = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "search",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "DeterministicRNG",
                ]
            )
            self.assertEqual(p_search.returncode, 0, p_search.stderr)
            search_out = json.loads(p_search.stdout)
            self.assertGreaterEqual(len(search_out["results"]), 1)
            spec_chunk_id = search_out["results"][0]["chunk_id"]
            self.assertIn("feat-rng", spec_chunk_id)

            # 4. kb fetch --role implementer (also test IDOR denial for L0 strategic doc)
            p_fetch = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "fetch",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "--include-neighbors",
                    "parent",
                    spec_chunk_id,
                    "cli-game:md:docs/strategic/INDEX.md#strategic-index",
                ]
            )
            self.assertEqual(p_fetch.returncode, 0, p_fetch.stderr)
            fetch_out = json.loads(p_fetch.stdout)
            self.assertEqual(len(fetch_out["chunks"]), 1)
            self.assertEqual(fetch_out["chunks"][0]["chunk_id"], spec_chunk_id)
            self.assertIn("cli-game:md:docs/strategic/INDEX.md#strategic-index", fetch_out["denied_ids"])

            # 5. kb note write + list
            p_note = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "note",
                    "write",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "--kind",
                    "decision_candidate",
                    "--title",
                    "Pin RNG seed before physics",
                    "--body",
                    "Reset DeterministicRNG before physics body spawn to keep replays deterministic.",
                    "--feature-id",
                    "feat-rng",
                    "--evidence",
                    "replay_test.py passed",
                    "--tag",
                    "rng",
                    "--promotion-candidate",
                    "--suggested-target",
                    "adr",
                ]
            )
            self.assertEqual(p_note.returncode, 0, p_note.stderr)
            note_out = json.loads(p_note.stdout)
            note_id = note_out["note_id"]
            self.assertEqual(note_out["ttl_days"], 60)

            p_note_list = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "note",
                    "list",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "--feature-id",
                    "feat-rng",
                ]
            )
            self.assertEqual(p_note_list.returncode, 0, p_note_list.stderr)
            note_list_out = json.loads(p_note_list.stdout)
            self.assertEqual(note_list_out["total"], 1)
            self.assertEqual(note_list_out["items"][0]["note_id"], note_id)

            # 6. kb promote list --role coordinator
            p_plist = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "promote",
                    "list",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "coordinator",
                ]
            )
            self.assertEqual(p_plist.returncode, 0, p_plist.stderr)
            plist_out = json.loads(p_plist.stdout)
            self.assertEqual(plist_out["total_active"], 1)
            self.assertEqual(plist_out["items"][0]["note_id"], note_id)

            # 7. kb promote draft --role planner --apply
            target_adr = "docs/adr/002-rng-seed-pin.md"
            p_pdraft = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "promote",
                    "draft",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "planner",
                    "--target",
                    target_adr,
                    "--apply",
                    note_id,
                ]
            )
            self.assertEqual(p_pdraft.returncode, 0, p_pdraft.stderr)
            pdraft_out = json.loads(p_pdraft.stdout)
            self.assertTrue(pdraft_out["applied"])
            self.assertTrue((repo / target_adr).is_file())

            # 8. kb promote mark
            p_pmark = _run_cli(
                [
                    "--repo-root",
                    str(repo),
                    "kb",
                    "promote",
                    "mark",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "planner",
                    "--promoted-to",
                    target_adr,
                    note_id,
                ]
            )
            self.assertEqual(p_pmark.returncode, 0, p_pmark.stderr)
            pmark_out = json.loads(p_pmark.stdout)
            self.assertEqual(pmark_out["promoted_count"], 1)

            # 9. kb gc
            p_gc = _run_cli(["--repo-root", str(repo), "kb", "gc", "--kb-dir", str(kb_dir)])
            self.assertEqual(p_gc.returncode, 0, p_gc.stderr)
            gc_out = json.loads(p_gc.stdout)
            self.assertEqual(gc_out["expired_count"], 0)

            # 10. kb status
            p_status = _run_cli(["--repo-root", str(repo), "kb", "status", "--kb-dir", str(kb_dir)])
            self.assertEqual(p_status.returncode, 0, p_status.stderr)
            status_out = json.loads(p_status.stdout)
            self.assertTrue(status_out["db_exists"])
            self.assertEqual(status_out["episodic_counts"]["promoted"], 1)
            self.assertGreaterEqual(status_out["total_chunks"], 4)

    def test_cli_kb_asset_commands_and_note_retract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = root / "Workspace"
            (ws / "GameSeeds").mkdir(parents=True, exist_ok=True)
            repo_a = self._create_sample_repo(ws / "GameSeeds", project_id="game-a", project_name="GameA")
            repo_b = self._create_sample_repo(ws / "GameSeeds", project_id="game-b", project_name="GameB")
            # Mark game-b's spell cast SFX as ready with CC0 so check-reuse finds it
            (repo_b / "audio").mkdir(parents=True, exist_ok=True)
            (repo_b / "audio" / "cast.ogg").write_bytes(b"OGG")
            (repo_b / "docs" / "art" / "asset-manifest.yaml").write_text(
                "\n".join(
                    [
                        "schema_version: 1",
                        "project_id: game-b",
                        'project_name: "GameB"',
                        'universe: "eldoria"',
                        'updated_at: "2026-12-10T00:00:00Z"',
                        "target_milestone: M1",
                        "assets:",
                        '  - id: "game-b:sfx:arcane-whoosh"',
                        '    name: "Ready Arcane Spell Cast SFX"',
                        '    asset_class: "combat_sfx"',
                        '    medium: "sfx"',
                        '    milestone_tier: "M1"',
                        '    status: "ready"',
                        "    quantity: 1",
                        '    summary: "Crisp arcane spell cast whoosh audio ready for reuse."',
                        '    tier0_fallback: "Procedural sine-sweep whoosh SFX"',
                        "    style:",
                        '      palette_mood: "Warm acoustic arcane"',
                        '      style_tags: ["arcane", "crisp"]',
                        '      permanence_scope: "none"',
                        '    repo_paths: ["audio/cast.ogg"]',
                        "    provenance:",
                        '      source: "kenney.nl"',
                        '      license: "CC0"',
                        "      attribution_required: false",
                        '    tags: ["spell", "cast", "combat"]',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            kb_dir = root / "ws-kb"

            # Index entire workspace
            p_idx = _run_cli(
                [
                    "kb",
                    "index",
                    "--workspace",
                    "--workspace-root",
                    str(ws),
                    "--workflow-root",
                    str(WORKFLOW_ROOT),
                    "--kb-dir",
                    str(kb_dir),
                ]
            )
            self.assertEqual(p_idx.returncode, 0, p_idx.stderr)
            idx_out = json.loads(p_idx.stdout)
            self.assertEqual(idx_out["repos_indexed"], 2)
            self.assertEqual(idx_out["errors"], [])

            # kb asset-search
            p_as = _run_cli(
                [
                    "kb",
                    "asset-search",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "asset-planner",
                    "--medium",
                    "sfx",
                    "arcane spell cast",
                ]
            )
            self.assertEqual(p_as.returncode, 0, p_as.stderr)
            as_out = json.loads(p_as.stdout)
            self.assertEqual(len(as_out["results"]), 2)

            # kb match-bundle
            p_mb = _run_cli(
                [
                    "kb",
                    "match-bundle",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "asset-planner",
                    "--license",
                    "CC0",
                    "--engine",
                    "godot4",
                    "arcane spell cast whoosh combat sfx",
                ]
            )
            self.assertEqual(p_mb.returncode, 0, p_mb.stderr)
            mb_out = json.loads(p_mb.stdout)
            self.assertGreaterEqual(len(mb_out["results"]), 1)
            self.assertEqual(mb_out["results"][0]["project_id"], "game-a")

            # kb check-reuse
            p_cr = _run_cli(
                [
                    "kb",
                    "check-reuse",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "asset-planner",
                    "game-a:sfx:spell-cast",
                ]
            )
            self.assertEqual(p_cr.returncode, 0, p_cr.stderr)
            cr_out = json.loads(p_cr.stdout)
            self.assertEqual(cr_out["direction"], "inbound")
            self.assertEqual(cr_out["results"][0]["chunk_id"], "game-b:sfx:arcane-whoosh")

            # kb note write + retract
            p_nw = _run_cli(
                [
                    "--repo-root",
                    str(repo_a),
                    "kb",
                    "note",
                    "write",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "--kind",
                    "gotcha",
                    "--title",
                    "Temporary build quirk",
                    "--body",
                    "Flush shader cache after upgrade.",
                ]
            )
            self.assertEqual(p_nw.returncode, 0, p_nw.stderr)
            nid = json.loads(p_nw.stdout)["note_id"]

            p_nr = _run_cli(
                [
                    "--repo-root",
                    str(repo_a),
                    "kb",
                    "note",
                    "retract",
                    "--kb-dir",
                    str(kb_dir),
                    "--role",
                    "implementer",
                    "--reason",
                    "No longer reproducible",
                    nid,
                ]
            )
            self.assertEqual(p_nr.returncode, 0, p_nr.stderr)
            self.assertEqual(json.loads(p_nr.stdout)["status"], "retracted")

    def test_cli_legacy_kb_index_remains_backward_compatible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = self._create_sample_repo(Path(tmp))
            proc = _run_cli(["--repo-root", str(repo), "kb-index"])
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out = json.loads(proc.stdout)
            self.assertFalse(out["skipped"])
            manifest_path = repo / "docs" / "strategic" / "_index" / "manifest.json"
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["schema_version"], 2)
            self.assertEqual(manifest["project_id"], "cli-game")
            self.assertGreaterEqual(manifest["entries_count"], 1)

    def test_vector_runtime_graceful_fallback_without_optional_deps(self) -> None:
        from mcp.workspace_agent_mcp.vector_runtime import (
            FastEmbedTextEmbedder,
            SqliteVecBackend,
            build_vector_runtime,
        )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = kb_paths(Path(tmp) / ".workflow-kb")["db_path"]
            conn = open_kb_connection(db_path)
            try:
                real_import = builtins.__import__

                def blocked_optional_import(name, globals=None, locals=None, fromlist=(), level=0):
                    if name in {"sqlite_vec", "fastembed"} or name.startswith(("sqlite_vec.", "fastembed.")):
                        raise ImportError(f"Simulated missing optional package: {name}")
                    return real_import(name, globals, locals, fromlist, level)

                with mock.patch.object(builtins, "__import__", side_effect=blocked_optional_import):
                    backend, embedder, status = build_vector_runtime(
                        conn,
                        preferred_backend="sqlite_vec",
                        model_id="BAAI/bge-small-en-v1.5",
                    )

                self.assertIsInstance(backend, VectorBackend)
                self.assertEqual(backend.backend_name, "sqlite_blob")
                self.assertIsNone(embedder)
                self.assertTrue(status["fallback_used"])
                self.assertFalse(status["sqlite_vec_available"])
                self.assertFalse(status["fastembed_available"])
                self.assertEqual(status["active_backend"], "sqlite_blob")
                self.assertGreaterEqual(len(status["warnings"]), 1)

                # Verify returned fallback backend actually works
                backend.ensure_space("text_default", "text", "test-model", 3)
                conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, project_id, project_name, project_type, authority, doc_type,
                        kb_level, title, summary, body, embed_text, est_tokens, content_hash, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        "c1",
                        "p1",
                        "P1",
                        "game",
                        "canonical",
                        "spec",
                        "L3",
                        "T1",
                        "S1",
                        "B1",
                        "B1",
                        1,
                        "h1",
                        "2026-12-10T00:00:00Z",
                    ),
                )
                self.assertEqual(backend.upsert("text_default", [("c1", "h1", [1.0, 0.0, 0.0])]), 1)
                hits = backend.search_filtered("text_default", [1.0, 0.0, 0.0], {"c1"}, 5)
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0][0], "c1")

                # Direct instantiation when optional deps missing raises ImportError cleanly
                with mock.patch.object(builtins, "__import__", side_effect=blocked_optional_import):
                    with self.assertRaises(ImportError):
                        SqliteVecBackend(conn)
                    with self.assertRaises(ImportError):
                        FastEmbedTextEmbedder()
            finally:
                conn.close()

    def test_vector_runtime_with_mocked_sqlite_vec_and_fastembed(self) -> None:
        from mcp.workspace_agent_mcp import vector_runtime as vr

        class FakeArray:
            def __init__(self, vals: list[float]) -> None:
                self._vals = vals

            def tolist(self) -> list[float]:
                return list(self._vals)

        class FakeTextEmbedding:
            def __init__(self, model_name: str, **kwargs) -> None:
                self.model_name = model_name

            def embed(self, texts: list[str]):
                for text in texts:
                    yield FakeArray([1.0, 0.0, 0.0, float(len(text))])

        fake_fastembed = types.ModuleType("fastembed")
        fake_fastembed.TextEmbedding = FakeTextEmbedding  # type: ignore[attr-defined]

        fake_sqlite_vec = types.ModuleType("sqlite_vec")

        def fake_load(conn: sqlite3.Connection) -> None:
            import math
            import struct

            def vec_distance_cosine(blob_a: bytes, blob_b: bytes) -> float:
                cnt = len(blob_a) // 4
                va = struct.unpack(f"<{cnt}f", blob_a)
                vb = struct.unpack(f"<{cnt}f", blob_b)
                dot = sum(x * y for x, y in zip(va, vb))
                na = math.sqrt(sum(x * x for x in va))
                nb = math.sqrt(sum(y * y for y in vb))
                if na == 0.0 or nb == 0.0:
                    return 1.0
                return 1.0 - (dot / (na * nb))

            conn.create_function("vec_distance_cosine", 2, vec_distance_cosine)

        fake_sqlite_vec.load = fake_load  # type: ignore[attr-defined]

        with tempfile.TemporaryDirectory() as tmp:
            db_path = kb_paths(Path(tmp) / ".workflow-kb")["db_path"]
            conn = open_kb_connection(db_path)
            try:
                if not hasattr(conn, "enable_load_extension"):
                    self.skipTest("sqlite3 build lacks enable_load_extension")

                with mock.patch.dict(
                    sys.modules,
                    {"fastembed": fake_fastembed, "sqlite_vec": fake_sqlite_vec},
                ), mock.patch.object(
                    vr.SqliteVecBackend,
                    "_create_vec_table",
                    lambda self_b, table_name, dims: self_b.conn.execute(
                        f"CREATE TABLE IF NOT EXISTS {table_name} (chunk_id TEXT PRIMARY KEY, embedding BLOB)"
                    ),
                ):
                    backend, embedder, status = vr.build_vector_runtime(
                        conn,
                        preferred_backend="sqlite_vec",
                        model_id="BAAI/bge-small-en-v1.5",
                    )
                    self.assertEqual(backend.backend_name, "sqlite_vec")
                    self.assertIsInstance(embedder, Embedder)
                    self.assertTrue(status["sqlite_vec_available"])
                    self.assertTrue(status["fastembed_available"])
                    self.assertFalse(status["fallback_used"])
                    assert embedder is not None
                    self.assertEqual(embedder.dims, 4)

                    backend.ensure_space("text_default", "text", embedder.model_id, embedder.dims)
                    conn.execute(
                        """
                        INSERT INTO chunks (
                            chunk_id, project_id, project_name, project_type, authority, doc_type,
                            kb_level, title, summary, body, embed_text, est_tokens, content_hash, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "c1",
                            "p1",
                            "P1",
                            "game",
                            "canonical",
                            "spec",
                            "L3",
                            "T1",
                            "S1",
                            "B1",
                            "B1",
                            1,
                            "h1",
                            "2026-12-10T00:00:00Z",
                        ),
                    )
                    vecs = embedder.embed_texts(["hello world"])
                    self.assertEqual(backend.upsert("text_default", [("c1", "h1", vecs[0])]), 1)
                    hits = backend.search_filtered("text_default", vecs[0], {"c1"}, 5)
                    self.assertEqual(len(hits), 1)
                    self.assertEqual(hits[0][0], "c1")
                    self.assertAlmostEqual(hits[0][1], 1.0, places=5)
                    self.assertEqual(backend.delete("text_default", ["c1"]), 1)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
