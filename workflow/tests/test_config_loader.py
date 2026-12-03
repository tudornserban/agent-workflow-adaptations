from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import (
    discover_workflow_root,
    is_submodule_layout,
    load_project_config,
    parse_yaml,
    resolve_effective_git_enabled,
)

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestYamlParser(unittest.TestCase):
    def test_parses_nested_mappings_lists_and_scalars(self) -> None:
        raw = """
# comment line
schema_version: 2
project_name: "Dynamic GO: Arena"
enabled: true
disabled: false
empty_val: null
ratio: 0.85
inline_list: ["a", "b:c", 3, true]
nested:
  host: gitlab
  items:
    - path: "docs/strategic"
      priority: 1
      tag: strategic
    - path: "docs/adr"
      priority: 2
"""
        data = parse_yaml(raw)
        self.assertEqual(data["schema_version"], 2)
        self.assertEqual(data["project_name"], "Dynamic GO: Arena")
        self.assertIs(data["enabled"], True)
        self.assertIs(data["disabled"], False)
        self.assertIsNone(data["empty_val"])
        self.assertAlmostEqual(data["ratio"], 0.85)
        self.assertEqual(data["inline_list"], ["a", "b:c", 3, True])
        self.assertEqual(data["nested"]["host"], "gitlab")
        self.assertEqual(len(data["nested"]["items"]), 2)
        self.assertEqual(data["nested"]["items"][0]["path"], "docs/strategic")
        self.assertEqual(data["nested"]["items"][1]["priority"], 2)

    def test_parses_empty_collections_and_inline_dict(self) -> None:
        raw = """
creative_gates: []
meta: {}
git: { host: "github", target_branch: "main", require_feature_branch: true }
"""
        data = parse_yaml(raw)
        self.assertEqual(data["creative_gates"], [])
        self.assertEqual(data["meta"], {})
        self.assertEqual(data["git"]["host"], "github")
        self.assertIs(data["git"]["require_feature_branch"], True)

    def test_malformed_yaml_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            parse_yaml("schema_version: 2\n  bad_indent_without_parent: true\n")
        with self.assertRaises(ValueError):
            parse_yaml("broken_list: [a, b\n")


class TestDiscoveryAndConfigLoader(unittest.TestCase):
    def test_discover_workflow_root_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create sibling and submodule candidates
            sibling_wf = root / "AgentWorkflowAdaptations"
            (sibling_wf / "workflow").mkdir(parents=True)
            (sibling_wf / "workflow-flags.yaml").write_text("GIT_ENABLED: true\n", encoding="utf-8")

            repo = root / "GameSeeds" / "MyGame"
            repo.mkdir(parents=True)

            # 1. ../../AgentWorkflowAdaptations
            self.assertEqual(discover_workflow_root(repo), sibling_wf.resolve())

            # 2. Submodule takes precedence over ../../
            sub_wf = repo / "external" / "AgentWorkflowAdaptations"
            (sub_wf / "workflow").mkdir(parents=True)
            (sub_wf / "workflow-flags.yaml").write_text("GIT_ENABLED: true\n", encoding="utf-8")
            self.assertEqual(discover_workflow_root(repo), sub_wf.resolve())
            self.assertTrue(is_submodule_layout(repo, sub_wf))
            self.assertFalse(is_submodule_layout(repo, sibling_wf))

            # 3. Env var takes precedence over submodule
            env_wf = root / "CustomWorkflow"
            (env_wf / "workflow").mkdir(parents=True)
            (env_wf / "workflow-flags.yaml").write_text("GIT_ENABLED: true\n", encoding="utf-8")
            old_env = os.environ.get("AGENT_WORKFLOW_ROOT")
            try:
                os.environ["AGENT_WORKFLOW_ROOT"] = str(env_wf)
                self.assertEqual(discover_workflow_root(repo), env_wf.resolve())
            finally:
                if old_env is None:
                    os.environ.pop("AGENT_WORKFLOW_ROOT", None)
                else:
                    os.environ["AGENT_WORKFLOW_ROOT"] = old_env

            # 4. Explicit arg takes precedence over everything
            self.assertEqual(discover_workflow_root(repo, explicit=sibling_wf), sibling_wf.resolve())

    def test_load_project_config_merges_preset_overrides_and_git_killswitch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "MyLib"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: mylib
project_name: MyLib
project_type: library
protected_write_prefixes:
  - "third_party"
flags:
  GIT_ENABLED: true
  MAX_DEBUG_RETRIES: 5
access_overrides:
  implementer:
    add_forbidden_write: ["core/interfaces/"]
  reviewer:
    replace_can_write: ["specs/"]
