#!/usr/bin/env python3
"""Unified V2 workflow CLI entrypoint (Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workflow.orchestrator import state_machine
from workflow.playtest import cli as playtest_cli
from workflow.routing import cli as routing_cli
from workflow.tools import (
    build_knowledge_index,
    check_project,
    check_upstream_divergence,
    evaluate_runs,
    git_mr,
    kb_cli,
    validate_handoff,
)

SUBCOMMANDS = {
    "state": state_machine.main,
    "validate": validate_handoff.main,
    "eval": evaluate_runs.main,
    "kb-index": build_knowledge_index.main,
    "kb": kb_cli.main,
    "git-mr": git_mr.main,
    "divergence": check_upstream_divergence.main,
    "check-project": check_project.main,
    "playtest": playtest_cli.main,
    "route": routing_cli.main,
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

    forwarded: list[str] = ["--repo-root", args.repo_root]
    if args.workflow_root and args.subcommand != "divergence":
        forwarded.extend(["--workflow-root", args.workflow_root])
    forwarded.extend(args.subargs)
    return int(SUBCOMMANDS[args.subcommand](forwarded))


if __name__ == "__main__":
    raise SystemExit(main())
