from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from mcp.workspace_agent_mcp.server import WorkspaceAgentHandlers

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestMcpHandlers(unittest.TestCase):
    def _make_workspace(self) -> tuple[Path, WorkspaceAgentHandlers]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name)
        game = ws / "GameSeeds" / "DemoGame"
        (game / "workflow").mkdir(parents=True)
        (game / "docs" / "strategic").mkdir(parents=True)
        (game / "docs" / "strategic" / "INDEX.md").write_text("# Demo Strategic Index\nCore pillar.\n", encoding="utf-8")
        (game / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: demogame\nproject_name: DemoGame\nproject_type: game\n",
            encoding="utf-8",
        )
        nokb = ws / "GameSeeds" / "NoKb"
        (nokb / "workflow").mkdir(parents=True)
        (nokb / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: nokb\nproject_name: NoKb\nproject_type: game\nknowledge_index:\n  enabled: false\n",
            encoding="utf-8",
        )
        handlers = WorkspaceAgentHandlers(
            workspace_root=ws,
            workflow_root=WORKFLOW_ROOT,
            audit_log_path=ws / "audit-events.jsonl",
        )
        return ws, handlers

    def test_read_and_write_workflow_tools_and_role_gating(self) -> None:
        _, h = self._make_workspace()

        # Project info
        info = json.loads(h.workflow_project_info("GameSeeds/DemoGame"))
        self.assertEqual(info["project_id"], "demogame")

        # Non-coordinator rejected on workflow_transition
        denied = json.loads(
            h.workflow_transition("implementer", "GameSeeds/DemoGame", "init", "feat-1")
        )
        self.assertFalse(denied["ok"])

        # Path traversal feature_id rejected on workflow_transition and workflow_status
        trav = json.loads(
            h.workflow_transition("coordinator", "GameSeeds/DemoGame", "init", "../../../../escaped_dir")
        )
        self.assertFalse(trav["ok"])
        trav_st = json.loads(h.workflow_status("GameSeeds/DemoGame", "../../../../escaped_dir"))
        self.assertIn("error", trav_st)

        # Coordinator allowed on workflow_transition
        inited = json.loads(
            h.workflow_transition("coordinator", "GameSeeds/DemoGame", "init", "feat-1")
        )
        self.assertTrue(inited["ok"])
        self.assertEqual(inited["result"]["state"], "PREFLIGHT")

        # Read-only status
        st = json.loads(h.workflow_status("GameSeeds/DemoGame", "feat-1"))
        self.assertEqual(st["state"], "PREFLIGHT")

        # Handoff validate delegates to V2 validate_handoff
        bad = json.loads(h.handoff_validate(json.dumps({"handoff_schema": "TaskHandoff"}), "GameSeeds/DemoGame"))
        self.assertFalse(bad["valid"])

        # Telemetry evaluate
        ev = json.loads(h.telemetry_evaluate("GameSeeds/DemoGame"))
        self.assertEqual(ev["total_runs"], 0)

    def test_kb_profiler_audit_and_path_traversal_rejection(self) -> None:
        _, h = self._make_workspace()

        # KB rebuild + search + get
        rebuilt = json.loads(h.kb_rebuild_index("designer", "GameSeeds/DemoGame"))
        self.assertTrue(rebuilt["ok"])
        self.assertGreaterEqual(rebuilt["result"]["entries_count"], 1)

        hits = json.loads(h.kb_search("GameSeeds/DemoGame", "Strategic"))
        self.assertGreaterEqual(hits["count"], 1)

        content = h.kb_get("GameSeeds/DemoGame/docs/strategic/INDEX.md")
        self.assertIn("Demo Strategic Index", content)

        # Disabled KB skips cleanly
        nokb_res = json.loads(h.kb_rebuild_index("coordinator", "GameSeeds/NoKb"))
        self.assertTrue(nokb_res["ok"])
        self.assertTrue(nokb_res["result"]["skipped"])

        # Path traversal rejected
        for bad_path in ("../../etc/passwd", "../outside.md", "GameSeeds/DemoGame/workflow/project.yaml"):
            res = json.loads(h.kb_get(bad_path))
            self.assertIn("error", res)

        # Role-gated audit_append & profiler_update
        self.assertFalse(json.loads(h.audit_append("implementer", '{"msg":"no"}'))["ok"])
        self.assertTrue(json.loads(h.audit_append("coordinator", '{"msg":"ok"}'))["ok"])

        self.assertFalse(
            json.loads(h.profiler_update("implementer", "GameSeeds/DemoGame", "demogame", '{"v":1}'))["ok"]
        )
        self.assertTrue(
            json.loads(h.profiler_update("designer", "GameSeeds/DemoGame", "demogame", '{"v":1}'))["ok"]
        )
        prof = json.loads(h.profiler_get("GameSeeds/DemoGame", "demogame"))
        self.assertEqual(prof["v"], 1)

        # Traversal on profiler_get rejected
        prof_bad = json.loads(h.profiler_get("../../etc", "passwd"))
        self.assertIn("error", prof_bad)

    def _make_hybrid_portfolio_workspace(self) -> tuple[Path, WorkspaceAgentHandlers]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name)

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
                            float(1 + t.count("dungeon") + t.count("sfx") + t.count("ember")),
                            float(1 + t.count("lockstep") + t.count("rng") + t.count("combat")),
                            float(1 + t.count("shader") + t.count("postmortem")),
                            float(1 + (len(t) % 7)),
                        ]
                    )
                return out

        alpha = ws / "GameSeeds" / "AlphaGame"
        (alpha / "workflow").mkdir(parents=True)
        (alpha / "docs" / "strategic").mkdir(parents=True)
        (alpha / "docs" / "art").mkdir(parents=True)
        (alpha / "specs" / "feat-mcp-1").mkdir(parents=True)
        (alpha / "src" / "interfaces").mkdir(parents=True)
        (alpha / "workflow" / "project.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 2",
                    "project_id: alphagame",
                    "project_name: AlphaGame",
                    "project_type: game",
                    "asset_profile:",
                    '  universe_canon_ref: "eldoria"',
                    '  engine: "godot"',
                    '  allowed_licenses: ["CC0", "CC-BY-4.0"]',
                    '  disallowed_licenses: ["GPL-3.0"]',
                    "knowledge_memory:",
                    "  enabled: true",
                    '  vector_backend: "sqlite_blob"',
                    "  episodic_ttl_days: 14",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        (alpha / "docs" / "strategic" / "INDEX.md").write_text(
            "# AlphaGame Strategic Map\nCore dark fantasy duel pillars.\n",
            encoding="utf-8",
        )
        (alpha / "specs" / "feat-mcp-1" / "spec.md").write_text(
            "---\nmodule_id: combat\n---\n# Combat Lockstep Spec\nDeterministic RNG tick rules.\n",
            encoding="utf-8",
        )
        (alpha / "src" / "interfaces" / "combat.h").write_text(
            "namespace alpha { struct CombatState { int tick; }; }\n",
            encoding="utf-8",
        )
        (alpha / "docs" / "art" / "asset-manifest.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 1",
                    "project_id: alphagame",
                    "project_name: AlphaGame",
                    'target_milestone: "M1"',
                    'universe: "eldoria"',
                    'updated_at: "2026-12-10T00:00:00Z"',
                    "assets:",
                    '  - id: "alphagame:sfx:ember-cast"',
                    '    name: "Ember Cast SFX"',
                    '    medium: "sfx"',
                    '    asset_class: "combat_sfx"',
                    '    milestone_tier: "M1"',
                    '    status: "ready"',
                    '    summary: "Crisp arcane ember spell cast sound effect for dungeon combat"',
                    '    tier0_fallback: "sine beep"',
                    '    selected_lane: "local_open_weight"',
                    "    characteristics:",
                    '      format: "wav"',
                    "    style:",
                    '      palette_mood: "arcane ember"',
                    '      style_tags: ["arcane", "crisp"]',
                    '      permanence_scope: "universe"',
                    '      permanence_ref: "eldoria-ember-magic"',
                    "    provenance:",
                    '      source: "internal"',
                    '      license: "CC0"',
                    "      attribution_required: false",
                    '    repo_paths: ["assets/sfx/ember_cast.wav"]',
                    '    tags: ["ember", "sfx", "spell"]',
                    '  - id: "alphagame:sfx:dungeon-door"',
                    '    name: "Dungeon Stone Door SFX"',
                    '    medium: "sfx"',
                    '    asset_class: "env_sfx"',
                    '    milestone_tier: "M1"',
                    '    status: "missing"',
                    '    summary: "Heavy dungeon stone door creak for catacombs"',
                    '    tier0_fallback: "click"',
                    "    characteristics:",
                    '      format: "wav"',
                    "    style:",
                    '      palette_mood: "gritty dungeon"',
                    '      style_tags: ["dungeon", "stone"]',
                    '      permanence_scope: "none"',
                    '    tags: ["dungeon", "sfx", "door"]',
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        beta = ws / "GameSeeds" / "BetaGame"
        (beta / "workflow").mkdir(parents=True)
        (beta / "docs" / "strategic").mkdir(parents=True)
        (beta / "docs" / "art").mkdir(parents=True)
        (beta / "specs" / "feat-beta").mkdir(parents=True)
        (beta / "workflow" / "project.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 2",
                    "project_id: betagame",
                    "project_name: BetaGame",
                    "project_type: game",
                    "asset_profile:",
                    '  universe_canon_ref: "eldoria"',
                    '  engine: "godot"',
                    '  allowed_licenses: ["CC0", "GPL-3.0"]',
                    '  disallowed_licenses: ["Proprietary"]',
                    "knowledge_memory:",
                    "  enabled: true",
                    '  vector_backend: "sqlite_blob"',
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        (beta / "docs" / "strategic" / "INDEX.md").write_text(
            "# BetaGame Strategic Map\nSibling game secret vision.\n",
            encoding="utf-8",
        )
        (beta / "specs" / "feat-beta" / "spec.md").write_text(
            "# Beta Secret Spec\nSibling beta-only combat details.\n",
            encoding="utf-8",
        )
        (beta / "docs" / "art" / "asset-manifest.yaml").write_text(
            "\n".join(
                [
                    "schema_version: 1",
                    "project_id: betagame",
                    "project_name: BetaGame",
                    'target_milestone: "M1"',
                    'universe: "eldoria"',
                    'updated_at: "2026-12-10T00:00:00Z"',
                    "assets:",
                    '  - id: "betagame:sfx:ember-echo"',
                    '    name: "Ember Spell Echo Need"',
                    '    medium: "sfx"',
                    '    asset_class: "combat_sfx"',
                    '    milestone_tier: "M1"',
                    '    status: "missing"',
                    '    summary: "Dungeon arcane ember spell cast sound needed"',
                    '    tier0_fallback: "sine beep"',
                    "    characteristics:",
                    '      format: "wav"',
                    "    style:",
                    '      palette_mood: "arcane"',
                    '      style_tags: ["arcane"]',
                    '      permanence_scope: "universe"',
                    '      permanence_ref: "eldoria-ember-magic"',
                    '    tags: ["dungeon", "ember", "sfx"]',
                    '  - id: "betagame:sfx:hero-taunt"',
                    '    name: "Beta Hero Taunt"',
                    '    medium: "sfx"',
                    '    asset_class: "voice"',
                    '    milestone_tier: "M2"',
                    '    status: "missing"',
                    '    summary: "Game-specific hero voice line"',
                    '    tier0_fallback: "beep"',
                    "    characteristics:",
                    '      format: "wav"',
                    "    style:",
                    '      palette_mood: "heroic"',
                    '      style_tags: ["voice"]',
                    '      permanence_scope: "game"',
                    '      permanence_ref: "beta-hero-unique"',
                    '    tags: ["voice"]',
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        handlers = WorkspaceAgentHandlers(
            workspace_root=ws,
            workflow_root=WORKFLOW_ROOT,
            audit_log_path=ws / "audit-events.jsonl",
            kb_dir=ws / ".workflow-kb",
            embedder=_HashEmbedder(),
        )
        return ws, handlers

    def test_project_info_asset_profile_and_asset_planner_roles(self) -> None:
        _, h = self._make_workspace()
        info = json.loads(h.workflow_project_info("GameSeeds/DemoGame"))
        self.assertIn("asset_profile", info)
        self.assertIn("knowledge_memory", info)
        self.assertEqual(info["asset_profile"]["manifest_path"], "docs/art/asset-manifest.yaml")
        self.assertIn("vector_backend", info["knowledge_memory"])

        rebuilt = json.loads(h.kb_rebuild_index("asset-planner", "GameSeeds/DemoGame"))
        self.assertTrue(rebuilt["ok"])
        self.assertGreaterEqual(rebuilt["result"]["entries_count"], 1)

        audited = json.loads(h.audit_append("asset-planner", '{"msg":"asset planner event"}'))
        self.assertTrue(audited["ok"])

    def test_hybrid_kb_mcp_tools_scoping_tokens_and_role_gating(self) -> None:
        _, h = self._make_hybrid_portfolio_workspace()

        # kb_sync role gating
        denied_sync = json.loads(h.kb_sync("implementer"))
        self.assertFalse(denied_sync["ok"])

        ap_sync = json.loads(h.kb_sync("asset-planner", "GameSeeds/AlphaGame"))
        self.assertTrue(ap_sync["ok"])
        self.assertFalse(ap_sync["result"]["skipped"])

        cp_sync = json.loads(h.kb_sync("creative-producer"))
        self.assertTrue(cp_sync["ok"])
        self.assertEqual(cp_sync["result"]["errors"], [])
        self.assertGreaterEqual(cp_sync["result"]["repos_indexed"], 2)

        status = json.loads(h.kb_status("coordinator"))
        self.assertTrue(status["db_exists"])
        self.assertIn("alphagame", status["projects"])
        self.assertIn("betagame", status["projects"])
        self.assertGreater(status["vector_count"], 0)

        # Scope enforcement on kb_toc, kb_query, kb_fetch
        imp_toc = json.loads(h.kb_toc("implementer", project_relative="GameSeeds/AlphaGame"))
        imp_pids = {p["project_id"] for p in imp_toc["projects"]}
        self.assertEqual(imp_pids, {"alphagame"})
        self.assertEqual(imp_toc["l0_l1_docs"], [])

        beta_q = json.loads(
            h.kb_query("designer", "Beta Secret Spec", project_id="betagame")
        )
        self.assertGreaterEqual(len(beta_q["results"]), 1)
        beta_chunk_id = beta_q["results"][0]["chunk_id"]

        imp_q = json.loads(
            h.kb_query("implementer", "Deterministic RNG", project_relative="GameSeeds/AlphaGame")
        )
        self.assertGreaterEqual(len(imp_q["results"]), 1)
        alpha_chunk_id = imp_q["results"][0]["chunk_id"]

        # IDOR protection: implementer cannot fetch sibling-project chunk
        imp_fetch = json.loads(
            h.kb_fetch(
                "implementer",
                [alpha_chunk_id, beta_chunk_id],
                project_relative="GameSeeds/AlphaGame",
                include_neighbors="edges_1hop",
            )
        )
        self.assertIn(beta_chunk_id, imp_fetch["denied_ids"])
        self.assertEqual([c["chunk_id"] for c in imp_fetch["chunks"]], [alpha_chunk_id])

        # kb_mint_scope_token role gating + anti-escalation
        self.assertFalse(
            json.loads(
                h.kb_mint_scope_token("implementer", "implementer", project_relative="GameSeeds/AlphaGame")
            )["ok"]
        )
        minted = json.loads(
            h.kb_mint_scope_token(
                "coordinator",
                "implementer",
                project_relative="GameSeeds/AlphaGame",
                module_id="combat",
                feature_id="feat-mcp-1",
            )
        )
        self.assertTrue(minted["ok"])
        token = minted["result"]["token"]

        tok_query = json.loads(
            h.kb_query("implementer", "Deterministic RNG", scope_token=token)
        )
        self.assertGreaterEqual(len(tok_query["results"]), 1)

        # Passing coordinator role with an implementer token must be blocked
        escalated = json.loads(
            h.kb_query("coordinator", "Beta Secret Spec", scope_token=token)
        )
        self.assertFalse(escalated.get("ok", True))
        self.assertIn("error", escalated)

        # Portfolio asset tools
        asearch = json.loads(
            h.kb_asset_search("asset-planner", "ember", medium="sfx")
        )
        self.assertGreaterEqual(len(asearch["results"]), 1)

        bundle = json.loads(
            h.kb_match_bundle(
                "asset-planner",
                "dungeon stone door sfx",
                license_name="GPL-3.0",
                engine="godot",
            )
        )
        rejected_pids = {r["project_id"]: r["reason"] for r in bundle["rejected_projects"]}
        self.assertIn("alphagame", rejected_pids)
        matched_ids = {r["chunk_id"] for r in bundle["results"]}
        self.assertIn("betagame:sfx:ember-echo", matched_ids)

        reuse = json.loads(
            h.kb_check_reuse("asset-planner", "alphagame:sfx:ember-cast")
        )
        self.assertEqual(reuse["direction"], "outbound")
        reuse_ids = [r["chunk_id"] for r in reuse["results"]]
        self.assertIn("betagame:sfx:ember-echo", reuse_ids)
        self.assertNotIn("betagame:sfx:hero-taunt", reuse_ids)

    def test_mcp_episodic_write_retract_promote_and_fsm_escalation_summary(self) -> None:
        ws, h = self._make_hybrid_portfolio_workspace()
        self.assertTrue(json.loads(h.kb_sync("coordinator"))["ok"])

        # kb_note_write: uses project episodic_ttl_days=14 for gotcha, 60 for failure_postmortem
        gotcha = json.loads(
            h.kb_note_write(
                "implementer",
                "gotcha",
                "Godot AudioServer bus leak",
                "Always reset AudioServer bus layout after dungeon scene unload.",
                project_relative="GameSeeds/AlphaGame",
                module_id="combat",
                feature_id="feat-mcp-1",
                evidence="Verified in audio teardown test",
                tags=["sfx", "dungeon"],
                promotion_candidate=True,
                suggested_target="spec",
            )
        )
        self.assertTrue(gotcha["ok"])
        gotcha_id = gotcha["result"]["note_id"]
        self.assertEqual(gotcha["result"]["ttl_days"], 14)

        postmortem = json.loads(
            h.kb_note_write(
                "implementer",
                "failure_postmortem",
                "Retry loop failed on missing shader cache",
                "Headless verification failed until shader cache prewarm ran.",
                project_relative="GameSeeds/AlphaGame",
                feature_id="feat-mcp-1",
                evidence="CI run #42",
                tags=["shader"],
            )
        )
        self.assertTrue(postmortem["ok"])
        pm_id = postmortem["result"]["note_id"]
        self.assertEqual(postmortem["result"]["ttl_days"], 60)

        beta_note = json.loads(
            h.kb_note_write(
                "planner",
                "gotcha",
                "BetaGame sibling note",
                "Only relevant for betagame.",
                project_relative="GameSeeds/BetaGame",
                feature_id="feat-beta",
            )
        )
        self.assertTrue(beta_note["ok"])
        beta_note_id = beta_note["result"]["note_id"]

        # Searchable immediately as [EPISODIC — unverified]
        q_ep = json.loads(
            h.kb_query(
                "implementer",
                "AudioServer bus leak",
                project_relative="GameSeeds/AlphaGame",
                authority="episodic",
            )
        )
        self.assertGreaterEqual(len(q_ep["results"]), 1)
        self.assertEqual(q_ep["results"][0]["chunk_id"], gotcha_id)
        self.assertEqual(q_ep["results"][0]["badge"], "[EPISODIC — unverified]")

        # Fetch cites note & increments reuse_count
        fetched_ep = json.loads(
            h.kb_fetch("implementer", [gotcha_id], project_relative="GameSeeds/AlphaGame")
        )
        self.assertEqual(fetched_ep["episodic_ids_fetched"], [gotcha_id])

        # kb_note_retract: unrelated role blocked, author succeeds
        denied_retract = json.loads(h.kb_note_retract("reviewer", pm_id, "not mine"))
        self.assertFalse(denied_retract["ok"])
        ok_retract = json.loads(h.kb_note_retract("implementer", pm_id, "superseded by fix"))
        self.assertTrue(ok_retract["ok"])
        self.assertEqual(ok_retract["result"]["status"], "retracted")
        q_after_retract = json.loads(
            h.kb_query(
                "implementer",
                "shader cache",
                project_relative="GameSeeds/AlphaGame",
                authority="episodic",
            )
        )
        self.assertNotIn(pm_id, {r["chunk_id"] for r in q_after_retract["results"]})

        # kb_promote_queue enforces caller read scope
        imp_queue = json.loads(
            h.kb_promote_queue("implementer", project_relative="GameSeeds/AlphaGame")
        )
        imp_q_ids = {item["note_id"] for item in imp_queue["items"]}
        self.assertIn(gotcha_id, imp_q_ids)
        self.assertNotIn(beta_note_id, imp_q_ids)
        gotcha_item = next(i for i in imp_queue["items"] if i["note_id"] == gotcha_id)
        self.assertEqual(gotcha_item["reuse_count"], 1)

        coord_queue = json.loads(h.kb_promote_queue("coordinator"))
        coord_q_ids = {item["note_id"] for item in coord_queue["items"]}
        self.assertIn(gotcha_id, coord_q_ids)
        self.assertIn(beta_note_id, coord_q_ids)

        # workflow_transition reaching ESCALATED shares self.kb_dir and attaches episodic_promotion_summary
        self.assertTrue(
            json.loads(h.workflow_transition("coordinator", "GameSeeds/AlphaGame", "init", "feat-mcp-1"))["ok"]
        )
        self.assertTrue(
            json.loads(h.workflow_transition("coordinator", "GameSeeds/AlphaGame", "advance", "feat-mcp-1"))["ok"]
        )
        self.assertTrue(
            json.loads(h.workflow_transition("coordinator", "GameSeeds/AlphaGame", "advance", "feat-mcp-1"))["ok"]
        )
        esc_res = {}
        for idx in range(4):
            esc_res = json.loads(
                h.workflow_transition(
                    "coordinator",
                    "GameSeeds/AlphaGame",
                    "fail",
                    "feat-mcp-1",
                    reason=f"debug attempt {idx + 1}",
                )
            )
            self.assertTrue(esc_res["ok"])
        self.assertEqual(esc_res["result"]["state"], "ESCALATED")
        self.assertIn("episodic_promotion_summary", esc_res["result"])
        summary_ids = {c["note_id"] for c in esc_res["result"]["episodic_promotion_summary"]["candidates"]}
        self.assertIn(gotcha_id, summary_ids)

        # kb_promote_draft: can_write enforced + YAML draft-only guard + write_mode="new_version"
        denied_draft = json.loads(
            h.kb_promote_draft(
                "implementer",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                "specs/feat-mcp-1/notes.md",
                apply=True,
            )
        )
        self.assertFalse(denied_draft["ok"])

        yaml_apply_denied = json.loads(
            h.kb_promote_draft(
                "asset-planner",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                "docs/art/asset-manifest.yaml",
                apply=True,
            )
        )
        self.assertFalse(yaml_apply_denied["ok"])
        yaml_draft = json.loads(
            h.kb_promote_draft(
                "asset-planner",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                "docs/art/asset-manifest.yaml",
                apply=False,
            )
        )
        self.assertTrue(yaml_draft["ok"])
        self.assertTrue(yaml_draft["result"]["draft_only"])

        existing_notes = ws / "GameSeeds" / "AlphaGame" / "specs" / "feat-mcp-1" / "notes.md"
        existing_notes.write_text("# Feature Notes\nInitial notes.\n", encoding="utf-8")

        applied = json.loads(
            h.kb_promote_draft(
                "coordinator",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                "specs/feat-mcp-1/notes.md",
                apply=True,
                write_mode="new_version",
            )
        )
        self.assertTrue(applied["ok"])
        self.assertTrue(applied["result"]["applied"])
        eff_rel = applied["result"]["effective_target_relative"]
        self.assertEqual(eff_rel, "specs/feat-mcp-1/notes-v1.1.md")
        versioned_file = ws / "GameSeeds" / "AlphaGame" / eff_rel
        self.assertTrue(versioned_file.is_file())
        self.assertIn('supersedes: "specs/feat-mcp-1/notes.md"', versioned_file.read_text(encoding="utf-8"))

        # kb_promote_mark: rejects missing target file, succeeds once written
        mark_missing = json.loads(
            h.kb_promote_mark(
                "coordinator",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                "specs/feat-mcp-1/missing.md",
            )
        )
        self.assertFalse(mark_missing["ok"])

        mark_ok = json.loads(
            h.kb_promote_mark(
                "coordinator",
                "GameSeeds/AlphaGame",
                [gotcha_id],
                eff_rel,
            )
        )
        self.assertTrue(mark_ok["ok"])
        self.assertEqual(mark_ok["result"]["promoted_count"], 1)

    def test_create_mcp_server_registers_all_28_tools(self) -> None:
        from mcp.workspace_agent_mcp.server import create_mcp_server

        class _FakeFastMCP:
            def __init__(self, name: str) -> None:
                self.name = name
                self.tools: dict[str, object] = {}

            def tool(self):
                def decorator(fn):
                    self.tools[fn.__name__] = fn
                    return fn

                return decorator

        fake_mcp = types.ModuleType("mcp")
        fake_server = types.ModuleType("mcp.server")
        fake_fastmcp = types.ModuleType("mcp.server.fastmcp")
        fake_fastmcp.FastMCP = _FakeFastMCP  # type: ignore[attr-defined]
        fake_server.fastmcp = fake_fastmcp  # type: ignore[attr-defined]
        fake_mcp.server = fake_server  # type: ignore[attr-defined]

        with mock.patch.dict(
            sys.modules,
            {
                "mcp": fake_mcp,
                "mcp.server": fake_server,
                "mcp.server.fastmcp": fake_fastmcp,
            },
        ):
            server = create_mcp_server()

        self.assertEqual(server.name, "workspace-agent")
        registered = set(server.tools.keys())
        expected = {
            # 11 legacy tools
            "workflow_project_info",
            "workflow_status",
            "handoff_validate",
            "telemetry_evaluate",
            "kb_search",
            "kb_get",
            "profiler_get",
            "workflow_transition",
            "kb_rebuild_index",
            "audit_append",
            "profiler_update",
            # 15 hybrid KB tools
            "kb_toc",
            "kb_query",
            "kb_fetch",
            "kb_asset_search",
            "kb_match_bundle",
            "kb_check_reuse",
            "kb_promote_queue",
            "kb_status",
            "kb_sync",
            "kb_note_write",
            "kb_note_retract",
            "kb_promote_draft",
            "kb_promote_mark",
            "kb_mint_scope_token",
            "kb_harvest_anomalies",
            # 5 model routing, eval & local-offload tools
            "route_select_model",
            "route_eval_status",
            "route_sync_telemetry",
            "route_local_status",
            "route_report_local_failure",
            "lifecycle_status",
            "feedback_status",
            "feedback_ingest",
        }
        self.assertEqual(registered, expected)

    def test_route_mcp_tools_and_role_gating(self) -> None:
        ws, h = self._make_hybrid_portfolio_workspace()
        sel = json.loads(
            h.route_select_model(
                agent_role="reviewer",
                origin="antigravity",
                objective="Audit cross-cutting FFI memory safety invariants",
                available_models=["Gemini Flash", "Gemini Neon (High)", "claude-sonnet-4-5"],
                allow_local_offload=False,
                project_relative="GameSeeds/AlphaGame",
            )
        )
        self.assertTrue(sel["ok"], sel)
        self.assertEqual(sel["origin"], "gemini")
        self.assertEqual(sel["task_type"], "review")
        self.assertIn(sel["selected_model"], {"gemini-2.5-pro", "gemini-3-pro", "claude-sonnet-4-5"})

        status = json.loads(h.route_eval_status(origin="gemini", task_type="review"))
        self.assertTrue(status["ok"])
        self.assertIn("gemini-3-pro", status["models"])

        # Role gating: implementer cannot sync telemetry into eval store
        denied = json.loads(h.route_sync_telemetry("implementer", project_relative="GameSeeds/AlphaGame"))
        self.assertFalse(denied["ok"])
        self.assertIn("not allowed", denied["error"])

        # Coordinator can sync telemetry
        allowed = json.loads(h.route_sync_telemetry("coordinator", project_relative="GameSeeds/AlphaGame"))
        self.assertTrue(allowed["ok"], allowed)

        # Local offload status & failure reporting (invalid role rejected; oom trips immediately)
        lo_status = json.loads(h.route_local_status(project_relative="GameSeeds/AlphaGame"))
        self.assertTrue(lo_status["ok"])
        self.assertTrue(lo_status["policy"]["enabled"])

        bad_role = json.loads(
            h.route_report_local_failure("bogus-role", "qwen2.5-coder:14b", "oom", kind="oom")
        )
        self.assertFalse(bad_role["ok"])

        tripped = json.loads(
            h.route_report_local_failure(
                "implementer",
                "qwen2.5-coder:14b",
                "Metal out of memory",
                kind="oom",
                project_relative="GameSeeds/AlphaGame",
            )
        )
        self.assertTrue(tripped["ok"])
        self.assertTrue(tripped["tripped"])
        self.assertFalse(tripped["enabled"])

    def test_resolve_vector_runtime_does_not_poison_sqlite_vec_after_sqlite_blob_and_reports_lancedb_fallback(
        self,
    ) -> None:
        from mcp.workspace_agent_mcp import vector_runtime as vr
        from workflow.knowledge.schema import kb_paths, open_kb_connection

        ws, _ = self._make_hybrid_portfolio_workspace()
        h = WorkspaceAgentHandlers(
            workspace_root=ws,
            workflow_root=WORKFLOW_ROOT,
            audit_log_path=ws / "audit-events.jsonl",
            kb_dir=ws / ".workflow-kb-vecprobe",
        )

        embed_init_count = 0

        class _FakeArray:
            def __init__(self, vals: list[float]) -> None:
                self._vals = vals

            def tolist(self) -> list[float]:
                return list(self._vals)

        class _FakeTextEmbedding:
            def __init__(self, model_name: str, **kwargs) -> None:
                nonlocal embed_init_count
                embed_init_count += 1
                self.model_name = model_name

            def embed(self, texts: list[str]):
                for text in texts:
                    yield _FakeArray([1.0, 0.0, 0.0, float(len(text))])

        fake_fastembed = types.ModuleType("fastembed")
        fake_fastembed.TextEmbedding = _FakeTextEmbedding  # type: ignore[attr-defined]

        fake_sqlite_vec = types.ModuleType("sqlite_vec")

        def _fake_load(conn) -> None:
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

        fake_sqlite_vec.load = _fake_load  # type: ignore[attr-defined]

        probe_conn = open_kb_connection(kb_paths(h.kb_dir)["db_path"])
        try:
            if not hasattr(probe_conn, "enable_load_extension"):
                self.skipTest("sqlite3 build lacks enable_load_extension")
        finally:
            probe_conn.close()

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
            # 1. First call targets AlphaGame (vector_backend: "sqlite_blob")
            sync_alpha = json.loads(h.kb_sync("asset-planner", "GameSeeds/AlphaGame"))
            self.assertTrue(sync_alpha["ok"])
            self.assertEqual(embed_init_count, 1)

            # 2. Subsequent portfolio kb_status requests preferred_backend="sqlite_vec":
            # must probe SqliteVecBackend instead of reusing stale sqlite_vec_available=False.
            status_res = json.loads(h.kb_status("coordinator"))
            vec_rt = status_res["vector_runtime"]
            self.assertEqual(vec_rt["active_backend"], "sqlite_vec")
            self.assertTrue(vec_rt["sqlite_vec_available"])
            self.assertFalse(vec_rt["fallback_used"])
            self.assertEqual(embed_init_count, 1)

            # 3. Subsequent unsupported backend ("lancedb") must report fallback_used=True + warning.
            conn = open_kb_connection(kb_paths(h.kb_dir)["db_path"])
            try:
                backend, embedder, lance_status = h._resolve_vector_runtime(conn, preferred_backend="lancedb")
                self.assertEqual(backend.backend_name, "sqlite_blob")
                self.assertIsNotNone(embedder)
                self.assertTrue(lance_status["fallback_used"])
                self.assertTrue(
                    any("lancedb" in w for w in lance_status["warnings"]),
                    f"Expected lancedb fallback warning, got: {lance_status['warnings']}",
                )
            finally:
                conn.close()

    def test_mcp_write_handlers_use_single_sqlite_connection(self) -> None:
        from mcp.workspace_agent_mcp import server as mcp_server

        ws, h = self._make_hybrid_portfolio_workspace()
        real_open = mcp_server.open_kb_connection
        open_calls: list[str] = []

        def _counting_open(db_path):
            open_calls.append(str(db_path))
            return real_open(db_path)

        with mock.patch("mcp.workspace_agent_mcp.server.open_kb_connection", side_effect=_counting_open), \
             mock.patch("workflow.knowledge.indexer.open_kb_connection", side_effect=_counting_open), \
             mock.patch("workflow.knowledge.episodic.open_kb_connection", side_effect=_counting_open), \
             mock.patch("workflow.knowledge.promotion.open_kb_connection", side_effect=_counting_open):
            # 1. kb_sync (single repo)
            open_calls.clear()
            sync_repo_res = json.loads(h.kb_sync("coordinator", "GameSeeds/AlphaGame"))
            self.assertTrue(sync_repo_res["ok"])
            self.assertEqual(len(open_calls), 1)

            # 2. kb_sync (workspace)
            open_calls.clear()
            sync_ws_res = json.loads(h.kb_sync("coordinator"))
            self.assertTrue(sync_ws_res["ok"])
            self.assertEqual(len(open_calls), 1)

            # 3. kb_note_write
            open_calls.clear()
            w1 = json.loads(
                h.kb_note_write(
                    "implementer",
                    "gotcha",
                    "Single conn note 1",
                    "Body 1.",
                    project_relative="GameSeeds/AlphaGame",
                )
            )
            self.assertTrue(w1["ok"])
            self.assertEqual(len(open_calls), 1)

            w2 = json.loads(
                h.kb_note_write(
                    "implementer",
                    "gotcha",
                    "Single conn note 2",
                    "Body 2.",
                    project_relative="GameSeeds/AlphaGame",
                )
            )
            self.assertTrue(w2["ok"])

            # 4. kb_note_retract
            open_calls.clear()
            ret = json.loads(h.kb_note_retract("implementer", w1["result"]["note_id"], "resolved"))
            self.assertTrue(ret["ok"])
            self.assertEqual(len(open_calls), 1)

            # 5. kb_promote_mark
            target = ws / "GameSeeds" / "AlphaGame" / "specs" / "feat-mcp-1" / "promoted.md"
            target.write_text("# Promoted\n", encoding="utf-8")
            open_calls.clear()
            pm = json.loads(
                h.kb_promote_mark(
                    "coordinator",
                    "GameSeeds/AlphaGame",
                    [w2["result"]["note_id"]],
                    "specs/feat-mcp-1/promoted.md",
                )
            )
            self.assertTrue(pm["ok"])
            self.assertEqual(len(open_calls), 1)

    def test_kb_status_episodic_counts_respect_include_episodic_module_feature_and_project_scope(
        self,
    ) -> None:
        _, h = self._make_hybrid_portfolio_workspace()
        self.assertTrue(json.loads(h.kb_sync("coordinator"))["ok"])

        # Seed notes across projects, modules, features, and statuses
        n_alpha_combat_f1 = json.loads(
            h.kb_note_write(
                "implementer",
                "gotcha",
                "Alpha combat f1",
                "Body a1",
                project_relative="GameSeeds/AlphaGame",
                module_id="combat",
                feature_id="feat-1",
            )
        )["result"]["note_id"]
        n_alpha_audio_f2 = json.loads(
            h.kb_note_write(
                "implementer",
                "gotcha",
                "Alpha audio f2",
                "Body a2",
                project_relative="GameSeeds/AlphaGame",
                module_id="audio",
                feature_id="feat-2",
            )
        )["result"]["note_id"]
        json.loads(
            h.kb_note_write(
                "implementer",
                "gotcha",
                "Alpha project-wide",
                "Body a3",
                project_relative="GameSeeds/AlphaGame",
            )
        )
        json.loads(
            h.kb_note_write(
                "implementer",
                "gotcha",
                "Beta combat",
                "Body b1",
                project_relative="GameSeeds/BetaGame",
                module_id="combat",
                feature_id="feat-1",
            )
        )
        self.assertTrue(
            json.loads(h.kb_note_retract("implementer", n_alpha_audio_f2, "cleanup"))["ok"]
        )

        # 1. Portfolio coordinator without project filter sees all 4 notes (3 active + 1 retracted)
        st_portfolio = json.loads(h.kb_status("coordinator"))
        self.assertEqual(st_portfolio["episodic_counts"], {"active": 3, "retracted": 1})

        # 2. Portfolio coordinator with explicit project_id or project_relative filters to AlphaGame only (2 active + 1 retracted)
        st_alpha_pid = json.loads(h.kb_status("coordinator", project_id="alphagame"))
        self.assertEqual(st_alpha_pid["episodic_counts"], {"active": 2, "retracted": 1})
        st_alpha_rel = json.loads(h.kb_status("coordinator", project_relative="GameSeeds/AlphaGame"))
        self.assertEqual(st_alpha_rel["episodic_counts"], {"active": 2, "retracted": 1})

        # 3. Universe role (planner): project_id scopes episodic to that project; without project_id returns {}
        st_planner_alpha = json.loads(h.kb_status("planner", project_id="alphagame"))
        self.assertEqual(st_planner_alpha["episodic_counts"], {"active": 2, "retracted": 1})
        st_planner_none = json.loads(h.kb_status("planner"))
        self.assertEqual(st_planner_none["episodic_counts"], {})

        # 4. scope_token with include_episodic=False (via allowed_kb_levels excluding 'episodic' or include_episodic=False)
        # First mint a token for implementer with module_id='combat' and feature_id='feat-1'
        tok_mod_feat = json.loads(
            h.kb_mint_scope_token(
                "coordinator",
                "implementer",
                project_id="alphagame",
                module_id="combat",
                feature_id="feat-1",
            )
        )["result"]["token"]
        st_mod_feat = json.loads(h.kb_status("implementer", scope_token=tok_mod_feat))
        # Alpha combat f1 + Alpha project-wide (NULL module/feature) = 2 active; Alpha audio f2 retracted is excluded!
        self.assertEqual(st_mod_feat["episodic_counts"], {"active": 2})

        # 5. Token bound with allowed_kb_levels=['L1'] excludes episodic
        tok_no_ep_lvl = json.loads(
            h.kb_mint_scope_token(
                "coordinator",
                "implementer",
                project_id="alphagame",
                allowed_kb_levels=["L1"],
            )
        )["result"]["token"]
        st_no_ep_lvl = json.loads(h.kb_status("implementer", scope_token=tok_no_ep_lvl))
        self.assertEqual(st_no_ep_lvl["episodic_counts"], {})

        # 6. Role/token with include_episodic=False returns {}
        from workflow.knowledge.policy import mint_scope_token
        from workflow.config_loader import load_project_config

        alpha_repo = h.workspace_root / "GameSeeds" / "AlphaGame"
        cfg = load_project_config(alpha_repo, workflow_root=WORKFLOW_ROOT)
        cfg["roles"]["implementer"]["knowledge_read"]["include_episodic"] = False
        tok_ep_false = mint_scope_token(
            h.kb_dir,
            minter_role="coordinator",
            target_role="implementer",
            project_id="alphagame",
            config=cfg,
        )["token"]
        st_ep_false = json.loads(h.kb_status("implementer", scope_token=tok_ep_false))
        self.assertEqual(st_ep_false["episodic_counts"], {})
        self.assertTrue(n_alpha_combat_f1)

    def test_kb_harvest_anomalies_role_gating_and_idempotency(self) -> None:
        ws, h = self._make_workspace()
        game = ws / "GameSeeds" / "DemoGame"
        (game / "workflow" / "logs").mkdir(parents=True, exist_ok=True)
        (game / "workflow" / "logs" / "events.jsonl").write_text(
            json.dumps(
                {
                    "at": "2026-12-22T12:00:00Z",
                    "action": "fail",
                    "feature_id": "feat-mcp",
                    "from_state": "REVIEWING",
                    "to_state": "IMPLEMENTING",
                    "reason": "Missing bounds guard on inventory index",
                    "debug_retry_count": 0,
                    "review_fail_count": 1,
                }
            )
            + "\n",
            encoding="utf-8",
        )

        # Implementer is not permitted to run portfolio/repo harvest
        denied = json.loads(h.kb_harvest_anomalies("implementer", project_relative="GameSeeds/DemoGame"))
        self.assertFalse(denied["ok"])

        # Coordinator harvests 1 failure_postmortem note; second run is idempotent
        first = json.loads(h.kb_harvest_anomalies("coordinator", project_relative="GameSeeds/DemoGame"))
        self.assertTrue(first["ok"])
        self.assertEqual(first["result"]["created_count"], 1)

        second = json.loads(h.kb_harvest_anomalies("coordinator", workspace_wide=True))
        self.assertTrue(second["ok"])
        self.assertEqual(second["result"]["created_count"], 0)
        self.assertEqual(second["result"]["skipped_existing_count"], 1)


if __name__ == "__main__":
    unittest.main()
