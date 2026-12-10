from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from workflow.config_loader import load_project_config
from workflow.knowledge.episodic import (
    maybe_pull_and_replay,
    record_citations,
    write_note,
)
from workflow.knowledge.policy import resolve_scope
from workflow.knowledge.promotion import promote_mark, promote_queue
from workflow.knowledge.query import kb_fetch, kb_query
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.sync import (
    active_episodic_write_path,
    init_sync_repo,
    is_sync_active,
    pull_sync_repo,
    push_sync_repo,
    sync_status,
)

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _init_bare_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "init", "--bare", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git init --bare failed: {proc.stderr}")
    return path


class TestKnowledgeSync(unittest.TestCase):
    def test_two_machines_concurrent_sharded_writes_cross_cite_and_promote_without_conflicts(self) -> None:
        no_global_git_env = {
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "user.useConfigOnly",
            "GIT_CONFIG_VALUE_0": "true",
        }
        with mock.patch.dict(os.environ, no_global_git_env, clear=False), tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = _init_bare_repo(root / "agent-kb-state.git")
            kb_a = root / "machine-a" / ".workflow-kb"
            kb_b = root / "machine-b" / ".workflow-kb"
            repo_a = root / "machine-a" / "GameSeeds" / "Demo"
            (repo_a / "workflow").mkdir(parents=True)
            (repo_a / "docs" / "adr").mkdir(parents=True)
            (repo_a / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: demogame\nproject_name: DemoGame\nproject_type: game\n",
                encoding="utf-8",
            )
            promoted_doc = repo_a / "docs" / "adr" / "2026-12-10-shared-lesson.md"
            promoted_doc.write_text("# Shared Lesson\nPromoted.\n", encoding="utf-8")

            # Both machines initialize while remote is still empty.
            st_a = init_sync_repo(kb_a, str(remote), writer_id="mac-studio", pull_ttl_seconds=0)
            st_b = init_sync_repo(kb_b, str(remote), writer_id="remote-agent", pull_ttl_seconds=0)
            self.assertTrue(st_a["active"])
            self.assertTrue(st_b["active"])

            # Machine A writes note_a and auto-pushes.
            note_a = write_note(
                kb_a,
                author_role="implementer",
                project_id="demogame",
                kind="gotcha",
                title="Mac build needs Ninja",
                body="Always pass -G Ninja when configuring CMake on macOS.",
                promotion_candidate=True,
            )
            self.assertTrue(note_a["sync"]["pushed"], f"note_a sync failed: {note_a['sync']}")
            self.assertTrue((kb_a / "sync" / "episodic" / "mac-studio.jsonl").is_file())

            # Machine B writes note_b WITHOUT pulling first; push auto-rebases cleanly with zero conflicts.
            note_b = write_note(
                kb_b,
                author_role="planner",
                project_id="demogame",
                kind="failure_postmortem",
                title="Remote shader cache OOM",
                body="Disable parallel LTO during low-RAM CI shader builds.",
                promotion_candidate=True,
            )
            self.assertTrue(note_b["sync"]["pushed"], f"note_b sync failed: {note_b['sync']}")
            self.assertTrue(note_b["sync"]["rebased"], f"note_b sync did not rebase: {note_b['sync']}")

            # Machine A pulls & replays -> both notes are searchable on Machine A.
            cfg = load_project_config(repo_a, workflow_root=WORKFLOW_ROOT)
            scope_coord = resolve_scope("coordinator", cfg, kb_dir=kb_a, project_id="demogame")
            conn_a = open_kb_connection(kb_paths(kb_a)["db_path"])
            try:
                maybe_pull_and_replay(kb_a, conn_a, force=True)
                hits = kb_query(conn_a, scope_coord, "shader cache OOM", limit=5)
                hit_ids = [h["chunk_id"] for h in hits["results"]]
                self.assertIn(note_b["note_id"], hit_ids)

                # Machine A fetches Machine B's note (auto-citing) and promotes it.
                fetched = kb_fetch(
                    conn_a,
                    scope_coord,
                    [note_b["note_id"]],
                    on_episodic_fetch=lambda ids: record_citations(kb_a, ids),
                )
                self.assertEqual(len(fetched["chunks"]), 1)
            finally:
                conn_a.close()

            promo = promote_mark(
                kb_a,
                agent_role="coordinator",
                repo_root=repo_a,
                note_ids=[note_b["note_id"]],
                promoted_to_relative="docs/adr/2026-12-10-shared-lesson.md",
            )
            self.assertTrue(promo["sync"]["pushed"], f"promo sync failed: {promo['sync']}")

            # Machine B pulls & replays -> note_b is marked promoted (reuse_count == 1) and removed from active search,
            # while note_a remains active on Machine B.
            conn_b = open_kb_connection(kb_paths(kb_b)["db_path"])
            try:
                maybe_pull_and_replay(kb_b, conn_b, force=True)
                row_b = conn_b.execute(
                    "SELECT status, reuse_count, promoted_to_path FROM episodic_notes WHERE note_id = ?",
                    (note_b["note_id"],),
                ).fetchone()
                self.assertIsNotNone(row_b)
                self.assertEqual(row_b["status"], "promoted")
                self.assertEqual(int(row_b["reuse_count"]), 1)
                self.assertEqual(row_b["promoted_to_path"], "docs/adr/2026-12-10-shared-lesson.md")

                active_hits = kb_query(conn_b, scope_coord, "Ninja", limit=5)
                self.assertIn(note_a["note_id"], [h["chunk_id"] for h in active_hits["results"]])
                promo_hits = kb_query(conn_b, scope_coord, "shader cache OOM", limit=5)
                self.assertNotIn(note_b["note_id"], [h["chunk_id"] for h in promo_hits["results"]])
            finally:
                conn_b.close()

            queue = promote_queue(kb_b, scope_coord)
            self.assertEqual([item["note_id"] for item in queue["items"]], [note_a["note_id"]])

    def test_legacy_episodic_preservation_offline_resilience_and_killswitch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = _init_bare_repo(root / "agent-kb-state.git")
            offline_backup = root / "agent-kb-state.offline"
            kb_dir = root / ".workflow-kb"

            # Write legacy episodic note before enabling sync.
            legacy_note = write_note(
                kb_dir,
                author_role="implementer",
                project_id="demogame",
                kind="gotcha",
                title="Legacy local gotcha",
                body="Written before sharded sync was enabled.",
            )
            self.assertNotIn("sync", legacy_note)
            self.assertTrue((kb_dir / "episodic.jsonl").is_file())

            init_sync_repo(kb_dir, str(remote), writer_id="laptop", pull_ttl_seconds=300)

            # Simulate offline by moving the bare remote temporarily.
            remote.rename(offline_backup)
            offline_pull = pull_sync_repo(kb_dir, force=True)
            self.assertFalse(offline_pull["ok"])
            self.assertTrue(offline_pull["offline"])

            offline_note = write_note(
                kb_dir,
                author_role="implementer",
                project_id="demogame",
                kind="debugging_lesson",
                title="Offline debugging note",
                body="Committed locally while offline and flushed later.",
            )
            self.assertTrue(offline_note["sync"]["committed"])
            self.assertFalse(offline_note["sync"]["pushed"])
            self.assertTrue(offline_note["sync"]["offline"])
            self.assertGreaterEqual(sync_status(kb_dir)["unpushed_commits"], 1)

            # Restore remote and flush queued commit.
            offline_backup.rename(remote)
            flushed = push_sync_repo(kb_dir)
            self.assertTrue(flushed["ok"])
            self.assertTrue(flushed["pushed"])
            self.assertEqual(sync_status(kb_dir)["unpushed_commits"], 0)

            # Verify both legacy and synced notes coexist in SQLite.
            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                maybe_pull_and_replay(kb_dir, conn, force=True)
                ids = {
                    str(r["note_id"])
                    for r in conn.execute("SELECT note_id FROM episodic_notes").fetchall()
                }
                self.assertEqual(ids, {legacy_note["note_id"], offline_note["note_id"]})
            finally:
                conn.close()

            # Killswitch via env disables remote sync and reverts writes to episodic.jsonl.
            with mock.patch.dict(os.environ, {"AGENT_WORKFLOW_KB_SYNC_ENABLED": "false"}, clear=False):
                self.assertFalse(is_sync_active(kb_dir))
                self.assertEqual(active_episodic_write_path(kb_dir), kb_paths(kb_dir)["episodic_path"])
                self.assertEqual(pull_sync_repo(kb_dir, force=True)["reason"], "sync_disabled")
                self.assertEqual(push_sync_repo(kb_dir)["reason"], "sync_disabled")

    def test_cli_kb_sync_subcommands_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote = _init_bare_repo(root / "kb-state.git")
            repo = root / "Game"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: cligame\nproject_name: CLIGame\nproject_type: game\n",
                encoding="utf-8",
            )
            kb_dir = root / "kb-store"
            cli_py = str(WORKFLOW_ROOT / "workflow" / "cli.py")

            def run_cli(*args: str) -> dict:
                proc = subprocess.run(
                    [sys.executable, cli_py, "--repo-root", str(repo), "--workflow-root", str(WORKFLOW_ROOT), "kb", *args, "--kb-dir", str(kb_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, f"CLI {args} failed: {proc.stderr}\n{proc.stdout}")
                return json.loads(proc.stdout)

            init_out = run_cli("sync", "init", str(remote), "--writer-id", "ci-runner")
            self.assertTrue(init_out["active"])
            self.assertEqual(init_out["writer_id"], "ci-runner")

            note_out = run_cli(
                "note",
                "write",
                "--role",
                "implementer",
                "--kind",
                "gotcha",
                "--title",
                "CLI sync test",
                "--body",
                "Verifies CLI note write triggers auto-push.",
            )
            self.assertTrue(note_out["sync"]["pushed"])

            status_out = run_cli("status")
            self.assertTrue(status_out["sync"]["active"])
            self.assertIn("ci-runner.jsonl", status_out["sync"]["shards"])

            pull_out = run_cli("sync", "pull")
            self.assertTrue(pull_out["pull"]["ok"])

            push_out = run_cli("sync", "push")
            self.assertTrue(push_out["ok"])


if __name__ == "__main__":
    unittest.main()
