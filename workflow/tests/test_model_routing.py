from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from workflow.config_loader import load_project_config, parse_yaml
from workflow.routing.difficulty import infer_task_type, judge_task_difficulty
from workflow.routing.eval_probes import (
    invoke_model_cli,
    load_probes,
    run_eval_suite,
    score_probe_response,
)
from workflow.routing.registry import (
    evaluate_model_qualification,
    get_eval_policy,
    get_qualification_status,
    import_benchmark_snapshot,
    load_merged_registry,
    normalize_origin,
    sync_telemetry_to_eval_store,
)
from workflow.routing.router import select_model

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _make_cfg() -> dict:
    return load_project_config(WORKFLOW_ROOT, workflow_root=WORKFLOW_ROOT)


class TestModelRoutingAndEvals(unittest.TestCase):
    def test_policy_yaml_and_model_registry_load_cleanly(self) -> None:
        raw = parse_yaml((WORKFLOW_ROOT / "workflow" / "policies" / "model-routing.yaml").read_text(encoding="utf-8"))
        self.assertIn("origin_pools", raw)
        self.assertIn("eval_policy", raw)
        self.assertIn("difficulty_scoring", raw)
        cfg = _make_cfg()
        models = cfg["model_registry"]["models"]
        for expected in ("gemini-2.5-flash", "gemini-3-pro", "claude-sonnet-4-5", "gpt-5.3-codex", "grok-4"):
            self.assertIn(expected, models)

    def test_difficulty_judging_and_task_type_inference(self) -> None:
        cfg = _make_cfg()
        self.assertEqual(infer_task_type("reviewer", config=cfg), "review")
        self.assertEqual(infer_task_type("implementer", state="DEBUGGING", config=cfg), "debugging")
        self.assertEqual(infer_task_type("implementer", explicit_task_type="planning", config=cfg), "planning")

        trivial = judge_task_difficulty(role="implementer", objective="Fix typo in readme", config=cfg)
        self.assertEqual(trivial["difficulty"], "trivial")
        self.assertEqual(trivial["source"], "judged")

        critical = judge_task_difficulty(
            role="implementer",
            objective="Redesign cross-cutting FFI concurrency architecture and memory safety",
            files_count=12,
            module_count=3,
            cross_cutting=True,
            high_confirmation_zone=True,
            acceptance_criteria_count=6,
            review_fail_count=1,
            debug_retry_count=2,
            wrong_assumptions_total=1,
            config=cfg,
        )
        self.assertEqual(critical["difficulty"], "critical")

        overridden = judge_task_difficulty(
            role="implementer",
            objective="Fix typo",
            explicit_difficulty="high",
            config=cfg,
        )
        self.assertEqual(overridden["difficulty"], "high")
        self.assertEqual(overridden["source"], "explicit")
        self.assertEqual(overridden["computed_difficulty"], "trivial")

    def test_origin_aliases_available_models_and_excluded_fallback(self) -> None:
        cfg = _make_cfg()
        self.assertEqual(normalize_origin("antigravity", cfg["routing"]), "gemini")
        self.assertEqual(normalize_origin("codex", cfg["routing"]), "gpt")
        self.assertEqual(normalize_origin("xai", cfg["routing"]), "grok")

        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "model-evals.json"
            # Low coding task should right-size to fast gemini-2.5-flash, not frontier gemini-3-pro
            res_low = select_model(
                origin="antigravity",
                role="implementer",
                objective="Fix typo in a helper comment",
                available_models=["Gemini Flash", "Gemini Neon (High)"],
                config=cfg,
                eval_store_path=store,
            )
            self.assertTrue(res_low["ok"], res_low)
            self.assertEqual(res_low["selected_model"], "gemini-2.5-flash")
            self.assertEqual(res_low["selected_runtime_name"], "Gemini Flash")
            self.assertIn("gemini-3-pro", res_low["fallback_chain"])

            # Excluding exhausted model moves cleanly to fallback
            res_ex = select_model(
                origin="gemini",
                role="implementer",
                objective="Fix typo in a helper comment",
                available_models=["Gemini Flash", "Gemini Neon (High)"],
                excluded_models=["Gemini Flash"],
                config=cfg,
                eval_store_path=store,
            )
            self.assertTrue(res_ex["ok"], res_ex)
            self.assertEqual(res_ex["selected_model"], "gemini-3-pro")

            # Grok default pool never leaks Gemini or Claude models
            res_grok = select_model(
                origin="grok",
                role="reviewer",
                objective="Review memory safety invariant",
                config=cfg,
                eval_store_path=store,
            )
            self.assertTrue(res_grok["ok"], res_grok)
            self.assertTrue(res_grok["selected_model"].startswith("grok"))

    def test_qualification_lifecycle_stale_untested_and_telemetry_demotion(self) -> None:
        cfg = _make_cfg()
        eval_policy = get_eval_policy(cfg)
        now = datetime.now(timezone.utc)

        # Unknown runtime model falls back as untested with explicit warning
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "model-evals.json"
            unk = select_model(
                origin="gpt",
                role="implementer",
                objective="Implement feature",
                available_models=["mystery-model-x"],
                config=cfg,
                eval_store_path=store,
            )
            self.assertTrue(unk["ok"])
            self.assertEqual(unk["qualification_status"], "untested")
            self.assertTrue(any("untested" in w.lower() for w in unk["warnings"]))

            # Stale evidence triggers stale status and due_for_reeval
            future = now + timedelta(days=45)
            status_future = get_qualification_status(cfg, origin="gemini", task_type="coding", eval_store_path=store, now_utc=future)
            self.assertGreater(status_future["due_for_reeval_count"], 0)
            self.assertEqual(status_future["models"]["gemini-2.5-flash"]["tasks"]["coding"]["status"], "stale")

            # Telemetry demotion overrides optimistic benchmark score
            repo = Path(tmp) / "DemoRepo"
            tel_dir = repo / "specs" / "f1" / "telemetry"
            tel_dir.mkdir(parents=True)
            for i in range(4):
                (tel_dir / f"run_{i}.json").write_text(
                    json.dumps(
                        {
                            "telemetry_schema_version": 2,
                            "feature_id": "f1",
                            "run_id": f"run_{i}",
                            "role": "implementer",
                            "state": "IMPLEMENTING",
                            "status": "fail" if i < 3 else "success",
                            "started_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "finished_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            "duration_seconds": 30,
                            "task_difficulty": "medium",
                            "recommended_tier": "balanced",
                            "actual_tier": "balanced",
                            "actual_model": "claude-sonnet-4-5",
                            "routing_rationale": "test",
                            "scope_compliant": True,
                            "wrong_assumptions_count": 1,
                            "inputs": [],
                            "outputs": [],
                        }
                    ),
                    encoding="utf-8",
                )
            sync_res = sync_telemetry_to_eval_store(repo, config=cfg, eval_store_path=store)
            self.assertTrue(sync_res["ok"])
            self.assertEqual(sync_res["synced_model_task_entries"], 1)

            merged = load_merged_registry(cfg, eval_store_path=store)
            qual = evaluate_model_qualification(merged["models"]["claude-sonnet-4-5"], "coding", eval_policy)
            self.assertEqual(qual["status"], "unqualified")
            self.assertIn("telemetry demotion", qual["reason"])

            # Routing refuses the unqualified sole candidate unless explicitly overridden
            blocked = select_model(
                origin="claude",
                role="implementer",
                objective="Implement feature",
                available_models=["claude-sonnet-4-5"],
                config=cfg,
                eval_store_path=store,
            )
            self.assertFalse(blocked["ok"])

            forced = select_model(
                origin="claude",
                role="implementer",
                objective="Implement feature",
                available_models=["claude-sonnet-4-5"],
                allow_unqualified_fallback=True,
                config=cfg,
                eval_store_path=store,
            )
            self.assertTrue(forced["ok"])
            self.assertEqual(forced["qualification_status"], "unqualified")
            self.assertTrue(any("UNQUALIFIED" in w for w in forced["warnings"]))

    def test_import_benchmark_snapshot_and_validation(self) -> None:
        cfg = _make_cfg()
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "model-evals.json"
            res = import_benchmark_snapshot(
                {
                    "source": "swe_verified_2026_12",
                    "updated_at": "2026-12-22T12:00:00Z",
                    "models": {
                        "Gemini Flash": {"coding": 0.86, "review": 0.77},
                    },
                },
                cfg,
                eval_store_path=store,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["models_updated"], ["gemini-2.5-flash"])
            self.assertEqual(res["imported_entries"], 2)

            with self.assertRaises(ValueError):
                import_benchmark_snapshot(
                    {
                        "models": {"gemini-2.5-flash": {"coding": 1.5}},
                    },
                    cfg,
                    eval_store_path=store,
                )

    def test_probe_suite_verifiers_and_mock_runner(self) -> None:
        suite = load_probes()
        self.assertEqual(len(suite["probes"]), 12)
        by_id = {p["id"]: p for p in suite["probes"]}

        # Coding AST probe passes valid Python function
        good_code = json.dumps(
            {
                "code": "def clamp_ratio(value: float) -> float:\n    return max(0.0, min(1.0, value))\n",
                "edge_cases": ["negative values", "values above 1.0"],
            }
        )
        self.assertTrue(score_probe_response(by_id["code-01-clamp-helper"], good_code)["passed"])

        # Coding AST probe rejects broken syntax
        bad_syntax = json.dumps({"code": "def clamp_ratio(value:\n", "edge_cases": ["bad"]})
        self.assertFalse(score_probe_response(by_id["code-01-clamp-helper"], bad_syntax)["passed"])

        # Forbidden substring check rejects eval(
        bad_eval = json.dumps(
            {
                "code": "def is_safe_relpath(raw: str) -> bool:\n    return bool(eval(raw))\n",
                "rejected_examples": ["../x", "/etc/passwd"],
            }
        )
        self.assertFalse(score_probe_response(by_id["code-02-path-containment"], bad_eval)["passed"])

        # Invalid JSON returns score 0.0
        bad_json = score_probe_response(by_id["coord-01-fsm-next-state"], "not json")
        self.assertEqual(bad_json["score"], 0.0)
        self.assertEqual(bad_json["check_pass_rate"], 0.0)

        # Strict scoring: failing a single critical check yields score 0.0 (no boilerplate inflation)
        major_instead_of_blocking = json.dumps(
            {
                "verdict": "fail",
                "severity": "major",
                "issue": "SQL injection vulnerability",
                "fix": "Use parameterized queries with ? placeholders",
            }
        )
        scored_rev = score_probe_response(by_id["review-01-sql-injection"], major_instead_of_blocking)
        self.assertFalse(scored_rev["passed"])
        self.assertEqual(scored_rev["score"], 0.0)
        self.assertGreater(scored_rev["check_pass_rate"], 0.8)

        # <think>...</think> blocks are stripped cleanly before JSON extraction
        with_think = (
            '<think>{"next_state": "FAKE"}</think>\n'
            '{"next_state": "REVIEWING", "next_role": "reviewer", "block_on_aspect2": false}'
        )
        self.assertTrue(score_probe_response(by_id["coord-01-fsm-next-state"], with_think)["passed"])

        # Mock invoker updates eval store and changes qualification
        cfg = _make_cfg()
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "model-evals.json"

            def _bad_invoker(provider: str, model_id: str, sys_p: str, usr_p: str) -> str:
                return json.dumps({"wrong": True})

            run_res = run_eval_suite(
                config=cfg,
                models=["gemini-2.5-pro"],
                adapter="api",
                task_types=["coding", "review"],
                eval_store_path=store,
                invoker=_bad_invoker,
            )
            self.assertTrue(run_res["ok"])
            self.assertEqual(run_res["models"]["gemini-2.5-pro"]["tasks"]["coding"]["passed"], 0)
            merged = load_merged_registry(cfg, eval_store_path=store)
            q = evaluate_model_qualification(merged["models"]["gemini-2.5-pro"], "coding", get_eval_policy(cfg))
            self.assertEqual(q["status"], "unqualified")
            self.assertIn("probe", q["evidence_sources"])

            # Dry run requires no network calls
            dry = run_eval_suite(
                config=cfg,
                models=["gemini-2.5-pro"],
                adapter="dry-run",
                task_types=["coding"],
                eval_store_path=store,
            )
            self.assertTrue(dry["dry_run"])
            self.assertEqual(dry["planned_calls"], 2)

            # Unlisted model with :tag infers local provider; provider_override wins explicitly
            dry_tag = run_eval_suite(
                config=cfg,
                models=["unlisted-coder:14b"],
                adapter="dry-run",
                task_types=["coding"],
                eval_store_path=store,
            )
            self.assertEqual(dry_tag["models"][0]["provider"], "local")

            dry_ov = run_eval_suite(
                config=cfg,
                models=["custom-local-model"],
                adapter="dry-run",
                task_types=["coding"],
                provider_override="local",
                eval_store_path=store,
            )
            self.assertEqual(dry_ov["models"][0]["provider"], "local")

    def test_cli_adapter_uses_shell_false(self) -> None:
        fake_proc = mock.Mock(returncode=0, stdout='{"ok": true}', stderr="")
        with mock.patch("workflow.routing.eval_probes.subprocess.run", return_value=fake_proc) as mocked:
            out = invoke_model_cli("my-runner --model {model}", "gemini-2.5-pro", "SYS", "USR")
            self.assertEqual(out, '{"ok": true}')
            args, kwargs = mocked.call_args
            self.assertEqual(args[0], ["my-runner", "--model", "gemini-2.5-pro"])
            self.assertIs(kwargs["shell"], False)

    def test_cli_subcommands_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "model-evals.json"
            base_cmd = [sys.executable, str(WORKFLOW_ROOT / "workflow" / "cli.py"), "--repo-root", str(WORKFLOW_ROOT), "route", "--eval-store", str(store)]

            for extra in (
                ["judge", "--role", "reviewer", "--objective", "Audit cross-cutting FFI safety"],
                ["select", "--origin", "gemini", "--role", "implementer", "--objective", "Fix typo", "--available-models", "Gemini Flash,Gemini Neon (High)"],
                ["status", "--origin", "gemini"],
                ["eval", "--models", "gemini-2.5-pro", "--task-types", "coding,review", "--dry-run"],
                ["eval", "--models", "unlisted:7b", "--provider", "local", "--task-types", "coding", "--dry-run"],
                ["sync-telemetry"],
            ):
                proc = subprocess.run(base_cmd + extra, capture_output=True, text=True, check=False)
                self.assertEqual(proc.returncode, 0, f"cmd={extra} stderr={proc.stderr} stdout={proc.stdout}")
                self.assertTrue(json.loads(proc.stdout)["ok"], proc.stdout)

            snap = Path(tmp) / "bench.json"
            snap.write_text(
                json.dumps({"source": "test_bench", "models": {"gpt-4.1": {"coding": 0.89}}}),
                encoding="utf-8",
            )
            proc_imp = subprocess.run(base_cmd + ["import-benchmarks", str(snap)], capture_output=True, text=True, check=False)
            self.assertEqual(proc_imp.returncode, 0, proc_imp.stderr)
            self.assertTrue(json.loads(proc_imp.stdout)["ok"])


if __name__ == "__main__":
    unittest.main()
