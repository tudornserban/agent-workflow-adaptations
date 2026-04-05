#!/usr/bin/env python3
"""Scan workspace telemetry JSON files and write AgentWorkflowAdaptations/logs/agent-audit/summary-*.json."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

def _load_price_table(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _price_for_model(table: dict, model_key: str | None) -> tuple[float, float]:
    models = table.get("models") or {}
    if not model_key:
        m = models.get("default") or {}
    else:
        m = models.get(model_key) or models.get("default") or {}
    inp = float(m.get("input_per_million", 0) or 0)
    out = float(m.get("output_per_million", 0) or 0)
    return inp, out


def _estimate_cost(
    table: dict, actual_model: str | None, in_tok: int | None, out_tok: int | None
) -> float | None:
    if in_tok is None and out_tok is None:
        return None
    inp_rate, out_rate = _price_for_model(table, actual_model)
    it = in_tok or 0
    ot = out_tok or 0
    return (it / 1_000_000.0) * inp_rate + (ot / 1_000_000.0) * out_rate


def _iter_telemetry_files(workspace: Path) -> list[Path]:
    out: list[Path] = []
    for p in workspace.rglob("telemetry"):
        if not p.is_dir():
            continue
        out.extend(sorted(p.glob("**/*.json")))
    return out


def _read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def aggregate(workspace: Path, price_path: Path) -> dict:
    table = _load_price_table(price_path)
    files = _iter_telemetry_files(workspace)
    runs: list[dict] = []
    by_agent: dict[str, list[dict]] = defaultdict(list)

    for fp in files:
        data = _read_json(fp)
        if not isinstance(data, dict):
            continue
        ver = data.get("telemetry_schema_version", 1)
        data["_source_path"] = str(fp.relative_to(workspace))
        if data.get("estimated_cost_usd") is None:
            est = _estimate_cost(
                table,
                data.get("actual_model"),
                data.get("estimated_input_tokens"),
                data.get("estimated_output_tokens"),
            )
            if est is not None:
                data["_derived_cost_usd"] = round(est, 6)
        runs.append(data)
        key = str(data.get("agent_key") or "unknown")
        by_agent[key].append(data)

    per_agent: dict[str, dict] = {}
    for agent, items in by_agent.items():
        durations = [float(x.get("duration_seconds") or 0) for x in items]
        wrong = sum(int(x.get("wrong_assumptions_count") or 0) for x in items)
        costs = [
            float(x.get("estimated_cost_usd") or x.get("_derived_cost_usd") or 0)
            for x in items
            if (x.get("estimated_cost_usd") is not None or x.get("_derived_cost_usd") is not None)
        ]
        per_agent[agent] = {
            "run_count": len(items),
            "status_counts": _count_status(items),
            "duration_seconds_sum": round(sum(durations), 3),
            "wrong_assumptions_sum": wrong,
            "estimated_cost_usd_sum": round(sum(costs), 6) if costs else None,
            "schema_versions_seen": sorted({int(x.get("telemetry_schema_version", 1)) for x in items}),
        }

    return {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "workspace_root": workspace.name,
        "telemetry_files_scanned": len(files),
        "runs_ingested": len(runs),
        "per_agent": per_agent,
        "runs": runs,
    }


def _count_status(items: list[dict]) -> dict[str, int]:
    c: dict[str, int] = defaultdict(int)
    for x in items:
        s = str(x.get("status") or "unknown")
        c[s] += 1
    return dict(c)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--workspace-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Workspace root (default: Separate/)",
    )
    p.add_argument(
        "--price-table",
        type=Path,
        default=None,
        help="Override path to model-price-table.json",
    )
    p.add_argument(
        "--date",
        type=str,
        default=None,
        help="Suffix YYYY-MM-DD (default: today UTC)",
    )
    args = p.parse_args()
    workspace: Path = args.workspace_root.resolve()
    price = args.price_table or (
        Path(__file__).resolve().parent / "model-price-table.json"
    )
    log_dir = Path(__file__).resolve().parents[1] / "logs" / "agent-audit"
    log_dir.mkdir(parents=True, exist_ok=True)
    day = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out_path = log_dir / f"summary-{day}.json"

    summary = aggregate(workspace, price)
    # Drop full runs from default summary to keep file small; optional --full
    slim = {k: v for k, v in summary.items() if k != "runs"}
    slim["run_source_paths"] = [r.get("_source_path") for r in summary["runs"]]
    out_path.write_text(json.dumps(slim, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path} ({summary['runs_ingested']} runs from {summary['telemetry_files_scanned']} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
