from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from mcp.workspace_agent_mcp.server import WorkspaceAgentHandlers

WORKFLOW_ROOT = Path(__file__).resolve().parents[2]


class TestMcpHandlers(unittest.TestCase):
    def _make_workspace(self) -> tuple[Path, WorkspaceAgentHandlers]:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ws = Path(tmp.name)
        game = ws / "GameSeeds" / "DemoGame"
        (game / "workflow").mkdir(parents=True)
        (game / "docs" / "strategic").mkdir(parents=True)
        (game / "docs" / "strategic" / "INDEX.md").write_text("# Demo Strategic Index\nCore pillar.\n", encoding="utf-8")
        (game / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: demogame\nproject_name: DemoGame\nproject_type: game\n",
            encoding="utf-8",
        )
        nokb = ws / "GameSeeds" / "NoKb"
        (nokb / "workflow").mkdir(parents=True)
        (nokb / "workflow" / "project.yaml").write_text(
            "schema_version: 2\nproject_id: nokb\nproject_name: NoKb\nproject_type: game\nknowledge_index:\n  enabled: false\n",
            encoding="utf-8",
        )
        handlers = WorkspaceAgentHandlers(
            workspace_root=ws,
            workflow_root=WORKFLOW_ROOT,
            audit_log_path=ws / "audit-events.jsonl",
        )
        return ws, handlers

    def test_read_and_write_workflow_tools_and_role_gating(self) -> None:
        _, h = self._make_workspace()

        # Project info
        info = json.loads(h.workflow_project_info("GameSeeds/DemoGame"))
        self.assertEqual(info["project_id"], "demogame")

        # Non-coordinator rejected on workflow_transition
        denied = json.loads(
            h.workflow_transition("implementer", "GameSeeds/DemoGame", "init", "feat-1")
        )
        self.assertFalse(denied["ok"])

        # Path traversal feature_id rejected on workflow_transition and workflow_status
        trav = json.loads(
            h.workflow_transition("coordinator", "GameSeeds/DemoGame", "init", "../../../../escaped_dir")
        )
        self.assertFalse(trav["ok"])
        trav_st = json.loads(h.workflow_status("GameSeeds/DemoGame", "../../../../escaped_dir"))
        self.assertIn("error", trav_st)

        # Coordinator allowed on workflow_transition
        inited = json.loads(
            h.workflow_transition("coordinator", "GameSeeds/DemoGame", "init", "feat-1")
        )
        self.assertTrue(inited["ok"])
        self.assertEqual(inited["result"]["state"], "PREFLIGHT")

        # Read-only status
        st = json.loads(h.workflow_status("GameSeeds/DemoGame", "feat-1"))
        self.assertEqual(st["state"], "PREFLIGHT")

        # Handoff validate delegates to V2 validate_handoff
        bad = json.loads(h.handoff_validate(json.dumps({"handoff_schema": "TaskHandoff"}), "GameSeeds/DemoGame"))
        self.assertFalse(bad["valid"])

        # Telemetry evaluate
        ev = json.loads(h.telemetry_evaluate("GameSeeds/DemoGame"))
        self.assertEqual(ev["total_runs"], 0)

    def test_kb_profiler_audit_and_path_traversal_rejection(self) -> None:
        _, h = self._make_workspace()

        # KB rebuild + search + get
        rebuilt = json.loads(h.kb_rebuild_index("designer", "GameSeeds/DemoGame"))
        self.assertTrue(rebuilt["ok"])
        self.assertGreaterEqual(rebuilt["result"]["entries_count"], 1)

        hits = json.loads(h.kb_search("GameSeeds/DemoGame", "Strategic"))
        self.assertGreaterEqual(hits["count"], 1)

        content = h.kb_get("GameSeeds/DemoGame/docs/strategic/INDEX.md")
        self.assertIn("Demo Strategic Index", content)

        # Disabled KB skips cleanly
        nokb_res = json.loads(h.kb_rebuild_index("coordinator", "GameSeeds/NoKb"))
        self.assertTrue(nokb_res["ok"])
        self.assertTrue(nokb_res["result"]["skipped"])

        # Path traversal rejected
        for bad_path in ("../../etc/passwd", "../outside.md", "GameSeeds/DemoGame/workflow/project.yaml"):
            res = json.loads(h.kb_get(bad_path))
            self.assertIn("error", res)

        # Role-gated audit_append & profiler_update
        self.assertFalse(json.loads(h.audit_append("implementer", '{"msg":"no"}'))["ok"])
        self.assertTrue(json.loads(h.audit_append("coordinator", '{"msg":"ok"}'))["ok"])

        self.assertFalse(
            json.loads(h.profiler_update("implementer", "GameSeeds/DemoGame", "demogame", '{"v":1}'))["ok"]
        )
        self.assertTrue(
            json.loads(h.profiler_update("designer", "GameSeeds/DemoGame", "demogame", '{"v":1}'))["ok"]
        )
        prof = json.loads(h.profiler_get("GameSeeds/DemoGame", "demogame"))
        self.assertEqual(prof["v"], 1)

        # Traversal on profiler_get rejected
        prof_bad = json.loads(h.profiler_get("../../etc", "passwd"))
        self.assertIn("error", prof_bad)


if __name__ == "__main__":
    unittest.main()
