from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from workflow.config_loader import load_project_config
from workflow.tools.validate_handoff import validate_payload

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


def _make_task_handoff(**overrides):
    doc = {
        "handoff_schema": "TaskHandoff",
        "schema_version": 2,
        "feature_id": "feat-001",
        "epic_id": "epic-01",
        "run_id": "run-001",
        "state": "IMPLEMENTING",
        "from_role": "coordinator",
        "to_role": "implementer",
        "created_at": "2026-11-26T18:00:00Z",
        "task_difficulty": "medium",
        "recommended_tier": "balanced",
        "routing_rationale": "Standard feature implementation",
        "context_pack": "standard",
        "objective": "Implement combat resolver",
        "scope": {
            "read_files": ["specs/feat-001/spec.md"],
            "allowed_write_paths": ["src/core/combat.cpp", "tests/combat_test.cpp"],
            "forbidden_paths": ["src/interfaces/"],
        },
        "acceptance_criteria": ["Unit tests pass"],
    }
    doc.update(overrides)
    return doc


def _make_result_handoff(**overrides):
    doc = {
        "handoff_schema": "ResultHandoff",
        "schema_version": 2,
        "feature_id": "feat-001",
        "run_id": "run-001",
        "state": "IMPLEMENTING",
        "from_role": "implementer",
        "to_role": "coordinator",
        "created_at": "2026-11-26T18:10:00Z",
        "status": "success",
        "summary": "Implemented combat resolver and added tests.",
        "files_modified": ["src/core/combat.cpp", "tests/combat_test.cpp"],
        "commands_executed": [{"command": "ctest --test-dir build", "exit_code": 0}],
        "assumptions": ["DeterministicRNG used"],
        "preference_citations": ["MEM-1"],
    }
    doc.update(overrides)
    return doc


def _make_review_handoff(**overrides):
    doc = {
        "handoff_schema": "ReviewHandoff",
        "schema_version": 2,
        "feature_id": "feat-001",
        "run_id": "run-002",
        "from_role": "reviewer",
        "to_role": "coordinator",
        "created_at": "2026-11-26T18:20:00Z",
        "verdict": "pass",
        "summary": "All invariants satisfied.",
        "invariants": {
            "core_header_hygiene": True,
            "determinism_preserved": True,
            "scope_respected": True,
            "tests_cover_acceptance_criteria": True,
        },
        "findings": [],
    }
    doc.update(overrides)
    return doc


def _make_telemetry(**overrides):
    doc = {
        "telemetry_schema_version": 2,
        "feature_id": "feat-001",
        "run_id": "run-001",
        "role": "implementer",
        "state": "IMPLEMENTING",
        "status": "success",
        "started_at": "2026-11-26T18:00:00Z",
        "finished_at": "2026-11-26T18:10:00Z",
        "duration_seconds": 600,
        "task_difficulty": "medium",
        "recommended_tier": "balanced",
        "actual_tier": "balanced",
        "routing_rationale": "Standard feature",
        "scope_compliant": True,
        "wrong_assumptions_count": 0,
        "inputs": ["specs/feat-001/spec.md"],
        "outputs": ["src/core/combat.cpp"],
    }
    doc.update(overrides)
    return doc


