#!/usr/bin/env python3
"""CLI subcommands for difficulty-aware, origin-scoped, eval-qualified model routing."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config
from workflow.routing.difficulty import infer_task_type, judge_task_difficulty
from workflow.routing.eval_probes import run_eval_suite
from workflow.routing.local_offload import (
    VALID_FAILURE_KINDS,
    inspect_local_offload,
    record_local_failure,
    reset_local_offload,
)
from workflow.routing.registry import (
    get_qualification_status,
    import_benchmark_snapshot,
    sync_telemetry_to_eval_store,
)
from workflow.routing.router import select_model


def _split_csv(raw: str | None) -> list[str] | None:
    if raw is None or not str(raw).strip():
        return None
    items = [x.strip() for x in str(raw).split(",") if x.strip()]
    return items or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="workflow/cli.py route", description="Model routing and periodic eval CLI.")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("--eval-store", default=None, help="Explicit runtime model-evals.json overlay path")

    sub = parser.add_subparsers(dest="command", required=True)

    p_judge = sub.add_parser("judge", help="Score task difficulty and infer task_type")
    p_judge.add_argument("--role", required=True)
    p_judge.add_argument("--objective", required=True)
    p_judge.add_argument("--task-type", default=None)
    p_judge.add_argument("--difficulty", default=None)
    p_judge.add_argument("--state", default="")
    p_judge.add_argument("--files-count", type=int, default=0)
    p_judge.add_argument("--module-count", type=int, default=0)
    p_judge.add_argument("--cross-cutting", action="store_true")
    p_judge.add_argument("--high-confirmation-zone", action="store_true")
    p_judge.add_argument("--acceptance-criteria-count", type=int, default=0)
    p_judge.add_argument("--review-fail-count", type=int, default=0)
    p_judge.add_argument("--debug-retry-count", type=int, default=0)
    p_judge.add_argument("--wrong-assumptions-total", type=int, default=0)

    p_select = sub.add_parser("select", help="Select best qualified model for an origin and task")
    p_select.add_argument("--origin", required=True)
    p_select.add_argument("--role", required=True)
    p_select.add_argument("--objective", required=True)
    p_select.add_argument("--available-models", default=None, help="Comma-separated runtime model names")
    p_select.add_argument("--excluded-models", default=None, help="Comma-separated exhausted/excluded models")
    p_select.add_argument("--task-type", default=None)
    p_select.add_argument("--difficulty", default=None)
    p_select.add_argument("--state", default="")
    p_select.add_argument("--files-count", type=int, default=0)
    p_select.add_argument("--module-count", type=int, default=0)
    p_select.add_argument("--cross-cutting", action="store_true")
    p_select.add_argument("--high-confirmation-zone", action="store_true")
    p_select.add_argument("--acceptance-criteria-count", type=int, default=0)
    p_select.add_argument("--review-fail-count", type=int, default=0)
    p_select.add_argument("--debug-retry-count", type=int, default=0)
    p_select.add_argument("--wrong-assumptions-total", type=int, default=0)
    p_select.add_argument("--allow-unqualified-fallback", action="store_true")
    p_select.add_argument("--no-local-offload", action="store_true", help="Skip local Ollama offload candidates")

    p_status = sub.add_parser("status", help="Show model qualification matrix and models due for re-eval")
    p_status.add_argument("--origin", default=None)
    p_status.add_argument("--task-type", default=None)

    p_eval = sub.add_parser("eval", help="Run periodic active probe suite against target models")
    p_eval.add_argument("--models", required=True, help="Comma-separated model IDs or aliases")
    p_eval.add_argument("--task-types", default=None, help="Comma-separated task types to run")
    p_eval.add_argument("--adapter", choices=("dry-run", "api", "cli"), default="api")
    p_eval.add_argument(
        "--provider",
        choices=("openai", "anthropic", "gemini", "xai", "local"),
        default=None,
        help="Override provider for unlisted/local models",
    )
    p_eval.add_argument("--dry-run", action="store_true", help="Plan probe calls without invoking models")
    p_eval.add_argument("--probes", default=None, help="Optional custom probes JSON path")
    p_eval.add_argument("--runner-cmd", default=None, help="CLI runner template containing {model}")
    p_eval.add_argument("--timeout", type=int, default=60)
    p_eval.add_argument("--update-registry", action="store_true")

    p_sync = sub.add_parser("sync-telemetry", help="Sync V2 run telemetry into the model eval store")
    p_sync.add_argument("--workspace-root", default=None, help="Optional portfolio workspace root")
    p_sync.add_argument("--update-registry", action="store_true")

    p_imp = sub.add_parser("import-benchmarks", help="Import external benchmark snapshot JSON")
    p_imp.add_argument("snapshot_path", help="Path to benchmark snapshot JSON file")
    p_imp.add_argument("--update-registry", action="store_true")

    sub.add_parser("local-status", help="Inspect local Ollama offload policy, breaker state, and discovered models")

    p_lfail = sub.add_parser("local-fail", help="Record a local-model failure mode (trips breaker when hit)")
    p_lfail.add_argument("--model", required=True, help="Local model ID that failed")
    p_lfail.add_argument("--reason", required=True, help="Failure reason description")
    p_lfail.add_argument("--kind", choices=sorted(VALID_FAILURE_KINDS), default="runtime_error")

    p_lreset = sub.add_parser("local-reset", help="Reset and re-enable local_offload after fixing failure cause")
    p_lreset.add_argument("--reason", default="manual_reset")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=Path(args.workflow_root) if args.workflow_root else None)

    try:
        if args.command == "judge":
            tt = infer_task_type(args.role, state=args.state, explicit_task_type=args.task_type, config=cfg)
            diff = judge_task_difficulty(
                role=args.role,
                objective=args.objective,
                explicit_difficulty=args.difficulty,
                files_count=args.files_count,
                module_count=args.module_count,
                cross_cutting=args.cross_cutting,
                high_confirmation_zone=args.high_confirmation_zone,
                acceptance_criteria_count=args.acceptance_criteria_count,
                review_fail_count=args.review_fail_count,
                debug_retry_count=args.debug_retry_count,
                wrong_assumptions_total=args.wrong_assumptions_total,
                config=cfg,
            )
            payload = {"ok": True, "task_type": tt, **diff}
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "select":
            payload = select_model(
                origin=args.origin,
                role=args.role,
                objective=args.objective,
                config=cfg,
                available_models=_split_csv(args.available_models),
                excluded_models=_split_csv(args.excluded_models),
                task_type=args.task_type,
                difficulty=args.difficulty,
                state=args.state,
                files_count=args.files_count,
                module_count=args.module_count,
                cross_cutting=args.cross_cutting,
                high_confirmation_zone=args.high_confirmation_zone,
                acceptance_criteria_count=args.acceptance_criteria_count,
                review_fail_count=args.review_fail_count,
                debug_retry_count=args.debug_retry_count,
                wrong_assumptions_total=args.wrong_assumptions_total,
                allow_unqualified_fallback=args.allow_unqualified_fallback,
                allow_local_offload=not args.no_local_offload,
                eval_store_path=args.eval_store,
            )
            print(json.dumps(payload, indent=2))
            return 0 if payload.get("ok") else 1

        if args.command == "status":
            payload = get_qualification_status(
                cfg,
                origin=args.origin,
                task_type=args.task_type,
                eval_store_path=args.eval_store,
            )
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "eval":
            adapter = "dry-run" if args.dry_run else args.adapter
            models = _split_csv(args.models) or []
            payload = run_eval_suite(
                config=cfg,
                models=models,
                adapter=adapter,
                probes_path=args.probes,
                task_types=_split_csv(args.task_types),
                runner_cmd=args.runner_cmd,
                eval_store_path=args.eval_store,
                update_registry=args.update_registry,
                provider_override=args.provider,
                timeout=args.timeout,
            )
            print(json.dumps(payload, indent=2))
            return 0 if payload.get("ok") else 1

        if args.command == "sync-telemetry":
            payload = sync_telemetry_to_eval_store(
                repo,
                config=cfg,
                workspace_root=Path(args.workspace_root) if args.workspace_root else None,
                eval_store_path=args.eval_store,
                update_registry=args.update_registry,
            )
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "import-benchmarks":
            payload = import_benchmark_snapshot(
                Path(args.snapshot_path),
                cfg,
                eval_store_path=args.eval_store,
                update_registry=args.update_registry,
            )
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "local-status":
            payload = inspect_local_offload(cfg, eval_store_path=args.eval_store)
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "local-fail":
            payload = record_local_failure(
                cfg,
                model_id=args.model,
                reason=args.reason,
                kind=args.kind,
                eval_store_path=args.eval_store,
            )
            print(json.dumps(payload, indent=2))
            return 0

        if args.command == "local-reset":
            payload = reset_local_offload(cfg, eval_store_path=args.eval_store, reason=args.reason)
            print(json.dumps(payload, indent=2))
            return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        return 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
