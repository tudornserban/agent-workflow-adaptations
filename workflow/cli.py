#!/usr/bin/env python3
"""Unified V2 workflow CLI entrypoint (Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workflow.orchestrator import state_machine
from workflow.orchestrator import asset_production
from workflow.orchestrator import decision_log as decide_cli
from workflow.orchestrator import feedback_cli
from workflow.orchestrator import lifecycle_machine as lifecycle_cli
from workflow.playtest import cli as playtest_cli
from workflow.routing import cli as routing_cli
from workflow.tools import (
    build_knowledge_index,
    check_project,
    check_upstream_divergence,
    evaluate_runs,
    export_bot_manifest,
    git_mr,
    kb_cli,
    validate_handoff,
)

SUBCOMMANDS = {
    "assets": asset_production.main,
    "state": state_machine.main,
    "lifecycle": lifecycle_cli.main,
    "decide": decide_cli.main,
    "feedback": feedback_cli.main,
    "validate": validate_handoff.main,
    "eval": evaluate_runs.main,
    "kb-index": build_knowledge_index.main,
    "kb": kb_cli.main,
    "git-mr": git_mr.main,
    "divergence": check_upstream_divergence.main,
    "check-project": check_project.main,
    "playtest": playtest_cli.main,
    "route": routing_cli.main,
    "bot-manifest": export_bot_manifest.main,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="workflow/cli.py",
        description="Canonical V2 AgentWorkflowAdaptations CLI.",
    )
    parser.add_argument("--repo-root", default=".", help="Target consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("subcommand", choices=sorted(SUBCOMMANDS.keys()), help="Workflow tool subcommand")
    parser.add_argument("subargs", nargs=argparse.REMAINDER, help="Arguments forwarded to the subcommand")
    args = parser.parse_args(argv)

    forwarded = list(args.subargs)
    prefix: list[str] = []
    if "--repo-root" not in forwarded:
        prefix.extend(["--repo-root", args.repo_root])
    if args.workflow_root and args.subcommand != "divergence" and "--workflow-root" not in forwarded:
        prefix.extend(["--workflow-root", args.workflow_root])
    forwarded = prefix + forwarded
    return int(SUBCOMMANDS[args.subcommand](forwarded))


if __name__ == "__main__":
    raise SystemExit(main())
