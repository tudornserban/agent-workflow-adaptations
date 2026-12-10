"""Deterministic Episode Digest builder from Aspect 1 playtest telemetry (stdlib only)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


def estimate_tokens(text: str) -> int:
    """Deterministic local token-budget estimator (used strictly for digest truncation, never LLM billing)."""
    if not text:
        return 1
    return max(1, int(math.ceil(len(text) / 3.5)))


def _truncate_text(val: str, limit: int = 140) -> str:
    clean = " ".join(str(val).split())
    if len(clean) <= limit:
        return clean
    return clean[: max(1, limit - 3)].rstrip() + "..."


def _normalize_episode(ep: dict[str, Any], idx: int) -> dict[str, Any]:
    seed = ep.get("seed", idx)
    outcome = str(ep.get("outcome", "unknown"))
    duration_ticks = int(ep.get("duration_ticks", ep.get("ticks", 0)) or 0)
    dead_ratio = float(ep.get("dead_time_ratio", 0.0) or 0.0)
    peak_swing = float(ep.get("peak_lead_swing", 0.0) or 0.0)
    raw_tps = ep.get("turning_points") or ep.get("events") or []
    tps: list[dict[str, Any]] = []
    if isinstance(raw_tps, list):
        for tp in raw_tps:
            if not isinstance(tp, dict):
                continue
            tps.append(
                {
                    "tick": int(tp.get("tick", 0) or 0),
                    "event": str(tp.get("event", tp.get("description", "event"))),
                    "delta": str(tp.get("delta", "")),
                    "state_summary": str(tp.get("state_summary", "")),
                }
            )
    return {
        "seed": seed,
        "outcome": outcome,
        "duration_ticks": duration_ticks,
        "dead_time_ratio": round(dead_ratio, 4),
        "peak_lead_swing": round(peak_swing, 4),
        "has_failure": bool(
            ep.get("has_failure")
            or outcome in ("crash", "softlock", "desync", "invariant_violation", "timeout", "fail")
        ),
        "turning_points": tps,
    }


def ingest_telemetry_reports(report_paths: list[Path]) -> dict[str, Any]:
    """Ingest and merge one or more raw Aspect 1 JSON reports into a normalized structure."""
    if not report_paths:
        raise ValueError("At least one telemetry report path is required")

    total_seeds = 0
    total_completed = 0
    inv_violations = 0
    rollback_desyncs = 0
    crashes = 0
    softlocks = 0
    win_rate_sums: dict[str, float] = {}
    win_rate_counts: dict[str, int] = {}
    snowball_curve: list[dict[str, Any]] = []
    dead_ratios: list[float] = []
    max_dead_streak = 0
    dpm_samples: list[float] = []
    failure_freq: dict[str, int] = {}
    episodes: list[dict[str, Any]] = []
    keyframes: list[dict[str, Any]] = []

    for rpath in report_paths:
        if not rpath.is_file():
            raise FileNotFoundError(f"Telemetry report not found: {rpath}")
        raw = json.loads(rpath.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Telemetry report must be a JSON object: {rpath}")

        ep_list = raw.get("episodes") if isinstance(raw.get("episodes"), list) else raw.get("traces")
        norm_eps: list[dict[str, Any]] = []
        if isinstance(ep_list, list):
            for idx, item in enumerate(ep_list):
                if isinstance(item, dict):
                    norm_eps.append(_normalize_episode(item, idx))
        episodes.extend(norm_eps)

        seeds = raw.get("seed_count")
        if isinstance(seeds, int) and not isinstance(seeds, bool):
            total_seeds += seeds
        else:
            total_seeds += len(norm_eps)

        comp = raw.get("completed_runs")
        if isinstance(comp, int) and not isinstance(comp, bool):
            total_completed += comp
        elif isinstance(raw.get("completion_rate"), (int, float)) and isinstance(seeds, int):
            total_completed += int(round(float(raw["completion_rate"]) * seeds))
        else:
            total_completed += sum(1 for e in norm_eps if not e["has_failure"])

        inv_violations += int(raw.get("invariant_violations", 0) or 0)
        rollback_desyncs += int(raw.get("rollback_desyncs", 0) or 0)
        crashes += int(raw.get("crashes", 0) or 0)
        softlocks += int(raw.get("softlocks", 0) or 0)

        wr = raw.get("win_rates")
        if isinstance(wr, dict):
            for k, v in wr.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    win_rate_sums[str(k)] = win_rate_sums.get(str(k), 0.0) + float(v)
                    win_rate_counts[str(k)] = win_rate_counts.get(str(k), 0) + 1

        sb = raw.get("snowball_curve")
        if isinstance(sb, list) and not snowball_curve:
            for pt in sb:
                if isinstance(pt, dict):
                    snowball_curve.append(dict(pt))
        elif isinstance(sb, dict) and not snowball_curve:
            for phase, val in sb.items():
                snowball_curve.append({"phase": str(phase), "lead_advantage": val})

        dt = raw.get("dead_time_stats")
        if isinstance(dt, dict):
            if isinstance(dt.get("idle_tick_ratio"), (int, float)):
                dead_ratios.append(float(dt["idle_tick_ratio"]))
            if isinstance(dt.get("max_consecutive_dead_ticks"), int):
                max_dead_streak = max(max_dead_streak, int(dt["max_consecutive_dead_ticks"]))
            if isinstance(dt.get("avg_decisions_per_minute"), (int, float)):
                dpm_samples.append(float(dt["avg_decisions_per_minute"]))

        ff = raw.get("failure_frequencies")
        if isinstance(ff, dict):
            for k, v in ff.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    failure_freq[str(k)] = failure_freq.get(str(k), 0) + v
        elif isinstance(ff, list):
            for item in ff:
                if isinstance(item, dict) and "reason" in item and isinstance(item.get("count"), int):
                    r = str(item["reason"])
                    failure_freq[r] = failure_freq.get(r, 0) + int(item["count"])

        kfs = raw.get("keyframe_screenshots") or raw.get("keyframes")
        if isinstance(kfs, list):
            for kf in kfs:
                if isinstance(kf, dict) and kf.get("path"):
                    keyframes.append(dict(kf))

    completion_rate = round(total_completed / total_seeds, 4) if total_seeds > 0 else 0.0
    win_rates = {k: round(win_rate_sums[k] / win_rate_counts[k], 4) for k in sorted(win_rate_sums)}
    if not dead_ratios and episodes:
        dead_ratios = [e["dead_time_ratio"] for e in episodes]

    dead_time_stats = {
        "idle_tick_ratio": round(sum(dead_ratios) / len(dead_ratios), 4) if dead_ratios else 0.0,
        "max_consecutive_dead_ticks": max_dead_streak,
        "avg_decisions_per_minute": round(sum(dpm_samples) / len(dpm_samples), 2) if dpm_samples else None,
    }
    sorted_failures = [
        {"reason": k, "count": v}
        for k, v in sorted(failure_freq.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    return {
        "seed_count": total_seeds,
        "completed_runs": total_completed,
        "completion_rate": completion_rate,
        "invariant_violations": inv_violations,
        "rollback_desyncs": rollback_desyncs,
        "crashes": crashes,
        "softlocks": softlocks,
        "win_rates": win_rates,
        "snowball_curve": snowball_curve,
        "dead_time_stats": dead_time_stats,
        "failure_frequencies": sorted_failures,
        "episodes": episodes,
        "keyframes": keyframes,
    }


def select_turning_point_traces(raw_data: dict[str, Any], max_traces: int = 4) -> list[dict[str, Any]]:
    """Deterministically select up to 3-4 highest-signal annotated traces."""
    episodes = list(raw_data.get("episodes") or [])
    if not episodes or max_traces <= 0:
        return []

    selected: list[dict[str, Any]] = []
    seen_keys: set[tuple[Any, int]] = set()

    def _pick(candidate: dict[str, Any], role_tag: str) -> None:
        if len(selected) >= max_traces:
            return
        key = (candidate.get("seed"), candidate.get("duration_ticks", 0))
        if key in seen_keys:
            return
        seen_keys.add(key)
        copy_ep = dict(candidate)
        copy_ep["selection_reason"] = role_tag
        selected.append(copy_ep)

    failures = [e for e in episodes if e.get("has_failure")]
    if failures:
        failures.sort(key=lambda e: (-len(e.get("turning_points") or []), str(e.get("seed"))))
        _pick(failures[0], "failure_or_softlock")

    by_swing = sorted(episodes, key=lambda e: (-float(e.get("peak_lead_swing", 0.0)), str(e.get("seed"))))
    _pick(by_swing[0], "steepest_lead_swing")

    by_dead = sorted(episodes, key=lambda e: (-float(e.get("dead_time_ratio", 0.0)), str(e.get("seed"))))
    _pick(by_dead[0], "highest_dead_time")

    by_len = sorted(episodes, key=lambda e: (-int(e.get("duration_ticks", 0)), str(e.get("seed"))))
    _pick(by_len[0], "longest_match_arc")

    for ep in episodes:
        if len(selected) >= max_traces:
            break
        _pick(ep, "representative_sample")

    return selected


def _collect_keyframes(
    raw_data: dict[str, Any],
    keyframe_dir: Path | None,
    repo_root: Path | None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = [dict(k) for k in (raw_data.get("keyframes") or []) if isinstance(k, dict)]
    if keyframe_dir is not None and keyframe_dir.is_dir():
        existing_paths = {str(x.get("path")) for x in items}
        for p in sorted(keyframe_dir.iterdir()):
            if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                rel = str(p.relative_to(repo_root)) if repo_root and p.is_relative_to(repo_root) else str(p)
                if rel not in existing_paths:
                    items.append({"path": rel, "tick": None, "caption": p.stem.replace("_", " ")})
    return items


def _render_markdown_digest(digest_obj: dict[str, Any]) -> str:
    m = digest_obj["summary_metrics"]
    lines = [
        "# Episode Digest",
        "",
        "## Aggregate Telemetry",
        (
            f"- Seeds: {m['seed_count']} | Completed: {m['completed_runs']} "
            f"({m['completion_rate'] * 100:.1f}%) | Invariant Violations: {m['invariant_violations']} "
            f"| Rollback Desyncs: {m['rollback_desyncs']} | Crashes: {m['crashes']} | Softlocks: {m['softlocks']}"
        ),
    ]
    wr = digest_obj.get("win_rates") or {}
    if wr:
        lines.append("- Win Rates: " + ", ".join(f"{k}={v:.3f}" for k, v in wr.items()))
    dt = digest_obj.get("dead_time_stats") or {}
    dpm_str = f", avg_decisions_per_min={dt['avg_decisions_per_minute']}" if dt.get("avg_decisions_per_minute") is not None else ""
    lines.append(
        f"- Dead-Time: idle_tick_ratio={dt.get('idle_tick_ratio', 0.0):.3f}, "
        f"max_consecutive_dead_ticks={dt.get('max_consecutive_dead_ticks', 0)}{dpm_str}"
    )

    sb = digest_obj.get("snowball_curve") or []
    if sb:
        lines.extend(["", "## Snowball Curve"])
        for pt in sb[:8]:
            parts = [f"{k}={v}" for k, v in pt.items()]
            lines.append("- " + ", ".join(parts))

    ff = digest_obj.get("failure_frequencies") or []
    if ff:
        lines.extend(["", "## Failure Frequencies"])
        for item in ff:
            lines.append(f"- {item['reason']}: {item['count']}")

    traces = digest_obj.get("turning_point_traces") or []
    if traces:
        lines.extend(["", "## Turning-Point Traces"])
        for tr in traces:
            lines.append(
                f"### Seed {tr['seed']} ({tr['outcome']}, ticks={tr['duration_ticks']}, "
                f"dead_ratio={tr['dead_time_ratio']:.2f}, swing={tr['peak_lead_swing']:.2f}, "
                f"tag={tr.get('selection_reason', 'sample')})"
            )
            for tp in tr.get("turning_points") or []:
                delta = f" [{tp['delta']}]" if tp.get("delta") else ""
                summary = f" — {tp['state_summary']}" if tp.get("state_summary") else ""
                lines.append(f"- tick {tp['tick']}: {tp['event']}{delta}{summary}")

    kfs = digest_obj.get("keyframe_screenshots") or []
    if kfs:
        lines.extend(["", "## Keyframes"])
        for kf in kfs:
            tick_info = f"tick {kf['tick']}: " if kf.get("tick") is not None else ""
            cap = f" ({kf['caption']})" if kf.get("caption") else ""
            lines.append(f"- {tick_info}{kf['path']}{cap}")

    return "\n".join(lines).strip() + "\n"


def _trim_traces(
    traces: list[dict[str, Any]],
    max_traces: int,
    max_tp_per_trace: int,
    str_limit: int,
) -> list[dict[str, Any]]:
    trimmed: list[dict[str, Any]] = []
    for tr in traces[:max_traces]:
        new_tr = dict(tr)
        tps = list(tr.get("turning_points") or [])[:max_tp_per_trace]
        new_tps: list[dict[str, Any]] = []
        for tp in tps:
            new_tps.append(
                {
                    "tick": tp.get("tick", 0),
                    "event": _truncate_text(tp.get("event", ""), str_limit),
                    "delta": _truncate_text(tp.get("delta", ""), min(60, str_limit)),
                    "state_summary": _truncate_text(tp.get("state_summary", ""), str_limit),
                }
            )
        new_tr["turning_points"] = new_tps
        trimmed.append(new_tr)
    return trimmed


def build_episode_digest(
    raw_data: dict[str, Any],
    token_budget: int = 5000,
    keyframe_dir: Path | None = None,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Compress raw Aspect 1 telemetry into a deterministic, token-capped JSON + Markdown Episode Digest."""
    if token_budget < 1:
        raise ValueError("token_budget must be >= 1")

    base_traces = select_turning_point_traces(raw_data, max_traces=4)
    keyframes = _collect_keyframes(raw_data, keyframe_dir=keyframe_dir, repo_root=repo_root)
    failures = list(raw_data.get("failure_frequencies") or [])
    snowball = list(raw_data.get("snowball_curve") or [])

    digest_obj: dict[str, Any] = {
        "summary_metrics": {
            "seed_count": int(raw_data.get("seed_count", 0)),
            "completed_runs": int(raw_data.get("completed_runs", 0)),
            "completion_rate": float(raw_data.get("completion_rate", 0.0)),
            "invariant_violations": int(raw_data.get("invariant_violations", 0)),
            "rollback_desyncs": int(raw_data.get("rollback_desyncs", 0)),
            "crashes": int(raw_data.get("crashes", 0)),
            "softlocks": int(raw_data.get("softlocks", 0)),
        },
        "win_rates": dict(raw_data.get("win_rates") or {}),
        "dead_time_stats": dict(raw_data.get("dead_time_stats") or {}),
        "snowball_curve": snowball,
        "failure_frequencies": failures,
        "turning_point_traces": _trim_traces(base_traces, max_traces=4, max_tp_per_trace=8, str_limit=180),
        "keyframe_screenshots": keyframes[:8],
    }

    markdown = _render_markdown_digest(digest_obj)
    compact_json = json.dumps(digest_obj, separators=(",", ":"), ensure_ascii=False)
    truncated = False

    compression_steps = [
        (4, 6, 140, 12, 6, 8),
        (4, 4, 110, 8, 4, 6),
        (3, 3, 90, 6, 3, 5),
        (2, 2, 75, 4, 2, 4),
        (1, 2, 60, 3, 1, 3),
    ]

    for max_tr, max_tp, slen, max_fail, max_kf, max_sb in compression_steps:
        if estimate_tokens(markdown) <= token_budget and estimate_tokens(compact_json) <= token_budget:
            break
        truncated = True
        digest_obj["turning_point_traces"] = _trim_traces(base_traces, max_tr, max_tp, slen)
        digest_obj["failure_frequencies"] = failures[:max_fail]
        digest_obj["keyframe_screenshots"] = keyframes[:max_kf]
        digest_obj["snowball_curve"] = snowball[:max_sb]
        markdown = _render_markdown_digest(digest_obj)
        compact_json = json.dumps(digest_obj, separators=(",", ":"), ensure_ascii=False)

    # Hard ceiling guarantee for tiny budgets
    max_chars = max(32, int(token_budget * 3.5))
    if estimate_tokens(markdown) > token_budget:
        truncated = True
        suffix = "\n...[TRUNCATED_TO_BUDGET]\n"
        keep = max(8, max_chars - len(suffix))
        markdown = markdown[:keep].rstrip() + suffix
        while estimate_tokens(markdown) > token_budget and len(markdown) > 32:
            keep = max(4, keep - 16)
            markdown = markdown[:keep].rstrip() + suffix

    if estimate_tokens(compact_json) > token_budget:
        truncated = True
        digest_obj["turning_point_traces"] = _trim_traces(base_traces, 1, 1, 40)
        digest_obj["snowball_curve"] = snowball[:2]
        digest_obj["failure_frequencies"] = failures[:2]
        digest_obj["keyframe_screenshots"] = []
        compact_json = json.dumps(digest_obj, separators=(",", ":"), ensure_ascii=False)

    est_tokens = estimate_tokens(markdown)
    return {
        "json_digest": digest_obj,
        "markdown": markdown,
        "digest_metrics": {
            "digest_token_budget": int(token_budget),
            "digest_estimated_tokens": est_tokens,
            "truncated": truncated,
            "seed_count": digest_obj["summary_metrics"]["seed_count"],
            "completion_rate": digest_obj["summary_metrics"]["completion_rate"],
            "invariant_violations": digest_obj["summary_metrics"]["invariant_violations"],
            "rollback_desyncs": digest_obj["summary_metrics"]["rollback_desyncs"],
            "crashes": digest_obj["summary_metrics"]["crashes"],
            "softlocks": digest_obj["summary_metrics"]["softlocks"],
        },
    }
