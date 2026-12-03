from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.tools.git_mr import check_git_mr, push_mr

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _init_git_repo(repo: Path, branch: str = "feat/demo") -> None:
    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    (repo / "README.md").write_text("hi\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    if branch != "main":
        subprocess.run(["git", "checkout", "-b", branch], cwd=repo, check=True, capture_output=True)


class TestGitMr(unittest.TestCase):
    def test_forbids_direct_target_branch_push(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "Game"
            repo.mkdir()
            _init_git_repo(repo, branch="main")
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            res = check_git_mr(repo, config=cfg)
            self.assertFalse(res["ok"])
            self.assertIn("target branch", res["errors"][0].lower())

    def test_builds_gitlab_and_github_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "GameGH"
            repo.mkdir()
            _init_git_repo(repo, branch="feat/test-gh")
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: gh
project_name: GH
project_type: game
git:
  host: github
  mr_mode: gh_cli
  target_branch: main
""",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            res = push_mr(repo, title="Test PR", dry_run=True, config=cfg)
            self.assertTrue(res["ok"])
            joined = " && ".join(res["planned_commands"])
            self.assertIn("gh pr create", joined)

            # When GIT_MR_ON_PUSH is false, omit gh pr create / MR flags
            cfg["flags"]["GIT_MR_ON_PUSH"] = False
            res_no_mr = push_mr(repo, title="Test Push Only", dry_run=True, config=cfg)
            self.assertTrue(res_no_mr["ok"])
            joined_no_mr = " && ".join(res_no_mr["planned_commands"])
            self.assertNotIn("gh pr create", joined_no_mr)
            self.assertIn("git push", joined_no_mr)

    def test_defaults_to_github_gh_cli_and_preserves_explicit_gitlab_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "DefaultHostGame"
            repo.mkdir()
            _init_git_repo(repo, branch="feat/default-gh")
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: dg\nproject_name: DG\nproject_type: game\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(cfg["git"]["host"], "github")
            self.assertEqual(cfg["git"]["mr_mode"], "gh_cli")
            chk = check_git_mr(repo, config=cfg)
            self.assertEqual(chk["mr_mode"], "gh_cli")
            res = push_mr(repo, title="Default PR", dry_run=True, config=cfg)
            self.assertTrue(res["ok"])
            self.assertIn("gh pr create", " && ".join(res["planned_commands"]))

            # Explicit GitLab mirror/legacy config remains supported
            (repo / "workflow" / "project.yaml").write_text(
                """
schema_version: 2
project_id: dg
project_name: DG
project_type: game
git:
  host: gitlab
  mr_mode: gitlab_push_options
""",
                encoding="utf-8",
            )
            cfg_gl = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            res_gl = push_mr(repo, title="GitLab MR", dry_run=True, config=cfg_gl)
            self.assertTrue(res_gl["ok"])
            self.assertIn("merge_request.create", " && ".join(res_gl["planned_commands"]))

    def test_submodule_layout_does_not_dirty_workflow_root_when_git_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "StandaloneGame"
            repo.mkdir()
            _init_git_repo(repo, branch="feat/sub")
            sub_wf = repo / "external" / "AgentWorkflowAdaptations"
            (sub_wf / "workflow" / "policies").mkdir(parents=True)
            (sub_wf / "logs").mkdir(parents=True)
            (sub_wf / "workflow-flags.yaml").write_text("GIT_ENABLED: true\n", encoding="utf-8")
            (sub_wf / "workflow" / "policies" / "access-policy.yaml").write_text(
                (WORKFLOW_ROOT / "workflow" / "policies" / "access-policy.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (sub_wf / "workflow" / "policies" / "model-routing.yaml").write_text(
                (WORKFLOW_ROOT / "workflow" / "policies" / "model-routing.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: sg\nproject_name: SG\nproject_type: game\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=sub_wf)
            res = push_mr(
                repo,
                title="Deferred",
                config=cfg,
                env={"AGENT_WORKFLOW_GIT_ENABLED": "false"},
            )
            self.assertTrue(res["deferred"])
            self.assertTrue((repo / "workflow" / "logs" / "git-deferred-actions.log").is_file())
            self.assertFalse((sub_wf / "logs" / "git-deferred-actions.log").exists())


if __name__ == "__main__":
    unittest.main()
