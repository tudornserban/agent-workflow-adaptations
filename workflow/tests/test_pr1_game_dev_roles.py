from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mcp.workspace_agent_mcp import server as mcp_server
from workflow.config_loader import load_project_config
from workflow.tools.validate_handoff import ROLE_IDS, validate_file, validate_payload

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "game_dev_handoffs"


def _cfg() -> dict:
    return load_project_config(WORKFLOW_ROOT, workflow_root=WORKFLOW_ROOT)


class TestPr1PoliciesAndRoles(unittest.TestCase):
    def test_access_policy_lists_fifteen_roles(self) -> None:
        cfg = _cfg()
        roles = cfg.get("roles") or {}
        self.assertEqual(len(roles), 15)
        self.assertEqual(set(roles.keys()), set(ROLE_IDS))

    def test_each_role_has_routing_and_default_tier(self) -> None:
        cfg = _cfg()
        routing = cfg.get("routing") or {}
        role_min = routing.get("role_minimum_tier") or {}
        role_task = routing.get("role_to_task_type") or {}
        for role_id in ROLE_IDS:
            self.assertIn(role_id, cfg["roles"], role_id)
            self.assertIn(role_id, role_min, role_id)
            self.assertIn(role_id, role_task, role_id)
            self.assertEqual(cfg["roles"][role_id]["default_tier"], role_min[role_id])

    def test_new_global_roles_execution_scope(self) -> None:
        cfg = _cfg()
        self.assertEqual(cfg["roles"]["director-proxy"]["execution_scope"], "dual")
        for global_role in ("art-director", "loremaster", "game-marketing", "game-critic"):
            self.assertEqual(cfg["roles"][global_role]["execution_scope"], "global")
        self.assertEqual(cfg["roles"]["playtest-lead"]["execution_scope"], "local")

    def test_mcp_kb_sync_includes_new_steward_roles(self) -> None:
        sync = mcp_server._KB_SYNC_ROLES
        for role in ("director-proxy", "loremaster", "art-director"):
            self.assertIn(role, sync)
        self.assertTrue(ROLE_IDS.issuperset(sync) or sync.issubset(ROLE_IDS))


class TestPr1GameDevHandoffs(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = _cfg()

    def test_fixture_files_validate(self) -> None:
        if not FIXTURES.is_dir():
            self.fail(f"missing fixtures dir: {FIXTURES}")
        for path in sorted(FIXTURES.glob("valid_*.json")):
            with self.subTest(path=path.name):
                self.assertEqual(validate_file(path, self.cfg), [], path.name)

    def test_invalid_fixtures_fail(self) -> None:
        for path in sorted(FIXTURES.glob("invalid_*.json")):
            with self.subTest(path=path.name):
                errs = validate_file(path, self.cfg)
                self.assertTrue(errs, f"expected errors for {path.name}")

    def test_director_decision_semantics(self) -> None:
        bad = {
            "handoff_schema": "DirectorDecisionHandoff",
            "schema_version": 2,
            "decision_id": "dec-1",
            "scope": "local",
            "domain": "SCOPE",
            "question": "Pick loop?",
            "options": [{"id": "a", "label": "A", "summary": "loop a"}],
            "chosen_option_id": "b",
            "confidence": 0.9,
            "auto_resolved": True,
            "escalated": True,
            "from_role": "director-proxy",
            "to_role": "designer",
            "project_id": "<sample-game>",
            "lifecycle_state": "M0_CONCEPT",
            "created_at": "2026-12-28T16:00:00Z",
        }
        errs = validate_payload(bad, self.cfg)
        self.assertTrue(any("chosen_option_id" in e for e in errs))
        self.assertTrue(any("auto_resolved" in e for e in errs))

    def test_critic_fatal_blocks_lifecycle(self) -> None:
        bad = {
            "handoff_schema": "CriticVerdictHandoff",
            "schema_version": 2,
            "subject_type": "gdd",
            "steelman_summary": "Strong hook",
            "findings": [
                {
                    "severity": "fatal",
                    "claim": "No loop",
                    "evidence_refs": ["docs/design/gdd.md"],
                }
            ],
            "taste_vs_flaw_flags": ["flaw"],
            "top_risks": [{"risk": "No fun", "cheapest_disproof_test": "Paper prototype"}],
            "blocks_lifecycle_advance": False,
            "from_role": "game-critic",
            "to_role": "director-proxy",
            "created_at": "2026-12-28T16:00:00Z",
        }
        self.assertTrue(any("blocks_lifecycle" in e for e in validate_payload(bad, self.cfg)))

    def test_marketing_requires_human_approval(self) -> None:
        doc = json.loads((FIXTURES / "valid_marketing_brief.json").read_text(encoding="utf-8"))
        doc["requires_human_approval"] = False
        self.assertTrue(validate_payload(doc, self.cfg))

    def test_telemetry_lifecycle_extensions(self) -> None:
        tel = {
            "telemetry_schema_version": 2,
            "feature_id": "lifecycle:<sample-game>",
            "run_id": "run-1",
            "role": "game-critic",
            "state": "PREFLIGHT",
            "status": "success",
            "started_at": "2026-12-28T10:00:00Z",
            "finished_at": "2026-12-28T10:05:00Z",
            "duration_seconds": 300,
            "task_difficulty": "medium",
            "recommended_tier": "reasoning",
            "actual_tier": "reasoning",
            "routing_rationale": "Advisory critic pass",
            "scope_compliant": True,
            "wrong_assumptions_count": 0,
            "inputs": [],
            "outputs": [],
            "lifecycle_state": "M0_CONCEPT",
            "handoff_schema_emitted": "CriticVerdictHandoff",
            "portfolio_scoped": True,
            "task_type": "critique",
        }
        self.assertEqual(validate_payload(tel, self.cfg), [])

    def test_cli_validate_dispatch(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "workflow").mkdir()
        (repo / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n",
            encoding="utf-8",
        )
        for name in (
            "valid_director_decision.json",
            "valid_critic_verdict.json",
            "valid_feedback_digest.json",
            "valid_marketing_brief.json",
            "valid_art_direction.json",
            "valid_canon_check.json",
        ):
            src = FIXTURES / name
            dest = repo / name
            dest.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
            cfg = load_project_config(repo, workflow_root=WORKFLOW_ROOT)
            self.assertEqual(validate_file(dest, cfg), [], name)


if __name__ == "__main__":
    unittest.main()