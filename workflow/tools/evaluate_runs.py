#!/usr/bin/env python3
"""Single-repo and portfolio (--workspace-root) V2 telemetry evaluator and routing advisor."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import discover_workflow_root, load_project_config


def _estimate_run_cost(run: dict[str, Any], pricing: dict[str, Any]) -> float:
    if isinstance(run.get("actual_cost_usd"), (int, float)) and not isinstance(run.get("actual_cost_usd"), bool):
        return float(run["actual_cost_usd"])
    if isinstance(run.get("estimated_cost_usd"), (int, float)) and not isinstance(run.get("estimated_cost_usd"), bool):
        return float(run["estimated_cost_usd"])
    in_tok = run.get("actual_input_tokens")
    if not isinstance(in_tok, int) or isinstance(in_tok, bool):
        in_tok = run.get("estimated_input_tokens")
    out_tok = run.get("actual_output_tokens")
    if not isinstance(out_tok, int) or isinstance(out_tok, bool):
        out_tok = run.get("estimated_output_tokens")
    if (not isinstance(in_tok, int) or isinstance(in_tok, bool)) and (
        not isinstance(out_tok, int) or isinstance(out_tok, bool)
    ):
        return 0.0
    tiers = (pricing or {}).get("tiers") or {}
    default_price = ((pricing or {}).get("models") or {}).get("default") or {
        "input_per_1m_usd": 3.0,
        "output_per_1m_usd": 15.0,
    }
    tier_price = tiers.get(str(run.get("actual_tier", "")), default_price)
    cost = 0.0
    if isinstance(in_tok, int):
        cost += (in_tok / 1_000_000.0) * float(tier_price.get("input_per_1m_usd", 3.0))
    if isinstance(out_tok, int):
        cost += (out_tok / 1_000_000.0) * float(tier_price.get("output_per_1m_usd", 15.0))
    return round(cost, 6)


def _discover_telemetry_files(repo_root: Path, specs_dir: str = "specs") -> list[Path]:
    found: list[Path] = []
    search_roots = [
        repo_root / specs_dir,
        repo_root / "docs" / "specs",
        repo_root / "docs" / "telemetry",
        repo_root / "workflow" / "logs" / "telemetry",
        repo_root / "workflow" / "logs" / "playtest",
    ]
    seen: set[Path] = set()
    for base in search_roots:
        if not base.is_dir():
            continue
        for p in base.rglob("*.json"):
            rp = p.resolve()
            if rp in seen:
                continue
            if "telemetry" in p.parts or p.name.startswith("telemetry") or p.name.endswith("-telemetry.json"):
                seen.add(rp)
                found.append(p)
    return sorted(found)


_DEFAULT_ROLE_TO_TASK_TYPE: dict[str, str] = {
    "coordinator": "coordination",
    "planner": "planning",
    "workflow-architect": "planning",
    "implementer": "coding",
    "infra": "coding",
    "reviewer": "review",
    "designer": "design",
    "asset-planner": "design",
    "creative-producer": "design",
}
_VALID_TASK_TYPES = frozenset({"coordination", "planning", "coding", "debugging", "review", "design"})


def _infer_run_task_type(run: dict[str, Any], role_to_task_type: dict[str, str] | None = None) -> str:
    explicit = run.get("task_type")
    if isinstance(explicit, str) and explicit in _VALID_TASK_TYPES:
        return explicit
    if str(run.get("state") or "").upper() == "DEBUGGING":
        return "debugging"
    role = str(run.get("role") or "")
    mapping = role_to_task_type or _DEFAULT_ROLE_TO_TASK_TYPE
    mapped = mapping.get(role)
    if isinstance(mapped, str) and mapped in _VALID_TASK_TYPES:
        return mapped
    return "coding"


def _summarize_bucket(
    items: list[dict[str, Any]],
    pricing: dict[str, Any],
    up_min: int,
    up_pass: float,
    up_wrong: float,
    down_min: int,
    down_pass: float,
    down_wrong: float,
    down_scope: float,
) -> dict[str, Any]:
    n = len(items)
    passes = sum(1 for x in items if x.get("status") == "success")
    scope_ok = sum(1 for x in items if x.get("scope_compliant") is True)
    wrong_runs = sum(1 for x in items if int(x.get("wrong_assumptions_count", 0)) > 0)
    pass_rate = passes / n if n else 0.0
    scope_rate = scope_ok / n if n else 0.0
    wrong_rate = wrong_runs / n if n else 0.0
    bucket_cost = round(sum(_estimate_run_cost(x, pricing) for x in items), 6)

    rec = "keep"
    if n >= up_min and (pass_rate < up_pass or wrong_rate >= up_wrong):
        rec = "up_tier"
    elif n >= down_min and pass_rate >= down_pass and wrong_rate <= down_wrong and scope_rate == down_scope:
        rec = "down_tier"

    return {
        "runs": n,
        "pass_rate": round(pass_rate, 4),
        "scope_compliance_rate": round(scope_rate, 4),
        "wrong_assumption_rate": round(wrong_rate, 4),
        "illustrative_estimated_cost_usd": bucket_cost,
        "recommendation": rec,
    }


def _summarize_runs(
    runs: list[dict[str, Any]],
    pricing: dict[str, Any],
    thresholds: dict[str, Any],
    role_to_task_type: dict[str, str] | None = None,
) -> dict[str, Any]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    model_task_buckets: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    total_cost = 0.0
    for r in runs:
        key = f"{r.get('role', 'unknown')}:{r.get('actual_tier', 'unknown')}"
        buckets[key].append(r)
        total_cost += _estimate_run_cost(r, pricing)
        actual_model = r.get("actual_model")
        if isinstance(actual_model, str) and actual_model.strip():
            tt = _infer_run_task_type(r, role_to_task_type=role_to_task_type)
            model_task_buckets[(actual_model.strip(), tt)].append(r)

    up_min = int(thresholds.get("up_tier_min_runs", 4))
    up_pass = float(thresholds.get("up_tier_pass_rate_below", 0.70))
    up_wrong = float(thresholds.get("up_tier_wrong_assumption_rate_at_least", 0.20))
    down_min = int(thresholds.get("down_tier_min_runs", 8))
    down_pass = float(thresholds.get("down_tier_pass_rate_at_least", 0.90))
    down_wrong = float(thresholds.get("down_tier_wrong_assumption_rate_at_most", 0.05))
    down_scope = float(thresholds.get("down_tier_scope_compliance_exact", 1.0))

    by_role_tier: dict[str, Any] = {}
    for key, items in sorted(buckets.items()):
        by_role_tier[key] = _summarize_bucket(
            items, pricing, up_min, up_pass, up_wrong, down_min, down_pass, down_wrong, down_scope
        )

    by_model_task: dict[str, Any] = {}
    for (model_id, task_type), items in sorted(model_task_buckets.items()):
        entry = _summarize_bucket(
            items, pricing, up_min, up_pass, up_wrong, down_min, down_pass, down_wrong, down_scope
        )
        timestamps = [
            str(x.get("finished_at") or x.get("started_at") or "")
            for x in items
            if str(x.get("finished_at") or x.get("started_at") or "").strip()
        ]
        entry["model_id"] = model_id
        entry["task_type"] = task_type
        entry["last_run_at"] = max(timestamps) if timestamps else None
        by_model_task[f"{model_id}:{task_type}"] = entry

    return {
        "total_runs": len(runs),
        "illustrative_estimated_cost_usd": round(total_cost, 6),
        "cost_note": "Illustrative estimates only; non-billing.",
        "by_role_tier": by_role_tier,
        "by_model_task": by_model_task,
    }


def evaluate_repo(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    files = _discover_telemetry_files(repo, specs_dir=str(cfg.get("specs_dir", "specs")))
    runs: list[dict[str, Any]] = []
    for f in files:
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(doc, dict) and doc.get("telemetry_schema_version") == 2:
            runs.append(doc)
    routing = cfg.get("routing") or {}
    thresholds = routing.get("evaluator_thresholds") or {}
    role_map = routing.get("role_to_task_type") if isinstance(routing.get("role_to_task_type"), dict) else None
    summary = _summarize_runs(runs, cfg.get("pricing") or {}, thresholds, role_to_task_type=role_map)
    summary["project_id"] = cfg.get("project_id", repo.name.lower())
    summary["repo_root"] = str(repo)
    summary["generated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return summary


def evaluate_workspace(workspace_root: Path, workflow_root: Path | None = None) -> dict[str, Any]:
    ws = workspace_root.resolve()
    wf_root = discover_workflow_root(ws, explicit=workflow_root)
    base_cfg = load_project_config(wf_root, workflow_root=wf_root)

    candidate_repos: list[Path] = []
    for sub in ("GameSeeds", "Apps"):
        d = ws / sub
        if d.is_dir():
            candidate_repos.extend(sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")))
    if (ws / "CoreEngine").is_dir():
        candidate_repos.append(ws / "CoreEngine")

    all_runs: list[dict[str, Any]] = []
    repo_reports: list[dict[str, Any]] = []
    for repo in candidate_repos:
        cfg = load_project_config(repo, workflow_root=wf_root)
        rep = evaluate_repo(repo, config=cfg)
        if rep["total_runs"] > 0:
            repo_reports.append(rep)
            for f in _discover_telemetry_files(repo, specs_dir=str(cfg.get("specs_dir", "specs"))):
                try:
                    doc = json.loads(f.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if isinstance(doc, dict) and doc.get("telemetry_schema_version") == 2:
                    all_runs.append(doc)

    base_routing = base_cfg.get("routing") or {}
    thresholds = base_routing.get("evaluator_thresholds") or {}
    role_map = base_routing.get("role_to_task_type") if isinstance(base_routing.get("role_to_task_type"), dict) else None
    agg = _summarize_runs(all_runs, base_cfg.get("pricing") or {}, thresholds, role_to_task_type=role_map)
    agg["workspace_root"] = str(ws)
    agg["generated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    agg["repos"] = repo_reports
    return agg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate V2 workflow telemetry runs.")
    parser.add_argument("--repo-root", default=".", help="Single repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    parser.add_argument("--workspace-root", default=None, help="Portfolio workspace root (Separate/)")
    parser.add_argument("--write-report", action="store_true", help="Write JSON report to logs")
    args = parser.parse_args(argv)

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if args.workspace_root:
        ws = Path(args.workspace_root).resolve()
        wf_root = discover_workflow_root(ws, explicit=args.workflow_root)
        report = evaluate_workspace(ws, workflow_root=wf_root)
        if args.write_report:
            out_path = wf_root / "logs" / "agent-audit" / f"summary-{today}.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    else:
        repo = Path(args.repo_root).resolve()
        cfg = load_project_config(repo, workflow_root=args.workflow_root)
        report = evaluate_repo(repo, config=cfg)
        if args.write_report:
            out_path = repo / "workflow" / "logs" / f"evaluation-{today}.json"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