class TestValidateHandoff(unittest.TestCase):
    def _config_for(self, yaml_text: str) -> dict:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        repo = Path(tmp.name)
        (repo / "workflow").mkdir()
        (repo / "workflow" / "project.yaml").write_text(yaml_text, encoding="utf-8")
        return load_project_config(repo, workflow_root=WORKFLOW_ROOT)

    def test_valid_payloads_pass(self) -> None:
        cfg = self._config_for(
            "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n"
        )
        self.assertEqual(validate_payload(_make_task_handoff(), cfg), [])
        self.assertEqual(validate_payload(_make_result_handoff(), cfg), [])
        self.assertEqual(validate_payload(_make_review_handoff(), cfg), [])
        self.assertEqual(validate_payload(_make_telemetry(), cfg), [])

    def test_case_insensitive_and_cross_platform_protected_paths_rejected(self) -> None:
        cfg = self._config_for(
            """
schema_version: 2
project_id: cyd
project_name: CYD
project_type: game
protected_write_prefixes:
  - "external/CoreEngine"
"""
        )
        for bad_path in (
            "EXTERNAL/CoreEngine/foo.h",
            "./.env",
            "src/../.env",
            r"external\coreengine\x.cpp",
            "/etc/passwd",
            " /etc/passwd",
            " .env",
            ".env ",
            "external/CoreEngine ",
            "C:foo.txt",
        ):
            task = _make_task_handoff(
                scope={
                    "read_files": [],
                    "allowed_write_paths": [bad_path],
                    "forbidden_paths": [],
                }
            )
            errs = validate_payload(task, cfg)
            self.assertTrue(errs, f"Expected error for bad path {bad_path!r}")

    def test_dotfile_protected_prefixes_do_not_false_positive_on_non_dotfiles(self) -> None:
        cfg = self._config_for(
            "schema_version: 2\nproject_id: g\nproject_name: G\nproject_type: game\n"
        )
        task = _make_task_handoff(
            scope={
                "read_files": [],
                "allowed_write_paths": ["env/dev.json", "git/hooks.py"],
                "forbidden_paths": [],
            }
        )
        self.assertEqual(validate_payload(task, cfg), [])

    def test_role_forbidden_write_and_strict_can_write(self) -> None:
        cfg = self._config_for(
            """
schema_version: 2
project_id: g
project_name: G
project_type: game
flags:
  STRICT_ACCESS_CAN_WRITE: true
"""
        )
        # reviewer cannot write src/
        task_forbidden = _make_task_handoff(
            to_role="reviewer",
            scope={
                "read_files": [],
                "allowed_write_paths": ["src/core/foo.cpp"],
                "forbidden_paths": [],
            },
        )
        self.assertTrue(validate_payload(task_forbidden, cfg))

        # implementer with STRICT_ACCESS_CAN_WRITE cannot write random_dir/foo.txt
        task_outside = _make_task_handoff(
            to_role="implementer",
            scope={
                "read_files": [],
                "allowed_write_paths": ["random_dir/foo.txt"],
                "forbidden_paths": [],
            },
        )
        self.assertTrue(validate_payload(task_outside, cfg))

    def test_dynamic_review_invariants_and_semantic_pass_gate(self) -> None:
        cfg = self._config_for(
            """
schema_version: 2
project_id: dgo
project_name: DynamicGO
project_type: game
review_invariants:
  - headless_core_hygiene
  - contract_parity_preserved
"""
        )
        # Missing required invariant key
        rev_missing = _make_review_handoff(invariants={"headless_core_hygiene": True})
        self.assertTrue(validate_payload(rev_missing, cfg))

        # Pass verdict with false invariant rejected
        rev_false = _make_review_handoff(
            verdict="pass",
            invariants={"headless_core_hygiene": True, "contract_parity_preserved": False},
        )
        self.assertTrue(validate_payload(rev_false, cfg))

        # Pass verdict with blocking finding rejected
        rev_blocking = _make_review_handoff(
            verdict="pass",
            invariants={"headless_core_hygiene": True, "contract_parity_preserved": True},
            findings=[{"severity": "blocking", "file": "src/a.cpp", "message": "Leak"}],
        )
        self.assertTrue(validate_payload(rev_blocking, cfg))

        # Fail verdict with blocking finding passes validation
        rev_fail = _make_review_handoff(
            verdict="fail",
            invariants={"headless_core_hygiene": True, "contract_parity_preserved": False},
            findings=[{"severity": "blocking", "file": "src/a.cpp", "message": "Mismatch"}],
        )
        self.assertEqual(validate_payload(rev_fail, cfg), [])

    def test_additional_properties_and_optional_fields(self) -> None:
        cfg = self._config_for(
            "schema_version: 2\nproject_id: lib\nproject_name: Lib\nproject_type: library\n"
        )
        task = _make_task_handoff(module_id="core.math", cross_cutting=False)
        self.assertEqual(validate_payload(task, cfg), [])

        bad = _make_task_handoff(unexpected_extra_key=123)
        self.assertTrue(validate_payload(bad, cfg))

        # Telemetry with null optional fields passes (no fabrication)
        tel = _make_telemetry(
            actual_model=None,
            estimated_input_tokens=None,
            estimated_output_tokens=None,
            estimated_cost_usd=None,
            module_id="core.math",
        )
        self.assertEqual(validate_payload(tel, cfg), [])

    def test_asset_planner_role_accepted_and_docs_only_boundaries_enforced(self) -> None:
        cfg = self._config_for(
            """
schema_version: 2
project_id: g
project_name: G
project_type: game
flags:
  STRICT_ACCESS_CAN_WRITE: true
"""
        )
        ok_task = _make_task_handoff(
            to_role="asset-planner",
            scope={
                "read_files": ["docs/design/gdd.md"],
                "allowed_write_paths": ["docs/art/asset-manifest.yaml", "docs/asset-briefs/pack-vetting.md"],
                "forbidden_paths": [],
            },
        )
        self.assertEqual(validate_payload(ok_task, cfg), [])

        ok_result = _make_result_handoff(
            from_role="asset-planner",
            files_modified=["docs/art/asset-manifest.yaml"],
        )
        self.assertEqual(validate_payload(ok_result, cfg), [])

        for forbidden_path in ("assets/hero.png", "ASSETS/sfx/hit.ogg", "data/units.json", "src/core/foo.cpp", "CMakeLists.txt"):
            bad_task = _make_task_handoff(
                to_role="asset-planner",
                scope={
                    "read_files": [],
                    "allowed_write_paths": [forbidden_path],
                    "forbidden_paths": [],
                },
            )
            self.assertTrue(validate_payload(bad_task, cfg), f"Expected error for {forbidden_path}")

        self.assertEqual(cfg["roles"]["asset-planner"]["default_tier"], "balanced")
        self.assertEqual(cfg["routing"]["role_minimum_tier"]["asset-planner"], "balanced")

    def test_optional_routing_fields_on_handoff_and_telemetry(self) -> None:
        cfg = load_project_config(WORKFLOW_ROOT, workflow_root=WORKFLOW_ROOT)
        task = _make_task_handoff(
            task_type="coding",
            selected_model="gemini-2.5-flash",
            origin="gemini",
        )
        self.assertEqual(validate_payload(task, cfg), [])

        bad_task = _make_task_handoff(task_type="invalid_type")
        self.assertTrue(any("task_type" in e for e in validate_payload(bad_task, cfg)))

        tel = {
            "telemetry_schema_version": 2,
            "feature_id": "feat-1",
            "run_id": "run-1",
            "role": "implementer",
            "state": "IMPLEMENTING",
            "status": "success",
            "started_at": "2026-12-22T10:00:00Z",
            "finished_at": "2026-12-22T10:01:00Z",
            "duration_seconds": 60,
            "task_difficulty": "low",
            "recommended_tier": "fast",
            "actual_tier": "fast",
            "routing_rationale": "ok",
            "scope_compliant": True,
            "wrong_assumptions_count": 0,
            "inputs": [],
            "outputs": [],
            "actual_model": "gemini-2.5-flash",
            "task_type": "coding",
            "origin": "gemini",
        }
        self.assertEqual(validate_payload(tel, cfg), [])

        bad_tel = dict(tel, task_type="bogus", origin=123)
        errs = validate_payload(bad_tel, cfg)
        self.assertTrue(any("task_type" in e for e in errs))
        self.assertTrue(any("origin" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
