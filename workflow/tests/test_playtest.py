from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.orchestrator.state_machine import advance_feature, fail_feature, init_feature
from workflow.playtest.digest import build_episode_digest, estimate_tokens, ingest_telemetry_reports
from workflow.playtest.llm_client import LLMCallResult, SpendCeilingExceededError
from workflow.playtest.personas import load_base_archetypes, load_personas, resolve_panel
from workflow.playtest.runner import run_aspect1_verify, run_aspect2_critique
from workflow.tools.check_project import audit_project, validate_project_config_dict
from workflow.tools.evaluate_runs import evaluate_repo
from workflow.tools.validate_handoff import validate_payload

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]
SCAFFOLD_DIR = WORKFLOW_ROOT / "workflow" / "playtest" / "templates" / "game_playtest_scaffold"

REQUIRED_12_ARCHETYPES = {
    "systems_optimizer",
    "opening_puzzle_solver",
    "risk_manager",
    "roster_caretaker",
    "builder_efficiency_planner",
    "colony_storyteller",
    "creature_designer",
    "ranked_specialist",
    "historical_battle_commander",
    "character_roleplayer",
    "compact_4x_player",
    "presentation_led_visitor",
}


class TestPlaytestFramework(unittest.TestCase):
    def _make_scaffold_repo(self, *, fail_aspect1: bool = False) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "workflow").mkdir(parents=True)
        (repo / "scripts").mkdir(parents=True)
        (repo / "docs" / "design").mkdir(parents=True)
        (repo / "docs" / "qa").mkdir(parents=True)

        (repo / "AGENTS.md").write_text("# AGENTS\nCall memory_core at start.\n", encoding="utf-8")
        shutil.copy2(SCAFFOLD_DIR / "pitch.md", repo / "docs" / "design" / "pitch.md")
        shutil.copy2(SCAFFOLD_DIR / "persona_overrides.yaml", repo / "docs" / "qa" / "persona_overrides.yaml")

        if fail_aspect1:
            (repo / "scripts" / "aspect1_harness_example.py").write_text(
                """import json, os
from pathlib import Path
rp = Path(os.environ["PLAYTEST_REPORT_PATH"])
rp.parent.mkdir(parents=True, exist_ok=True)
rp.write_text(json.dumps({
  "seed_count": 20, "completed_runs": 18, "invariant_violations": 1,
  "rollback_desyncs": 0, "crashes": 0, "softlocks": 2,
  "episodes": [{"seed": 1, "outcome": "softlock", "duration_ticks": 120, "dead_time_ratio": 0.4,
                "turning_points": [{"tick": 55, "event": "softlock_on_turn_end"}]}]
}), encoding="utf-8")
""",
                encoding="utf-8",
            )
        else:
            shutil.copy2(SCAFFOLD_DIR / "aspect1_harness_example.py", repo / "scripts" / "aspect1_harness_example.py")

        snippet = (SCAFFOLD_DIR / "project.playtest.snippet.yaml").read_text(encoding="utf-8")
        (repo / "workflow" / "project.yaml").write_text(
            "schema_version: 2\n"
            "project_id: sample-game\n"
            'project_name: "Sample Game"\n'
            "project_type: game\n"
            "flags:\n"
            "  MAX_DEBUG_RETRIES: 1\n"
            + snippet,
            encoding="utf-8",
        )
        return repo

    def test_base_archetypes_and_scaffold_personas_load_cleanly(self) -> None:
        base = load_base_archetypes(workflow_root=WORKFLOW_ROOT)
        self.assertEqual(set(base.keys()), REQUIRED_12_ARCHETYPES)
        for pid, p in base.items():
            for req in (
                "primary_motivation",
                "session_time_budget",
                "friction_triggers",
                "ownership_expectations",
                "anti_sycophancy_skepticism",
            ):
                self.assertTrue(p.get(req), f"{pid} missing {req}")

        repo = self._make_scaffold_repo()
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        merged = load_personas(repo, cfg)
        self.assertIn("newcomer_curiosity_tester", merged)
        self.assertIn(
            "Tooltip math omits exact cooldown or armor reduction scaling",
            merged["systems_optimizer"]["friction_triggers"],
        )
        panel = resolve_panel(merged, cfg)
        self.assertEqual(len(panel), 6)
        audit = audit_project(repo, workflow_root=WORKFLOW_ROOT)
        self.assertTrue(audit["ok"], audit)

    def test_project_config_rejects_blocking_aspect2_and_invalid_playtest_bounds(self) -> None:
        bad_raw = {
            "schema_version": 2,
            "project_id": "g",
            "project_name": "G",
            "project_type": "game",
            "playtest": {
                "enabled": True,
                "aspect1_deterministic": {"seed_count": 0, "report_path": "../escape.json"},
                "aspect2_qualitative": {
                    "digest_token_budget": 9000,
                    "model_tier": "ultra",
                    "live_probe_max_calls": 25,
                    "spend_ceiling_per_run_usd": -1,
                },
                "fsm_hooks": {
                    "aspect2_milestone_only": False,
                    "aspect2_blocks_engineering_loop": True,
                },
            },
        }
        errs = validate_project_config_dict(bad_raw)
        self.assertTrue(any("seed_count" in e for e in errs), errs)
        self.assertTrue(any("report_path" in e for e in errs), errs)
        self.assertTrue(any("digest_token_budget" in e for e in errs), errs)
        self.assertTrue(any("model_tier" in e for e in errs), errs)
        self.assertTrue(any("live_probe_max_calls" in e for e in errs), errs)
        self.assertTrue(any("spend_ceiling_per_run_usd" in e for e in errs), errs)
        self.assertTrue(any("aspect2_milestone_only" in e for e in errs), errs)
        self.assertTrue(any("aspect2_blocks_engineering_loop" in e for e in errs), errs)

    def test_fsm_aspect1_blocks_verifying_and_aspect2_stays_non_blocking(self) -> None:
        # 1. Aspect 1 failure inside VERIFYING routes to DEBUGGING and blocks REVIEWING
        bad_repo = self._make_scaffold_repo(fail_aspect1=True)
        bad_cfg = load_project_config(bad_repo, workflow_root=WORKFLOW_ROOT)
        init_feature(bad_repo, "feat-a1-fail", config=bad_cfg)
        advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)  # SPEC_READY
        advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)  # IMPLEMENTING
        advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)  # VERIFYING

        st = advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)
        self.assertEqual(st["state"], "DEBUGGING")
        self.assertTrue(st["aspect1_gate_blocked"])
        self.assertFalse(st["last_aspect1_passed"])

        # Second failure exceeds MAX_DEBUG_RETRIES=1 -> ESCALATED
        advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)  # IMPLEMENTING
        advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)  # VERIFYING
        st2 = advance_feature(bad_repo, "feat-a1-fail", config=bad_cfg)
        self.assertEqual(st2["state"], "ESCALATED")

        # 2. Aspect 1 pass inside VERIFYING advances to REVIEWING, and Aspect 2 never blocks
        ok_repo = self._make_scaffold_repo(fail_aspect1=False)
        ok_cfg = load_project_config(ok_repo, workflow_root=WORKFLOW_ROOT)
        run_aspect1_verify(ok_repo, ok_cfg, feature_id="feat-a1-ok")
        crit = run_aspect2_critique(ok_repo, ok_cfg, milestone="M1", tier="local", dry_run=True, feature_id="feat-a1-ok")
        a2_handoff = Path(crit["handoff_path"])

        init_feature(ok_repo, "feat-a1-ok", config=ok_cfg)
        advance_feature(ok_repo, "feat-a1-ok", config=ok_cfg)  # SPEC_READY
        advance_feature(ok_repo, "feat-a1-ok", handoff_path=a2_handoff, config=ok_cfg)  # IMPLEMENTING
        advance_feature(ok_repo, "feat-a1-ok", handoff_path=a2_handoff, config=ok_cfg)  # VERIFYING
        with self.assertRaises(ValueError):
            fail_feature(ok_repo, "feat-a1-ok", reason="subjective taste", handoff_path=a2_handoff, config=ok_cfg)
        st_rev = advance_feature(ok_repo, "feat-a1-ok", handoff_path=a2_handoff, config=ok_cfg)  # REVIEWING
        self.assertEqual(st_rev["state"], "REVIEWING")
        self.assertTrue(st_rev["last_aspect1_passed"])
        st_done = advance_feature(ok_repo, "feat-a1-ok", handoff_path=a2_handoff, config=ok_cfg)  # FEATURE_READY
        self.assertEqual(st_done["state"], "FEATURE_READY")

    def test_digest_builder_enforces_token_budget(self) -> None:
        huge_episodes = []
        for idx in range(30):
            huge_episodes.append(
                {
                    "seed": idx + 1,
                    "outcome": "softlock" if idx == 0 else "victory",
                    "duration_ticks": 400 + idx * 10,
                    "dead_time_ratio": 0.05 + (idx % 5) * 0.1,
                    "peak_lead_swing": 0.2 + (idx % 4) * 0.2,
                    "turning_points": [
                        {
                            "tick": t * 25,
                            "event": f"detailed_combat_and_economy_resolution_event_{idx}_{t}_" + ("x" * 90),
                            "delta": "+2.5",
                            "state_summary": "Long summary " + ("y" * 80),
                        }
                        for t in range(12)
                    ],
                }
            )
        raw = {
            "seed_count": 30,
            "completed_runs": 29,
            "completion_rate": 29 / 30,
            "invariant_violations": 0,
            "rollback_desyncs": 0,
            "crashes": 0,
            "softlocks": 1,
            "win_rates": {"alpha": 0.55, "beta": 0.45},
            "snowball_curve": [{"tick": i * 100, "leader_win_prob": 0.5 + i * 0.04} for i in range(10)],
            "dead_time_stats": {"idle_tick_ratio": 0.22, "max_consecutive_dead_ticks": 30},
            "failure_frequencies": [{"reason": f"err_{i}", "count": 20 - i} for i in range(20)],
            "episodes": huge_episodes,
            "keyframes": [{"path": f"screens/kf_{i}.png", "tick": i * 50, "caption": "cap"} for i in range(10)],
        }
        with tempfile.TemporaryDirectory() as tmp:
            rp = Path(tmp) / "raw.json"
            rp.write_text(json.dumps(raw), encoding="utf-8")
            ingested = ingest_telemetry_reports([rp])
        digest = build_episode_digest(ingested, token_budget=350)
        self.assertTrue(digest["digest_metrics"]["truncated"])
        self.assertLessEqual(digest["digest_metrics"]["digest_estimated_tokens"], 350)
        self.assertLessEqual(estimate_tokens(digest["markdown"]), 350)

    def test_playtest_verdict_validation_anti_sycophancy_and_telemetry_honesty(self) -> None:
        repo = self._make_scaffold_repo(fail_aspect1=False)
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        run_aspect1_verify(repo, cfg, feature_id="feat-val")
        res = run_aspect2_critique(repo, cfg, milestone="M1", tier="local", dry_run=True, feature_id="feat-val")

        handoff = res["handoff"]
        telemetry = res["telemetry"]
        self.assertEqual(validate_payload(handoff, cfg), [])
        self.assertEqual(validate_payload(telemetry, cfg), [])

        # Dry-run must omit unmeasured model/token/cost fields (zero fabrication)
        for hidden_key in (
            "actual_model",
            "actual_input_tokens",
            "actual_output_tokens",
            "cached_input_tokens",
            "actual_cost_usd",
        ):
            self.assertNotIn(hidden_key, telemetry)

        # Reject missing Review Exercise field, < 2 friction findings, or composite score
        bad_missing_field = json.loads(json.dumps(handoff))
        del bad_missing_field["persona_verdicts"][0]["review_exercise"]["what_it_cost_me"]
        self.assertTrue(validate_payload(bad_missing_field, cfg))

        bad_few_findings = json.loads(json.dumps(handoff))
        bad_few_findings["persona_verdicts"][0]["friction_findings"] = bad_few_findings["persona_verdicts"][0][
            "friction_findings"
        ][:1]
        self.assertTrue(validate_payload(bad_few_findings, cfg))

        bad_composite = json.loads(json.dumps(handoff))
        bad_composite["persona_verdicts"][0]["composite_score"] = 7.5
        self.assertTrue(validate_payload(bad_composite, cfg))

        bad_blocking = json.loads(json.dumps(handoff))
        bad_blocking["non_blocking"] = False
        self.assertTrue(validate_payload(bad_blocking, cfg))

    def test_measured_llm_transport_live_probe_cap_batch_and_spend_ceiling(self) -> None:
        repo = self._make_scaffold_repo(fail_aspect1=False)
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        run_aspect1_verify(repo, cfg, feature_id="feat-llm")

        call_counter = {"n": 0}

        def fake_transport(**kwargs) -> LLMCallResult:
            call_counter["n"] += 1
            if kwargs.get("persona") and "Newcomer" not in kwargs["user_prompt"]:
                body = {
                    "verdict": "mixed",
                    "review_exercise": {
                        "what_i_came_for": "Clear tactical causality.",
                        "what_happened": "Seed 19 stalled for 18 ticks at tick 310.",
                        "presentation_or_readability_cue": "Idle cooldown state lacked visual cue.",
                        "what_it_cost_me": "Wasted 21% of run time.",
                        "what_would_change_my_verdict": "Surface cooldown recovery options.",
                        "cited_evidence_ticks": ["seed=19 tick=310", "seed=7 tick=290"],
                    },
                    "friction_findings": [
                        {
                            "severity": "high",
                            "category": "dead_time",
                            "description": "18 consecutive dead ticks in midgame.",
                            "evidence_ref": "seed=19 tick=310",
                        },
                        {
                            "severity": "medium",
                            "category": "telegraphing",
                            "description": "Missed counter telegraph at tick 80.",
                            "evidence_ref": "seed=19 tick=80",
                        },
                    ],
                }
                content = json.dumps(body)
            else:
                content = "Probe found unlabelled status cue at tick 80."
            return LLMCallResult(
                content=content,
                raw_json={"mock": True},
                actual_model="claude-haiku-4-5",
                actual_input_tokens=400,
                actual_output_tokens=150,
                cached_input_tokens=300,
                actual_cost_usd=0.01,
            )

        # 25 probe steps must be capped at 15 LLM calls (6 panel + 15 probe = 21 total)
        steps_25 = [{"seed": i, "tick": i * 10} for i in range(25)]
        res = run_aspect2_critique(
            repo,
            cfg,
            milestone="M2",
            tier="budget",
            feature_id="feat-llm",
            live_probe=True,
            probe_steps=steps_25,
            batch_only=True,
            llm_transport=fake_transport,
        )
        self.assertEqual(res["handoff"]["live_probe_summary"]["calls_used"], 15)
        self.assertEqual(call_counter["n"], 6 + 15)
        self.assertIsNotNone(res["batch_file"])
        self.assertTrue(Path(res["batch_file"]).is_file())

        tel = res["telemetry"]
        self.assertEqual(tel["actual_model"], "claude-haiku-4-5")
        self.assertEqual(tel["actual_input_tokens"], 21 * 400)
        self.assertEqual(tel["actual_output_tokens"], 21 * 150)
        self.assertEqual(tel["cached_input_tokens"], 21 * 300)
        self.assertAlmostEqual(tel["actual_cost_usd"], 0.21, places=5)
        self.assertEqual(validate_payload(tel, cfg), [])

        eval_rep = evaluate_repo(repo, config=cfg)
        self.assertGreater(eval_rep["illustrative_estimated_cost_usd"], 0.2)

        # Lower per-run spend ceiling to verify SpendCeilingExceededError triggers
        cfg["playtest"]["aspect2_qualitative"]["spend_ceiling_per_run_usd"] = 0.02
        with self.assertRaises(SpendCeilingExceededError):
            run_aspect2_critique(
                repo,
                cfg,
                milestone="M2",
                tier="budget",
                feature_id="feat-llm",
                llm_transport=fake_transport,
            )

    def test_cli_playtest_verify_critique_and_validate(self) -> None:
        repo = self._make_scaffold_repo(fail_aspect1=False)
        p_ver = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_ROOT / "workflow" / "cli.py"),
                "--repo-root",
                str(repo),
                "playtest",
                "verify",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p_ver.returncode, 0, p_ver.stderr)
        ver_out = json.loads(p_ver.stdout)
        self.assertTrue(ver_out["ok"])

        p_crit = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_ROOT / "workflow" / "cli.py"),
                "--repo-root",
                str(repo),
                "playtest",
                "critique",
                "--milestone",
                "M1",
                "--tier",
                "local",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p_crit.returncode, 0, p_crit.stderr)
        crit_out = json.loads(p_crit.stdout)
        self.assertTrue(crit_out["ok"])

        p_val = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_ROOT / "workflow" / "cli.py"),
                "--repo-root",
                str(repo),
                "validate",
                ver_out["handoff_path"],
                crit_out["handoff_path"],
                crit_out["telemetry_path"],
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(p_val.returncode, 0, p_val.stdout + p_val.stderr)


if __name__ == "__main__":
    unittest.main()
