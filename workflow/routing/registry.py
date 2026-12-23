"""Model registry loading, eval-store overlay merging, qualification scoring, and sync helpers."""

from __future__ import annotations

import copy
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from workflow.routing.difficulty import VALID_TASK_TYPES
from workflow.tools.evaluate_runs import evaluate_repo, evaluate_workspace

DEFAULT_EVAL_POLICY: dict[str, Any] = {
    "eval_ttl_days": 30,
    "allow_stale_fallback": True,
    "allow_untested_fallback": True,
    "telemetry_min_runs": 4,
    "telemetry_fail_pass_rate_below": 0.70,
    "telemetry_fail_wrong_assumption_rate_at_least": 0.20,
    "weights": {
        "probe": 0.50,
        "telemetry": 0.35,
        "benchmark": 0.15,
    },
    "min_composite_score_by_task_type": {
        "coordination": 0.70,
        "planning": 0.80,
        "coding": 0.75,
        "debugging": 0.78,
        "review": 0.80,
        "design": 0.75,
    },
}

DEFAULT_ORIGIN_ALIASES: dict[str, str] = {
    "antigravity": "gemini",
    "google": "gemini",
    "codex": "gpt",
    "openai": "gpt",
    "anthropic": "claude",
    "claude-code": "claude",
    "xai": "grok",
}

_CHANNELS = ("probe", "telemetry", "benchmark")


