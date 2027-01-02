from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from workflow.tools.build_knowledge_index import build_index
from workflow.tools.check_project import audit_project

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestCliAndTemplates(unittest.TestCase):
    def test_cli_dry_run_and_kb_index_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "NoKbGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: nokb
project_name: NoKB
project_type: game
knowledge_index:
  enabled: false
""",
                encoding="utf-8",
            )
            (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core at start.\n", encoding="utf-8")

            # CLI state dry-run
            proc = subprocess.run(
                [sys.executable, str(WORKFLOW_ROOT / "workflow" / "cli.py"), "--repo-root", str(repo), "state", "dry-run"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])

            # CLI kb-index exits 0 and skips cleanly when disabled
            proc_kb = subprocess.run(
                [sys.executable, str(WORKFLOW_ROOT / "workflow" / "cli.py"), "--repo-root", str(repo), "kb-index"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_kb.returncode, 0, proc_kb.stderr)
            self.assertTrue(json.loads(proc_kb.stdout)["skipped"])

            # CLI check-project passes
            proc_chk = subprocess.run(
                [sys.executable, str(WORKFLOW_ROOT / "workflow" / "cli.py"), "--repo-root", str(repo), "check-project"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_chk.returncode, 0, proc_chk.stderr)
            self.assertTrue(json.loads(proc_chk.stdout)["ok"])

    def test_starter_templates_are_valid_and_include_memory_rule(self) -> None:
        templates_dir = WORKFLOW_ROOT / "workflow" / "templates"
        for kind in ("game", "library", "android"):
            with tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp) / f"demo_{kind}"
                (repo / "workflow").mkdir(parents=True)
                (repo / "workflow" / "project.yaml").write_text(
                    (templates_dir / f"project.{kind}.yaml").read_text(encoding="utf-8"),
                    encoding="utf-8",
                )
                agents_text = (templates_dir / f"AGENTS.{kind}.md").read_text(encoding="utf-8")
                self.assertIn('## Personal memory (MCP server "memory")', agents_text)
                self.assertIn("memory_core", agents_text)
                if kind == "game":
                    self.assertIn("asset-planner", agents_text)
                    self.assertIn("docs/art/asset-manifest.yaml", agents_text)
                    (repo / "docs" / "art").mkdir(parents=True)
                    (repo / "docs" / "art" / "asset-manifest.yaml").write_text(
                        (templates_dir / "asset-manifest.yaml").read_text(encoding="utf-8"),
                        encoding="utf-8",
                    )
                (repo / "AGENTS.md").write_text(agents_text, encoding="utf-8")

                audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
                self.assertTrue(audit["ok"], f"{kind} template audit failed: {audit}")
                if kind == "game":
                    self.assertEqual(audit["warnings"], [], f"game template audit had warnings: {audit}")

    def test_workflow_run_launcher_forwards_cli(self) -> None:
        launcher = WORKFLOW_ROOT / "workflow" / "templates" / "workflow_run.py"
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "LauncherRepo"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: lr\nproject_name: LR\nproject_type: game\n",
                encoding="utf-8",
            )
            proc = subprocess.run(
                [
                    sys.executable,
                    str(launcher),
                    "--workflow-root",
                    str(WORKFLOW_ROOT),
                    "--repo-root",
                    str(repo),
                    "state",
                    "dry-run",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(json.loads(proc.stdout)["ok"])

    def test_skills_registry_and_role_prompts_are_consistent(self) -> None:
        from workflow.config_loader import parse_yaml

        registry = parse_yaml((WORKFLOW_ROOT / "skills-registry.yaml").read_text(encoding="utf-8"))
        skills = registry.get("skills") or []
        skill_ids = {s["id"] for s in skills}
        self.assertIn("asset-needs-cataloging", skill_ids)
        self.assertIn("asset-sourcing-and-vetting", skill_ids)
        for skill in skills:
            skill_path = WORKFLOW_ROOT / skill["path"]
            self.assertTrue(skill_path.is_file(), f"Missing registered skill file: {skill['path']}")

        planner_prompt = (WORKFLOW_ROOT / "workflow" / "agents" / "asset-planner.md").read_text(encoding="utf-8")
        self.assertIn("memory_core", planner_prompt)
        self.assertIn("asset-needs-cataloging", planner_prompt)
        self.assertIn("asset-sourcing-and-vetting", planner_prompt)

    def test_templates_and_all_migration_plans_use_github_canonical_and_v2_asset_profile(self) -> None:
        import re

        from workflow.config_loader import parse_yaml
        from workflow.tools.check_project import validate_project_config_dict

        templates_dir = WORKFLOW_ROOT / "workflow" / "templates"
        for kind in ("game", "library", "android"):
            parsed = parse_yaml((templates_dir / f"project.{kind}.yaml").read_text(encoding="utf-8"))
            self.assertEqual(parsed["git"]["host"], "github", f"{kind} template must default to github")
            self.assertEqual(parsed["git"]["mr_mode"], "gh_cli", f"{kind} template must default to gh_cli")

        migrations_dir = WORKFLOW_ROOT / "docs" / "migrations"
        workflow_only_migrations = frozenset({"asset-manifest-v1-rotoscope.md"})
        migration_files = sorted(
            p
            for p in migrations_dir.glob("*.md")
            if p.name != "README.md" and p.name not in workflow_only_migrations
        )
        self.assertEqual(len(migration_files), 10)
        rotoscope_note = migrations_dir / "asset-manifest-v1-rotoscope.md"
        self.assertTrue(rotoscope_note.is_file(), "workflow-only rotoscope schema note must exist")
        for mf in migration_files:
            text = mf.read_text(encoding="utf-8")
            match = re.search(r"```yaml\n(.*?)\n```", text, flags=re.DOTALL)
            self.assertIsNotNone(match, f"No starter project.yaml block found in {mf.name}")
            raw_cfg = parse_yaml(match.group(1))
            errs = validate_project_config_dict(raw_cfg)
            self.assertEqual(errs, [], f"Invalid project.yaml in {mf.name}: {errs}")
            self.assertEqual(raw_cfg["git"]["host"], "github", f"{mf.name} must use host: github")
            self.assertEqual(raw_cfg["git"]["mr_mode"], "gh_cli", f"{mf.name} must use mr_mode: gh_cli")
            if raw_cfg["project_type"] == "game":
                self.assertIn("asset_profile", raw_cfg, f"{mf.name} missing asset_profile")
                self.assertIn("asset-planner", text, f"{mf.name} missing asset-planner onboarding notes")


if __name__ == "__main__":
    unittest.main()
