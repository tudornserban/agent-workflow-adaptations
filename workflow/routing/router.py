"""Origin-scoped, difficulty-aware, eval-qualified model selection."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from workflow.orchestrator.state_machine import DEFAULT_TIER_ORDER, compute_recommended_tier
from workflow.routing.difficulty import infer_task_type, judge_task_difficulty
from workflow.routing.local_offload import (
    discover_ollama_models,
    effective_local_offload_status,
    get_local_offload_policy,
    is_task_eligible_for_local_offload,
    record_local_failure,
    record_local_success,
)
from workflow.routing.registry import (
    evaluate_model_qualification,
    get_eval_policy,
    load_merged_registry,
    normalize_origin,
    resolve_model_alias,
)


def _model_cost_key(model_id: str, tier: str, pricing: dict[str, Any]) -> float:
    models = pricing.get("models") if isinstance(pricing.get("models"), dict) else {}
    tiers = pricing.get("tiers") if isinstance(pricing.get("tiers"), dict) else {}
    p = models.get(model_id) or tiers.get(tier) or models.get("default") or {}
    in_p = float(p.get("input_per_1m_usd", 3.0))
    out_p = float(p.get("output_per_1m_usd", 15.0))
    # Weight output slightly higher as typical coding/planning token blend
    return round(in_p + (2.0 * out_p), 6)


def _evidence_strength(sources: list[str]) -> int:
    # Prefer probe + telemetry > probe > telemetry > benchmark-only > none
    score = 0
    if "probe" in sources:
        score += 3
    if "telemetry" in sources:
        score += 2
    if "benchmark" in sources:
        score += 1
    return score


def select_model(
    *,
    origin: str,
    role: str,
    objective: str,
    config: dict[str, Any],
    available_models: list[str] | None = None,
    excluded_models: list[str] | None = None,
    task_type: str | None = None,
    difficulty: str | None = None,
    state: str = "",
    files_count: int = 0,
    module_count: int = 0,
    cross_cutting: bool = False,
    high_confirmation_zone: bool = False,
    acceptance_criteria_count: int = 0,
    review_fail_count: int = 0,
    debug_retry_count: int = 0,
    wrong_assumptions_total: int = 0,
    allow_unqualified_fallback: bool = False,
    allow_local_offload: bool = True,
    local_discovery_fn: Callable[[], dict[str, Any]] | None = None,
    eval_store_path: Path | str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Judge task difficulty, resolve origin pool, filter by eval qualification, and select the best model."""
    routing = config.get("routing") or {}
    pricing = config.get("pricing") or {}
    tier_order = list(routing.get("tier_order") or DEFAULT_TIER_ORDER)
    eval_policy = get_eval_policy(config)
    registry = load_merged_registry(config, eval_store_path=eval_store_path)
    reg_models = registry.get("models") if isinstance(registry.get("models"), dict) else {}

    norm_origin = normalize_origin(origin, routing)
    resolved_task_type = infer_task_type(role, state=state, explicit_task_type=task_type, config=config)
    diff_result = judge_task_difficulty(
        role=role,
        objective=objective,
        explicit_difficulty=difficulty,
        files_count=files_count,
        module_count=module_count,
        cross_cutting=cross_cutting,
        high_confirmation_zone=high_confirmation_zone,
        acceptance_criteria_count=acceptance_criteria_count,
        review_fail_count=review_fail_count,
        debug_retry_count=debug_retry_count,
        wrong_assumptions_total=wrong_assumptions_total,
        config=config,
    )
    state_doc = {
        "review_fail_count": int(review_fail_count or 0),
        "debug_retry_count": int(debug_retry_count or 0),
        "wrong_assumptions_total": int(wrong_assumptions_total or 0),
        "high_confirmation_zone": bool(high_confirmation_zone),
    }
    recommended_tier = compute_recommended_tier(role, diff_result["difficulty"], state_doc, config)
    req_idx = tier_order.index(recommended_tier) if recommended_tier in tier_order else 2

    # Build origin candidate list preserving the runtime string reported by the initiating agent
    raw_pool: list[str]
    pool_source: str
    if available_models is not None and len(available_models) > 0:
        raw_pool = [str(m).strip() for m in available_models if isinstance(m, str) and str(m).strip()]
        pool_source = "caller_available_models"
    else:
        origin_pools = routing.get("origin_pools") if isinstance(routing.get("origin_pools"), dict) else {}
        if isinstance(origin_pools.get(norm_origin), list) and origin_pools[norm_origin]:
            raw_pool = [str(m).strip() for m in origin_pools[norm_origin] if str(m).strip()]
            pool_source = f"origin_pools.{norm_origin}"
        else:
            raw_pool = sorted(
                mid
                for mid, entry in reg_models.items()
                if isinstance(entry, dict) and norm_origin in (entry.get("origin_families") or [])
            )
            pool_source = "registry.origin_families"

    excluded_canonical: set[str] = set()
    excluded_raw_lower: set[str] = set()
    for ex in excluded_models or []:
        if isinstance(ex, str) and ex.strip():
            excluded_raw_lower.add(ex.strip().lower())
            canon, _ = resolve_model_alias(ex, registry)
            excluded_canonical.add(canon.lower())

    allow_stale = bool(eval_policy.get("allow_stale_fallback", True))
    allow_untested = bool(eval_policy.get("allow_untested_fallback", True))

    candidates: list[dict[str, Any]] = []
    seen_canonical: set[str] = set()
    warnings: list[str] = []

    local_policy = get_local_offload_policy(config)
    local_eligible_task = is_task_eligible_for_local_offload(
        diff_result["difficulty"],
        resolved_task_type,
        local_policy,
    )
    local_meta: dict[str, Any] = {
        "enabled": False,
        "tripped": False,
        "eligible_task": local_eligible_task,
        "used_local": False,
        "discovered_models": [],
    }
    discovered_local_names: list[str] = []
    if allow_local_offload and norm_origin != "local":
        lo_status = effective_local_offload_status(config, eval_store_path=eval_store_path)
        local_meta["enabled"] = bool(lo_status["effective_enabled"])
        local_meta["tripped"] = bool(lo_status["tripped"])
        if lo_status["tripped"]:
            warnings.append(
                f"local_offload is disabled (circuit breaker tripped: {lo_status['trip_reason']}). "
                "Inspect and run `workflow/cli.py route local-reset` to re-enable."
            )
        elif lo_status["effective_enabled"] and local_eligible_task:
            disc = (
                local_discovery_fn()
                if local_discovery_fn is not None
                else discover_ollama_models(
                    str(local_policy.get("ollama_base_url") or "http://127.0.0.1:11434"),
                    timeout=float(local_policy.get("discovery_timeout_seconds", 1.0)),
                )
            )
            if disc.get("reachable"):
                record_local_success(config, model_id="ollama", eval_store_path=eval_store_path)
                discovered_local_names = [str(m).strip() for m in (disc.get("models") or []) if str(m).strip()]
                local_meta["discovered_models"] = list(discovered_local_names)
            else:
                fail_res = record_local_failure(
                    config,
                    model_id="ollama",
                    reason=str(disc.get("error") or "Ollama unreachable"),
                    kind="unreachable",
                    eval_store_path=eval_store_path,
                )
                if fail_res.get("newly_tripped"):
                    local_meta["enabled"] = False
                    local_meta["tripped"] = True
                    warnings.append(
                        f"Ollama unreachable; local_offload circuit breaker tripped to enabled=false ({fail_res['trip_reason']}). Falling back to cloud."
                    )
                else:
                    warnings.append(
                        f"Ollama unreachable ({disc.get('error')}); falling back to cloud "
                        f"(consecutive_failures={fail_res['consecutive_failures']})."
                    )

    pool_entries: list[tuple[str, bool]] = [(name, False) for name in raw_pool]
    for l_name in discovered_local_names:
        pool_entries.append((l_name, True))
    prefer_local = bool(local_policy.get("prefer_when_qualified", True))

    for runtime_name, is_local_offload in pool_entries:
        canonical_id, entry = resolve_model_alias(runtime_name, registry)
        if canonical_id.lower() in seen_canonical:
            continue
        if runtime_name.lower() in excluded_raw_lower or canonical_id.lower() in excluded_canonical:
            continue
        seen_canonical.add(canonical_id.lower())

        model_tier = str(entry.get("capability_tier") or "balanced") if isinstance(entry, dict) else None
        tier_idx = tier_order.index(model_tier) if model_tier in tier_order else -1
        qual = evaluate_model_qualification(entry, resolved_task_type, eval_policy, now_utc=now_utc)
        q_status = qual["status"]
        meets_tier = tier_idx >= req_idx

        bucket: int | None = None
        if q_status == "qualified" and meets_tier:
            bucket = 0
        elif q_status == "stale" and meets_tier and allow_stale and not is_local_offload:
            bucket = 1
        elif q_status == "qualified" and not meets_tier and not is_local_offload:
            bucket = 2
        elif q_status == "stale" and not meets_tier and allow_stale and not is_local_offload:
            bucket = 3
        elif q_status == "untested" and allow_untested and not is_local_offload:
            bucket = 4
        elif q_status == "unqualified" and allow_unqualified_fallback and not is_local_offload:
            bucket = 5

        comp = float(qual["composite_score"]) if isinstance(qual["composite_score"], (int, float)) else -1.0
        cost_key = _model_cost_key(canonical_id, model_tier or "balanced", pricing)
        ev_strength = _evidence_strength(qual["evidence_sources"])

        # Right-sizing inside buckets 0-1: minimize tier overshoot above required tier.
        # Under-tiered buckets 2-3: prefer the closest (highest) tier below required.
        if bucket in (0, 1):
            tier_distance = tier_idx - req_idx
        elif bucket in (2, 3):
            tier_distance = req_idx - tier_idx
        else:
            tier_distance = 99

        # Prefer qualified discovered local offload ahead of cloud when enabled and task-eligible.
        local_priority = 0 if (prefer_local and is_local_offload and bucket == 0) else 1

        sort_key = (
            bucket if bucket is not None else 999,
            local_priority,
            tier_distance,
            -comp,
            -ev_strength,
            cost_key,
            canonical_id.lower(),
        )
        candidates.append(
            {
                "model_id": canonical_id,
                "runtime_name": runtime_name,
                "capability_tier": model_tier,
                "is_local_offload": is_local_offload,
                "meets_required_tier": meets_tier,
                "qualification_status": q_status,
                "composite_score": qual["composite_score"],
                "min_required_score": qual["min_required_score"],
                "evidence_sources": qual["evidence_sources"],
                "freshest_at": qual["freshest_at"],
                "age_days": qual["age_days"],
                "reason": qual["reason"],
                "eligible": bucket is not None,
                "bucket": bucket,
                "illustrative_cost_index": cost_key,
                "_sort_key": sort_key,
            }
        )

    candidates.sort(key=lambda c: c["_sort_key"])
    for c in candidates:
        c.pop("_sort_key", None)

    eligible = [c for c in candidates if c["eligible"]]
    if not eligible:
        if not raw_pool:
            reason = f"No candidate models available for origin={norm_origin!r}."
        elif not candidates:
            reason = f"All candidate models for origin={norm_origin!r} were excluded."
        else:
            reason = (
                f"No eligible qualified model for origin={norm_origin!r}, task_type={resolved_task_type!r} "
                f"(candidates evaluated: {len(candidates)})."
            )
        return {
            "ok": False,
            "error": reason,
            "origin": norm_origin,
            "pool_source": pool_source,
            "role": role,
            "task_type": resolved_task_type,
            "task_difficulty": diff_result["difficulty"],
            "difficulty_source": diff_result["source"],
            "difficulty_breakdown": diff_result,
            "recommended_tier": recommended_tier,
            "selected_model": None,
            "selected_runtime_name": None,
            "selected_tier": None,
            "qualification_status": None,
            "composite_score": None,
            "evidence_sources": [],
            "fallback_chain": [],
            "warnings": warnings,
            "routing_rationale": reason,
            "local_offload": local_meta,
            "candidates": candidates,
        }

    picked = eligible[0]
    local_meta["used_local"] = bool(picked.get("is_local_offload"))
    if picked["qualification_status"] == "stale":
        warnings.append(
            f"Selected model {picked['model_id']!r} has stale eval evidence "
            f"(age={picked['age_days']}d); run `workflow/cli.py route eval` or sync telemetry."
        )
    if picked["qualification_status"] == "untested":
        warnings.append(
            f"Selected model {picked['model_id']!r} is untested for task_type={resolved_task_type!r}; "
            "add it to model-registry.json and run evals."
        )
    if picked["qualification_status"] == "unqualified":
        warnings.append(
            f"Selected model {picked['model_id']!r} is UNQUALIFIED for task_type={resolved_task_type!r} "
            "(selected only because allow_unqualified_fallback=True)."
        )
    if not picked["meets_required_tier"]:
        warnings.append(
            f"Selected model {picked['model_id']!r} (tier={picked['capability_tier']}) is below "
            f"recommended_tier={recommended_tier}."
        )

    fallback_chain = [c["model_id"] for c in eligible[1:]]
    rationale = (
        f"origin={norm_origin} role={role} task_type={resolved_task_type} "
        f"difficulty={diff_result['difficulty']} ({diff_result['source']}, score={diff_result['score']}) "
        f"recommended_tier={recommended_tier} -> selected={picked['model_id']} "
        f"(tier={picked['capability_tier']}, status={picked['qualification_status']}, "
        f"score={picked['composite_score']})"
    )

    return {
        "ok": True,
        "origin": norm_origin,
        "pool_source": pool_source,
        "role": role,
        "task_type": resolved_task_type,
        "task_difficulty": diff_result["difficulty"],
        "difficulty_source": diff_result["source"],
        "difficulty_breakdown": diff_result,
        "recommended_tier": recommended_tier,
        "selected_model": picked["model_id"],
        "selected_runtime_name": picked["runtime_name"],
        "selected_tier": picked["capability_tier"],
        "qualification_status": picked["qualification_status"],
        "composite_score": picked["composite_score"],
        "evidence_sources": picked["evidence_sources"],
        "fallback_chain": fallback_chain,
        "warnings": warnings,
        "routing_rationale": rationale,
        "local_offload": local_meta,
        "candidates": candidates,
    }
