from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.orchestrator.state_machine import (
    advance_feature,
    fail_feature,
    get_status,
    init_feature,
    run_dry_run,
)

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestStateMachine(unittest.TestCase):
    def _make_repo(self, project_yaml: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "workflow").mkdir(parents=True)
        (repo / "workflow" / "project.yaml").write_text(project_yaml, encoding="utf-8")
        return repo

    def test_happy_path_and_high_confirmation_auto_escalation(self) -> None:
        repo = self._make_repo(
            """
schema_version: 2
project_id: g
project_name: G
project_type: game
high_confirmation_paths:
  - "src/interfaces/"
"""
        )
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        st = init_feature(repo, "feat-1", epic_id="epic-1", difficulty="low", config=cfg)
        self.assertEqual(st["state"], "PREFLIGHT")
        self.assertFalse(st["high_confirmation_zone"])

        # PREFLIGHT -> SPEC_READY
        st = advance_feature(repo, "feat-1", config=cfg)
        self.assertEqual(st["state"], "SPEC_READY")

        # SPEC_READY -> IMPLEMENTING with TaskHandoff touching high_confirmation_paths
        handoff = repo / "task.json"
        handoff.write_text(
            json.dumps(
                {
                    "handoff_schema": "TaskHandoff",
                    "schema_version": 2,
                    "feature_id": "feat-1",
                    "epic_id": "epic-1",
                    "run_id": "run-1",
                    "state": "IMPLEMENTING",
                    "from_role": "coordinator",
                    "to_role": "implementer",
                    "created_at": "2026-11-26T18:00:00Z",
                    "task_difficulty": "low",
                    "recommended_tier": "fast",
                    "routing_rationale": "Test",
                    "context_pack": "standard",
                    "objective": "Update interface",
                    "scope": {
                        "read_files": [],
                        "allowed_write_paths": ["src/interfaces/ICombat.h"],
                        "forbidden_paths": [],
                    },
                    "acceptance_criteria": ["Compiles"],
                }
            ),
            encoding="utf-8",
        )
        st = advance_feature(repo, "feat-1", handoff_path=handoff, config=cfg)
        self.assertEqual(st["state"], "IMPLEMENTING")
        self.assertTrue(st["high_confirmation_zone"])
        # low -> fast, +1 for high_confirmation_zone -> balanced
        self.assertEqual(st["next_recommended_tier"], "balanced")

        # IMPLEMENTING -> VERIFYING -> REVIEWING -> FEATURE_READY
        st = advance_feature(repo, "feat-1", config=cfg)
        self.assertEqual(st["state"], "VERIFYING")
        st = advance_feature(repo, "feat-1", config=cfg)
        self.assertEqual(st["state"], "REVIEWING")
        st = advance_feature(repo, "feat-1", config=cfg)
        self.assertEqual(st["state"], "FEATURE_READY")
        self.assertEqual(get_status(repo, "feat-1", config=cfg)["state"], "FEATURE_READY")

    def test_debug_and_review_retries_respect_config_flags_and_escalate(self) -> None:
        repo = self._make_repo(
            """
schema_version: 2
project_id: g
project_name: G
project_type: game
flags:
  MAX_DEBUG_RETRIES: 1
  MAX_REVIEW_RETRIES: 1
"""
        )
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        init_feature(repo, "feat-dbg", difficulty="low", config=cfg)
        advance_feature(repo, "feat-dbg", config=cfg)  # SPEC_READY
        advance_feature(repo, "feat-dbg", config=cfg)  # IMPLEMENTING
        advance_feature(repo, "feat-dbg", config=cfg)  # VERIFYING

        # First failure enters DEBUGGING
        st = fail_feature(repo, "feat-dbg", reason="unit test failed", config=cfg)
        self.assertEqual(st["state"], "DEBUGGING")
        self.assertEqual(st["debug_retry_count"], 1)

        # Back to IMPLEMENTING -> VERIFYING -> second failure exceeds MAX_DEBUG_RETRIES=1 -> ESCALATED
        advance_feature(repo, "feat-dbg", config=cfg)  # IMPLEMENTING
        advance_feature(repo, "feat-dbg", config=cfg)  # VERIFYING
        st = fail_feature(repo, "feat-dbg", reason="still failing", config=cfg)
        self.assertEqual(st["state"], "ESCALATED")

    def test_module_workflow_gate_requires_valid_module_or_cross_cutting(self) -> None:
        repo = self._make_repo(
            """
schema_version: 2
project_id: coreengine
project_name: CoreEngine
project_type: library
module_workflow:
  enabled: true
  single_module_default: true
  registry_path: "docs/agentic/modules/registry.json"
"""
        )
        (repo / "docs" / "agentic" / "modules").mkdir(parents=True)
        (repo / "docs" / "agentic" / "modules" / "registry.json").write_text(
            json.dumps({"modules": [{"id": "core.math"}, {"id": "core.rng"}]}),
            encoding="utf-8",
        )
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)

        # Missing --module and not cross_cutting -> error
        with self.assertRaises(ValueError):
            init_feature(repo, "feat-m1", config=cfg)

        # Unknown module -> error
        with self.assertRaises(ValueError):
            init_feature(repo, "feat-m2", module_id="core.unknown", config=cfg)

        # Valid module succeeds
        st = init_feature(repo, "feat-m3", module_id="core.math", config=cfg)
        self.assertEqual(st["module_id"], "core.math")
        self.assertFalse(st["cross_cutting"])

        # Cross-cutting succeeds without module_id
        st2 = init_feature(repo, "feat-m4", cross_cutting=True, config=cfg)
        self.assertTrue(st2["cross_cutting"])

    def test_dry_run_leaves_no_artifacts(self) -> None:
        repo = self._make_repo("schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n")
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
        res = run_dry_run(repo, config=cfg)
        self.assertTrue(res["ok"])
        self.assertFalse((repo / "specs").exists())

    def test_rejects_path_traversal_feature_id_and_mismatched_handoff_and_terminal_fail(self) -> None:
        repo = self._make_repo("schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n")
        cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)

        for bad_fid in ("../../escaped", "/tmp/evil", "a/b", " feat "):
            with self.assertRaises(ValueError):
                init_feature(repo, bad_fid, config=cfg)

        init_feature(repo, "feat-ok", difficulty="low", config=cfg)
        advance_feature(repo, "feat-ok", config=cfg)  # SPEC_READY
        advance_feature(repo, "feat-ok", config=cfg)  # IMPLEMENTING

        # Mismatched feature_id in ResultHandoff rejected
        wrong_feat = repo / "wrong_feat.json"
        wrong_feat.write_text(
            json.dumps(
                {
                    "handoff_schema": "ResultHandoff",
                    "schema_version": 2,
                    "feature_id": "other-feat",
                    "run_id": "r1",
                    "state": "IMPLEMENTING",
                    "from_role": "implementer",
                    "to_role": "coordinator",
                    "created_at": "2026-11-26T18:00:00Z",
                    "status": "success",
                    "summary": "Done",
                    "files_modified": [],
                    "commands_executed": [],
                    "assumptions": [],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            advance_feature(repo, "feat-ok", handoff_path=wrong_feat, config=cfg)

        # Failed ResultHandoff cannot advance
        fail_res = repo / "fail_res.json"
        fail_res.write_text(
            json.dumps(
                {
                    "handoff_schema": "ResultHandoff",
                    "schema_version": 2,
                    "feature_id": "feat-ok",
                    "run_id": "r2",
                    "state": "IMPLEMENTING",
                    "from_role": "implementer",
                    "to_role": "coordinator",
                    "created_at": "2026-11-26T18:00:00Z",
                    "status": "fail",
                    "summary": "Failed",
                    "files_modified": [],
                    "commands_executed": [],
                    "assumptions": [],
                }
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError):
            advance_feature(repo, "feat-ok", handoff_path=fail_res, config=cfg)

        # wrong_assumptions on fail_feature increments wrong_assumptions_total and bumps tier
        st = fail_feature(repo, "feat-ok", reason="bad assumption", wrong_assumptions=1, config=cfg)
        self.assertEqual(st["wrong_assumptions_total"], 1)
        self.assertEqual(st["next_recommended_tier"], "balanced")

        # Complete feature and verify fail_feature cannot un-complete FEATURE_READY
        advance_feature(repo, "feat-ok", config=cfg)  # IMPLEMENTING
        advance_feature(repo, "feat-ok", config=cfg)  # VERIFYING
        advance_feature(repo, "feat-ok", config=cfg)  # REVIEWING
        advance_feature(repo, "feat-ok", config=cfg)  # FEATURE_READY
        with self.assertRaises(ValueError):
            fail_feature(repo, "feat-ok", reason="late fail", config=cfg)


if __name__ == "__main__":
    unittest.main()
