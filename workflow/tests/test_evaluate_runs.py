from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.tools.evaluate_runs import evaluate_repo, evaluate_workspace

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _write_run(
    path: Path,
    role: str,
    tier: str,
    status: str,
    wrong: int = 0,
    scope_ok: bool = True,
    in_tok: int | None = None,
    out_tok: int | None = None,
    actual_model: str | None = None,
    task_type: str | None = None,
    state: str = "IMPLEMENTING",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "telemetry_schema_version": 2,
        "feature_id": "f1",
        "run_id": path.stem,
        "role": role,
        "state": state,
        "status": status,
        "started_at": "2026-11-26T10:00:00Z",
        "finished_at": "2026-11-26T10:01:00Z",
        "duration_seconds": 60,
        "task_difficulty": "medium",
        "recommended_tier": tier,
        "actual_tier": tier,
        "routing_rationale": "test",
        "scope_compliant": scope_ok,
        "wrong_assumptions_count": wrong,
        "inputs": [],
        "outputs": [],
    }
    if in_tok is not None:
        doc["estimated_input_tokens"] = in_tok
    if out_tok is not None:
        doc["estimated_output_tokens"] = out_tok
    if actual_model is not None:
        doc["actual_model"] = actual_model
    if task_type is not None:
        doc["task_type"] = task_type
    path.write_text(json.dumps(doc), encoding="utf-8")


