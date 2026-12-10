#!/usr/bin/env python3
"""Playtest CLI subcommands (`playtest verify` and `playtest critique`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config
from workflow.playtest.llm_client import SpendCeilingExceededError
from workflow.playtest.runner import run_aspect1_verify, run_aspect2_critique


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Two-tier Automated AI Playtesting CLI")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    sub = parser.add_subparsers(dest="playtest_cmd", required=True)

    p_verify = sub.add_parser("verify", help="Run Aspect 1 deterministic invariant + rollback + bot sweep gate")
    p_verify.add_argument("--feature-id", default="playtest-verify")
    p_verify.add_argument("--report-path", default=None, help="Override Aspect 1 JSON report path")
    p_verify.add_argument("--output", default=None, help="Explicit output path for PlaytestVerdictHandoff JSON")

    p_crit = sub.add_parser("critique", help="Run Aspect 2 persona-grounded qualitative playtest critique")
    p_crit.add_argument("--milestone", required=True, help="Milestone or designer gate label (e.g. M1)")
    p_crit.add_argument(
        "--tier",
        choices=["local", "budget", "balanced", "frontier"],
        default=None,
        help="Model tier override",
    )
    p_crit.add_argument("--scenario", default=None, help="Scenario ID from project.yaml playtest.scenarios")
    p_crit.add_argument("--report-path", default=None, help="Override telemetry report path")
    p_crit.add_argument("--live-probe", action="store_true", help="Enable secondary coarse live_probe (<= 15 calls)")
    p_crit.add_argument("--batch", action="store_true", help="Write batch API JSONL requests")
    p_crit.add_argument("--dry-run", action="store_true", help="Run deterministic offline mock without live LLM calls")
    p_crit.add_argument("--feature-id", default=None)
    p_crit.add_argument("--output", default=None, help="Explicit output path for PlaytestVerdictHandoff JSON")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    try:
        if args.playtest_cmd == "verify":
            res = run_aspect1_verify(
                repo,
                config=cfg,
                feature_id=args.feature_id,
                report_path_override=args.report_path,
                output_path=Path(args.output) if args.output else None,
            )
        else:
            res = run_aspect2_critique(
                repo,
                config=cfg,
                milestone=args.milestone,
                tier=args.tier,
                feature_id=args.feature_id,
                report_path_override=args.report_path,
                scenario_id=args.scenario,
                live_probe=args.live_probe,
                dry_run=args.dry_run,
                batch_only=args.batch,
                output_path=Path(args.output) if args.output else None,
            )
    except (ValueError, FileNotFoundError, RuntimeError, SpendCeilingExceededError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
