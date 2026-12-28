from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from mcp.workspace_agent_mcp.server import WorkspaceAgentHandlers
from workflow.feedback.adapters.ai_playtest import AiPlaytestAdapter
from workflow.feedback.adapters.base import NotConfigured, validate_feedback_item
from workflow.feedback.adapters.discord import DiscordAdapter
from workflow.feedback.adapters.itch_io import ItchIoAdapter
from workflow.feedback.adapters.playtest_notes_forms import PlaytestNotesFormsAdapter
from workflow.feedback.adapters.social_comment_threads import SocialCommentThreadsAdapter
from workflow.feedback.adapters.steam_forums import SteamForumsAdapter
from workflow.feedback.adapters.steam_reviews import SteamReviewsAdapter
from workflow.feedback.ledger import append_feedback_items, build_feedback_digest, ingest_adapters, load_ledger
from workflow.orchestrator.lifecycle_machine import init_lifecycle
from workflow.tools.export_bot_manifest import build_manifest, check_manifest, write_manifest
from workflow.tools.validate_handoff import validate_payload

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "feedback"


def _project_config(extra: str = "") -> str:
    base = """schema_version: 2
project_id: sample-game
project_name: Sample
project_type: game
lifecycle:
  enabled: true
  state_path: workflow/lifecycle/state.json
feedback_hub:
  enabled: true
  ledger_path: workflow/feedback/ledger.jsonl
  open_ticket_ids:
    - task-duplicate-key
  adapters:
    ai_playtest:
      enabled: true
    playtest_notes_forms:
      enabled: true
      inbox_glob: workflow/feedback/imports/*.{md,csv}
    itch_io:
      enabled: true
    steam_reviews:
      enabled: false
    steam_forums:
      enabled: false
    discord:
      enabled: false
    social_comment_threads:
      enabled: false
"""
    return base + extra