class TestEvaluateRuns(unittest.TestCase):
    def test_up_tier_and_down_tier_recommendations_and_cost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "MyGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n",
                encoding="utf-8",
            )
            tel_dir = repo / "specs" / "f1" / "telemetry"
            # 4 implementer runs at fast: 2 pass, 2 fail -> pass_rate 0.50 -> up_tier
            for i in range(4):
                _write_run(
                    tel_dir / f"imp_{i}.json",
                    "implementer",
                    "fast",
                    "success" if i < 2 else "fail",
                    in_tok=100_000,
                    out_tok=50_000,
                )
            # 8 planner runs at balanced: all pass, 0 wrong, 100% scope -> down_tier
            for i in range(8):
                _write_run(tel_dir / f"pln_{i}.json", "planner", "balanced", "success")

            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            report = evaluate_repo(repo, config=cfg)
            self.assertEqual(report["total_runs"], 12)
            self.assertEqual(report["by_role_tier"]["implementer:fast"]["recommendation"], "up_tier")
            self.assertEqual(report["by_role_tier"]["planner:balanced"]["recommendation"], "down_tier")
            self.assertGreater(report["illustrative_estimated_cost_usd"], 0.0)

    def test_portfolio_workspace_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            g1 = ws / "GameSeeds" / "Alpha"
            _write_run(g1 / "specs" / "f1" / "telemetry" / "r1.json", "implementer", "fast", "success")
            ce = ws / "CoreEngine"
            _write_run(ce / "specs" / "f2" / "telemetry" / "r2.json", "reviewer", "reasoning", "success")

            summary = evaluate_workspace(ws, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(summary["total_runs"], 2)
            self.assertEqual(len(summary["repos"]), 2)

    def test_by_model_task_aggregation_and_inference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ModelEvalGame"
            (repo / "workflow").mkdir(parents=True)
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: meg\nproject_name: MEG\nproject_type: game\n",
                encoding="utf-8",
            )
            tel_dir = repo / "specs" / "f1" / "telemetry"
            for i in range(4):
                _write_run(
                    tel_dir / f"code_{i}.json",
                    "implementer",
                    "fast",
                    "success" if i < 2 else "fail",
                    actual_model="gemini-2.5-flash",
                )
            _write_run(
                tel_dir / "dbg_0.json",
                "implementer",
                "balanced",
                "success",
                actual_model="claude-sonnet-4-5",
                state="DEBUGGING",
            )
            _write_run(
                tel_dir / "rev_0.json",
                "reviewer",
                "reasoning",
                "success",
                actual_model="gpt-5.3-codex",
                task_type="review",
            )

            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            report = evaluate_repo(repo, config=cfg)
            bmt = report["by_model_task"]
            self.assertIn("gemini-2.5-flash:coding", bmt)
            self.assertEqual(bmt["gemini-2.5-flash:coding"]["runs"], 4)
            self.assertEqual(bmt["gemini-2.5-flash:coding"]["recommendation"], "up_tier")
            self.assertEqual(bmt["gemini-2.5-flash:coding"]["model_id"], "gemini-2.5-flash")
            self.assertEqual(bmt["gemini-2.5-flash:coding"]["task_type"], "coding")
            self.assertIn("claude-sonnet-4-5:debugging", bmt)
            self.assertIn("gpt-5.3-codex:review", bmt)
            self.assertEqual(bmt["gpt-5.3-codex:review"]["last_run_at"], "2026-11-26T10:01:00Z")

    def test_separates_playtest_telemetry_and_audits_untraced_events_failures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            game = ws / "GameSeeds" / "MixedGame"
            (game / "workflow").mkdir(parents=True)
            (game / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: mixed\nproject_name: MixedGame\nproject_type: game\n",
                encoding="utf-8",
            )
            # 1 engineering run with a wrong assumption
            eng_path = game / "specs" / "f1" / "telemetry-v1.json"
            _write_run(
                eng_path,
                "implementer",
                "fast",
                "success",
                wrong=1,
                actual_model="gemini-2.5-flash",
            )
            eng_doc = json.loads(eng_path.read_text(encoding="utf-8"))
            eng_doc["wrong_assumptions"] = ["Forgot to clamp negative velocity before step."]
            eng_path.write_text(json.dumps(eng_doc), encoding="utf-8")

            # 10 Aspect 1 playtest runs under workflow/logs/playtest -> must NOT pollute implementer:fast
            for i in range(10):
                _write_run(
                    game / "workflow" / "logs" / "playtest" / f"pt-a1-20261223-{i:02d}-telemetry.json",
                    "implementer",
                    "fast",
                    "success",
                    state="VERIFYING",
                )

            # Repo with ZERO telemetry files but 2 review failures in events.jsonl
            silent = ws / "GameSeeds" / "SilentFailGame"
            (silent / "workflow" / "logs").mkdir(parents=True)
            (silent / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: silentfail\nproject_name: SilentFailGame\nproject_type: game\n",
                encoding="utf-8",
            )
            events = [
                {
                    "at": "2026-12-20T10:00:00Z",
                    "action": "fail",
                    "feature_id": "shop_core",
                    "from_state": "REVIEWING",
                    "to_state": "IMPLEMENTING",
                    "reason": "Review reproduced unnormalized catalog keys",
                    "debug_retry_count": 0,
                    "review_fail_count": 1,
                },
                {
                    "at": "2026-12-20T11:00:00Z",
                    "action": "fail",
                    "feature_id": "shop_core",
                    "from_state": "DEBUGGING",
                    "to_state": "ESCALATED",
                    "reason": "Retry budget exhausted on crash",
                    "debug_retry_count": 4,
                    "review_fail_count": 1,
                },
            ]
            (silent / "workflow" / "logs" / "events.jsonl").write_text(
                "\n".join(json.dumps(e) for e in events) + "\n",
                encoding="utf-8",
            )

            cfg = load_project_config(game, workflow_root=WORKFLOW_ROOT)
            rep = evaluate_repo(game, config=cfg)
            self.assertEqual(rep["total_runs"], 1)
            self.assertEqual(rep["by_role_tier"]["implementer:fast"]["runs"], 1)
            self.assertEqual(rep["by_role_tier"]["implementer:fast"]["recommendation"], "keep")
            self.assertEqual(rep["playtest"]["total_runs"], 10)
            self.assertEqual(rep["playtest"]["by_role_tier"]["implementer:fast"]["runs"], 10)
            self.assertEqual(len(rep["anomalies"]["wrong_assumption_events"]), 1)
            self.assertEqual(
                rep["anomalies"]["wrong_assumption_events"][0]["wrong_assumptions"],
                ["Forgot to clamp negative velocity before step."],
            )

            portfolio = evaluate_workspace(ws, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(portfolio["total_runs"], 1)
            self.assertEqual(portfolio["playtest"]["total_runs"], 10)
            self.assertEqual(portfolio["anomalies"]["failed_events_count"], 2)
            self.assertEqual(portfolio["anomalies"]["escalated_events_count"], 1)
            self.assertEqual(len(portfolio["anomalies"]["untraced_failures"]), 2)
            repo_ids = {r["project_id"] for r in portfolio["repos"]}
            self.assertIn("silentfail", repo_ids)


if __name__ == "__main__":
    unittest.main()
