from __future__ import annotations

import hashlib
import json
import sqlite3
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.knowledge.policy import ScopeContext, resolve_scope
from workflow.knowledge.query import (
    kb_asset_search,
    kb_check_reuse,
    kb_fetch,
    kb_match_bundle,
    kb_query,
    kb_toc,
    sanitize_fts_query,
)
from workflow.knowledge.schema import open_kb_connection
from workflow.knowledge.vector_backend import NoopVectorBackend, SqliteBlobVectorBackend

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class DeterministicTestEmbedder:
    """Stdlib-only keyword-based embedder so vector cosine similarity is meaningful and deterministic."""

    space_id = "text_default"
    modality = "text"
    model_id = "mock-keyword-8d"
    dims = 8

    _BUCKETS = (
        ("rng", "determinism", "seed", "random"),
        ("audio", "sfx", "sound", "spell", "cast", "whoosh", "blast"),
        ("combat", "damage", "status", "fire", "arcane"),
        ("ui", "hud", "frame", "button", "icon", "panel"),
        ("fantasy", "dark", "medieval", "parchment", "eldoria"),
        ("cyber", "neon", "sci", "synth"),
        ("shader", "godot", "vfx", "particle"),
        ("hero", "character", "portrait", "sprite", "rig"),
    )

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            lower = text.lower()
            vec = [0.0] * self.dims
            for idx, keywords in enumerate(self._BUCKETS):
                vec[idx] = float(sum(lower.count(kw) for kw in keywords))
            if not any(vec):
                digest = hashlib.sha256(text.encode("utf-8")).digest()
                vec = [((b / 255.0) * 0.1 + 0.01) for b in digest[: self.dims]]
            out.append(vec)
        return out


