#!/usr/bin/env python3
"""Feedback hub CLI: status, ingest, digest."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config
from workflow.feedback.adapters import REGISTERED_ADAPTERS, STUB_ADAPTER_IDS
from workflow.feedback.ledger import build_feedback_digest, ingest_adapters, load_ledger


def feedback_status(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    hub = dict(cfg.get("feedback_hub") or {})
    enabled = bool(hub.get("enabled", False))
    ledger_rel = str(hub.get("ledger_path", "workflow/feedback/ledger.jsonl"))
    repo = repo_root.resolve()
    ledger_path = (repo / ledger_rel).resolve()
    item_count = len(load_ledger(repo, cfg))
    adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
    adapters: list[dict[str, Any]] = []
    for adapter_id in sorted(REGISTERED_ADAPTERS.keys()):
        acfg = adapters_cfg.get(adapter_id) if isinstance(adapters_cfg.get(adapter_id), dict) else {}
        adapters.append(
            {
                "adapter_id": adapter_id,
                "enabled": bool(acfg.get("enabled", False)) if isinstance(acfg, dict) else False,
                "stubbed": adapter_id in STUB_ADAPTER_IDS,
            }
        )
    return {
        "feedback_hub_enabled": enabled,
        "ledger_path": str(ledger_path),
        "ledger_item_count": item_count,
        "adapters": adapters,
    }


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo-root", default=".", help="Consumer repository root")
    common.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")

    parser = argparse.ArgumentParser(description="Feedback hub CLI", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Report adapter config and ledger counts", parents=[common])

    ingest_p = sub.add_parser("ingest", help="Run enabled adapters and append to ledger", parents=[common])
    ingest_p.add_argument("--adapter", default=None, help="Run a single adapter id")

    digest_p = sub.add_parser("digest", help="Build FeedbackDigestHandoff from ledger", parents=[common])
    digest_p.add_argument("--out", default=None, help="Write digest JSON to path (default stdout)")
    digest_p.add_argument("--digest-id", default=None, help="Optional digest_id override")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    if args.command == "status":
        print(json.dumps(feedback_status(repo, config=cfg), indent=2))
        return 0

    if args.command == "ingest":
        try:
            result = ingest_adapters(repo, adapter_id=args.adapter, config=cfg)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "digest":
        try:
            digest = build_feedback_digest(repo, config=cfg, digest_id=args.digest_id)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        payload = json.dumps(digest, indent=2) + "\n"
        if args.out:
            out_path = (repo / args.out).resolve() if not Path(args.out).is_absolute() else Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(payload, encoding="utf-8")
            print(json.dumps({"ok": True, "path": str(out_path), "digest_id": digest["digest_id"]}, indent=2))
        else:
            print(payload, end="")
        return 0

    print(f"ERROR: unknown command {args.command!r}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())