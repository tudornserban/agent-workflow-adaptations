from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.knowledge.anomalies import (
    harvest_repo_anomalies,
    harvest_workspace_anomalies,
)
from workflow.knowledge.episodic import retract_note
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.orchestrator.state_machine import advance_feature, fail_feature, init_feature

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _write_telemetry(
    path: Path,
    *,
    feature_id: str = "feat-1",
    run_id: str = "run-1",
    role: str = "implementer",
    state: str = "VERIFYING",
    status: str = "success",
    wrong_assumptions: list[str] | None = None,
    errors: list[str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wa = list(wrong_assumptions or [])
    doc = {
        "telemetry_schema_version": 2,
        "feature_id": feature_id,
        "run_id": run_id,
        "role": role,
        "state": state,
        "status": status,
        "started_at": "2026-12-23T10:00:00Z",
        "finished_at": "2026-12-23T10:02:00Z",
        "duration_seconds": 120,
        "task_difficulty": "high",
        "recommended_tier": "reasoning",
        "actual_tier": "reasoning",
        "routing_rationale": "test run",
        "scope_compliant": True,
        "wrong_assumptions_count": len(wa),
        "wrong_assumptions": wa,
        "errors": list(errors or []),
        "inputs": ["specs/feat-1/plan.md"],
        "outputs": ["src/core.py"],
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


class TestKnowledgeAnomalies(unittest.TestCase):
    def _make_workspace(self) -> tuple[Path, Path, Path]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name)
        kb_dir = ws / ".workflow-kb"

        g1 = ws / "GameSeeds" / "AlphaGame"
        (g1 / "workflow" / "logs").mkdir(parents=True)
        (g1 / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: alphagame\nproject_name: AlphaGame\nproject_type: game\n",
            encoding="utf-8",
        )
        _write_telemetry(
            g1 / "specs" / "combat-core" / "telemetry-v1.json",
            feature_id="combat-core",
            run_id="combat-01",
            role="implementer",
            wrong_assumptions=[
                "Initial JsonParser held const std::string& to temporary oss.str(); store by value instead."
            ],
        )
        _write_telemetry(
            g1 / "specs" / "combat-core" / "telemetry-fail.json",
            feature_id="combat-core",
            run_id="combat-02",
            role="implementer",
            status="fail",
            errors=["Determinism hash mismatch between tick 120 and replay."],
        )
        # Playtest telemetry with an error should NOT be harvested into engineering anomaly notes
        _write_telemetry(
            g1 / "workflow" / "logs" / "playtest" / "pt-a1-20261223-01-telemetry.json",
            feature_id="combat-core",
            run_id="pt-a1-20261223-01",
            role="implementer",
            status="fail",
            errors=["Playtest harness timeout"],
        )

        g2 = ws / "GameSeeds" / "BetaGame"
        (g2 / "workflow" / "logs").mkdir(parents=True)
        (g2 / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: betagame\nproject_name: BetaGame\nproject_type: game\n",
            encoding="utf-8",
        )
        events = [
            {
                "at": "2026-12-20T19:22:46Z",
                "action": "fail",
                "feature_id": "02_shop_core",
                "from_state": "REVIEWING",
                "to_state": "IMPLEMENTING",
                "reason": "Review found unnormalized catalog keys accepted by shop loader",
                "debug_retry_count": 0,
                "review_fail_count": 1,
            }
        ]
        (g2 / "workflow" / "logs" / "events.jsonl").write_text(
            "\n".join(json.dumps(e) for e in events) + "\n",
            encoding="utf-8",
        )
        return ws, g1, kb_dir

    def test_harvest_repo_anomalies_dry_run_idempotent_and_respects_retraction(self) -> None:
        ws, g1, kb_dir = self._make_workspace()
        cfg = load_project_config(g1, workflow_root=WORKFLOW_ROOT)

        # Dry run writes nothing
        dry = harvest_repo_anomalies(g1, kb_dir, config=cfg, dry_run=True)
        self.assertTrue(dry["ok"])
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["candidates_found"], 2)
        self.assertEqual(dry["created_count"], 0)
        self.assertFalse(kb_paths(kb_dir)["db_path"].exists())

        # Live harvest creates 2 notes (1 debugging_lesson + 1 failure_postmortem), skips playtest
        res1 = harvest_repo_anomalies(g1, kb_dir, config=cfg, dry_run=False)
        self.assertTrue(res1["ok"])
        self.assertEqual(res1["created_count"], 2)
        self.assertEqual(res1["skipped_existing_count"], 0)
        kinds = sorted(n["kind"] for n in res1["created_notes"])
        self.assertEqual(kinds, ["debugging_lesson", "failure_postmortem"])

        # Second run is 100% idempotent
        res2 = harvest_repo_anomalies(g1, kb_dir, config=cfg, dry_run=False)
        self.assertEqual(res2["created_count"], 0)
        self.assertEqual(res2["skipped_existing_count"], 2)

        # Retracting a harvested note prevents re-harvesting it
        retract_id = res1["created_notes"][0]["note_id"]
        retract_note(kb_dir, agent_role="coordinator", note_id=retract_id, reason="superseded")
        res3 = harvest_repo_anomalies(g1, kb_dir, config=cfg, dry_run=False)
        self.assertEqual(res3["created_count"], 0)
        self.assertEqual(res3["skipped_existing_count"], 2)

    def test_harvest_workspace_anomalies_and_cli(self) -> None:
        ws, _, kb_dir = self._make_workspace()
        res = harvest_workspace_anomalies(ws, kb_dir, workflow_root=WORKFLOW_ROOT, dry_run=False)
        self.assertTrue(res["ok"])
        # 2 from AlphaGame telemetry + 1 from BetaGame events.jsonl
        self.assertEqual(res["created_count"], 3)
        self.assertEqual(res["skipped_existing_count"], 0)

        # CLI re-run across workspace reports 0 new and 3 skipped
        proc = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_ROOT / "workflow" / "cli.py"),
                "--workflow-root",
                str(WORKFLOW_ROOT),
                "kb",
                "harvest-anomalies",
                "--workspace-root",
                str(ws),
                "--workspace",
                "--kb-dir",
                str(kb_dir),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        cli_out = json.loads(proc.stdout)
        self.assertTrue(cli_out["ok"])
        self.assertEqual(cli_out["created_count"], 0)
        self.assertEqual(cli_out["skipped_existing_count"], 3)

    def test_fsm_fail_feature_auto_captures_postmortem_when_kb_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "MyGame"
            kb_dir = Path(tmp) / ".workflow-kb"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: mygame\nproject_name: MyGame\nproject_type: game\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            cfg["flags"]["MAX_DEBUG_RETRIES"] = 1
            # Initialize an active KB store so live capture activates
            open_kb_connection(kb_paths(kb_dir)["db_path"]).close()
            init_feature(repo, "feat-x", difficulty="low", config=cfg)
            advance_feature(repo, "feat-x", config=cfg)  # SPEC_READY
            advance_feature(repo, "feat-x", config=cfg)  # IMPLEMENTING
            advance_feature(repo, "feat-x", config=cfg)  # VERIFYING

            # Retry failure captures a debugging_lesson
            st = fail_feature(
                repo,
                "feat-x",
                reason="Snapshot checksum diverged on turn 42",
                config=cfg,
                kb_dir=kb_dir,
            )
            self.assertEqual(st["state"], "DEBUGGING")
            self.assertIn("captured_failure_note_id", st)

            # Escalated failure captures a failure_postmortem
            advance_feature(repo, "feat-x", config=cfg)  # IMPLEMENTING
            advance_feature(repo, "feat-x", config=cfg)  # VERIFYING
            st_esc = fail_feature(
                repo,
                "feat-x",
                reason="Deterministic checksum still diverging after retry",
                config=cfg,
                kb_dir=kb_dir,
            )
            self.assertEqual(st_esc["state"], "ESCALATED")
            self.assertIn("captured_failure_note_id", st_esc)

            conn = open_kb_connection(kb_paths(kb_dir)["db_path"])
            try:
                rows = conn.execute("SELECT kind, feature_id, body FROM episodic_notes ORDER BY created_at, note_id").fetchall()
            finally:
                conn.close()
            self.assertEqual(len(rows), 2)
            self.assertEqual({r["kind"] for r in rows}, {"debugging_lesson", "failure_postmortem"})
            self.assertTrue(any("Snapshot checksum diverged on turn 42" in r["body"] for r in rows))

            # Subsequent batch harvest does NOT duplicate the live-captured notes
            harv = harvest_repo_anomalies(repo, kb_dir, config=cfg, dry_run=False)
            self.assertEqual(harv["created_count"], 0)
            self.assertEqual(harv["skipped_existing_count"], 2)


if __name__ == "__main__":
    unittest.main()