def _insert_chunk(
    conn: sqlite3.Connection,
    *,
    chunk_id: str,
    project_id: str,
    project_name: str = "Project",
    project_type: str = "game",
    universe: str | None = None,
    authority: str = "canonical",
    doc_type: str = "spec",
    kb_level: str = "L3",
    rel_path: str | None = "docs/doc.md",
    heading_path: str | None = "Section",
    parent_chunk_id: str | None = None,
    module_id: str | None = None,
    feature_id: str | None = None,
    title: str = "Title",
    summary: str = "Summary",
    body: str = "Body text",
    embed_text: str | None = None,
    est_tokens: int | None = None,
    metadata: dict | None = None,
    engine: str | None = None,
    medium: str | None = None,
    asset_class: str | None = None,
    milestone_tier: str | None = None,
    asset_status: str | None = None,
    permanence_scope: str | None = None,
    permanence_ref: str | None = None,
    selected_lane: str | None = None,
    license_name: str | None = None,
    attribution_required: int | None = None,
    has_repo_files: int | None = None,
    tags: list[tuple[str, str]] | None = None,
    edges: list[tuple[str, str, str | None]] | None = None,
    updated_at: str = "2026-12-10T00:00:00Z",
) -> None:
    eff_embed = embed_text if embed_text is not None else f"{title}\n{summary}\n{body}"
    eff_tokens = est_tokens if est_tokens is not None else max(1, len(body) // 4)
    chash = hashlib.sha256(f"{chunk_id}:{body}".encode("utf-8")).hexdigest()
    meta_json = json.dumps(metadata or {}, sort_keys=True)
    tag_pairs = tags or []
    tags_text = " ".join(t for t, _ in tag_pairs)

    with conn:
        conn.execute(
            """
            INSERT INTO chunks (
                chunk_id, project_id, project_name, project_type, universe, authority,
                doc_type, kb_level, rel_path, heading_path, parent_chunk_id, module_id,
                feature_id, title, summary, body, embed_text, est_tokens, content_hash,
                modality, media_refs_json, metadata_json, engine, medium, asset_class,
                milestone_tier, asset_status, permanence_scope, permanence_ref,
                selected_lane, license, attribution_required, has_repo_files, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'text', '[]', ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                chunk_id,
                project_id,
                project_name,
                project_type,
                universe,
                authority,
                doc_type,
                kb_level,
                rel_path,
                heading_path,
                parent_chunk_id,
                module_id,
                feature_id,
                title,
                summary,
                body,
                eff_embed,
                eff_tokens,
                chash,
                meta_json,
                engine,
                medium,
                asset_class,
                milestone_tier,
                asset_status,
                permanence_scope,
                permanence_ref,
                selected_lane,
                license_name,
                attribution_required,
                has_repo_files,
                updated_at,
            ),
        )
        conn.execute(
            "INSERT INTO chunks_fts (chunk_id, title, heading_path, summary, body, tags_text) VALUES (?, ?, ?, ?, ?, ?)",
            (chunk_id, title, heading_path or "", summary, body, tags_text),
        )
        for tag, kind in tag_pairs:
            conn.execute(
                "INSERT OR IGNORE INTO chunk_tags (chunk_id, tag, tag_kind) VALUES (?, ?, ?)",
                (chunk_id, tag, kind),
            )
        for etype, dst_ref, dst_cid in edges or []:
            conn.execute(
                "INSERT OR IGNORE INTO chunk_edges (src_chunk_id, edge_type, dst_ref, dst_chunk_id) VALUES (?, ?, ?, ?)",
                (chunk_id, etype, dst_ref, dst_cid),
            )


def _index_all_vectors(
    conn: sqlite3.Connection,
    backend: SqliteBlobVectorBackend,
    embedder: DeterministicTestEmbedder,
) -> None:
    backend.ensure_space(embedder.space_id, embedder.modality, embedder.model_id, embedder.dims)
    rows = conn.execute("SELECT chunk_id, content_hash, embed_text FROM chunks ORDER BY chunk_id").fetchall()
    vecs = embedder.embed_texts([r["embed_text"] for r in rows])
    records = [(r["chunk_id"], r["content_hash"], v) for r, v in zip(rows, vecs)]
    backend.upsert(embedder.space_id, records)


class TestKnowledgeQuery(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_project_config(WORKFLOW_ROOT)

    def test_fts_sanitizer_handles_symbols_and_operator_edge_cases(self) -> None:
        conn = open_kb_connection(Path(":memory:"))
        self.addCleanup(conn.close)

        _insert_chunk(
            conn,
            chunk_id="coreengine:iface:rng.hpp#DeterministicRNG",
            project_id="coreengine",
            project_name="CoreEngine",
            project_type="library",
            doc_type="interface_contract",
            kb_level="interface",
            title="CoreEngine::DeterministicRNG",
            summary="Deterministic PRNG interface",
            body="class CoreEngine::DeterministicRNG provides seeded streams.",
        )
        _insert_chunk(
            conn,
            chunk_id="misspellcasters:sfx:spell-01",
            project_id="misspellcasters",
            project_name="Misspellcasters",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Spell Cast SFX",
            summary="Asset ref misspellcasters:sfx:spell-01 for fire spell.",
            body="Asset misspellcasters:sfx:spell-01 plays when casting.",
            medium="sfx",
            asset_status="ready",
        )
        _insert_chunk(
            conn,
            chunk_id="misspellcasters:spec:quote",
            project_id="misspellcasters",
            project_name="Misspellcasters",
            universe="eldoria",
            doc_type="spec",
            kb_level="L3",
            title="Quote Parser Note",
            summary="Handling unclosed quote in parser",
            body="Handles unclosed quote strings and AND OR NOT operators safely.",
        )

        scope = resolve_scope("coordinator", self.cfg)

        # Symbol with ::
        r_sym1 = kb_query(conn, scope, "CoreEngine::DeterministicRNG")
        self.assertEqual([h["chunk_id"] for h in r_sym1["results"]], ["coreengine:iface:rng.hpp#DeterministicRNG"])

        # Colon + hyphen asset ID
        r_sym2 = kb_query(conn, scope, "misspellcasters:sfx:spell-01")
        self.assertEqual([h["chunk_id"] for h in r_sym2["results"]], ["misspellcasters:sfx:spell-01"])

        # Unclosed quote
        r_quote = kb_query(conn, scope, '"unclosed quote')
        self.assertEqual([h["chunk_id"] for h in r_quote["results"]], ["misspellcasters:spec:quote"])

        # Reserved FTS5 keywords and empty parens
        r_ops = kb_query(conn, scope, "AND OR NOT ()")
        self.assertEqual([h["chunk_id"] for h in r_ops["results"]], ["misspellcasters:spec:quote"])

        # Empty query string
        r_empty = kb_query(conn, scope, "")
        self.assertEqual(r_empty["results"], [])
        self.assertEqual(sanitize_fts_query(""), "")
        self.assertEqual(sanitize_fts_query("() --- ::"), "")

        # Multi-term OR fallback when strict AND returns 0 hits
        r_or = kb_query(conn, scope, "DeterministicRNG nonexistenttoken")
        self.assertEqual([h["chunk_id"] for h in r_or["results"]], ["coreengine:iface:rng.hpp#DeterministicRNG"])

    def test_progressive_toc_hybrid_rrf_and_authority_ranking(self) -> None:
        conn = open_kb_connection(Path(":memory:"))
        self.addCleanup(conn.close)

        _insert_chunk(
            conn,
            chunk_id="game-a:md:docs/strategic/INDEX.md#overview",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            authority="canonical",
            doc_type="strategic_doc",
            kb_level="L0",
            rel_path="docs/strategic/INDEX.md",
            title="Game A Strategic Index",
            summary="L0 portfolio vision for Game A",
            body="Strategic L0 overview.",
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:md:docs/strategic/pillars/combat.md#pillars",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            authority="canonical",
            doc_type="strategic_doc",
            kb_level="L1",
            rel_path="docs/strategic/pillars/combat.md",
            title="Combat Pillar",
            summary="L1 deterministic combat pillar",
            body="Deterministic combat rules.",
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:spec:rng",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            authority="canonical",
            doc_type="spec",
            kb_level="L3",
            module_id="combat",
            title="RNG Determinism Spec",
            summary="Seeded RNG determinism for combat.",
            body="Use seeded deterministic rng for combat simulation.",
            est_tokens=42,
            tags=[("determinism", "tag"), ("combat", "tag")],
            edges=[("LINKS_TO", "coreengine:iface:rng", None), ("USED_BY_FEATURE", "feat-1", None)],
        )
        _insert_chunk(
            conn,
            chunk_id="ep:game-a:20261210-abcd1234",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            authority="episodic",
            doc_type="episodic_note",
            kb_level="episodic",
            rel_path=None,
            module_id="combat",
            title="RNG Determinism Spec",
            summary="Seeded RNG determinism for combat.",
            body="Use seeded deterministic rng for combat simulation.",
            est_tokens=42,
            tags=[("determinism", "tag"), ("combat", "tag")],
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:spec:other",
            project_id="game-b",
            project_name="Game B",
            universe="neon",
            authority="canonical",
            doc_type="spec",
            kb_level="L3",
            title="Neon UI Spec",
            summary="Cyber neon UI layout",
            body="Neon synth HUD panel layout.",
        )

        embedder = DeterministicTestEmbedder()
        backend = SqliteBlobVectorBackend(conn)
        _index_all_vectors(conn, backend, embedder)

        # 1. kb_toc respects implementer scope (no L0/L1, only game-a, episodic count = 1)
        imp_scope = resolve_scope("implementer", self.cfg, project_id="game-a", universe="eldoria")
        toc_imp = kb_toc(conn, imp_scope)
        self.assertEqual([p["project_id"] for p in toc_imp["projects"]], ["game-a"])
        self.assertEqual(toc_imp["l0_l1_docs"], [])
        self.assertEqual(toc_imp["episodic_counts"]["total"], 1)
        self.assertEqual(toc_imp["doc_type_counts"], {"episodic_note": 1, "spec": 1})

        # Implementer asking for game-b in kb_toc gets empty projects (no leakage)
        toc_imp_b = kb_toc(conn, imp_scope, project_id="game-b")
        self.assertEqual(toc_imp_b["projects"], [])

        # Coordinator sees both projects + L0/L1 pointers
        coord_scope = resolve_scope("coordinator", self.cfg)
        toc_coord = kb_toc(conn, coord_scope)
        self.assertEqual({p["project_id"] for p in toc_coord["projects"]}, {"game-a", "game-b"})
        self.assertEqual(len(toc_coord["l0_l1_docs"]), 2)

        # 2. kb_query compact cards, RRF fusion, and canonical (1.0) > episodic (0.85)
        res = kb_query(
            conn,
            imp_scope,
            "seeded deterministic rng combat",
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual(len(res["results"]), 2)
        first, second = res["results"]
        self.assertEqual(first["chunk_id"], "game-a:spec:rng")
        self.assertEqual(first["authority"], "canonical")
        self.assertEqual(first["edge_count"], 2)
        self.assertEqual(first["est_tokens"], 42)
        self.assertNotIn("body", first)
        self.assertNotIn("embed_text", first)

        self.assertEqual(second["chunk_id"], "ep:game-a:20261210-abcd1234")
        self.assertEqual(second["authority"], "episodic")
        self.assertEqual(second["badge"], "[EPISODIC — unverified]")
        self.assertGreater(first["score"], second["score"])

        # Exact RRF ratio check when both rank 1/2 identically in FTS and Vector:
        # first: 1.0 * (0.55/61 + 0.45/61) = 1/61; second: 0.85 * (0.55/62 + 0.45/62) = 0.85/62
        expected_first = round(1.0 * (0.55 / 61.0 + 0.45 / 61.0), 6)
        expected_second = round(0.85 * (0.55 / 62.0 + 0.45 / 62.0), 6)
        self.assertAlmostEqual(first["score"], expected_first, places=6)
        self.assertAlmostEqual(second["score"], expected_second, places=6)

        # Lexical-only fallback works with NoopVectorBackend
        res_lex = kb_query(conn, imp_scope, "deterministic rng", vector_backend=NoopVectorBackend())
        self.assertEqual(res_lex["results"][0]["chunk_id"], "game-a:spec:rng")

        # Vector-only mode works via SqliteBlobVectorBackend without FTS
        res_vec = kb_query(
            conn,
            imp_scope,
            "deterministic rng",
            mode="vector",
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual(res_vec["results"][0]["chunk_id"], "game-a:spec:rng")

    def test_kb_fetch_idor_denial_token_budget_neighbors_and_citation_callback(self) -> None:
        conn = open_kb_connection(Path(":memory:"))
        self.addCleanup(conn.close)

        _insert_chunk(
            conn,
            chunk_id="game-a:spec:parent",
            project_id="game-a",
            universe="eldoria",
            doc_type="spec",
            kb_level="L3",
            heading_path="Combat",
            title="Combat Overview",
            summary="Parent combat overview summary.",
            body="Combat overview body.",
            est_tokens=20,
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:spec:child",
            project_id="game-a",
            universe="eldoria",
            doc_type="spec",
            kb_level="L3",
            parent_chunk_id="game-a:spec:parent",
            heading_path="Combat > Status Effects",
            title="Status Effects",
            summary="Child status effects.",
            body="Status effects detail body.",
            est_tokens=50,
            edges=[
                ("LINKS_TO", "game-a:adr:001", "game-a:adr:001"),
                ("LINKS_TO", "game-b:spec:secret", "game-b:spec:secret"),  # out-of-scope edge target!
            ],
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:adr:001",
            project_id="game-a",
            universe="eldoria",
            doc_type="adr",
            kb_level="L3",
            title="ADR 001",
            summary="Status stack ADR.",
            body="ADR 001 body.",
            est_tokens=60,
        )
        _insert_chunk(
            conn,
            chunk_id="ep:game-a:20261210-11112222",
            project_id="game-a",
            universe="eldoria",
            authority="episodic",
            doc_type="episodic_note",
            kb_level="episodic",
            rel_path=None,
            title="Gotcha Note",
            summary="Gotcha about ticks.",
            body="Do not mutate status list during iteration.",
            est_tokens=40,
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:spec:huge",
            project_id="game-a",
            universe="eldoria",
            doc_type="spec",
            kb_level="L3",
            title="Huge Spec",
            summary="Very large spec.",
            body="X" * 2000,
            est_tokens=500,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:spec:secret",
            project_id="game-b",
            universe="neon",
            doc_type="spec",
            kb_level="L3",
            title="Secret Game B Spec",
            summary="Should never leak.",
            body="TOP_SECRET_GAME_B_BODY",
            est_tokens=20,
        )

        imp_scope = resolve_scope("implementer", self.cfg, project_id="game-a", universe="eldoria")
        cited_batches: list[list[str]] = []

        # 1. IDOR denial + budget overflow + citation callback
        fetched = kb_fetch(
            conn,
            imp_scope,
            [
                "game-b:spec:secret",
                "game-a:spec:child",
                "ep:game-a:20261210-11112222",
                "game-a:adr:001",
            ],
            token_budget=100,
            include_neighbors="parent",
            on_episodic_fetch=lambda ids: cited_batches.append(list(ids)),
        )
        self.assertEqual(fetched["denied_ids"], ["game-b:spec:secret"])
        self.assertEqual([c["chunk_id"] for c in fetched["chunks"]], ["game-a:spec:child", "ep:game-a:20261210-11112222"])
        self.assertEqual(fetched["omitted_ids"], ["game-a:adr:001"])
        self.assertNotIn("TOP_SECRET_GAME_B_BODY", json.dumps(fetched))
        self.assertEqual(cited_batches, [["ep:game-a:20261210-11112222"]])

        # Parent breadcrumb + summary attached
        child_chunk = fetched["chunks"][0]
        self.assertIsNotNone(child_chunk["parent"])
        self.assertEqual(child_chunk["parent"]["chunk_id"], "game-a:spec:parent")
        self.assertEqual(child_chunk["parent"]["heading_path"], "Combat")
        self.assertEqual(child_chunk["parent"]["summary"], "Parent combat overview summary.")

        # 2. edges_1hop only attaches scoped resolved 1-hop linked cards (excludes game-b:spec:secret)
        fetched_edges = kb_fetch(
            conn,
            imp_scope,
            ["game-a:spec:child"],
            token_budget=500,
            include_neighbors="edges_1hop",
        )
        neighbor_ids = [n["chunk_id"] for n in fetched_edges["chunks"][0]["neighbors"]]
        self.assertEqual(neighbor_ids, ["game-a:adr:001"])

        # 3. Single chunk exceeding budget returns truncated=True
        fetched_trunc = kb_fetch(
            conn,
            imp_scope,
            ["game-a:spec:huge"],
            token_budget=50,
        )
        self.assertEqual(len(fetched_trunc["chunks"]), 1)
        huge_out = fetched_trunc["chunks"][0]
        self.assertTrue(huge_out["truncated"])
        self.assertLess(len(huge_out["body"]), 2000)

        # 4. Budget is capped at scope.max_fetch_tokens (2500 for implementer)
        fetched_capped = kb_fetch(conn, imp_scope, ["game-a:adr:001"], token_budget=999999)
        self.assertEqual(fetched_capped["token_budget"], imp_scope.max_fetch_tokens)

    def test_asset_search_match_bundle_and_bidirectional_check_reuse_permanence(self) -> None:
        conn = open_kb_connection(Path(":memory:"))
        self.addCleanup(conn.close)

        # Asset profiles (for disallowed_licenses & engine)
        _insert_chunk(
            conn,
            chunk_id="game-a:asset_profile",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            doc_type="game_asset_profile",
            kb_level="asset",
            title="Game A Asset Profile",
            summary="Eldoria dark fantasy profile",
            body="Game A profile",
            engine="godot",
            metadata={
                "doc_type": "game_asset_profile",
                "project_id": "game-a",
                "universe": "eldoria",
                "engine": "godot",
                "allowed_licenses": ["CC0", "MIT", "custom_inhouse"],
                "disallowed_licenses": ["GPL-3.0", "NC-only"],
            },
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:asset_profile",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset_profile",
            kb_level="asset",
            title="Game B Asset Profile",
            summary="Eldoria companion game",
            body="Game B profile",
            engine="godot",
            metadata={
                "doc_type": "game_asset_profile",
                "project_id": "game-b",
                "universe": "eldoria",
                "engine": "godot",
                "allowed_licenses": ["CC0"],
                "disallowed_licenses": ["CC-BY-4.0", "GPL-3.0"],
            },
        )
        _insert_chunk(
            conn,
            chunk_id="game-c:asset_profile",
            project_id="game-c",
            project_name="Game C",
            universe="neon",
            doc_type="game_asset_profile",
            kb_level="asset",
            title="Game C Asset Profile",
            summary="Neon cyber game",
            body="Game C profile",
            engine="unity",
            metadata={
                "doc_type": "game_asset_profile",
                "project_id": "game-c",
                "universe": "neon",
                "engine": "unity",
                "allowed_licenses": ["CC0", "CC-BY-4.0"],
                "disallowed_licenses": ["GPL-3.0"],
            },
        )

        # Assets in Game A (eldoria, godot)
        _insert_chunk(
            conn,
            chunk_id="game-a:gui_hud:ui-frame",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Dark Fantasy UI Frame",
            summary="Ornate stone HUD frame for dark fantasy inventory.",
            body="Ornate dark fantasy HUD frame missing.",
            engine="godot",
            medium="gui_hud",
            asset_class="ui_frame",
            milestone_tier="mvp",
            asset_status="missing",
            permanence_scope="none",
            has_repo_files=0,
            tags=[("ui", "tag"), ("dark-fantasy", "style")],
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:sfx:fire-whoosh-missing",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Eldoria Fire Spell Whoosh",
            summary="Universe fire magic whoosh SFX.",
            body="Universe fire magic cast whoosh sfx.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="missing",
            permanence_scope="universe",
            permanence_ref="fire_magic",
            has_repo_files=0,
            tags=[("spell", "tag")],
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:2d_sprite:hero-ready",
            project_id="game-a",
            project_name="Game A",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Eldoria Hero Portrait Ready",
            summary="Shared Eldoria protagonist sprite ready in repo.",
            body="Hero character portrait sprite.",
            engine="godot",
            medium="2d_sprite",
            asset_class="character",
            milestone_tier="vertical_slice",
            asset_status="ready",
            permanence_scope="game",
            permanence_ref="eldoria_hero",
            license_name="CC0",
            has_repo_files=1,
            tags=[("hero", "tag"), ("hand-painted", "style")],
        )

        # Assets in Game B (eldoria, godot)
        _insert_chunk(
            conn,
            chunk_id="game-b:sfx:fire-exact-ref",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Eldoria Fire Blast Exact Ref",
            summary="Fire spell blast SFX sharing fire_magic canon.",
            body="Fire blast sound effect.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="universe",
            permanence_ref="fire_magic",
            license_name="CC0",
            has_repo_files=1,
            tags=[("spell", "tag")],
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:sfx:ice-other-ref",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Eldoria Ice Spell Sound",
            summary="Fire and ice magic spell sound in Eldoria.",
            body="Fire ice spell sound.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="universe",
            permanence_ref="ice_magic",
            license_name="CC0",
            has_repo_files=1,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:sfx:game-scoped-shared-ref",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Game B Fire Variant",
            summary="Game-adapted fire whoosh sharing fire_magic.",
            body="Fire whoosh variant.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="game",
            permanence_ref="fire_magic",
            license_name="CC0",
            has_repo_files=1,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:sfx:game-scoped-unshared",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Game B Exclusive Fire Sound",
            summary="Game B bespoke fire whoosh.",
            body="Bespoke fire whoosh.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="game",
            permanence_ref="game_b_only",
            license_name="CC0",
            has_repo_files=1,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:sfx:disallowed-lic",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="GPL Fire Sound",
            summary="Fire whoosh licensed under GPL-3.0.",
            body="Fire whoosh gpl.",
            engine="godot",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="universe",
            permanence_ref="fire_magic",
            license_name="GPL-3.0",
            has_repo_files=1,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:2d_sprite:hero-missing-same-ref",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Eldoria Hero Needed",
            summary="Needs Eldoria hero portrait.",
            body="Hero character portrait needed.",
            engine="godot",
            medium="2d_sprite",
            asset_class="character",
            milestone_tier="vertical_slice",
            asset_status="missing",
            permanence_scope="game",
            permanence_ref="eldoria_hero",
            has_repo_files=0,
        )
        _insert_chunk(
            conn,
            chunk_id="game-b:2d_sprite:other-missing-diff-ref",
            project_id="game-b",
            project_name="Game B",
            universe="eldoria",
            doc_type="game_asset",
            kb_level="asset",
            title="Shopkeeper Needed",
            summary="Needs shopkeeper sprite.",
            body="Shopkeeper sprite needed.",
            engine="godot",
            medium="2d_sprite",
            asset_class="character",
            milestone_tier="vertical_slice",
            asset_status="missing",
            permanence_scope="game",
            permanence_ref="shopkeeper",
            has_repo_files=0,
        )

        # Assets in Game C (neon, unity)
        _insert_chunk(
            conn,
            chunk_id="game-c:sfx:neon-fire-universe",
            project_id="game-c",
            project_name="Game C",
            universe="neon",
            doc_type="game_asset",
            kb_level="asset",
            title="Neon Fire Plasma",
            summary="Neon universe fire plasma sound.",
            body="Fire plasma sound.",
            engine="unity",
            medium="sfx",
            asset_class="spell_sfx",
            milestone_tier="mvp",
            asset_status="ready",
            permanence_scope="universe",
            permanence_ref="fire_magic",
            license_name="CC0",
            has_repo_files=1,
        )
        _insert_chunk(
            conn,
            chunk_id="game-c:gui_hud:neon-button-t0",
            project_id="game-c",
            project_name="Game C",
            universe="neon",
            doc_type="game_asset",
            kb_level="asset",
            title="UI Button Placeholder",
            summary="Tier0 placeholder UI button and frame.",
            body="UI button frame placeholder.",
            engine="unity",
            medium="gui_hud",
            asset_class="ui_button",
            milestone_tier="mvp",
            asset_status="tier0_placeholder",
            permanence_scope="none",
            has_repo_files=0,
        )

        embedder = DeterministicTestEmbedder()
        backend = SqliteBlobVectorBackend(conn)
        _index_all_vectors(conn, backend, embedder)

        ap_scope = resolve_scope("asset-planner", self.cfg)

        # 1. kb_asset_search filters
        s_res = kb_asset_search(
            conn,
            ap_scope,
            "fantasy frame",
            filters={
                "medium": "gui_hud",
                "milestone_tier": "mvp",
                "asset_status": "missing",
                "has_repo_files": False,
                "tags": ["ui"],
                "style_tags": ["dark-fantasy"],
            },
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual([r["chunk_id"] for r in s_res["results"]], ["game-a:gui_hud:ui-frame"])

        s_lic = kb_asset_search(
            conn,
            ap_scope,
            "",
            filters={"medium": "2d_sprite", "license": "CC0", "has_repo_files": True},
        )
        self.assertEqual([r["chunk_id"] for r in s_lic["results"]], ["game-a:2d_sprite:hero-ready"])

        # 2. kb_match_bundle rejects games whose disallowed_licenses includes license_name
        #    and matches missing / tier0_placeholder assets
        bundle_res = kb_match_bundle(
            conn,
            ap_scope,
            "UI frame and stone button pack for dark fantasy HUD",
            license_name="CC-BY-4.0",
            vector_backend=backend,
            embedder=embedder,
        )
        matched_ids = [r["chunk_id"] for r in bundle_res["results"]]
        self.assertIn("game-a:gui_hud:ui-frame", matched_ids)
        self.assertIn("game-c:gui_hud:neon-button-t0", matched_ids)

        bundle_gpl = kb_match_bundle(
            conn,
            ap_scope,
            "UI frame button",
            license_name="GPL-3.0",
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual(bundle_gpl["results"], [])
        rejected_pids = {r["project_id"] for r in bundle_gpl["rejected_projects"]}
        self.assertEqual(rejected_pids, {"game-a", "game-b", "game-c"})

        # 3. kb_check_reuse inbound (missing source, permanence_scope == "universe")
        in_res = kb_check_reuse(
            conn,
            ap_scope,
            "game-a:sfx:fire-whoosh-missing",
            direction="auto",
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual(in_res["direction"], "inbound")
        in_ids = [r["chunk_id"] for r in in_res["results"]]
        # Cross-universe (game-c:sfx:neon-fire-universe) hard-excluded
        self.assertNotIn("game-c:sfx:neon-fire-universe", in_ids)
        # Disallowed license (GPL-3.0) hard-excluded
        self.assertNotIn("game-b:sfx:disallowed-lic", in_ids)
        # Unshared game-scoped asset hard-excluded
        self.assertNotIn("game-b:sfx:game-scoped-unshared", in_ids)
        # Exact permanence_ref universe match ranks #1
        self.assertEqual(in_ids[0], "game-b:sfx:fire-exact-ref")
        self.assertIn("game-b:sfx:ice-other-ref", in_ids)
        # Shared universe + permanence_ref game-scoped asset is included WITH adaptation_warning
        self.assertIn("game-b:sfx:game-scoped-shared-ref", in_ids)
        by_id = {r["chunk_id"]: r for r in in_res["results"]}
        self.assertTrue(bool(by_id["game-b:sfx:game-scoped-shared-ref"].get("adaptation_warning")))
        self.assertFalse(bool(by_id["game-b:sfx:fire-exact-ref"].get("adaptation_warning")))

        # 4. kb_check_reuse outbound (ready source with permanence_scope == "game")
        out_res = kb_check_reuse(
            conn,
            ap_scope,
            "game-a:2d_sprite:hero-ready",
            direction="auto",
            vector_backend=backend,
            embedder=embedder,
        )
        self.assertEqual(out_res["direction"], "outbound")
        out_ids = [r["chunk_id"] for r in out_res["results"]]
        self.assertEqual(out_ids, ["game-b:2d_sprite:hero-missing-same-ref"])
        self.assertTrue(bool(out_res["results"][0].get("adaptation_warning")))

        # 5. creative-producer ("universe") cannot access game-c ("neon") even for permanence_scope == "none"
        cp_scope = resolve_scope("creative-producer", self.cfg, project_id="game-a", universe="eldoria")
        cp_bundle = kb_match_bundle(
            conn,
            cp_scope,
            "UI button frame",
            license_name="CC0",
            vector_backend=backend,
            embedder=embedder,
        )
        cp_ids = [r["chunk_id"] for r in cp_bundle["results"]]
        self.assertIn("game-a:gui_hud:ui-frame", cp_ids)
        self.assertNotIn("game-c:gui_hud:neon-button-t0", cp_ids)

        # 6. Out-of-scope parent & tight edges_1hop budget checks in kb_fetch
        _insert_chunk(
            conn,
            chunk_id="game-a:l1:secret-parent",
            project_id="game-a",
            universe="eldoria",
            doc_type="strategic_doc",
            kb_level="L1",
            title="L1 Strategic Parent",
            summary="L1 parent out of implementer scope.",
            body="L1 parent body",
            est_tokens=20,
        )
        _insert_chunk(
            conn,
            chunk_id="game-a:spec:child-of-l1",
            project_id="game-a",
            universe="eldoria",
            doc_type="spec",
            kb_level="L3",
            parent_chunk_id="game-a:l1:secret-parent",
            title="L3 Child",
            summary="L3 child",
            body="L3 child body",
            est_tokens=50,
            edges=[("LINKS_TO", "game-a:gui_hud:ui-frame", "game-a:adr:001")],
        )
        # Re-use implementer scope (L3/interface/episodic only -> L1 parent denied)
        _insert_chunk(
            conn,
            chunk_id="game-a:adr:001",
            project_id="game-a",
            universe="eldoria",
            doc_type="adr",
            kb_level="L3",
            title="ADR 001",
            summary="ADR summary",
            body="ADR body",
            est_tokens=20,
        )
        imp_scope = resolve_scope("implementer", self.cfg, project_id="game-a", universe="eldoria")
        f_l1 = kb_fetch(
            conn,
            imp_scope,
            ["game-a:spec:child-of-l1"],
            token_budget=55,
            include_neighbors="both",
        )
        self.assertIsNone(f_l1["chunks"][0]["parent"])
        self.assertEqual(f_l1["chunks"][0]["neighbors"], [])


if __name__ == "__main__":
    unittest.main()