""",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(cfg["project_type"], "library")
            self.assertIn("module_scope_respected", cfg["review_invariants"])
            self.assertIn(".env", cfg["protected_write_prefixes"])
            self.assertIn("third_party", cfg["protected_write_prefixes"])
            self.assertEqual(cfg["flags"]["MAX_DEBUG_RETRIES"], 5)
            self.assertIn("core/interfaces/", cfg["roles"]["implementer"]["forbidden_write"])
            self.assertEqual(cfg["roles"]["reviewer"]["can_write"], ["specs/"])

            # Env var override disables GIT_ENABLED even when global & project are true
            self.assertTrue(resolve_effective_git_enabled(cfg, env={}))
            self.assertFalse(
                resolve_effective_git_enabled(cfg, env={"AGENT_WORKFLOW_GIT_ENABLED": "false"})
            )
            self.assertFalse(
                resolve_effective_git_enabled(cfg, env={"AGENT_WORKFLOW_GIT_ENABLED": "0"})
            )
            self.assertFalse(
                resolve_effective_git_enabled(cfg, env={"AGENT_WORKFLOW_GIT_ENABLED": "no"})
            )

    def test_transitional_legacy_consumer_workflow_flags_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "LegacyGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: lg\nproject_name: Legacy\nproject_type: game\n",
                encoding="utf-8",
            )
            (repo / "workflow" / "workflow-flags.yaml").write_text(
                "GIT_ENABLED: false\nMAX_REVIEW_RETRIES: 4\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(cfg["flags"]["MAX_REVIEW_RETRIES"], 4)
            self.assertFalse(resolve_effective_git_enabled(cfg, env={}))

    def test_quoted_false_git_enabled_fails_closed_and_check_project_rejects_it(self) -> None:
        from workflow.tools.check_project import audit_project

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "QuotedFalse"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                'schema_version: 2\nproject_id: qf\nproject_name: QF\nproject_type: game\nflags:\n  GIT_ENABLED: "false"\n',
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(resolve_effective_git_enabled(cfg, env={}))
            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(audit["ok"])

            # Malformed YAML returns ok: False instead of raising
            (repo / "workflow" / "project.yaml").write_text("broken: [unclosed\n", encoding="utf-8")
            bad_audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(bad_audit["ok"])
            self.assertTrue(bad_audit["errors"])

    def test_asset_profile_defaults_and_validation(self) -> None:
        from workflow.tools.check_project import audit_project, validate_project_config_dict

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ProfileGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core.\n", encoding="utf-8")
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: profile-game
project_name: "Profile Game"
project_type: game
asset_profile:
  manifest_path: "docs/art/asset-manifest.yaml"
  art_bible_path: "docs/art/art-bible.md"
  universe_canon_ref: "zodiac-military"
  engine: "godot4"
  preferred_formats:
    image: "png"
    model_3d: "glb"
    audio: "ogg"
  style_pillars: ["high-contrast silhouette"]
  allowed_licenses: ["CC0", "MIT"]
  disallowed_licenses: ["CC-BY-NC"]
  budget_posture: "zero_cost_first"
  custom_asset_classes: ["unit_portraits"]
""",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(cfg["asset_profile"]["engine"], "godot4")
            self.assertEqual(cfg["asset_profile"]["budget_posture"], "zero_cost_first")
            self.assertEqual(cfg["asset_profile"]["preferred_formats"]["audio"], "ogg")

            audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
            self.assertTrue(audit["ok"], audit)

        # Reject target_milestone (single source of truth is asset-manifest.yaml), bad budget_posture, and traversal paths
        bad_raw = {
            "schema_version": 2,
            "project_id": "g",
            "project_name": "G",
            "project_type": "game",
            "asset_profile": {
                "target_milestone": "M1",
                "budget_posture": "unlimited_aaa",
                "manifest_path": "../escape.yaml",
                "art_bible_path": "/abs/bible.md",
            },
        }
        errs = validate_project_config_dict(bad_raw)
        self.assertTrue(any("target_milestone" in e for e in errs), errs)
        self.assertTrue(any("budget_posture" in e for e in errs), errs)
        self.assertTrue(any("manifest_path" in e for e in errs), errs)
        self.assertTrue(any("art_bible_path" in e for e in errs), errs)

        # Unhashable list/dict enum values in project config must return errors rather than raising TypeError
        unhashable_raw = {
            "schema_version": 2,
            "project_id": "g",
            "project_name": "G",
            "project_type": ["game"],
            "maturity_tier": {"t": "T2"},
            "git": {"host": ["github"], "mr_mode": {}},
            "asset_profile": {"budget_posture": ["indie_lean"]},
        }
        u_errs = validate_project_config_dict(unhashable_raw)
        self.assertTrue(any("project_type" in e for e in u_errs), u_errs)
        self.assertTrue(any("maturity_tier" in e for e in u_errs), u_errs)
        self.assertTrue(any("git.host" in e for e in u_errs), u_errs)
        self.assertTrue(any("git.mr_mode" in e for e in u_errs), u_errs)
        self.assertTrue(any("budget_posture" in e for e in u_errs), u_errs)


if __name__ == "__main__":
    unittest.main()
