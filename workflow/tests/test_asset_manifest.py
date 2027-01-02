from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import parse_yaml
from workflow.tools.check_project import audit_project, validate_asset_manifest_dict

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _minimal_manifest(**overrides):
    doc = {
        "schema_version": 1,
        "project_id": "demo-game",
        "project_name": "Demo Game",
        "universe": None,
        "updated_at": "2026-12-03T12:00:00Z",
        "target_milestone": "M1",
        "assets": [
            {
                "id": "demo-game:2d_sprite:hero-idle",
                "name": "Hero Idle Sprite",
                "asset_class": "character_sprites",
                "medium": "2d_sprite",
                "milestone_tier": "M0",
                "status": "missing",
                "summary": "Idle sprite for the playable hero.",
                "tier0_fallback": "Procedural colored capsule in Godot SubViewport",
            }
        ],
    }
    doc.update(overrides)
    return doc


class TestAssetManifest(unittest.TestCase):
    def test_template_manifest_and_json_schema_are_valid(self) -> None:
        schema_path = WORKFLOW_ROOT / "workflow" / "schemas" / "asset-manifest.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)

        tpl_path = WORKFLOW_ROOT / "workflow" / "templates" / "asset-manifest.yaml"
        parsed = parse_yaml(tpl_path.read_text(encoding="utf-8"))
        errs, warns = validate_asset_manifest_dict(parsed, expected_project_id="sample-game")
        self.assertEqual(errs, [], errs)
        self.assertEqual(warns, [], warns)
        self.assertGreaterEqual(len(parsed["assets"]), 2)

    def test_minimal_core_entry_passes_without_optional_blocks(self) -> None:
        errs, warns = validate_asset_manifest_dict(_minimal_manifest(), expected_project_id="demo-game")
        self.assertEqual(errs, [])
        self.assertEqual(warns, [])

    def test_rejects_id_drift_duplicates_and_project_id_mismatch(self) -> None:
        doc = _minimal_manifest(
            assets=[
                {
                    "id": "other-game:2d_sprite:hero",
                    "name": "Wrong Project Prefix",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:mismatch",
                    "name": "Wrong Medium Segment",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:dup",
                    "name": "Dup 1",
                    "asset_class": "sfx",
                    "medium": "sfx",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
                {
                    "id": "demo-game:sfx:dup",
                    "name": "Dup 2",
                    "asset_class": "sfx",
                    "medium": "sfx",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                },
            ]
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="different-id")
        self.assertTrue(any("project_id" in e for e in errs), errs)
        self.assertTrue(any("other-game:2d_sprite:hero" in e for e in errs), errs)
        self.assertTrue(any("demo-game:sfx:mismatch" in e for e in errs), errs)
        self.assertTrue(any("duplicate" in e.lower() for e in errs), errs)

    def test_rejects_unknown_keys_bool_quantity_unsafe_paths_and_missing_universe_ref(self) -> None:
        doc = _minimal_manifest(
            unexpected_top_key=1,
            assets=[
                {
                    "id": "demo-game:2d_sprite:bad-item",
                    "name": "Bad Item",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M1",
                    "status": "missing",
                    "quantity": True,
                    "summary": "s",
                    "tier0_fallback": "f",
                    "style": {
                        "permanence_scope": "universe",
                        "permanence_ref": None,
                        "reference_paths": ["../secret.md"],
                    },
                    "generation_options": [
                        {
                            "lane": "cloud_ai_api",
                            "feasibility": "high",
                            "cost": "$5",
                            "estimated_effort": "1h",
                            "consistency_risk": "low",
                        }
                    ],
                    "repo_paths": ["/abs/hero.png"],
                }
            ],
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertTrue(any("unexpected_top_key" in e for e in errs), errs)
        self.assertTrue(any("quantity" in e for e in errs), errs)
        self.assertTrue(any("permanence_ref" in e for e in errs), errs)
        self.assertTrue(any("reference_paths" in e for e in errs), errs)
        self.assertTrue(any("repo_paths" in e for e in errs), errs)
        self.assertTrue(any("cost" in e or "estimated_cost_usd" in e for e in errs), errs)

    def test_completeness_warnings_and_audit_project_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "WarnGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "docs" / "art").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: warn-game
project_name: "Warn Game"
project_type: game
asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  universe_canon_ref: "zodiac-military"
""",
                encoding="utf-8",
            )
            # 1. Missing configured manifest -> ok: True with warning
            audit_missing = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit_missing["ok"], audit_missing)
            self.assertTrue(any("asset-manifest.yaml" in w for w in audit_missing["warnings"]), audit_missing)

            # 2. Malformed YAML manifest -> ok: False with error (no uncaught exception)
            (repo / "docs" / "art" / "asset-manifest.yaml").write_text("assets: [unclosed\n", encoding="utf-8")
            audit_bad_yaml = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(audit_bad_yaml["ok"])
            self.assertTrue(audit_bad_yaml["errors"])

            # 3. Ready entry without repo_paths/provenance + universe mismatch -> ok: True with warnings
            (repo / "docs" / "art" / "asset-manifest.yaml").write_text(
                """
schema_version: 1
project_id: warn-game
project_name: "Warn Game"
universe: "other-universe"
updated_at: "2026-12-03T12:00:00Z"
target_milestone: M1
assets:
  - id: "warn-game:sfx:slash"
    name: "Sword Slash"
    asset_class: "combat_sfx"
    medium: "sfx"
    milestone_tier: "M1"
    status: "ready"
    summary: "Metallic sword slash SFX."
    tier0_fallback: "Synthesized noise burst"
""",
                encoding="utf-8",
            )
            audit_warns = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit_warns["ok"], audit_warns)
            self.assertTrue(any("repo_paths" in w for w in audit_warns["warnings"]), audit_warns)
            self.assertTrue(any("provenance" in w for w in audit_warns["warnings"]), audit_warns)
            self.assertTrue(any("universe" in w for w in audit_warns["warnings"]), audit_warns)

    def test_backward_compat_repo_without_asset_profile_or_manifest_has_zero_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "PlainGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: plain\nproject_name: Plain\nproject_type: game\n",
                encoding="utf-8",
            )
            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit["ok"], audit)
            self.assertEqual(audit["warnings"], [])

    def test_rejects_unhashable_list_and_dict_enum_values(self) -> None:
        doc = _minimal_manifest(
            target_milestone=["M1"],
            assets=[
                {
                    "id": "demo-game:2d_sprite:unhashable",
                    "name": "Unhashable Enums",
                    "asset_class": "chars",
                    "medium": ["2d_sprite"],
                    "milestone_tier": {"tier": "M0"},
                    "status": ["missing"],
                    "summary": "s",
                    "tier0_fallback": "f",
                    "selected_lane": ["cloud_ai_api"],
                    "style": {"permanence_scope": ["game"]},
                    "generation_options": [
                        {
                            "lane": ["cloud_ai_api"],
                            "feasibility": {"level": "high"},
                            "estimated_cost_usd": "$5",
                            "estimated_effort": "1h",
                            "consistency_risk": ["low"],
                        }
                    ],
                    "ready_made_candidates": [
                        {
                            "title": "Pack",
                            "source": "itch.io",
                            "license": "CC0",
                            "fit_verdict": ["direct_fit"],
                        }
                    ],
                }
            ],
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertTrue(any("target_milestone" in e for e in errs), errs)
        self.assertTrue(any(".medium" in e for e in errs), errs)
        self.assertTrue(any(".milestone_tier" in e for e in errs), errs)
        self.assertTrue(any(".status" in e for e in errs), errs)
        self.assertTrue(any(".selected_lane" in e for e in errs), errs)
        self.assertTrue(any("permanence_scope" in e for e in errs), errs)
        self.assertTrue(any(".lane" in e for e in errs), errs)
        self.assertTrue(any(".feasibility" in e for e in errs), errs)
        self.assertTrue(any(".consistency_risk" in e for e in errs), errs)
        self.assertTrue(any(".fit_verdict" in e for e in errs), errs)

    def test_rotoscope_in_production_example_passes(self) -> None:
        doc = _minimal_manifest(
            assets=[
                {
                    "id": "demo-game:animation:carry",
                    "name": "Carry",
                    "asset_class": "rotoscope_motion",
                    "medium": "animation",
                    "milestone_tier": "M1",
                    "status": "in_production",
                    "summary": "Filmed carry cycle.",
                    "tier0_fallback": "Hand-keyed placeholder",
                    "tags": ["rotoscope"],
                    "rotoscope": {
                        "mode": "video_to_mocap",
                        "captures": [
                            {
                                "capture_id": "cap-1",
                                "source_type": "self_filmed",
                                "sha256": "b" * 64,
                                "private_storage_ref": "capture-store:cap-1",
                                "fps": 60,
                            }
                        ],
                        "likeness": {
                            "consent_status": "pending",
                            "consent_ref": "consent-1",
                            "subject_is_minor": False,
                            "guardian_consent_ref": None,
                            "recognizable": False,
                            "cloud_processing_allowed": False,
                            "opt_ins": {
                                "commercial_game": True,
                                "trailers": False,
                                "cross_project_reuse": False,
                                "cloud_processing": False,
                                "model_training": False,
                            },
                        },
                        "style_lock": {
                            "art_bible_path": "docs/art/art-bible.md",
                            "art_bible_commit": "abc1234",
                            "palette_ref": "docs/art/rotoscope-profile.json",
                            "target_fps": 12,
                        },
                        "tools": [
                            {
                                "name": "mediapipe",
                                "version": "0.10.0",
                                "license": "Apache-2.0",
                                "weights_sha256": None,
                                "service": {"tier": "local", "qualification": "qualified"},
                            }
                        ],
                        "generative_ai_used": False,
                        "review": {
                            "human_review_policy": "required",
                            "waiver_ref": None,
                            "human_keyframe_pass": "pending",
                            "final_human_pass": "pending",
                            "temporal_consistency": "pending",
                            "silhouette_readability": "pending",
                            "anti_ai_look": "pending",
                        },
                    },
                }
            ]
        )
        errs, warns = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertEqual(errs, [], errs)

    def test_ready_rotoscope_requires_consent_style_lock_and_review(self) -> None:
        base_rs = {
            "mode": "traced_2d",
            "captures": [
                {
                    "capture_id": "cap-1",
                    "source_type": "self_filmed",
                    "sha256": "c" * 64,
                    "private_storage_ref": "capture-store:cap-1",
                    "fps": 60,
                }
            ],
            "likeness": {
                "consent_status": "cleared",
                "consent_ref": "consent-1",
                "subject_is_minor": False,
                "guardian_consent_ref": None,
                "recognizable": False,
                "cloud_processing_allowed": False,
                "opt_ins": {
                    "commercial_game": True,
                    "trailers": False,
                    "cross_project_reuse": False,
                    "cloud_processing": False,
                    "model_training": False,
                },
            },
            "style_lock": {
                "art_bible_path": "docs/art/art-bible.md",
                "art_bible_commit": "abc1234",
                "palette_ref": "docs/art/rotoscope-profile.json",
                "target_fps": 12,
            },
            "tools": [
                {
                    "name": "opencv",
                    "version": "4.10.0",
                    "license": "Apache-2.0",
                    "service": {"tier": "local", "qualification": "qualified"},
                }
            ],
            "generative_ai_used": False,
            "review": {
                "human_review_policy": "required",
                "human_keyframe_pass": "pending",
                "final_human_pass": "pending",
                "temporal_consistency": "pass",
                "silhouette_readability": "pass",
                "anti_ai_look": "pass",
            },
        }
        entry = {
            "id": "demo-game:cutscene:council-vignette",
            "name": "Council Vignette",
            "asset_class": "rotoscope_vignettes",
            "medium": "cutscene",
            "milestone_tier": "M2",
            "status": "ready",
            "summary": "Short traced vignette.",
            "tier0_fallback": "Comic panel stills",
            "rotoscope": base_rs,
        }
        errs, _ = validate_asset_manifest_dict(
            _minimal_manifest(assets=[entry]), expected_project_id="demo-game"
        )
        self.assertTrue(any("human_keyframe_pass" in e for e in errs), errs)

        ready_rs = dict(base_rs)
        ready_rs["review"] = {
            "human_review_policy": "required",
            "human_keyframe_pass": "pass",
            "final_human_pass": "pass",
            "temporal_consistency": "pass",
            "silhouette_readability": "pass",
            "anti_ai_look": "pass",
        }
        entry["rotoscope"] = ready_rs
        errs_ok, _ = validate_asset_manifest_dict(
            _minimal_manifest(assets=[entry]), expected_project_id="demo-game"
        )
        self.assertEqual(errs_ok, [], errs_ok)

        waived_rs = dict(ready_rs)
        waived_rs["review"] = {
            "human_review_policy": "waived",
            "waiver_ref": "waiver-rotoscope-001",
            "human_keyframe_pass": "waived",
            "final_human_pass": "waived",
            "temporal_consistency": "pass",
            "silhouette_readability": "pass",
            "anti_ai_look": "pass",
        }
        entry["rotoscope"] = waived_rs
        errs_waived, _ = validate_asset_manifest_dict(
            _minimal_manifest(assets=[entry]), expected_project_id="demo-game"
        )
        self.assertEqual(errs_waived, [], errs_waived)

    def test_paid_rotoscope_tool_requires_cloud_opt_in(self) -> None:
        doc = _minimal_manifest(
            assets=[
                {
                    "id": "demo-game:animation:paid-mocap",
                    "name": "Paid Mocap Trial",
                    "asset_class": "rotoscope_motion",
                    "medium": "animation",
                    "milestone_tier": "M1",
                    "status": "in_production",
                    "summary": "Declared paid adapter only.",
                    "tier0_fallback": "Reference timing",
                    "rotoscope": {
                        "mode": "video_to_mocap",
                        "captures": [
                            {
                                "capture_id": "cap-1",
                                "source_type": "self_filmed",
                                "sha256": "d" * 64,
                                "private_storage_ref": "capture-store:cap-1",
                                "fps": 60,
                            }
                        ],
                        "likeness": {
                            "consent_status": "pending",
                            "consent_ref": "consent-1",
                            "recognizable": False,
                            "cloud_processing_allowed": False,
                            "opt_ins": {
                                "commercial_game": True,
                                "trailers": False,
                                "cross_project_reuse": False,
                                "cloud_processing": False,
                                "model_training": False,
                            },
                        },
                        "style_lock": {
                            "art_bible_path": "docs/art/art-bible.md",
                            "art_bible_commit": "abc1234",
                            "palette_ref": "docs/art/rotoscope-profile.json",
                            "target_fps": 12,
                        },
                        "tools": [
                            {
                                "name": "rokoko-vision",
                                "version": "untested",
                                "license": "unverified",
                                "service": {"tier": "paid", "qualification": "untested"},
                            }
                        ],
                        "generative_ai_used": False,
                        "review": {"human_review_policy": "required"},
                    },
                }
            ]
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertTrue(any("cloud_processing_allowed" in e for e in errs), errs)
        self.assertTrue(any("opt_ins.cloud_processing" in e for e in errs), errs)

    def test_rejects_null_characteristics_and_style_and_symlink_escape(self) -> None:
        doc = _minimal_manifest(
            assets=[
                {
                    "id": "demo-game:2d_sprite:null-blocks",
                    "name": "Null Blocks",
                    "asset_class": "chars",
                    "medium": "2d_sprite",
                    "milestone_tier": "M0",
                    "status": "missing",
                    "summary": "s",
                    "tier0_fallback": "f",
                    "characteristics": None,
                    "style": None,
                }
            ]
        )
        errs, _ = validate_asset_manifest_dict(doc, expected_project_id="demo-game")
        self.assertTrue(any("characteristics" in e for e in errs), errs)
        self.assertTrue(any("style" in e for e in errs), errs)

        with tempfile.TemporaryDirectory() as tmp:
            outside = Path(tmp) / "secret.yaml"
            outside.write_text("schema_version: 1\n", encoding="utf-8")
            repo = Path(tmp) / "SymlinkGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "docs" / "art").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: sym\nproject_name: Sym\nproject_type: game\n",
                encoding="utf-8",
            )
            (repo / "docs" / "art" / "asset-manifest.yaml").symlink_to(outside)
            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(audit["ok"], audit)
            self.assertTrue(any("symlink" in e.lower() or "escape" in e.lower() or "outside" in e.lower() for e in audit["errors"]), audit)


if __name__ == "__main__":
    unittest.main()
