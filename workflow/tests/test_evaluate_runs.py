from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.tools.evaluate_runs import evaluate_repo, evaluate_workspace

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _write_run(path: Path, role: str, tier: str, status: str, wrong: int = 0, scope_ok: bool = True, in_tok: int | None = None, out_tok: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "telemetry_schema_version": 2,
        "feature_id": "f1",
        "run_id": path.stem,
        "role": role,
        "state": "IMPLEMENTING",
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


if __name__ == "__main__":
    unittest.main()
