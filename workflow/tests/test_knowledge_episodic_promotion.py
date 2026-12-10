from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.knowledge.episodic import (
    VALID_NOTE_KINDS,
    gc_expired,
    record_citations,
    replay_episodic_log,
    retract_note,
    write_note,
)
from workflow.knowledge.indexer import index_repo, index_workspace
from workflow.knowledge.policy import resolve_scope
from workflow.knowledge.promotion import (
    build_feature_promotion_summary,
    promote_draft,
    promote_mark,
    promote_queue,
)
from workflow.knowledge.query import kb_fetch, kb_query
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.vector_backend import SqliteBlobVectorBackend
from workflow.orchestrator.state_machine import advance_feature, fail_feature, init_feature

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class _HashEmbedder:
    space_id = "text_default"
    modality = "text"
    model_id = "test-hash-4d"
    dims = 4

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            t = text.lower()
            out.append(
                [
                    float(1 + t.count("lockstep") + t.count("rng")),
                    float(1 + t.count("shader") + t.count("vulkan")),
                    float(1 + t.count("crash") + t.count("postmortem")),
                    float(1 + len(t) % 7),
                ]
            )
        return out


class TestEpisodicAndPromotion(unittest.TestCase):
    def _make_repo(
        self,
        root: Path,
        project_id: str,
        project_name: str,
        *,
        project_type: str = "game",
        universe: str | None = None,
    ) -> Path:
        repo = root / project_name
        (repo / "workflow").mkdir(parents=True, exist_ok=True)
        lines = [
            "schema_version: 2",
            f"project_id: {project_id}",
            f"project_name: {project_name}",
            f"project_type: {project_type}",
            "knowledge_memory:",
            "  enabled: true",
            '  vector_backend: "sqlite_blob"',
        ]
        if universe:
            lines.append("asset_profile:")
            lines.append(f'  universe_canon_ref: "{universe}"')
        (repo / "workflow" / "project.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return repo

    def test_episodic_write_cite_retract_ttl_gc_and_full_db_rebuild_replay(self) -> None:
        self.assertEqual(
            set(VALID_NOTE_KINDS),
            {
                "gotcha",
                "debugging_lesson",
                "decision_candidate",
                "interface_note",
                "asset_note",
                "failure_postmortem",
            },
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo(root, "spellcasters", "Spellcasters", universe="eldoria")
            kb_dir = root / ".workflow-kb"
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            embedder = _HashEmbedder()

            # Write gotcha (30d default TTL), failure_postmortem (60d default TTL),
            # another gotcha to retract, and a note to mark promoted later.
            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                backend = SqliteBlobVectorBackend(conn)
                n_gotcha = write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="spellcasters",
                    project_name="Spellcasters",
                    project_type="game",
                    universe="eldoria",
                    kind="gotcha",
                    title="Lockstep RNG seed reset",
                    body="Always reseed DeterministicRNG before simulation tick 0.",
                    feature_id="feat-lockstep",
                    evidence="Observed desync in tick 12 replay",
                    tags=["lockstep", "rng"],
                    promotion_candidate=True,
                    suggested_target="adr",
                    vector_backend=backend,
                    embedder=embedder,
                )
                n_post = write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="spellcasters",
                    project_name="Spellcasters",
                    project_type="game",
                    universe="eldoria",
                    kind="failure_postmortem",
                    title="Vulkan descriptor pool crash",
                    body="Descriptor pool exhausted after 1024 spell particles.",
                    feature_id="feat-vfx",
                    tags=["vulkan", "crash"],
                    vector_backend=backend,
                    embedder=embedder,
                )
                n_retract = write_note(
                    kb_dir,
                    author_role="planner",
                    project_id="spellcasters",
                    project_name="Spellcasters",
                    kind="debugging_lesson",
                    title="Transient log noise",
                    body="Temporary false positive during refactor.",
                    tags=["noise"],
                )
                n_promo = write_note(
                    kb_dir,
                    author_role="planner",
                    project_id="spellcasters",
                    project_name="Spellcasters",
                    kind="decision_candidate",
                    title="Pin fixed timestep to 60Hz",
                    body="Fixed 16.666ms simulation step prevents drift.",
                    tags=["timestep"],
                    promotion_candidate=True,
                    suggested_target="adr",
                )
            finally:
                conn.close()

            self.assertEqual(n_gotcha["ttl_days"], 30)
            self.assertEqual(n_post["ttl_days"], 60)
            self.assertEqual(n_promo["ttl_days"], 60)
            self.assertTrue(n_gotcha["note_id"].startswith("ep:spellcasters:"))

            # JSONL log exists and holds 4 create events
            jsonl_lines = kb_paths(kb_dir)["episodic_path"].read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(jsonl_lines), 4)

            # Query & kb_fetch triggers citation callback -> increments reuse_count
            imp_scope = resolve_scope("implementer", cfg, kb_dir=kb_dir, project_id="spellcasters")
            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                qres = kb_query(
                    conn,
                    imp_scope,
                    "Lockstep RNG seed",
                    mode="hybrid",
                    vector_backend=SqliteBlobVectorBackend(conn),
                    embedder=embedder,
                )
                hit_ids = [h["chunk_id"] for h in qres["results"]]
                self.assertIn(n_gotcha["note_id"], hit_ids)

                fetched = kb_fetch(
                    conn,
                    imp_scope,
                    [n_gotcha["note_id"]],
                    on_episodic_fetch=lambda ids: record_citations(kb_dir, ids),
                )
                self.assertEqual(fetched["episodic_ids_fetched"], [n_gotcha["note_id"]])

                row = conn.execute(
                    "SELECT reuse_count FROM episodic_notes WHERE note_id = ?",
                    (n_gotcha["note_id"],),
                ).fetchone()
                self.assertEqual(row["reuse_count"], 1)
            finally:
                conn.close()

            # Retract rejects unrelated implementer, allows original author or steward
            with self.assertRaises(PermissionError):
                retract_note(
                    kb_dir,
                    agent_role="implementer",
                    note_id=n_retract["note_id"],
                    reason="not my note",
                )
            retracted = retract_note(
                kb_dir,
                agent_role="coordinator",
                note_id=n_retract["note_id"],
                reason="superseded by clean test",
            )
            self.assertEqual(retracted["status"], "retracted")

            # Original implementer author can retract their own note
            n_self = write_note(
                kb_dir,
                author_role="implementer",
                project_id="spellcasters",
                kind="gotcha",
                title="Self-retractable note",
                body="Disregard after test.",
            )
            retracted_self = retract_note(
                kb_dir,
                agent_role="implementer",
                note_id=n_self["note_id"],
                reason="author retracted",
            )
            self.assertEqual(retracted_self["status"], "retracted")

            # Promote n_promo so replay verifies promoted state too
            (repo / "docs" / "adr").mkdir(parents=True, exist_ok=True)
            (repo / "docs" / "adr" / "0001-timestep.md").write_text("# ADR 0001\n", encoding="utf-8")
            promote_mark(
                kb_dir,
                agent_role="planner",
                repo_root=repo,
                note_ids=[n_promo["note_id"]],
                promoted_to_relative="docs/adr/0001-timestep.md",
            )

            # GC at +35 days expires 30d gotcha, preserves 60d failure_postmortem
            future_35d = datetime.now(timezone.utc) + timedelta(days=35)
            gc_res = gc_expired(kb_dir, now_utc=future_35d)
            self.assertEqual(gc_res["expired_count"], 1)
            self.assertEqual(gc_res["expired_note_ids"], [n_gotcha["note_id"]])

            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_gotcha["note_id"],)).fetchone()
                )
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks_fts WHERE chunk_id = ?", (n_gotcha["note_id"],)).fetchone()
                )
                self.assertIsNotNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_post["note_id"],)).fetchone()
                )
            finally:
                conn.close()

            # Delete knowledge.db completely and rebuild via index_repo + replay_episodic_log
            db_path = kb_paths(kb_dir)["db_path"]
            db_path.unlink()
            self.assertFalse(db_path.exists())

            index_repo(repo, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT, config=cfg, embedder=embedder)

            conn = open_kb_connection(db_path)
            try:
                gotcha_row = conn.execute(
                    "SELECT reuse_count, status FROM episodic_notes WHERE note_id = ?",
                    (n_gotcha["note_id"],),
                ).fetchone()
                post_row = conn.execute(
                    "SELECT reuse_count, status FROM episodic_notes WHERE note_id = ?",
                    (n_post["note_id"],),
                ).fetchone()
                ret_row = conn.execute(
                    "SELECT status, retract_reason FROM episodic_notes WHERE note_id = ?",
                    (n_retract["note_id"],),
                ).fetchone()
                pro_row = conn.execute(
                    "SELECT status, promoted_to_path FROM episodic_notes WHERE note_id = ?",
                    (n_promo["note_id"],),
                ).fetchone()

                self.assertEqual(gotcha_row["reuse_count"], 1)
                self.assertEqual(gotcha_row["status"], "active")
                self.assertEqual(post_row["status"], "active")
                self.assertEqual(ret_row["status"], "retracted")
                self.assertEqual(ret_row["retract_reason"], "superseded by clean test")
                self.assertEqual(pro_row["status"], "promoted")
                self.assertEqual(pro_row["promoted_to_path"], "docs/adr/0001-timestep.md")

                # Active episodic chunks + FTS5 + vectors are restored; retracted/promoted are not in chunks
                self.assertIsNotNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_gotcha["note_id"],)).fetchone()
                )
                self.assertIsNotNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_post["note_id"],)).fetchone()
                )
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_retract["note_id"],)).fetchone()
                )
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_promo["note_id"],)).fetchone()
                )
                fts_hit = conn.execute(
                    "SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH '\"DeterministicRNG\"'"
                ).fetchall()
                self.assertEqual([r["chunk_id"] for r in fts_hit], [n_gotcha["note_id"]])
                vec_rows = conn.execute(
                    "SELECT chunk_id FROM chunk_vectors WHERE space_id = 'text_default'"
                ).fetchall()
                vec_ids = {r["chunk_id"] for r in vec_rows}
                self.assertIn(n_gotcha["note_id"], vec_ids)
                self.assertIn(n_post["note_id"], vec_ids)

                # PROMOTED_TO edge materialized onto the indexed canonical ADR chunk
                edges = conn.execute(
                    "SELECT src_chunk_id, edge_type, dst_ref FROM chunk_edges WHERE edge_type = 'PROMOTED_TO'"
                ).fetchall()
                self.assertTrue(
                    any(e["dst_ref"] == n_promo["note_id"] for e in edges),
                    f"Expected PROMOTED_TO edge for {n_promo['note_id']}, got {[dict(e) for e in edges]}",
                )
            finally:
                conn.close()

            # Direct replay_episodic_log on a blank DB also works standalone
            db_path.unlink()
            conn = open_kb_connection(db_path)
            try:
                stats = replay_episodic_log(
                    kb_dir,
                    conn,
                    vector_backend=SqliteBlobVectorBackend(conn),
                    embedder=embedder,
                )
                self.assertEqual(stats["active_notes"], 2)
                self.assertEqual(stats["promoted_notes"], 1)
                self.assertEqual(stats["retracted_notes"], 2)
            finally:
                conn.close()

            # index_workspace on a portfolio workspace with deleted DB also replays episodic.jsonl
            ws_root = root / "ws"
            ws_games = ws_root / "GameSeeds"
            ws_games.mkdir(parents=True)
            ws_repo = self._make_repo(ws_games, "spellcasters", "Spellcasters", universe="eldoria")
            (ws_repo / "docs" / "adr").mkdir(parents=True, exist_ok=True)
            (ws_repo / "docs" / "adr" / "0001-timestep.md").write_text("# ADR 0001\n", encoding="utf-8")
            db_path.unlink()
            ws_report = index_workspace(ws_root, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(ws_report["repos_indexed"], 1)
            conn = open_kb_connection(db_path)
            try:
                self.assertEqual(
                    conn.execute("SELECT COUNT(*) FROM episodic_notes WHERE status = 'active'").fetchone()[0],
                    2,
                )
            finally:
                conn.close()

    def test_promote_queue_draft_versioning_yaml_guard_and_mark_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo_a = self._make_repo(root, "game-a", "GameA", universe="eldoria")
            repo_b = self._make_repo(root, "game-b", "GameB", universe="neon")
            kb_dir = root / ".workflow-kb"
            cfg_a = load_project_config(repo_a, workflow_root=WORKFLOW_ROOT)

            # Seed episodic notes in two projects with varied scoring factors
            n_low = write_note(
                kb_dir,
                author_role="implementer",
                project_id="game-a",
                project_name="GameA",
                kind="gotcha",
                title="Minor UI alignment quirk",
                body="Padding is 4px off in 4K.",
                feature_id="feat-ui",
                ttl_days=30,
                promotion_candidate=False,
                suggested_target="spec",
            )
            n_high = write_note(
                kb_dir,
                author_role="implementer",
                project_id="game-a",
                project_name="GameA",
                kind="failure_postmortem",
                title="Determinism desync on fixed point sqrt",
                body="Use lookup table instead of std::sqrt.",
                feature_id="feat-combat",
                evidence="Verified across 10k replay frames",
                tags=["determinism", "math"],
                ttl_days=5,  # near expiry <= 7d (+1.5)
                promotion_candidate=True,  # +3.0
                suggested_target="adr",
            )
            record_citations(kb_dir, [n_high["note_id"]])  # +1.0 -> total 2.5+3.0+1.0+1.5 = 8.0
            n_other = write_note(
                kb_dir,
                author_role="designer",
                project_id="game-b",
                project_name="GameB",
                kind="asset_note",
                title="Neon boss shader note",
                body="Use emissive rim mask.",
                suggested_target="asset_manifest",
            )

            # 1. Scope enforcement on promote_queue
            imp_scope = resolve_scope("implementer", cfg_a, kb_dir=kb_dir, project_id="game-a")
            imp_queue = promote_queue(kb_dir, imp_scope)
            imp_ids = [item["note_id"] for item in imp_queue["items"]]
            self.assertEqual(imp_ids, [n_high["note_id"], n_low["note_id"]])
            self.assertNotIn(n_other["note_id"], imp_ids)
            self.assertAlmostEqual(imp_queue["items"][0]["priority_score"], 8.0, places=3)
            self.assertTrue(imp_queue["items"][0]["recommended_target_relative"].startswith("docs/adr/"))

            coord_scope = resolve_scope("coordinator", cfg_a, kb_dir=kb_dir)
            coord_queue = promote_queue(kb_dir, coord_scope)
            coord_ids = {item["note_id"] for item in coord_queue["items"]}
            self.assertEqual(coord_ids, {n_low["note_id"], n_high["note_id"], n_other["note_id"]})

            # 2. Strict access-policy can_write enforcement regardless of STRICT_ACCESS_CAN_WRITE=false
            self.assertFalse(bool(cfg_a["flags"]["STRICT_ACCESS_CAN_WRITE"]))
            with self.assertRaises(PermissionError):
                promote_draft(
                    kb_dir,
                    agent_role="implementer",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    target_relative="docs/adr/0001-sqrt.md",
                    config=cfg_a,
                    apply=True,
                )

            # 3. YAML guard: apply=True rejected, apply=False returns YAML snippet
            with self.assertRaises(ValueError) as yaml_err:
                promote_draft(
                    kb_dir,
                    agent_role="asset-planner",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    target_relative="docs/art/asset-manifest.yaml",
                    config=cfg_a,
                    apply=True,
                )
            self.assertIn("draft-only", str(yaml_err.exception).lower())

            yaml_preview = promote_draft(
                kb_dir,
                agent_role="asset-planner",
                repo_root=repo_a,
                note_ids=[n_high["note_id"]],
                target_relative="docs/art/asset-manifest.yaml",
                config=cfg_a,
                apply=False,
            )
            self.assertFalse(yaml_preview["applied"])
            self.assertTrue(yaml_preview["draft_only"])
            self.assertIn(n_high["note_id"], yaml_preview["content"])

            # 4. Existing Markdown append vs new_version sibling with supersedes frontmatter
            topic_rel = "docs/strategic/topics/combat.md"
            topic_file = repo_a / topic_rel
            topic_file.parent.mkdir(parents=True, exist_ok=True)
            topic_file.write_text("# Combat Topics\n\nOriginal combat canon.\n", encoding="utf-8")

            appended = promote_draft(
                kb_dir,
                agent_role="designer",
                repo_root=repo_a,
                note_ids=[n_high["note_id"]],
                target_relative=topic_rel,
                config=cfg_a,
                apply=True,
                write_mode="append",
            )
            self.assertTrue(appended["applied"])
            self.assertEqual(appended["effective_target_relative"], topic_rel)
            topic_text_after_append = topic_file.read_text(encoding="utf-8")
            self.assertIn("Original combat canon.", topic_text_after_append)
            self.assertIn(n_high["note_id"], topic_text_after_append)

            versioned = promote_draft(
                kb_dir,
                agent_role="designer",
                repo_root=repo_a,
                note_ids=[n_low["note_id"]],
                target_relative=topic_rel,
                config=cfg_a,
                apply=True,
                write_mode="new_version",
            )
            self.assertTrue(versioned["applied"])
            self.assertEqual(versioned["effective_target_relative"], "docs/strategic/topics/combat-v1.1.md")
            v11_file = repo_a / "docs/strategic/topics/combat-v1.1.md"
            self.assertTrue(v11_file.is_file())
            v11_text = v11_file.read_text(encoding="utf-8")
            self.assertIn(f'supersedes: "{topic_rel}"', v11_text)
            self.assertIn(n_low["note_id"], v11_text)
            # Original file was NOT modified by new_version
            self.assertNotIn(n_low["note_id"], topic_file.read_text(encoding="utf-8"))

            # Subsequent new_version against v1.1 increments to v1.2
            versioned_12 = promote_draft(
                kb_dir,
                agent_role="designer",
                repo_root=repo_a,
                note_ids=[n_high["note_id"]],
                target_relative="docs/strategic/topics/combat-v1.1.md",
                config=cfg_a,
                apply=True,
                write_mode="new_version",
            )
            self.assertEqual(versioned_12["effective_target_relative"], "docs/strategic/topics/combat-v1.2.md")
            v12_text = (repo_a / "docs/strategic/topics/combat-v1.2.md").read_text(encoding="utf-8")
            self.assertIn('supersedes: "docs/strategic/topics/combat-v1.1.md"', v12_text)

            # Path traversal and symlink escape rejected
            with self.assertRaises(ValueError):
                promote_draft(
                    kb_dir,
                    agent_role="coordinator",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    target_relative="../outside.md",
                    config=cfg_a,
                )
            outside_file = root / "outside.md"
            outside_file.write_text("# Outside\n", encoding="utf-8")
            sym_target = repo_a / "docs" / "strategic" / "topics" / "escape.md"
            sym_target.symlink_to(outside_file)
            with self.assertRaises(ValueError):
                promote_mark(
                    kb_dir,
                    agent_role="designer",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    promoted_to_relative="docs/strategic/topics/escape.md",
                )

            # 5. promote_mark verification: nonexistent file rejected, succeeds once file exists
            with self.assertRaises(FileNotFoundError):
                promote_mark(
                    kb_dir,
                    agent_role="designer",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    promoted_to_relative="docs/strategic/topics/does-not-exist.md",
                )

            with self.assertRaises(PermissionError):
                promote_mark(
                    kb_dir,
                    agent_role="implementer",
                    repo_root=repo_a,
                    note_ids=[n_high["note_id"]],
                    promoted_to_relative=topic_rel,
                )

            # Index repo_a so target_rel canonical chunk exists, then mark promoted
            index_repo(repo_a, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT, config=cfg_a)
            mark_res = promote_mark(
                kb_dir,
                agent_role="designer",
                repo_root=repo_a,
                note_ids=[n_high["note_id"]],
                promoted_to_relative=topic_rel,
            )
            self.assertEqual(mark_res["promoted_count"], 1)

            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                note_row = conn.execute(
                    "SELECT status, promoted_to_path FROM episodic_notes WHERE note_id = ?",
                    (n_high["note_id"],),
                ).fetchone()
                self.assertEqual(note_row["status"], "promoted")
                self.assertEqual(note_row["promoted_to_path"], topic_rel)
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (n_high["note_id"],)).fetchone()
                )
                self.assertIsNone(
                    conn.execute("SELECT 1 FROM chunks_fts WHERE chunk_id = ?", (n_high["note_id"],)).fetchone()
                )
                edge_rows = conn.execute(
                    "SELECT src_chunk_id, edge_type, dst_ref FROM chunk_edges WHERE edge_type = 'PROMOTED_TO'"
                ).fetchall()
                self.assertTrue(
                    any(e["dst_ref"] == n_high["note_id"] for e in edge_rows),
                    f"Missing PROMOTED_TO edge: {[dict(r) for r in edge_rows]}",
                )
            finally:
                conn.close()

    def test_fsm_hooks_attach_promotion_summary_on_feature_ready_and_escalated_only_when_notes_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo(root, "fsm-game", "FsmGame")
            kb_dir = root / ".workflow-kb"
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            cfg["flags"]["MAX_DEBUG_RETRIES"] = 1

            # 1. No episodic notes -> FEATURE_READY and ESCALATED omit episodic_promotion_summary
            init_feature(repo, "feat-clean", difficulty="low", config=cfg)
            advance_feature(repo, "feat-clean", config=cfg, kb_dir=kb_dir)  # SPEC_READY
            advance_feature(repo, "feat-clean", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-clean", config=cfg, kb_dir=kb_dir)  # VERIFYING
            advance_feature(repo, "feat-clean", config=cfg, kb_dir=kb_dir)  # REVIEWING
            st_ready_clean = advance_feature(repo, "feat-clean", config=cfg, kb_dir=kb_dir)  # FEATURE_READY
            self.assertEqual(st_ready_clean["state"], "FEATURE_READY")
            self.assertNotIn("episodic_promotion_summary", st_ready_clean)

            init_feature(repo, "feat-esc-clean", difficulty="low", config=cfg)
            advance_feature(repo, "feat-esc-clean", config=cfg, kb_dir=kb_dir)  # SPEC_READY
            advance_feature(repo, "feat-esc-clean", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-esc-clean", config=cfg, kb_dir=kb_dir)  # VERIFYING
            fail_feature(repo, "feat-esc-clean", reason="retry 1", config=cfg, kb_dir=kb_dir)  # DEBUGGING
            advance_feature(repo, "feat-esc-clean", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-esc-clean", config=cfg, kb_dir=kb_dir)  # VERIFYING
            st_esc_clean = fail_feature(repo, "feat-esc-clean", reason="fatal", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_esc_clean["state"], "ESCALATED")
            self.assertNotIn("episodic_promotion_summary", st_esc_clean)

            # 2. With active episodic notes -> FEATURE_READY attaches summary, state.json stays clean
            n_ready = write_note(
                kb_dir,
                author_role="implementer",
                project_id="fsm-game",
                kind="gotcha",
                title="Clamp camera zoom",
                body="Keep zoom >= 0.25 to avoid NaN projection.",
                feature_id="feat-with-notes",
                promotion_candidate=True,
                suggested_target="spec",
            )
            init_feature(repo, "feat-with-notes", difficulty="low", config=cfg)
            advance_feature(repo, "feat-with-notes", config=cfg, kb_dir=kb_dir)  # SPEC_READY
            advance_feature(repo, "feat-with-notes", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-with-notes", config=cfg, kb_dir=kb_dir)  # VERIFYING
            advance_feature(repo, "feat-with-notes", config=cfg, kb_dir=kb_dir)  # REVIEWING
            st_ready_notes = advance_feature(repo, "feat-with-notes", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_ready_notes["state"], "FEATURE_READY")
            self.assertIn("episodic_promotion_summary", st_ready_notes)
            summary_ready = st_ready_notes["episodic_promotion_summary"]
            self.assertEqual(summary_ready["count"], 1)
            self.assertEqual(summary_ready["candidates"][0]["note_id"], n_ready["note_id"])

            # state.json does NOT persist episodic_promotion_summary
            persisted = json.loads((repo / "specs" / "feat-with-notes" / "state.json").read_text(encoding="utf-8"))
            self.assertNotIn("episodic_promotion_summary", persisted)

            # 3. With active episodic notes -> fail_feature reaching ESCALATED attaches summary
            n_fail = write_note(
                kb_dir,
                author_role="implementer",
                project_id="fsm-game",
                kind="failure_postmortem",
                title="Allocator deadlock on worker shutdown",
                body="Join audio thread before tearing down arena.",
                feature_id="feat-esc-notes",
                suggested_target="runbook",
            )
            init_feature(repo, "feat-esc-notes", difficulty="low", config=cfg)
            advance_feature(repo, "feat-esc-notes", config=cfg, kb_dir=kb_dir)  # SPEC_READY
            advance_feature(repo, "feat-esc-notes", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-esc-notes", config=cfg, kb_dir=kb_dir)  # VERIFYING
            st_dbg_notes = fail_feature(repo, "feat-esc-notes", reason="deadlock 1", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_dbg_notes["state"], "DEBUGGING")
            # Active failure_postmortem triggers summary even on retry failure
            self.assertIn("episodic_promotion_summary", st_dbg_notes)

            advance_feature(repo, "feat-esc-notes", config=cfg, kb_dir=kb_dir)  # IMPLEMENTING
            advance_feature(repo, "feat-esc-notes", config=cfg, kb_dir=kb_dir)  # VERIFYING
            st_esc_notes = fail_feature(repo, "feat-esc-notes", reason="deadlock 2", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_esc_notes["state"], "ESCALATED")
            self.assertIn("episodic_promotion_summary", st_esc_notes)
            self.assertEqual(st_esc_notes["episodic_promotion_summary"]["candidates"][0]["note_id"], n_fail["note_id"])

            # events.jsonl logged episodic_promotion_summary
            events = [
                json.loads(line)
                for line in (repo / "workflow" / "logs" / "events.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            esc_events = [e for e in events if e.get("feature_id") == "feat-esc-notes" and e.get("to_state") == "ESCALATED"]
            self.assertEqual(len(esc_events), 1)
            self.assertIn("episodic_promotion_summary", esc_events[0])

            # 4. Non-candidate gotcha does NOT attach on retry failure, only on ESCALATED
            write_note(
                kb_dir,
                author_role="implementer",
                project_id="fsm-game",
                kind="gotcha",
                title="Minor non-candidate gotcha",
                body="Just a reminder.",
                feature_id="feat-retry-quiet",
                promotion_candidate=False,
            )
            init_feature(repo, "feat-retry-quiet", difficulty="low", config=cfg)
            advance_feature(repo, "feat-retry-quiet", config=cfg, kb_dir=kb_dir)
            advance_feature(repo, "feat-retry-quiet", config=cfg, kb_dir=kb_dir)
            advance_feature(repo, "feat-retry-quiet", config=cfg, kb_dir=kb_dir)
            st_dbg_quiet = fail_feature(repo, "feat-retry-quiet", reason="retry 1", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_dbg_quiet["state"], "DEBUGGING")
            self.assertNotIn("episodic_promotion_summary", st_dbg_quiet)
            advance_feature(repo, "feat-retry-quiet", config=cfg, kb_dir=kb_dir)
            advance_feature(repo, "feat-retry-quiet", config=cfg, kb_dir=kb_dir)
            st_esc_quiet = fail_feature(repo, "feat-retry-quiet", reason="escalate", config=cfg, kb_dir=kb_dir)
            self.assertEqual(st_esc_quiet["state"], "ESCALATED")
            self.assertIn("episodic_promotion_summary", st_esc_quiet)

    def test_vector_delete_runs_post_commit_without_nested_transaction_and_promote_draft_rejects_directory_target(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = self._make_repo(root, "vec-post", "VecPost")
            kb_dir = root / ".workflow-kb"
            embedder = _HashEmbedder()

            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                real_backend = SqliteBlobVectorBackend(conn)
                delete_events: list[tuple[str, list[str], bool, int]] = []

                class _SpyBackend:
                    backend_name = "sqlite_blob"

                    def ensure_space(self, space_id: str, modality: str, model_id: str, dims: int) -> None:
                        real_backend.ensure_space(space_id, modality, model_id, dims)

                    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int:
                        return real_backend.upsert(space_id, records)

                    def list_spaces(self) -> list[dict[str, object]]:
                        return real_backend.list_spaces()

                    def search_filtered(
                        self, space_id: str, query_vector: list[float], candidate_chunk_ids: set[str], top_k: int
                    ) -> list[tuple[str, float]]:
                        return real_backend.search_filtered(space_id, query_vector, candidate_chunk_ids, top_k)

                    def delete(self, space_id: str, chunk_ids: list[str]) -> int:
                        remaining_chunks = int(
                            conn.execute(
                                f"SELECT COUNT(*) FROM chunks WHERE chunk_id IN ({','.join('?' for _ in chunk_ids)})",
                                chunk_ids,
                            ).fetchone()[0]
                        )
                        delete_events.append((space_id, list(chunk_ids), conn.in_transaction, remaining_chunks))
                        return real_backend.delete(space_id, chunk_ids)

                spy = _SpyBackend()
                n1 = write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="vec-post",
                    kind="gotcha",
                    title="Retract post-commit check",
                    body="Lockstep vector test 1.",
                    vector_backend=spy,
                    embedder=embedder,
                    conn=conn,
                )
                n2 = write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="vec-post",
                    kind="gotcha",
                    title="GC post-commit check",
                    body="Lockstep vector test 2.",
                    ttl_days=5,
                    vector_backend=spy,
                    embedder=embedder,
                    conn=conn,
                )
                n3 = write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="vec-post",
                    kind="gotcha",
                    title="Promote post-commit check",
                    body="Lockstep vector test 3.",
                    vector_backend=spy,
                    embedder=embedder,
                    conn=conn,
                )

                # Directory target on promote_draft must raise ValueError, not IsADirectoryError
                dir_target = repo / "specs" / "feat-dir" / "notes.md"
                dir_target.mkdir(parents=True)
                cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
                with self.assertRaises(ValueError):
                    promote_draft(
                        kb_dir,
                        agent_role="coordinator",
                        repo_root=repo,
                        note_ids=[n3["note_id"]],
                        target_relative="specs/feat-dir/notes.md",
                        config=cfg,
                        write_mode="append",
                    )
                with self.assertRaises(ValueError):
                    promote_draft(
                        kb_dir,
                        agent_role="coordinator",
                        repo_root=repo,
                        note_ids=[n3["note_id"]],
                        target_relative="specs/feat-dir/notes.md",
                        config=cfg,
                        write_mode="new_version",
                    )

                # 1. retract_note deletes backend vectors strictly after SQLite commit
                retract_note(
                    kb_dir,
                    agent_role="implementer",
                    note_id=n1["note_id"],
                    reason="stale",
                    vector_backend=spy,
                    conn=conn,
                )
                self.assertEqual(len(delete_events), 1)
                self.assertEqual(delete_events[-1][1], [n1["note_id"]])
                self.assertFalse(delete_events[-1][2], "vector_backend.delete must run outside SQLite transaction")
                self.assertEqual(delete_events[-1][3], 0)

                # 2. gc_expired deletes backend vectors strictly after SQLite commit
                future = datetime.now(timezone.utc) + timedelta(days=10)
                gc_expired(kb_dir, now_utc=future, vector_backend=spy, conn=conn)
                self.assertEqual(len(delete_events), 2)
                self.assertEqual(delete_events[-1][1], [n2["note_id"]])
                self.assertFalse(delete_events[-1][2])
                self.assertEqual(delete_events[-1][3], 0)

                # 3. promote_mark deletes backend vectors strictly after SQLite commit
                target_file = repo / "specs" / "feat-dir" / "promoted.md"
                target_file.write_text("# Promoted\n", encoding="utf-8")
                promote_mark(
                    kb_dir,
                    agent_role="coordinator",
                    repo_root=repo,
                    note_ids=[n3["note_id"]],
                    promoted_to_relative="specs/feat-dir/promoted.md",
                    vector_backend=spy,
                    conn=conn,
                )
                self.assertEqual(len(delete_events), 3)
                self.assertEqual(delete_events[-1][1], [n3["note_id"]])
                self.assertFalse(delete_events[-1][2])
                self.assertEqual(delete_events[-1][3], 0)

                # 4. replay_episodic_log deletes stale episodic vectors strictly after SQLite commit
                write_note(
                    kb_dir,
                    author_role="implementer",
                    project_id="vec-post",
                    kind="gotcha",
                    title="Replay post-commit check",
                    body="Active note for replay.",
                    vector_backend=spy,
                    embedder=embedder,
                    conn=conn,
                )
                prev_len = len(delete_events)
                replay_episodic_log(kb_dir, conn, vector_backend=spy, embedder=embedder)
                self.assertEqual(len(delete_events), prev_len + 1)
                self.assertFalse(delete_events[-1][2])
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
