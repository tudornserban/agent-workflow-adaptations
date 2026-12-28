#!/usr/bin/env python3
"""Feedback hub status stub (full ingest in PR 3)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config


def feedback_status(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    hub = dict(cfg.get("feedback_hub") or {})
    enabled = bool(hub.get("enabled", False))
    ledger_rel = str(hub.get("ledger_path", "workflow/feedback/ledger.jsonl"))
    repo = repo_root.resolve()
    ledger_path = (repo / ledger_rel).resolve()
    item_count = 0
    if ledger_path.is_file():
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item_count += 1
    adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
    adapters: list[dict[str, Any]] = []
    for adapter_id, acfg in sorted(adapters_cfg.items()):
        entry = {"adapter_id": adapter_id, "enabled": False, "stubbed": True}
        if isinstance(acfg, dict):
            entry["enabled"] = bool(acfg.get("enabled", False))
            entry["stubbed"] = adapter_id in {
                "steam_reviews",
                "steam_forums",
                "discord",
                "social_comment_threads",
            }
        adapters.append(entry)
    return {
        "feedback_hub_enabled": enabled,
        "ledger_path": str(ledger_path),
        "ledger_item_count": item_count,
        "adapters": adapters,
        "note": "ingest/digest adapters ship in PR 3; status is read-only",
    }


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo-root", default=".", help="Consumer repository root")
    common.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")

    parser = argparse.ArgumentParser(description="Feedback hub CLI (PR 2 status stub)", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Report adapter config and ledger counts", parents=[common])
    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)
    if args.command != "status":
        print(f"ERROR: unknown command {args.command!r}", file=sys.stderr)
        return 1
    print(json.dumps(feedback_status(repo, config=cfg), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())