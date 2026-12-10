from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from typing import Any

from workflow.config_loader import load_project_config
from workflow.knowledge.chunkers import (
    ChunkRecord,
    chunk_asset_manifest,
    chunk_interface_file,
    chunk_markdown_file,
)
from workflow.knowledge.indexer import index_repo, index_workspace
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.vector_backend import SqliteBlobVectorBackend

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class MockDeterministicEmbedder:
    """Deterministic stdlib-only embedder that records all embedded texts."""

    space_id = "text_default"
    modality = "text"
    model_id = "mock-deterministic-8d"
    dims = 8

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    @property
    def total_embedded(self) -> int:
        return sum(len(batch) for batch in self.calls)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        out: list[list[float]] = []
        for text in texts:
            digest = hashlib.sha256(text.encode("utf-8")).digest()
            vec = [((b / 255.0) * 2.0 - 1.0) for b in digest[: self.dims]]
            if not any(vec):
                vec[0] = 1.0
            out.append(vec)
        return out


def _write_text(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _write_project_yaml(
    repo: Path,
    *,
    project_id: str,
    project_name: str,
    project_type: str = "game",
    extra_lines: list[str] | None = None,
) -> None:
    lines = [
        "schema_version: 2",
        f"project_id: {project_id}",
        f'project_name: "{project_name}"',
        f"project_type: {project_type}",
        'specs_dir: "specs"',
    ]
    if extra_lines:
        lines.extend(extra_lines)
    _write_text(repo / "workflow" / "project.yaml", "\n".join(lines) + "\n")


class TestKnowledgeChunkersAndIndexer(unittest.TestCase):
    def test_markdown_chunker_headings_fenced_code_duplicates_splits_and_edges(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            _write_project_yaml(repo, project_id="demo-game", project_name="Demo Game")
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)

            # 1. Complex spec with valid frontmatter, fenced blocks, duplicate headings,
            #    oversized section (>3600 chars), links, and asset references.
            long_para_a = "Alpha combat rule details. " * 90  # ~2430 chars
            long_para_b = "Beta combat rule details. " * 90  # ~2340 chars
            spec_md = (
                "---\n"
                'summary: "Core combat status specification."\n'
                "module_id: combat\n"
                'supersedes: "docs/adr/old-combat.md"\n'
                "depends_on:\n"
                '  - "docs/adr/a.md"\n'
                "tags: [combat, determinism]\n"
                "---\n"
                "# Combat System\n\n"
                "See [Architecture](../../docs/strategic/pillars/p.md) and asset demo-game:sfx:cast-hit.\n\n"
                "```python\n"
                "# fake heading inside backtick fence\n"
                "def cast():\n"
                "    return True\n"
                "```\n\n"
                "~~~\n"
                "# fake heading inside tilde fence\n"
                "~~~\n\n"
                "## Notes\n\n"
                "First notes section.\n\n"
                "## Notes\n\n"
                "Second duplicate notes section.\n\n"
                "## Long Rules\n\n"
                f"{long_para_a}\n\n"
                f"{long_para_b}\n"
            )
            spec_file = _write_text(repo / "specs" / "feat-1" / "spec.md", spec_md)
            spec_chunks = chunk_markdown_file(repo, spec_file, cfg, scan_tag="specs")

            self.assertTrue(all(isinstance(c, ChunkRecord) for c in spec_chunks))
            self.assertTrue(all(c.doc_type == "spec" and c.kb_level == "L3" for c in spec_chunks))
            self.assertTrue(all(c.feature_id == "feat-1" for c in spec_chunks))
            self.assertTrue(all(c.module_id == "combat" for c in spec_chunks))

            headings = [c.title for c in spec_chunks]
            self.assertNotIn("fake heading inside backtick fence", headings)
            self.assertNotIn("fake heading inside tilde fence", headings)

            chunk_ids = [c.chunk_id for c in spec_chunks]
            self.assertIn("demo-game:md:specs/feat-1/spec.md#combat-system", chunk_ids)
            self.assertIn("demo-game:md:specs/feat-1/spec.md#combat-system/notes", chunk_ids)
            self.assertIn("demo-game:md:specs/feat-1/spec.md#combat-system/notes~2", chunk_ids)

            split_chunks = [c for c in spec_chunks if "#p" in c.chunk_id]
            self.assertGreaterEqual(len(split_chunks), 2)
            self.assertIn("demo-game:md:specs/feat-1/spec.md#combat-system/long-rules#p1", [c.chunk_id for c in split_chunks])
            self.assertIn("demo-game:md:specs/feat-1/spec.md#combat-system/long-rules#p2", [c.chunk_id for c in split_chunks])
            for sc in split_chunks:
                self.assertEqual(sc.parent_chunk_id, "demo-game:md:specs/feat-1/spec.md#combat-system")
                self.assertLessEqual(len(sc.body), 3600)

            root_chunk = next(c for c in spec_chunks if c.chunk_id.endswith("#combat-system"))
            self.assertEqual(root_chunk.summary, "Core combat status specification.")
            self.assertIn(("combat", "tag"), root_chunk.tags)
            self.assertIn(("determinism", "tag"), root_chunk.tags)
            self.assertIn(("specs", "scan_root"), root_chunk.tags)
            self.assertIn(("LINKS_TO", "docs/strategic/pillars/p.md"), root_chunk.edges)
            self.assertIn(("SUPERSEDES", "docs/adr/old-combat.md"), root_chunk.edges)
            self.assertIn(("DEPENDS_ON", "docs/adr/a.md"), root_chunk.edges)
            self.assertIn(("REFERENCES_ASSET", "demo-game:sfx:cast-hit"), root_chunk.edges)

            # 2. Malformed frontmatter must not crash
            malformed_file = _write_text(
                repo / "docs" / "adr" / "a.md",
                "---\n\tbad_tab: [unclosed\n---\n# ADR Decision\n\nUse deterministic PRNG.\n",
            )
            adr_chunks = chunk_markdown_file(repo, malformed_file, cfg)
            self.assertEqual(len(adr_chunks), 1)
            self.assertEqual(adr_chunks[0].doc_type, "adr")
            self.assertEqual(adr_chunks[0].kb_level, "L3")
            self.assertEqual(adr_chunks[0].title, "ADR Decision")

            # 3. L0 / L1 / L2 strategic hierarchy classification
            idx_file = _write_text(repo / "docs" / "strategic" / "INDEX.md", "# Strategic Index\n\nHub.\n")
            pil_file = _write_text(repo / "docs" / "strategic" / "pillars" / "p.md", "# Pillar One\n\nRule.\n")
            top_file = _write_text(repo / "docs" / "strategic" / "topics" / "t.md", "# Topic One\n\nLore.\n")

            idx_c = chunk_markdown_file(repo, idx_file, cfg)[0]
            pil_c = chunk_markdown_file(repo, pil_file, cfg)[0]
            top_c = chunk_markdown_file(repo, top_file, cfg)[0]

            self.assertEqual((idx_c.doc_type, idx_c.kb_level), ("strategic_doc", "L0"))
            self.assertEqual((pil_c.doc_type, pil_c.kb_level), ("strategic_doc", "L1"))
            self.assertEqual((top_c.doc_type, top_c.kb_level), ("strategic_doc", "L2"))

    def test_asset_manifest_chunker_canonical_embedding_and_error_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve()
            healthy = ws / "GameSeeds" / "HealthyGame"
            broken = ws / "GameSeeds" / "BrokenGame"

            _write_project_yaml(
                healthy,
                project_id="healthy-game",
                project_name="Healthy Game",
                extra_lines=[
                    "asset_profile:",
                    '  manifest_path: "docs/art/asset-manifest.yaml"',
                    '  art_bible_path: "docs/art/art-bible.md"',
                    '  universe_canon_ref: "arcane-realms"',
                    '  engine: "godot4"',
                    '  style_pillars: ["ink-lines", "warm-lanterns"]',
                    '  allowed_licenses: ["CC0", "MIT"]',
                    '  disallowed_licenses: ["CC-BY-NC"]',
                    '  budget_posture: "indie_lean"',
                ],
            )
            _write_text(
                healthy / "docs" / "art" / "art-bible.md",
                "# Healthy Game Art Bible\n\nMuted charcoal inks paired with warm amber spell glow.\n",
            )
            _write_text(
                healthy / "docs" / "art" / "asset-manifest.yaml",
                "\n".join(
                    [
                        "schema_version: 1",
                        "project_id: healthy-game",
                        'project_name: "Healthy Game"',
                        'universe: "arcane-realms"',
                        'updated_at: "2026-12-09T12:00:00Z"',
                        "target_milestone: M1",
                        "assets:",
                        '  - id: "healthy-game:2d_sprite:ember-mage"',
                        '    name: "Ember Mage Sprite"',
                        '    asset_class: "character_sprites"',
                        '    medium: "2d_sprite"',
                        '    milestone_tier: "M1"',
                        '    status: "ready"',
                        '    summary: "Playable mage sprite sheet with cast and idle frames."',
                        "    characteristics:",
                        '      format: "PNG atlas"',
                        '      dimensions_or_budget: "64x64 px"',
                        '      engine_notes: "Godot 4 AnimatedSprite2D"',
                        '      loop_or_rig: "8-frame loop"',
                        '      accessibility_notes: "High contrast cloak silhouette"',
                        "    style:",
                        '      palette_mood: "Warm ember highlights on charcoal ink"',
                        '      style_tags: ["hand-inked", "dark-fantasy"]',
                        '      permanence_scope: "universe"',
                        '      permanence_ref: "canon-ember-mage"',
                        '    tier0_fallback: "Procedural indigo capsule"',
                        "    generation_options:",
                        '      - lane: "cloud_ai_api"',
                        '        feasibility: "high"',
                        '        estimated_cost_usd: "$99.99"',
                        '        estimated_effort: "4h"',
                        '        consistency_risk: "low"',
                        "    ready_made_candidates:",
                        '      - title: "Pack A"',
                        '        source: "itch.io"',
                        '        license: "CC0"',
                        '        price_usd: "$42.50"',
                        '        fit_verdict: "direct_fit"',
                        '    selected_lane: "cloud_ai_api"',
                        '    repo_paths: ["assets/sprites/ember_mage.png"]',
                        "    provenance:",
                        '      source: "in-house"',
                        '      license: "CC0"',
                        "      attribution_required: false",
                        '    tags: ["mage", "player"]',
                        '    feature_refs: ["feat-mage"]',
                        "",
                    ]
                ),
            )

            cfg = load_project_config(healthy, workflow_root=WORKFLOW_ROOT)
            chunks, errs = chunk_asset_manifest(healthy, cfg)
            self.assertEqual(errs, [])
            by_id = {c.chunk_id: c for c in chunks}
            self.assertIn("healthy-game:2d_sprite:ember-mage", by_id)
            self.assertIn("healthy-game:asset_profile", by_id)

            asset_chunk = by_id["healthy-game:2d_sprite:ember-mage"]
            self.assertEqual(asset_chunk.doc_type, "game_asset")
            self.assertEqual(asset_chunk.kb_level, "asset")
            self.assertEqual(asset_chunk.universe, "arcane-realms")
            self.assertEqual(asset_chunk.engine, "godot4")
            self.assertEqual(asset_chunk.asset_status, "ready")
            self.assertEqual(asset_chunk.permanence_scope, "universe")
            self.assertEqual(asset_chunk.permanence_ref, "canon-ember-mage")
            self.assertEqual(asset_chunk.selected_lane, "cloud_ai_api")
            self.assertEqual(asset_chunk.license, "CC0")
            self.assertEqual(asset_chunk.attribution_required, 0)
            self.assertEqual(asset_chunk.has_repo_files, 1)

            # Verify canonical ROADMAP.md §3 embed_text and exclusion of volatile fields
            et = asset_chunk.embed_text
            self.assertIn("Game: Healthy Game (healthy-game) | Universe: arcane-realms | Engine: godot4", et)
            self.assertIn("Asset: Ember Mage Sprite | Class: character_sprites | Medium: 2d_sprite | Tier: M1", et)
            self.assertIn("Purpose: Playable mage sprite sheet with cast and idle frames.", et)
            self.assertIn("Characteristics: format=PNG atlas; budget=64x64 px;", et)
            self.assertIn("Style: mood=Warm ember highlights on charcoal ink; tags=hand-inked, dark-fantasy; permanence=universe (canon-ember-mage)", et)
            self.assertIn("Tier-0 Fallback: Procedural indigo capsule", et)
            self.assertIn("Tags: mage, player", et)
            for volatile in ("ready", "$99.99", "assets/sprites/ember_mage.png", "2026-12-09T12:00:00Z", "$42.50"):
                self.assertNotIn(volatile, et)
            self.assertNotIn("None", et)
            self.assertNotIn("N/A", et)

            # Verify all 18 metadata fields from ROADMAP.md §4
            meta = json.loads(asset_chunk.metadata_json)
            expected_18 = {
                "doc_type",
                "project_id",
                "universe",
                "engine",
                "medium",
                "asset_class",
                "milestone_tier",
                "status",
                "permanence_scope",
                "permanence_ref",
                "selected_lane",
                "license",
                "attribution_required",
                "has_repo_files",
                "style_tags",
                "tags",
                "updated_at",
                "content_hash",
            }
            self.assertTrue(expected_18.issubset(set(meta.keys())))
            self.assertEqual(meta["status"], "ready")
            self.assertTrue(meta["has_repo_files"])
            self.assertFalse(meta["attribution_required"])

            media_refs = json.loads(asset_chunk.media_refs_json)
            self.assertEqual(media_refs, [{"path": "assets/sprites/ember_mage.png", "modality": "image"}])

            profile_chunk = by_id["healthy-game:asset_profile"]
            self.assertEqual(profile_chunk.doc_type, "game_asset_profile")
            self.assertEqual(profile_chunk.kb_level, "asset")
            self.assertIn("Muted charcoal inks", profile_chunk.body)

            # BrokenGame has an invalid manifest AND valid markdown
            _write_project_yaml(broken, project_id="broken-game", project_name="Broken Game")
            _write_text(broken / "docs" / "design" / "loop.md", "# Core Loop\n\nStill valid markdown.\n")
            _write_text(
                broken / "docs" / "art" / "asset-manifest.yaml",
                "schema_version: 99\nproject_id: wrong-id\n",
            )

            kb_dir = ws / ".workflow-kb"
            report = index_workspace(ws, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(report["repos_scanned"], 2)
            self.assertGreaterEqual(len(report["errors"]), 1)

            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                healthy_assets = conn.execute(
                    "SELECT chunk_id FROM chunks WHERE project_id = 'healthy-game' AND doc_type = 'game_asset'"
                ).fetchall()
                self.assertEqual([r["chunk_id"] for r in healthy_assets], ["healthy-game:2d_sprite:ember-mage"])

                broken_assets = conn.execute(
                    "SELECT chunk_id FROM chunks WHERE project_id = 'broken-game' AND doc_type = 'game_asset'"
                ).fetchall()
                self.assertEqual(broken_assets, [])

                broken_md = conn.execute(
                    "SELECT chunk_id FROM chunks WHERE project_id = 'broken-game' AND doc_type = 'design_doc'"
                ).fetchall()
                self.assertEqual(len(broken_md), 1)
            finally:
                conn.close()

    def test_interface_chunker_cpp_headers_and_json_schemas(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            _write_project_yaml(repo, project_id="coreengine", project_name="CoreEngine", project_type="library")
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)

            hpp_file = _write_text(
                repo / "core" / "interfaces" / "rng.hpp",
                "\n".join(
                    [
                        "#pragma once",
                        "#include <cstdint>",
                        "",
                        "namespace core {",
                        "// Brace in comment: { } should not confuse parser",
                        "struct ForwardDecl;",
                        "",
                        "struct DeterministicRNG {",
                        "    uint64_t state;",
                        "    uint64_t next_u64();",
                        "};",
                        "",
                        "class StreamMixer {",
                        "public:",
                        "    void seed(uint64_t s);",
                        "};",
                        "} // namespace core",
                        "",
                    ]
                ),
            )
            hpp_chunks = chunk_interface_file(repo, hpp_file, cfg)
            self.assertTrue(all(c.doc_type == "interface_contract" and c.kb_level == "interface" for c in hpp_chunks))
            hpp_ids = {c.chunk_id: c for c in hpp_chunks}
            self.assertIn("coreengine:iface:core/interfaces/rng.hpp#file", hpp_ids)
            self.assertTrue(any("DeterministicRNG" in cid for cid in hpp_ids))
            self.assertTrue(any("StreamMixer" in cid for cid in hpp_ids))
            self.assertFalse(any("ForwardDecl" in cid for cid in hpp_ids))

            schema_file = _write_text(
                repo / "workflow" / "schemas" / "demo.schema.json",
                json.dumps(
                    {
                        "$schema": "https://json-schema.org/draft/2020-12/schema",
                        "title": "Demo Contract",
                        "type": "object",
                        "properties": {"name": {"type": "string"}},
                        "$defs": {
                            "rng_config": {
                                "type": "object",
                                "required": ["seed"],
                                "properties": {"seed": {"type": "integer"}},
                            },
                            "status_enum": {"type": "string", "enum": ["ok", "fail"]},
                        },
                    },
                    indent=2,
                ),
            )
            schema_chunks = chunk_interface_file(repo, schema_file, cfg)
            self.assertTrue(all(c.doc_type == "interface_contract" and c.kb_level == "interface" for c in schema_chunks))
            schema_ids = {c.chunk_id for c in schema_chunks}
            self.assertIn("coreengine:iface:workflow/schemas/demo.schema.json#file", schema_ids)
            self.assertIn("coreengine:iface:workflow/schemas/demo.schema.json#rng_config", schema_ids)
            self.assertIn("coreengine:iface:workflow/schemas/demo.schema.json#status_enum", schema_ids)

    def test_incremental_sync_tombstones_vector_sync_and_disabled_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "GameSeeds" / "SyncDemo"
            _write_project_yaml(repo, project_id="sync-demo", project_name="Sync Demo")
            doc_a = _write_text(
                repo / "docs" / "design" / "combat.md",
                "# Combat\n\nInitial combat text. See [Net ADR](../adr/001-net.md).\n\n## Damage\n\nInitial damage formula.\n",
            )
            doc_b = _write_text(
                repo / "docs" / "adr" / "001-net.md",
                "# ADR 001\n\nDeterministic lockstep.\n",
            )

            kb_dir = root / "isolated-kb"
            db_path = kb_paths(kb_dir)["db_path"]
            conn = open_kb_connection(db_path)
            try:
                backend = SqliteBlobVectorBackend(conn)
                embedder = MockDeterministicEmbedder()

                # 1. Initial index
                r1 = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=embedder,
                )
                self.assertFalse(r1["skipped"])
                self.assertGreaterEqual(r1["chunks_upserted"], 3)
                self.assertEqual(r1["vectors_upserted"], r1["chunks_upserted"])
                initial_embeds = embedder.total_embedded
                self.assertEqual(initial_embeds, r1["chunks_upserted"])

                # Verify FTS5 indexing and chunk_edges.dst_chunk_id resolution
                fts_hits = conn.execute(
                    "SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH 'lockstep'"
                ).fetchall()
                self.assertEqual([r["chunk_id"] for r in fts_hits], ["sync-demo:md:docs/adr/001-net.md#adr-001"])

                edge_row = conn.execute(
                    """
                    SELECT dst_chunk_id FROM chunk_edges
                    WHERE src_chunk_id = 'sync-demo:md:docs/design/combat.md#combat'
                      AND edge_type = 'LINKS_TO'
                      AND dst_ref = 'docs/adr/001-net.md'
                    """
                ).fetchone()
                self.assertIsNotNone(edge_row)
                self.assertEqual(edge_row["dst_chunk_id"], "sync-demo:md:docs/adr/001-net.md#adr-001")

                # Seed an episodic chunk to verify canonical sync/tombstoning NEVER deletes it
                conn.execute(
                    """
                    INSERT INTO chunks (
                        chunk_id, project_id, project_name, project_type, authority,
                        doc_type, kb_level, rel_path, title, summary, body, embed_text,
                        est_tokens, content_hash, updated_at
                    ) VALUES (
                        'ep:sync-demo:20261210-1234abcd', 'sync-demo', 'Sync Demo', 'game', 'episodic',
                        'episodic_note', 'episodic', NULL, 'Gotcha', 'Watch lockstep', 'Watch lockstep',
                        'Watch lockstep', 3, 'ephash1', '2026-12-10T00:00:00Z'
                    )
                    """
                )
                conn.commit()

                # 2. Second run with no changes -> skips everything, 0 re-embeds
                r2 = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=embedder,
                )
                self.assertGreater(r2["files_skipped"], 0)
                self.assertEqual(r2["chunks_upserted"], 0)
                self.assertEqual(embedder.total_embedded, initial_embeds)

                # 3. Modify only one section of doc_a -> re-embeds ONLY that 1 changed chunk
                _write_text(
                    doc_a,
                    "# Combat\n\nInitial combat text. See [Net ADR](../adr/001-net.md).\n\n## Damage\n\nUpdated critical damage formula.\n",
                )
                r3 = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=embedder,
                )
                self.assertEqual(r3["chunks_upserted"], 1)
                self.assertEqual(r3["vectors_upserted"], 1)
                self.assertEqual(embedder.total_embedded, initial_embeds + 1)

                # 4. Delete doc_b -> removes indexed_files, chunks, chunks_fts, and chunk_vectors rows
                doc_b.unlink()
                r4 = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=embedder,
                )
                self.assertEqual(r4["files_deleted"], 1)
                self.assertGreaterEqual(r4["chunks_deleted"], 1)
                self.assertGreaterEqual(r4["vectors_deleted"], 1)

                adr_id = "sync-demo:md:docs/adr/001-net.md#adr-001"
                self.assertIsNone(
                    conn.execute(
                        "SELECT 1 FROM indexed_files WHERE project_id = 'sync-demo' AND rel_path = 'docs/adr/001-net.md'"
                    ).fetchone()
                )
                self.assertIsNone(conn.execute("SELECT 1 FROM chunks WHERE chunk_id = ?", (adr_id,)).fetchone())
                self.assertIsNone(conn.execute("SELECT 1 FROM chunks_fts WHERE chunk_id = ?", (adr_id,)).fetchone())
                self.assertIsNone(conn.execute("SELECT 1 FROM chunk_vectors WHERE chunk_id = ?", (adr_id,)).fetchone())

                edge_after_delete = conn.execute(
                    """
                    SELECT dst_chunk_id FROM chunk_edges
                    WHERE src_chunk_id = 'sync-demo:md:docs/design/combat.md#combat'
                      AND edge_type = 'LINKS_TO'
                      AND dst_ref = 'docs/adr/001-net.md'
                    """
                ).fetchone()
                self.assertIsNotNone(edge_after_delete)
                self.assertIsNone(edge_after_delete["dst_chunk_id"])

                # Episodic chunk must remain untouched
                self.assertIsNotNone(
                    conn.execute(
                        "SELECT 1 FROM chunks WHERE chunk_id = 'ep:sync-demo:20261210-1234abcd'"
                    ).fetchone()
                )
            finally:
                conn.close()

            # 5. Disabled repo via knowledge_index.enabled: false (and no explicit knowledge_memory.enabled: true)
            disabled_repo = root / "GameSeeds" / "NoKb"
            _write_project_yaml(
                disabled_repo,
                project_id="nokb",
                project_name="No KB",
                extra_lines=["knowledge_index:", "  enabled: false"],
            )
            _write_text(disabled_repo / "docs" / "design" / "ignored.md", "# Ignored\n\nText.\n")
            r_dis = index_repo(disabled_repo, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(r_dis["skipped"])
            self.assertEqual(r_dis["chunks_upserted"], 0)

            # 6. Symlink escaping repo root must be rejected/skipped cleanly without indexing outside content
            outside_file = root / "secret_outside.md"
            _write_text(outside_file, "# Secret\n\nOutside repo content.\n")
            symlink_target = repo / "docs" / "design" / "escape.md"
            os.symlink(outside_file, symlink_target)
            r_sym = index_repo(repo, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT)
            self.assertGreaterEqual(len(r_sym["errors"]), 1)
            conn2 = open_kb_connection(db_path)
            try:
                esc_row = conn2.execute(
                    "SELECT 1 FROM chunks WHERE rel_path = 'docs/design/escape.md'"
                ).fetchone()
                self.assertIsNone(esc_row)
            finally:
                conn2.close()

    def test_embedding_or_vector_upsert_failure_does_not_commit_indexed_files_and_retries_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "GameSeeds" / "RetryVec"
            _write_project_yaml(repo, project_id="retry-vec", project_name="Retry Vec")
            _write_text(
                repo / "docs" / "design" / "physics.md",
                "# Physics\n\nFixed timestep solver.\n",
            )
            kb_dir = root / "isolated-kb"
            db_path = kb_paths(kb_dir)["db_path"]

            class _FailingEmbedder(MockDeterministicEmbedder):
                def embed_texts(self, texts: list[str]) -> list[list[float]]:
                    raise RuntimeError("transient embedding failure")

            conn = open_kb_connection(db_path)
            try:
                backend = SqliteBlobVectorBackend(conn)
                # 1. Embedder failure must leave indexed_files and chunks uncommitted
                with self.assertRaises(RuntimeError):
                    index_repo(
                        repo,
                        kb_dir=kb_dir,
                        workflow_root=WORKFLOW_ROOT,
                        vector_backend=backend,
                        embedder=_FailingEmbedder(),
                        conn=conn,
                    )
                self.assertIsNone(
                    conn.execute(
                        "SELECT 1 FROM indexed_files WHERE project_id = 'retry-vec' AND rel_path = 'docs/design/physics.md'"
                    ).fetchone()
                )
                self.assertEqual(
                    int(conn.execute("SELECT COUNT(*) FROM chunks WHERE project_id = 'retry-vec'").fetchone()[0]),
                    0,
                )

                # 2. Incremental full=False retry with working embedder succeeds
                working_embedder = MockDeterministicEmbedder()
                r_ok = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=working_embedder,
                    full=False,
                    conn=conn,
                )
                self.assertEqual(r_ok["files_indexed"], 2)
                self.assertGreaterEqual(r_ok["vectors_upserted"], 2)
                self.assertIsNotNone(
                    conn.execute(
                        "SELECT 1 FROM indexed_files WHERE project_id = 'retry-vec' AND rel_path = 'docs/design/physics.md'"
                    ).fetchone()
                )

                # 3. backend.upsert failure on a new file must also leave indexed_files uncommitted so full=False retries vectors
                _write_text(
                    repo / "docs" / "design" / "audio.md",
                    "# Audio\n\nStreaming voice pool.\n",
                )

                class _FailingUpsertBackend(SqliteBlobVectorBackend):
                    def upsert(self, space_id: str, records: list[tuple[str, str, list[float]]]) -> int:
                        raise RuntimeError("transient vector upsert failure")

                with self.assertRaises(RuntimeError):
                    index_repo(
                        repo,
                        kb_dir=kb_dir,
                        workflow_root=WORKFLOW_ROOT,
                        vector_backend=_FailingUpsertBackend(conn),
                        embedder=working_embedder,
                        full=False,
                        conn=conn,
                    )
                self.assertIsNone(
                    conn.execute(
                        "SELECT 1 FROM indexed_files WHERE project_id = 'retry-vec' AND rel_path = 'docs/design/audio.md'"
                    ).fetchone()
                )

                r_retry = index_repo(
                    repo,
                    kb_dir=kb_dir,
                    workflow_root=WORKFLOW_ROOT,
                    vector_backend=backend,
                    embedder=working_embedder,
                    full=False,
                    conn=conn,
                )
                self.assertEqual(r_retry["files_indexed"], 1)
                self.assertGreaterEqual(r_retry["vectors_upserted"], 1)
                self.assertIsNotNone(
                    conn.execute(
                        "SELECT 1 FROM chunk_vectors WHERE chunk_id = 'retry-vec:md:docs/design/audio.md#audio'"
                    ).fetchone()
                )
            finally:
                conn.close()

    def test_non_list_modalities_raises_value_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            repo = root / "GameSeeds" / "BadModalities"
            _write_project_yaml(
                repo,
                project_id="bad-mods",
                project_name="Bad Mods",
                extra_lines=["knowledge_memory:", '  modalities: "text"'],
            )
            kb_dir = root / "isolated-kb"
            with self.assertRaises(ValueError):
                index_repo(repo, kb_dir=kb_dir, workflow_root=WORKFLOW_ROOT)


if __name__ == "__main__":
    unittest.main()
