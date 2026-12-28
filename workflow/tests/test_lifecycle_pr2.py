from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config, resolve_portfolio_root
from workflow.orchestrator.decision_log import (
    clear_veto_digest,
    evaluate_decision_policy,
    log_decision,
    read_veto_digest,
)
from workflow.orchestrator.lifecycle_machine import (
    FORWARD_TRANSITION,
    REQUIRED_GATES,
    advance_lifecycle,
    archive_lifecycle,
    get_lifecycle_status,
    init_lifecycle,
    mark_gate,
    pause_lifecycle,
    resume_lifecycle,
)
from workflow.tools.evaluate_runs import evaluate_repo

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _write_project_yaml(repo: Path, extra: str = "") -> None:
    base = """schema_version: 2
project_id: sample-game
project_name: Sample
project_type: game
lifecycle:
  enabled: true
  state_path: workflow/lifecycle/state.json
director_proxy:
  enabled: true
  local_decision_log: docs/decisions/decision-log.jsonl
  portfolio_decision_log: docs/decisions/decision-log.jsonl
portfolio:
  enabled: true
  portfolio_checkout: external/portfolio
feedback_hub:
  enabled: true
  ledger_path: workflow/feedback/ledger.jsonl
  adapters:
    ai_playtest:
      enabled: true
"""
    (repo / "workflow").mkdir(parents=True, exist_ok=True)
    (repo / "workflow" / "project.yaml").write_text(base + extra, encoding="utf-8")


def _sample_handoff(**overrides: object) -> dict:
    doc = {
        "handoff_schema": "DirectorDecisionHandoff",
        "schema_version": 2,
        "decision_id": "dec-test-1",
        "scope": "local",
        "domain": "SCOPE",
        "question": "Pick loop?",
        "options": [{"id": "a", "label": "A", "summary": "loop a"}],
        "chosen_option_id": "a",
        "confidence": 0.85,
        "auto_resolved": False,
        "escalated": False,
        "from_role": "director-proxy",
        "to_role": "designer",
        "created_at": "2026-12-28T16:00:00Z",
        "project_id": "sample-game",
        "lifecycle_state": "M0_CONCEPT",
        "risk_class": "low",
        "preference_citations": [],
        "evidence_refs": [],
        "override_of": None,
    }
    doc.update(overrides)
    return doc