def utc_now_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def _read_json_dict(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def resolve_eval_store_path(
    workflow_root: Path,
    workspace_root: Path | None = None,
    explicit: Path | str | None = None,
) -> Path:
    """Resolve the local runtime eval store overlay path."""
    if explicit is not None and str(explicit).strip():
        return Path(explicit).expanduser().resolve()
    wf_root = workflow_root.resolve()
    try:
        from workflow.knowledge.schema import resolve_kb_dir

        kb_dir = resolve_kb_dir(workspace_root=workspace_root, workflow_root=wf_root)
        return (kb_dir / "model-evals.json").resolve()
    except Exception:
        return (wf_root / ".workflow-kb" / "model-evals.json").resolve()


def _merge_task_eval_channel(
    base_ch: dict[str, Any] | None,
    overlay_ch: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if not isinstance(overlay_ch, dict):
        return copy.deepcopy(base_ch) if isinstance(base_ch, dict) else None
    if not isinstance(base_ch, dict):
        return copy.deepcopy(overlay_ch)
    base_dt = _parse_iso_utc(base_ch.get("updated_at"))
    ov_dt = _parse_iso_utc(overlay_ch.get("updated_at"))
    if ov_dt is None:
        return copy.deepcopy(base_ch)
    if base_dt is None or ov_dt >= base_dt:
        return copy.deepcopy(overlay_ch)
    return copy.deepcopy(base_ch)


def load_merged_registry(
    config: dict[str, Any],
    eval_store_path: Path | str | None = None,
) -> dict[str, Any]:
    """Merge runtime eval-store overlay onto canonical workflow/policies/model-registry.json."""
    base_reg = copy.deepcopy(config.get("model_registry") or {})
    if "models" not in base_reg or not isinstance(base_reg.get("models"), dict):
        base_reg = {"schema_version": 1, "updated_at": utc_now_str(), "models": {}}

    meta = config.get("_meta") or {}
    wf_root_raw = meta.get("workflow_root")
    if eval_store_path is not None:
        store_path = Path(eval_store_path).expanduser().resolve()
    elif wf_root_raw:
        store_path = resolve_eval_store_path(Path(str(wf_root_raw)))
    else:
        store_path = None

    overlay = _read_json_dict(store_path) if store_path is not None else {}
    ov_models = overlay.get("models") if isinstance(overlay.get("models"), dict) else {}

    merged_models: dict[str, dict[str, Any]] = {}
    for mid, entry in (base_reg.get("models") or {}).items():
        if isinstance(entry, dict):
            merged_models[mid] = copy.deepcopy(entry)

    for mid, ov_entry in ov_models.items():
        if not isinstance(ov_entry, dict):
            continue
        if mid not in merged_models:
            # Preserve overlay-only eval entries even if not yet listed in canonical registry
            merged_models[mid] = {
                "model_id": mid,
                "provider": str(ov_entry.get("provider") or "unknown"),
                "capability_tier": str(ov_entry.get("capability_tier") or "balanced"),
                "aliases": list(ov_entry.get("aliases") or []),
                "origin_families": list(ov_entry.get("origin_families") or []),
                "eval_ttl_days": int(ov_entry.get("eval_ttl_days") or DEFAULT_EVAL_POLICY["eval_ttl_days"]),
                "task_evals": copy.deepcopy(ov_entry.get("task_evals") or {}),
                "registry_listed": False,
            }
            continue
        target = merged_models[mid]
        t_evals = target.setdefault("task_evals", {})
        ov_evals = ov_entry.get("task_evals") if isinstance(ov_entry.get("task_evals"), dict) else {}
        for task_type, ch_map in ov_evals.items():
            if not isinstance(ch_map, dict):
                continue
            dst_ch_map = t_evals.setdefault(task_type, {})
            for ch in _CHANNELS:
                merged_ch = _merge_task_eval_channel(dst_ch_map.get(ch), ch_map.get(ch))
                if merged_ch is not None:
                    dst_ch_map[ch] = merged_ch

    base_reg["models"] = merged_models
    if store_path is not None:
        base_reg["_eval_store_path"] = str(store_path)
    return base_reg


def normalize_origin(origin: str, routing_cfg: dict[str, Any] | None = None) -> str:
    """Normalize an initiating agent origin family using routing origin_aliases."""
    raw = str(origin or "").strip().lower()
    if not raw:
        raise ValueError("origin must be a non-empty string")
    aliases = dict(DEFAULT_ORIGIN_ALIASES)
    cfg_aliases = (routing_cfg or {}).get("origin_aliases")
    if isinstance(cfg_aliases, dict):
        for k, v in cfg_aliases.items():
            if isinstance(k, str) and isinstance(v, str):
                aliases[k.strip().lower()] = v.strip().lower()
    return aliases.get(raw, raw)


def resolve_model_alias(
    name: str,
    registry: dict[str, Any],
) -> tuple[str, dict[str, Any] | None]:
    """Resolve a runtime model string to (canonical_model_id, entry_or_None)."""
    raw = str(name or "").strip()
    if not raw:
        return "", None
    needle = raw.lower()
    models = registry.get("models") if isinstance(registry.get("models"), dict) else {}

    # Exact canonical match first (case-insensitive)
    for mid, entry in models.items():
        if str(mid).lower() == needle and isinstance(entry, dict):
            return str(mid), entry

    # Alias match (case-insensitive)
    for mid, entry in models.items():
        if not isinstance(entry, dict):
            continue
        aliases = entry.get("aliases") or []
        if any(isinstance(a, str) and a.strip().lower() == needle for a in aliases):
            return str(mid), entry

    return raw, None


def get_eval_policy(config: dict[str, Any]) -> dict[str, Any]:
    """Merge eval_policy defaults with workflow/policies/model-routing.yaml overrides."""
    routing = config.get("routing") or {}
    raw_ep = routing.get("eval_policy") if isinstance(routing.get("eval_policy"), dict) else {}
    out = copy.deepcopy(DEFAULT_EVAL_POLICY)
    for k, v in raw_ep.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(copy.deepcopy(v))
        else:
            out[k] = copy.deepcopy(v)
    return out


def _telemetry_channel_score(tel: dict[str, Any]) -> float:
    if isinstance(tel.get("score"), (int, float)) and not isinstance(tel.get("score"), bool):
        return max(0.0, min(1.0, float(tel["score"])))
    pass_rate = float(tel.get("pass_rate", 0.0))
    wrong_rate = float(tel.get("wrong_assumption_rate", 0.0))
    scope_rate = float(tel.get("scope_compliance_rate", 1.0))
    # Pass rate dominates; wrong assumptions and scope misses apply clear penalties
    raw = pass_rate - (0.35 * wrong_rate) - (0.15 * max(0.0, 1.0 - scope_rate))
    return round(max(0.0, min(1.0, raw)), 4)


def evaluate_model_qualification(
    model_entry: dict[str, Any] | None,
    task_type: str,
    eval_policy: dict[str, Any],
    *,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Compute qualification status, composite score, staleness, and evidence for (model, task_type)."""
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    min_scores = eval_policy.get("min_composite_score_by_task_type") or {}
    min_req = float(min_scores.get(task_type, 0.75))

    if not isinstance(model_entry, dict) or model_entry.get("registry_listed") is False:
        return {
            "status": "untested",
            "composite_score": None,
            "min_required_score": min_req,
            "evidence_sources": [],
            "freshest_at": None,
            "age_days": None,
            "due_for_reeval": True,
            "reason": "Model has no canonical eval entry in registry.",
        }

    ttl_days = int(model_entry.get("eval_ttl_days") or eval_policy.get("eval_ttl_days", 30))
    task_evals = model_entry.get("task_evals") if isinstance(model_entry.get("task_evals"), dict) else {}
    ch_map = task_evals.get(task_type) if isinstance(task_evals.get(task_type), dict) else {}

    weights = eval_policy.get("weights") or DEFAULT_EVAL_POLICY["weights"]
    weighted_sum = 0.0
    weight_total = 0.0
    sources: list[str] = []
    timestamps: list[datetime] = []

    probe = ch_map.get("probe")
    if isinstance(probe, dict) and isinstance(probe.get("score"), (int, float)) and not isinstance(probe.get("score"), bool):
        p_score = max(0.0, min(1.0, float(probe["score"])))
        w = float(weights.get("probe", 0.50))
        weighted_sum += w * p_score
        weight_total += w
        sources.append("probe")
        dt = _parse_iso_utc(probe.get("updated_at"))
        if dt is not None:
            timestamps.append(dt)

    tel = ch_map.get("telemetry")
    tel_demoted = False
    tel_demote_reason = ""
    if isinstance(tel, dict) and isinstance(tel.get("runs"), int) and not isinstance(tel.get("runs"), bool) and tel["runs"] > 0:
        t_score = _telemetry_channel_score(tel)
        w = float(weights.get("telemetry", 0.35))
        weighted_sum += w * t_score
        weight_total += w
        sources.append("telemetry")
        dt = _parse_iso_utc(tel.get("updated_at"))
        if dt is not None:
            timestamps.append(dt)
        min_runs = int(eval_policy.get("telemetry_min_runs", 4))
        fail_pass = float(eval_policy.get("telemetry_fail_pass_rate_below", 0.70))
        fail_wrong = float(eval_policy.get("telemetry_fail_wrong_assumption_rate_at_least", 0.20))
        if tel["runs"] >= min_runs:
            pr = float(tel.get("pass_rate", 0.0))
            wr = float(tel.get("wrong_assumption_rate", 0.0))
            if pr < fail_pass:
                tel_demoted = True
                tel_demote_reason = f"telemetry demotion: pass_rate={pr:.2f} < {fail_pass:.2f} over {tel['runs']} runs"
            elif wr >= fail_wrong:
                tel_demoted = True
                tel_demote_reason = f"telemetry demotion: wrong_assumption_rate={wr:.2f} >= {fail_wrong:.2f} over {tel['runs']} runs"

    bench = ch_map.get("benchmark")
    if isinstance(bench, dict) and isinstance(bench.get("score"), (int, float)) and not isinstance(bench.get("score"), bool):
        b_score = max(0.0, min(1.0, float(bench["score"])))
        w = float(weights.get("benchmark", 0.15))
        weighted_sum += w * b_score
        weight_total += w
        sources.append("benchmark")
        dt = _parse_iso_utc(bench.get("updated_at"))
        if dt is not None:
            timestamps.append(dt)

    if not sources or weight_total <= 0.0:
        return {
            "status": "untested",
            "composite_score": None,
            "min_required_score": min_req,
            "evidence_sources": [],
            "freshest_at": None,
            "age_days": None,
            "due_for_reeval": True,
            "reason": f"No eval evidence recorded for task_type={task_type!r}.",
        }

    composite = round(weighted_sum / weight_total, 4)
    freshest_dt = max(timestamps) if timestamps else None
    freshest_at = freshest_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if freshest_dt is not None else None
    age_days = round((now - freshest_dt).total_seconds() / 86400.0, 2) if freshest_dt is not None else None
    is_stale = age_days is None or age_days > ttl_days

    if tel_demoted:
        status = "unqualified"
        reason = tel_demote_reason
    elif composite < min_req:
        status = "unqualified"
        reason = f"composite_score={composite:.4f} < min_required={min_req:.2f}"
    elif is_stale:
        status = "stale"
        reason = f"evidence age {age_days}d exceeds ttl={ttl_days}d (composite={composite:.4f})"
    else:
        status = "qualified"
        reason = f"composite_score={composite:.4f} >= min_required={min_req:.2f} via {','.join(sources)}"

    return {
        "status": status,
        "composite_score": composite,
        "min_required_score": min_req,
        "evidence_sources": sources,
        "freshest_at": freshest_at,
        "age_days": age_days,
        "due_for_reeval": bool(is_stale or status in ("untested", "unqualified")),
        "reason": reason,
    }


def _update_eval_file(
    target_path: Path,
    updates: dict[str, dict[str, dict[str, dict[str, Any]]]],
    *,
    is_canonical_registry: bool = False,
) -> Path:
    doc = _read_json_dict(target_path)
    if not doc:
        doc = {
            "schema_version": 1,
            "updated_at": utc_now_str(),
            "models": {},
        }
    models = doc.setdefault("models", {})
    if not isinstance(models, dict):
        models = {}
        doc["models"] = models

    for model_id, task_map in updates.items():
        if model_id not in models or not isinstance(models[model_id], dict):
            if is_canonical_registry:
                models[model_id] = {
                    "model_id": model_id,
                    "provider": "unknown",
                    "capability_tier": "balanced",
                    "aliases": [],
                    "origin_families": [],
                    "eval_ttl_days": int(DEFAULT_EVAL_POLICY["eval_ttl_days"]),
                    "task_evals": {},
                }
            else:
                models[model_id] = {"model_id": model_id, "task_evals": {}}
        t_evals = models[model_id].setdefault("task_evals", {})
        for task_type, ch_map in task_map.items():
            dst = t_evals.setdefault(task_type, {})
            for ch, payload in ch_map.items():
                dst[ch] = copy.deepcopy(payload)

    doc["updated_at"] = utc_now_str()
    return _atomic_write_json(target_path, doc)


def record_channel_updates(
    updates: dict[str, dict[str, dict[str, dict[str, Any]]]],
    config: dict[str, Any],
    *,
    eval_store_path: Path | str | None = None,
    update_registry: bool = False,
) -> list[str]:
    """Persist eval channel updates to runtime eval store and optionally canonical registry."""
    meta = config.get("_meta") or {}
    wf_root = Path(str(meta.get("workflow_root") or Path(__file__).resolve().parents[2]))
    written: list[str] = []
    if update_registry:
        reg_path = wf_root / "workflow" / "policies" / "model-registry.json"
        _update_eval_file(reg_path, updates, is_canonical_registry=True)
        written.append(str(reg_path))
    else:
        store_path = resolve_eval_store_path(wf_root, explicit=eval_store_path)
        _update_eval_file(store_path, updates, is_canonical_registry=False)
        written.append(str(store_path))
    return written


def import_benchmark_snapshot(
    snapshot: Path | str | dict[str, Any],
    config: dict[str, Any],
    *,
    eval_store_path: Path | str | None = None,
    update_registry: bool = False,
) -> dict[str, Any]:
    """Validate and import external benchmark scores into the eval store or canonical registry."""
    if isinstance(snapshot, (Path, str)):
        raw = json.loads(Path(snapshot).read_text(encoding="utf-8"))
    elif isinstance(snapshot, dict):
        raw = snapshot
    else:
        raise ValueError("snapshot must be a file path or JSON object dict")
    if not isinstance(raw, dict):
        raise ValueError("benchmark snapshot must be a JSON object")

    default_source = str(raw.get("source") or "external_benchmark").strip() or "external_benchmark"
    default_updated = str(raw.get("updated_at") or utc_now_str()).strip()
    if _parse_iso_utc(default_updated) is None:
        raise ValueError(f"Invalid updated_at ISO-8601 UTC timestamp: {default_updated!r}")

    entries = raw.get("models")
    if not isinstance(entries, dict):
        raise ValueError("benchmark snapshot must contain a 'models' object mapping model_id -> {task_type: score}")

    merged_reg = load_merged_registry(config, eval_store_path=eval_store_path)
    updates: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    imported_count = 0

    for raw_model, task_scores in entries.items():
        if not isinstance(task_scores, dict):
            raise ValueError(f"Model {raw_model!r} benchmark entry must be an object")
        canonical_id, _ = resolve_model_alias(str(raw_model), merged_reg)
        for tt, val in task_scores.items():
            if tt not in VALID_TASK_TYPES:
                raise ValueError(f"Invalid task_type {tt!r} for model {raw_model!r}")
            if isinstance(val, dict):
                score = val.get("score")
                src = str(val.get("source") or default_source)
                upd = str(val.get("updated_at") or default_updated)
            else:
                score = val
                src = default_source
                upd = default_updated
            if isinstance(score, bool) or not isinstance(score, (int, float)) or score < 0.0 or score > 1.0:
                raise ValueError(f"Benchmark score for {raw_model!r}:{tt} must be a number in [0.0, 1.0], got {score!r}")
            if _parse_iso_utc(upd) is None:
                raise ValueError(f"Invalid updated_at for {raw_model!r}:{tt}: {upd!r}")
            updates.setdefault(canonical_id, {}).setdefault(tt, {})["benchmark"] = {
                "score": round(float(score), 4),
                "source": src,
                "updated_at": upd,
            }
            imported_count += 1

    written = record_channel_updates(
        updates,
        config,
        eval_store_path=eval_store_path,
        update_registry=update_registry,
    )
    return {
        "ok": True,
        "imported_entries": imported_count,
        "models_updated": sorted(updates.keys()),
        "written_paths": written,
    }


def sync_telemetry_to_eval_store(
    repo_root: Path,
    *,
    config: dict[str, Any] | None = None,
    workspace_root: Path | None = None,
    eval_store_path: Path | str | None = None,
    update_registry: bool = False,
) -> dict[str, Any]:
    """Aggregate V2 telemetry by (model, task_type) and persist into the telemetry eval channel."""
    from workflow.config_loader import load_project_config

    cfg = config or load_project_config(repo_root)
    meta = cfg.get("_meta") or {}
    wf_root = Path(str(meta.get("workflow_root") or Path(__file__).resolve().parents[2]))

    if workspace_root is not None:
        report = evaluate_workspace(Path(workspace_root), workflow_root=wf_root)
    else:
        report = evaluate_repo(repo_root, config=cfg)

    by_model_task = report.get("by_model_task") or {}
    merged_reg = load_merged_registry(cfg, eval_store_path=eval_store_path)
    updates: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    synced_count = 0

    for _, stats in by_model_task.items():
        if not isinstance(stats, dict):
            continue
        raw_mid = str(stats.get("model_id") or "").strip()
        tt = str(stats.get("task_type") or "").strip()
        if not raw_mid or tt not in VALID_TASK_TYPES:
            continue
        canonical_id, _ = resolve_model_alias(raw_mid, merged_reg)
        tel_entry = {
            "runs": int(stats.get("runs", 0)),
            "pass_rate": float(stats.get("pass_rate", 0.0)),
            "scope_compliance_rate": float(stats.get("scope_compliance_rate", 1.0)),
            "wrong_assumption_rate": float(stats.get("wrong_assumption_rate", 0.0)),
            "updated_at": str(stats.get("last_run_at") or utc_now_str()),
        }
        tel_entry["score"] = _telemetry_channel_score(tel_entry)
        updates.setdefault(canonical_id, {}).setdefault(tt, {})["telemetry"] = tel_entry
        synced_count += 1

    written: list[str] = []
    local_offload_tripped = False
    if updates:
        written = record_channel_updates(
            updates,
            cfg,
            eval_store_path=eval_store_path,
            update_registry=update_registry,
        )
        # Trip local_offload circuit breaker if any local model degrades in real telemetry.
        from workflow.routing.local_offload import get_local_offload_policy, record_local_failure

        lo_policy = get_local_offload_policy(cfg)
        cb = lo_policy.get("circuit_breaker") or {}
        min_runs = int(cb.get("min_telemetry_runs", 4))
        fail_pass = float(cb.get("telemetry_fail_pass_rate_below", 0.70))
        fail_wrong = float(cb.get("telemetry_fail_wrong_assumption_rate_at_least", 0.20))
        reg_models = merged_reg.get("models") or {}
        for mid, task_map in updates.items():
            entry = reg_models.get(mid)
            is_local = (isinstance(entry, dict) and str(entry.get("provider") or "").lower() == "local") or (":" in mid)
            if not is_local:
                continue
            for tt, ch_map in task_map.items():
                tel = ch_map.get("telemetry")
                if not isinstance(tel, dict):
                    continue
                runs = int(tel.get("runs", 0))
                pr = float(tel.get("pass_rate", 1.0))
                wr = float(tel.get("wrong_assumption_rate", 0.0))
                if runs >= min_runs and (pr < fail_pass or wr >= fail_wrong):
                    trip_res = record_local_failure(
                        cfg,
                        model_id=mid,
                        reason=f"task={tt} pass_rate={pr:.2f} wrong_assumption_rate={wr:.2f} over {runs} runs",
                        kind="telemetry_degradation",
                        eval_store_path=eval_store_path,
                    )
                    if trip_res.get("tripped"):
                        local_offload_tripped = True

    return {
        "ok": True,
        "total_runs_scanned": int(report.get("total_runs", 0)),
        "synced_model_task_entries": synced_count,
        "models_updated": sorted(updates.keys()),
        "local_offload_tripped": local_offload_tripped,
        "written_paths": written,
    }


def get_qualification_status(
    config: dict[str, Any],
    *,
    origin: str | None = None,
    task_type: str | None = None,
    eval_store_path: Path | str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Return full model qualification matrix and models due for periodic re-evaluation."""
    routing = config.get("routing") or {}
    reg = load_merged_registry(config, eval_store_path=eval_store_path)
    eval_policy = get_eval_policy(config)
    models = reg.get("models") or {}

    norm_origin = normalize_origin(origin, routing) if isinstance(origin, str) and origin.strip() else None
    filter_tt = task_type.strip().lower() if isinstance(task_type, str) and task_type.strip() else None
    if filter_tt is not None and filter_tt not in VALID_TASK_TYPES:
        raise ValueError(f"Invalid task_type {task_type!r}; expected one of {sorted(VALID_TASK_TYPES)}")

    target_types = (filter_tt,) if filter_tt is not None else tuple(sorted(VALID_TASK_TYPES))
    pool_ids: set[str] | None = None
    if norm_origin is not None:
        origin_pools = routing.get("origin_pools") if isinstance(routing.get("origin_pools"), dict) else {}
        pool_ids = set(str(x) for x in (origin_pools.get(norm_origin) or []))
        for mid, entry in models.items():
            if isinstance(entry, dict) and norm_origin in (entry.get("origin_families") or []):
                pool_ids.add(mid)

    matrix: dict[str, dict[str, Any]] = {}
    due_for_reeval: list[dict[str, Any]] = []
    for mid in sorted(models.keys()):
        if pool_ids is not None and mid not in pool_ids:
            continue
        entry = models[mid]
        if not isinstance(entry, dict):
            continue
        task_results: dict[str, Any] = {}
        for tt in target_types:
            q = evaluate_model_qualification(entry, tt, eval_policy, now_utc=now_utc)
            task_results[tt] = q
            if q["due_for_reeval"]:
                due_for_reeval.append(
                    {
                        "model_id": mid,
                        "task_type": tt,
                        "status": q["status"],
                        "age_days": q["age_days"],
                        "reason": q["reason"],
                    }
                )
        matrix[mid] = {
            "provider": entry.get("provider"),
            "capability_tier": entry.get("capability_tier"),
            "aliases": entry.get("aliases") or [],
            "origin_families": entry.get("origin_families") or [],
            "tasks": task_results,
        }

    return {
        "ok": True,
        "origin": norm_origin,
        "task_type": filter_tt,
        "eval_store_path": reg.get("_eval_store_path"),
        "eval_ttl_days": int(eval_policy.get("eval_ttl_days", 30)),
        "model_count": len(matrix),
        "due_for_reeval_count": len(due_for_reeval),
        "due_for_reeval": due_for_reeval,
        "models": matrix,
    }