class TestFeedbackPr3(unittest.TestCase):
    def _make_repo(self) -> tempfile.TemporaryDirectory:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "workflow").mkdir(parents=True)
        (repo / "workflow" / "project.yaml").write_text(_project_config(), encoding="utf-8")
        return tmp

    def _load_cfg(self, repo: Path) -> dict:
        from workflow.config_loader import load_project_config

        return load_project_config(repo, workflow_root=WORKFLOW_ROOT)

    def test_ai_playtest_adapter(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        out = repo / "workflow" / "playtest" / "runs"
        out.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_playtest-handoff.json", out / "run-fixture-1-handoff.json")
        cfg = self._load_cfg(repo)
        items = AiPlaytestAdapter().ingest(cfg, repo)
        self.assertGreaterEqual(len(items), 3)
        self.assertTrue(any(i.episode_digest_tick == "tick-001" for i in items))
        self.assertEqual(validate_feedback_item(items[0].to_dict()), [])

    def test_playtest_notes_forms_md_and_csv(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        inbox = repo / "workflow" / "feedback" / "imports"
        inbox.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_notes.md", inbox / "notes.md")
        shutil.copy(FIXTURES / "sample_form.csv", inbox / "form.csv")
        cfg = self._load_cfg(repo)
        items = PlaytestNotesFormsAdapter().ingest(cfg, repo)
        self.assertGreaterEqual(len(items), 3)
        severities = {i.severity for i in items}
        self.assertIn("major", severities)
        self.assertIn("minor", severities)

    def test_itch_io_cache_fixture(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        cache = repo / "workflow" / "feedback" / "cache"
        cache.mkdir(parents=True)
        shutil.copy(FIXTURES / "itch_io_comments.json", cache / "itch_io_page.json")
        cfg = self._load_cfg(repo)
        items = ItchIoAdapter().ingest(cfg, repo)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].source_adapter, "itch_io")

    def test_stub_adapters_not_configured_when_enabled(self) -> None:
        cfg = {
            "feedback_hub": {
                "enabled": True,
                "adapters": {
                    "steam_reviews": {"enabled": True},
                    "steam_forums": {"enabled": True},
                    "discord": {"enabled": True},
                    "social_comment_threads": {"enabled": True},
                },
            }
        }
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: shutil.rmtree(repo, ignore_errors=True))
        for cls in (SteamReviewsAdapter, SteamForumsAdapter, DiscordAdapter, SocialCommentThreadsAdapter):
            with self.assertRaises(NotConfigured):
                cls().ingest(cfg, repo)

    def test_ledger_dedupe_and_digest_validation(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        playtest_dir = repo / "workflow" / "playtest" / "runs"
        playtest_dir.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_playtest-handoff.json", playtest_dir / "run-handoff.json")
        inbox = repo / "workflow" / "feedback" / "imports"
        inbox.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_notes.md", inbox / "notes.md")
        cache = repo / "workflow" / "feedback" / "cache"
        cache.mkdir(parents=True)
        shutil.copy(FIXTURES / "itch_io_comments.json", cache / "itch_io_page.json")
        cfg = self._load_cfg(repo)
        init_lifecycle(repo, config=cfg)
        ingest = ingest_adapters(repo, config=cfg)
        self.assertGreater(ingest["appended"], 0)
        first_count = len(load_ledger(repo, cfg))
        second = ingest_adapters(repo, config=cfg)
        self.assertEqual(second["appended"], 0)
        self.assertGreater(second["skipped_duplicates"], 0)
        self.assertEqual(len(load_ledger(repo, cfg)), first_count)
        digest = build_feedback_digest(repo, config=cfg, digest_id="fd-test-1")
        self.assertEqual(digest["handoff_schema"], "FeedbackDigestHandoff")
        self.assertFalse(validate_payload(digest, config=cfg))
        self.assertIn("workflow/playtest/digests/milestone-m2.json", digest["episode_digest_refs"])

    def test_cli_feedback_commands(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        playtest_dir = repo / "workflow" / "playtest" / "runs"
        playtest_dir.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_playtest-handoff.json", playtest_dir / "x-handoff.json")
        cli = WORKFLOW_ROOT / "workflow" / "cli.py"

        st = subprocess.run(
            ["python3", str(cli), "feedback", "status", "--repo-root", str(repo), "--workflow-root", str(WORKFLOW_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(st.returncode, 0, st.stderr)
        status = json.loads(st.stdout)
        self.assertTrue(status["feedback_hub_enabled"])

        ing = subprocess.run(
            [
                "python3",
                str(cli),
                "feedback",
                "ingest",
                "--adapter",
                "ai_playtest",
                "--repo-root",
                str(repo),
                "--workflow-root",
                str(WORKFLOW_ROOT),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ing.returncode, 0, ing.stderr)
        ing_doc = json.loads(ing.stdout)
        self.assertGreaterEqual(ing_doc["appended"], 1)

        dg = subprocess.run(
            [
                "python3",
                str(cli),
                "feedback",
                "digest",
                "--repo-root",
                str(repo),
                "--workflow-root",
                str(WORKFLOW_ROOT),
                "--digest-id",
                "fd-cli-test",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(dg.returncode, 0, dg.stderr)
        self.assertIn("FeedbackDigestHandoff", dg.stdout)

    def test_export_bot_manifest_check(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name) / "bot-manifest.json"
        manifest = build_manifest(workflow_root=WORKFLOW_ROOT)
        self.assertEqual(len(manifest["role_prompts"]), 15)
        write_manifest(manifest, out)
        self.assertFalse(check_manifest(manifest, out))
        manifest["engine"]["git_commit"] = "deadbeef"
        self.assertTrue(check_manifest(manifest, out))

    def test_mcp_lifecycle_and_feedback_handlers(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name)
        game = ws / "GameSeeds" / "Sample"
        game.mkdir(parents=True)
        (game / "workflow").mkdir(parents=True)
        (game / "workflow" / "project.yaml").write_text(_project_config(), encoding="utf-8")
        init_lifecycle(game, config=self._load_cfg(game))
        handlers = WorkspaceAgentHandlers(
            workspace_root=ws,
            workflow_root=WORKFLOW_ROOT,
            audit_log_path=ws / "audit.jsonl",
        )

        lc = json.loads(handlers.lifecycle_status("GameSeeds/Sample"))
        self.assertTrue(lc["ok"])
        self.assertEqual(lc["status"]["lifecycle_state"], "M0_CONCEPT")

        fb_st = json.loads(handlers.feedback_status("GameSeeds/Sample"))
        self.assertTrue(fb_st["ok"])

        denied = json.loads(handlers.feedback_ingest("implementer", "GameSeeds/Sample"))
        self.assertFalse(denied["ok"])

        playtest_dir = game / "workflow" / "playtest" / "runs"
        playtest_dir.mkdir(parents=True)
        shutil.copy(FIXTURES / "sample_playtest-handoff.json", playtest_dir / "m-handoff.json")

        ok = json.loads(handlers.feedback_ingest("playtest-lead", "GameSeeds/Sample", "ai_playtest"))
        self.assertTrue(ok["ok"])
        self.assertGreaterEqual(ok["result"]["appended"], 1)

    def test_open_ticket_dedupe_on_append(self) -> None:
        tmp = self._make_repo()
        repo = Path(tmp.name)
        cfg = self._load_cfg(repo)
        from workflow.feedback.adapters.base import normalize_feedback_item

        item = normalize_feedback_item(
            source_adapter="playtest_notes_forms",
            source_ref="workflow/feedback/imports/x.md",
            verbatim="duplicate ticket body",
        )
        item.dedupe_key = "task-duplicate-key"
        res = append_feedback_items(repo, [item], config=cfg)
        self.assertEqual(res["appended"], 0)
        self.assertEqual(res["skipped_duplicates"], 1)


if __name__ == "__main__":
    unittest.main()