class TestLifecycleFSM(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "game"
        self.repo.mkdir(parents=True)
        _write_project_yaml(self.repo)
        self.cfg = load_project_config(self.repo, workflow_root=WORKFLOW_ROOT)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_init_and_forward_path_with_gates(self) -> None:
        init_lifecycle(self.repo, config=self.cfg)
        st = get_lifecycle_status(self.repo, config=self.cfg)
        self.assertEqual(st["lifecycle_state"], "M0_CONCEPT")
        self.assertEqual(st["allowed_forward"], FORWARD_TRANSITION["M0_CONCEPT"])
        with self.assertRaises(ValueError):
            advance_lifecycle(self.repo, config=self.cfg)
        for gate in REQUIRED_GATES[("M0_CONCEPT", "M1_VERTICAL_SLICE")]:
            mark_gate(self.repo, gate, config=self.cfg)
        nxt = advance_lifecycle(self.repo, config=self.cfg)
        self.assertEqual(nxt["lifecycle_state"], "M1_VERTICAL_SLICE")

    def test_backward_loopback(self) -> None:
        init_lifecycle(self.repo, config=self.cfg)
        mark_gate(self.repo, "critic_verdict_no_fatal", config=self.cfg)
        mark_gate(self.repo, "director_decision_core_loop", config=self.cfg)
        advance_lifecycle(self.repo, config=self.cfg)
        back = advance_lifecycle(self.repo, to_state="M0_CONCEPT", config=self.cfg)
        self.assertEqual(back["lifecycle_state"], "M0_CONCEPT")

    def test_pause_resume_and_archive(self) -> None:
        init_lifecycle(self.repo, config=self.cfg)
        pause_lifecycle(self.repo, config=self.cfg)
        with self.assertRaises(ValueError):
            advance_lifecycle(self.repo, config=self.cfg)
        resume_lifecycle(self.repo, config=self.cfg)
        with self.assertRaises(ValueError):
            archive_lifecycle(self.repo, human_confirm=False, config=self.cfg)
        archived = archive_lifecycle(self.repo, human_confirm=True, config=self.cfg)
        self.assertTrue(archived["archived"])


class TestConfigLoaderPr2(unittest.TestCase):
    def test_backward_compatible_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "legacy"
            repo.mkdir()
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: x\nproject_name: X\nproject_type: game\n",
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertFalse(cfg["portfolio"]["enabled"])
            self.assertFalse(cfg["lifecycle"]["enabled"])
            self.assertEqual(cfg["lifecycle"]["default_phase"], "M0_CONCEPT")

    def test_portfolio_checkout_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "game"
            repo.mkdir(parents=True)
            port = repo / "external" / "portfolio"
            port.mkdir(parents=True)
            _write_project_yaml(repo)
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            root = resolve_portfolio_root(repo, cfg)
            self.assertEqual(root, port.resolve())


class TestDecisionLog(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "game"
        self.repo.mkdir(parents=True)
        (self.repo / "external" / "portfolio" / "docs" / "decisions").mkdir(parents=True)
        _write_project_yaml(self.repo)
        self.cfg = load_project_config(self.repo, workflow_root=WORKFLOW_ROOT)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_low_risk_auto_and_medium_veto(self) -> None:
        low = _sample_handoff(confidence=0.81, risk_class="low", domain="SCOPE")
        pol = evaluate_decision_policy(low, self.cfg)
        self.assertTrue(pol["auto_resolved"])
        self.assertFalse(pol["escalated"])

        med = _sample_handoff(confidence=0.91, risk_class="medium", domain="VIS")
        pol_m = evaluate_decision_policy(med, self.cfg)
        self.assertTrue(pol_m["auto_resolved"])
        self.assertTrue(pol_m["veto_digest"])

        hard = _sample_handoff(confidence=0.99, risk_class="low", domain="canon_override")
        pol_h = evaluate_decision_policy(hard, self.cfg)
        self.assertTrue(pol_h["escalated"])
        self.assertFalse(pol_h["auto_resolved"])

    def test_dual_scope_and_global_queue(self) -> None:
        handoff_path = self.repo / "handoff.json"
        handoff_path.write_text(
            json.dumps(_sample_handoff(scope="both", confidence=0.75, risk_class="low")),
            encoding="utf-8",
        )
        res = log_decision(self.repo, handoff_path, config=self.cfg)
        local_log = self.repo / "docs" / "decisions" / "decision-log.jsonl"
        port_log = self.repo / "external" / "portfolio" / "docs" / "decisions" / "decision-log.jsonl"
        self.assertTrue(local_log.is_file())
        self.assertTrue(port_log.is_file())
        queue = self.repo / "workflow" / "logs" / "global-queue.jsonl"
        self.assertTrue(queue.is_file())

    def test_veto_digest_clear(self) -> None:
        handoff_path = self.repo / "handoff.json"
        handoff_path.write_text(
            json.dumps(_sample_handoff(confidence=0.92, risk_class="medium", domain="VIS")),
            encoding="utf-8",
        )
        log_decision(self.repo, handoff_path, config=self.cfg)
        items = read_veto_digest(self.repo, config=self.cfg)
        self.assertEqual(len(items), 1)
        clear_veto_digest(self.repo, config=self.cfg)
        self.assertEqual(read_veto_digest(self.repo, config=self.cfg), [])


class TestCliPr2(unittest.TestCase):
    def test_cli_subcommands(self) -> None:
        cli = WORKFLOW_ROOT / "workflow" / "cli.py"
        proc = subprocess.run(
            ["python3", str(cli), "lifecycle", "status", "--repo-root", str(WORKFLOW_ROOT)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)  # not initialized in engine repo

    def test_feedback_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "game"
            repo.mkdir()
            _write_project_yaml(repo)
            cli = WORKFLOW_ROOT / "workflow" / "cli.py"
            proc = subprocess.run(
                ["python3", str(cli), "feedback", "status", "--repo-root", str(repo)],
                capture_output=True,
                text=True,
                check=True,
            )
            data = json.loads(proc.stdout)
            self.assertTrue(data["feedback_hub_enabled"])
            self.assertGreaterEqual(len(data["adapters"]), 1)


class TestEvaluateRunsLifecycleGrouping(unittest.TestCase):
    def test_group_by_lifecycle_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "game"
            repo.mkdir()
            (repo / "workflow").mkdir()
            (repo / "workflow" / "project.yaml").write_text(
                "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n",
                encoding="utf-8",
            )
            tel = repo / "specs" / "f1" / "telemetry" / "r1.json"
            tel.parent.mkdir(parents=True)
            tel.write_text(
                json.dumps(
                    {
                        "telemetry_schema_version": 2,
                        "feature_id": "f1",
                        "run_id": "r1",
                        "role": "game-critic",
                        "state": "PREFLIGHT",
                        "status": "success",
                        "started_at": "2026-11-26T10:00:00Z",
                        "finished_at": "2026-11-26T10:01:00Z",
                        "duration_seconds": 60,
                        "task_difficulty": "medium",
                        "recommended_tier": "reasoning",
                        "actual_tier": "reasoning",
                        "routing_rationale": "test",
                        "scope_compliant": True,
                        "wrong_assumptions_count": 0,
                        "inputs": [],
                        "outputs": [],
                        "lifecycle_state": "M0_CONCEPT",
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            rep = evaluate_repo(repo, config=cfg, group_by="lifecycle_state")
            self.assertIn("M0_CONCEPT", rep["by_lifecycle_state"])
            self.assertEqual(rep["roles_run_count_by_id"]["game-critic"], 1)
            self.assertEqual(rep["roles_run_count_by_id"]["director-proxy"], 0)


if __name__ == "__main__":
    unittest.main()