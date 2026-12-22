"""Fail-open Ollama local model discovery and sticky failure-mode circuit breaker."""

from __future__ import annotations

import copy
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

from workflow.routing.registry import (
    _atomic_write_json,
    _read_json_dict,
    evaluate_model_qualification,
    get_eval_policy,
    load_merged_registry,
    resolve_eval_store_path,
    resolve_model_alias,
    utc_now_str,
)

DEFAULT_LOCAL_OFFLOAD: dict[str, Any] = {
    "enabled": True,
    "ollama_base_url": "http://127.0.0.1:11434",
    "discovery_timeout_seconds": 1.0,
    "max_difficulty": "low",
    "allowed_task_types": ["coordination", "coding", "design"],
    "prefer_when_qualified": True,
    "circuit_breaker": {
        "consecutive_failures_trip": 2,
        "min_telemetry_runs": 4,
        "telemetry_fail_pass_rate_below": 0.70,
        "telemetry_fail_wrong_assumption_rate_at_least": 0.20,
    },
}

_DIFFICULTY_ORDER: tuple[str, ...] = ("trivial", "low", "medium", "high", "critical")
_FALSE_ENV_VALUES = frozenset({"false", "0", "no", "off"})
_TRUE_ENV_VALUES = frozenset({"true", "1", "yes", "on"})
_EMBEDDING_MARKERS = ("embed", "bge-", "e5-")
_MAX_FAILURE_HISTORY = 20

VALID_FAILURE_KINDS = frozenset(
    {
        "runtime_error",
        "timeout",
        "oom",
        "invalid_output",
        "unreachable",
        "telemetry_degradation",
        "probe_regression",
    }
)
IMMEDIATE_TRIP_KINDS = frozenset({"oom", "telemetry_degradation", "probe_regression"})


def get_local_offload_policy(config: dict[str, Any]) -> dict[str, Any]:
    """Merge default local_offload policy with workflow/policies/model-routing.yaml."""
    routing = config.get("routing") or {}
    raw = routing.get("local_offload") if isinstance(routing.get("local_offload"), dict) else {}
    out = copy.deepcopy(DEFAULT_LOCAL_OFFLOAD)
    for k, v in raw.items():
        if k == "circuit_breaker" and isinstance(v, dict):
            out["circuit_breaker"].update(copy.deepcopy(v))
        else:
            out[k] = copy.deepcopy(v)
    return out


def _store_path_for(config: dict[str, Any], eval_store_path: Path | str | None = None) -> Path:
    meta = config.get("_meta") or {}
    wf_root = Path(str(meta.get("workflow_root") or Path(__file__).resolve().parents[2]))
    return resolve_eval_store_path(wf_root, explicit=eval_store_path)


def _default_state() -> dict[str, Any]:
    return {
        "enabled": True,
        "tripped": False,
        "consecutive_failures": 0,
        "trip_reason": None,
        "tripped_at": None,
        "last_failure_at": None,
        "last_reset_at": None,
        "last_reset_reason": None,
        "failure_history": [],
    }


def _is_embedding_model(name: str) -> bool:
    low = str(name or "").strip().lower()
    return any(marker in low for marker in _EMBEDDING_MARKERS)


def discover_ollama_models(
    base_url: str = "http://127.0.0.1:11434",
    *,
    timeout: float = 1.0,
) -> dict[str, Any]:
    """Query Ollama /api/tags (fail-open) and skip embedding-only models."""
    clean_base = str(base_url or "http://127.0.0.1:11434").rstrip("/")
    url = f"{clean_base}/api/tags"
    req = urllib.request.Request(url=url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=max(0.2, float(timeout))) as resp:
            raw = resp.read().decode("utf-8")
            parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object from Ollama /api/tags")
        entries = parsed.get("models")
        if not isinstance(entries, list):
            raise ValueError("Ollama /api/tags missing 'models' list")
        chat_models: list[str] = []
        skipped_embed: list[str] = []
        for item in entries:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "").strip()
            if not name:
                continue
            if _is_embedding_model(name):
                skipped_embed.append(name)
            else:
                chat_models.append(name)
        return {
            "reachable": True,
            "base_url": clean_base,
            "models": chat_models,
            "embedding_models_skipped": skipped_embed,
            "error": None,
        }
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "reachable": False,
            "base_url": clean_base,
            "models": [],
            "embedding_models_skipped": [],
            "error": str(exc),
        }


def load_local_offload_state(
    config: dict[str, Any],
    eval_store_path: Path | str | None = None,
) -> dict[str, Any]:
    """Load persisted local_offload circuit-breaker state from the runtime eval store."""
    store = _store_path_for(config, eval_store_path)
    doc = _read_json_dict(store)
    raw = doc.get("local_offload_state")
    state = _default_state()
    if isinstance(raw, dict):
        for k in state:
            if k in raw:
                state[k] = copy.deepcopy(raw[k])
    if not isinstance(state.get("failure_history"), list):
        state["failure_history"] = []
    return state


def _save_local_offload_state(
    config: dict[str, Any],
    state: dict[str, Any],
    eval_store_path: Path | str | None = None,
) -> Path:
    store = _store_path_for(config, eval_store_path)
    doc = _read_json_dict(store)
    if not doc:
        doc = {"schema_version": 1, "updated_at": utc_now_str(), "models": {}}
    doc["local_offload_state"] = copy.deepcopy(state)
    doc["updated_at"] = utc_now_str()
    return _atomic_write_json(store, doc)


def effective_local_offload_status(
    config: dict[str, Any],
    *,
    eval_store_path: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Evaluate fail-safe AND across env override, policy.enabled, and sticky circuit breaker."""
    policy = get_local_offload_policy(config)
    state = load_local_offload_state(config, eval_store_path=eval_store_path)
    env_map = env if env is not None else os.environ
    env_raw = str(env_map.get("AGENT_WORKFLOW_LOCAL_OFFLOAD_ENABLED", "") or "").strip().lower()
    env_enabled = True
    env_override: bool | None = None
    if env_raw in _FALSE_ENV_VALUES:
        env_enabled = False
        env_override = False
    elif env_raw in _TRUE_ENV_VALUES:
        env_override = True

    policy_enabled = bool(policy.get("enabled", True))
    state_enabled = bool(state.get("enabled", True)) and not bool(state.get("tripped", False))
    effective = env_enabled and policy_enabled and state_enabled

    disabled_reason: str | None = None
    if not env_enabled:
        disabled_reason = "AGENT_WORKFLOW_LOCAL_OFFLOAD_ENABLED is set to false"
    elif not policy_enabled:
        disabled_reason = "model-routing.yaml local_offload.enabled is false"
    elif not state_enabled:
        disabled_reason = str(state.get("trip_reason") or "local_offload circuit breaker tripped")

    return {
        "effective_enabled": effective,
        "env_override": env_override,
        "policy_enabled": policy_enabled,
        "state_enabled": state_enabled,
        "tripped": bool(state.get("tripped", False)),
        "trip_reason": state.get("trip_reason"),
        "tripped_at": state.get("tripped_at"),
        "consecutive_failures": int(state.get("consecutive_failures", 0)),
        "disabled_reason": disabled_reason,
        "eval_store_path": str(_store_path_for(config, eval_store_path)),
    }


def record_local_failure(
    config: dict[str, Any],
    *,
    model_id: str,
    reason: str,
    kind: str = "runtime_error",
    eval_store_path: Path | str | None = None,
    immediate_trip: bool = False,
) -> dict[str, Any]:
    """Record a local-model failure and flip enabled=False automatically when thresholds hit."""
    norm_kind = str(kind or "runtime_error").strip().lower()
    if norm_kind not in VALID_FAILURE_KINDS:
        raise ValueError(f"Invalid failure kind {kind!r}; expected one of {sorted(VALID_FAILURE_KINDS)}")

    policy = get_local_offload_policy(config)
    cb = policy.get("circuit_breaker") or {}
    trip_after = max(1, int(cb.get("consecutive_failures_trip", 2)))
    state = load_local_offload_state(config, eval_store_path=eval_store_path)

    now_str = utc_now_str()
    state["consecutive_failures"] = int(state.get("consecutive_failures", 0)) + 1
    state["last_failure_at"] = now_str
    entry = {
        "at": now_str,
        "model_id": str(model_id or "local").strip() or "local",
        "kind": norm_kind,
        "reason": str(reason or "").strip() or norm_kind,
    }
    history = list(state.get("failure_history") or [])
    history.append(entry)
    state["failure_history"] = history[-_MAX_FAILURE_HISTORY:]

    should_trip = (
        bool(immediate_trip)
        or norm_kind in IMMEDIATE_TRIP_KINDS
        or state["consecutive_failures"] >= trip_after
    )
    newly_tripped = False
    if should_trip and not bool(state.get("tripped", False)):
        newly_tripped = True
        state["enabled"] = False
        state["tripped"] = True
        state["tripped_at"] = now_str
        state["trip_reason"] = f"{norm_kind} ({entry['model_id']}): {entry['reason']}"

    store_path = _save_local_offload_state(config, state, eval_store_path=eval_store_path)
    return {
        "ok": True,
        "newly_tripped": newly_tripped,
        "tripped": bool(state["tripped"]),
        "enabled": bool(state["enabled"]),
        "consecutive_failures": int(state["consecutive_failures"]),
        "trip_reason": state["trip_reason"],
        "recorded": entry,
        "eval_store_path": str(store_path),
    }


def record_local_success(
    config: dict[str, Any],
    *,
    model_id: str,
    eval_store_path: Path | str | None = None,
) -> dict[str, Any]:
    """Reset consecutive failure counter on success without clearing a sticky trip."""
    del model_id
    state = load_local_offload_state(config, eval_store_path=eval_store_path)
    if int(state.get("consecutive_failures", 0)) == 0:
        return {"ok": True, "updated": False, "state": state}
    state["consecutive_failures"] = 0
    _save_local_offload_state(config, state, eval_store_path=eval_store_path)
    return {"ok": True, "updated": True, "state": state}


def reset_local_offload(
    config: dict[str, Any],
    *,
    eval_store_path: Path | str | None = None,
    reason: str = "manual_reset",
) -> dict[str, Any]:
    """Explicitly re-enable local_offload after inspecting and fixing a circuit-breaker trip."""
    state = load_local_offload_state(config, eval_store_path=eval_store_path)
    state["enabled"] = True
    state["tripped"] = False
    state["consecutive_failures"] = 0
    state["trip_reason"] = None
    state["tripped_at"] = None
    state["last_reset_at"] = utc_now_str()
    state["last_reset_reason"] = str(reason or "manual_reset").strip() or "manual_reset"
    store_path = _save_local_offload_state(config, state, eval_store_path=eval_store_path)
    return {
        "ok": True,
        "enabled": True,
        "tripped": False,
        "consecutive_failures": 0,
        "last_reset_at": state["last_reset_at"],
        "last_reset_reason": state["last_reset_reason"],
        "eval_store_path": str(store_path),
    }


def is_task_eligible_for_local_offload(
    difficulty: str,
    task_type: str,
    policy: dict[str, Any],
) -> bool:
    """Return True iff task difficulty <= max_difficulty and task_type is in allowed_task_types."""
    max_diff = str(policy.get("max_difficulty") or "low").strip().lower()
    cur_diff = str(difficulty or "").strip().lower()
    if cur_diff not in _DIFFICULTY_ORDER or max_diff not in _DIFFICULTY_ORDER:
        return False
    if _DIFFICULTY_ORDER.index(cur_diff) > _DIFFICULTY_ORDER.index(max_diff):
        return False
    allowed = {str(t).strip().lower() for t in (policy.get("allowed_task_types") or [])}
    return str(task_type or "").strip().lower() in allowed


def inspect_local_offload(
    config: dict[str, Any],
    *,
    eval_store_path: Path | str | None = None,
    discover_fn: Callable[[], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return policy, circuit-breaker status, live Ollama discovery, and task qualifications."""
    policy = get_local_offload_policy(config)
    status = effective_local_offload_status(config, eval_store_path=eval_store_path)
    state = load_local_offload_state(config, eval_store_path=eval_store_path)
    disc = (
        discover_fn()
        if discover_fn is not None
        else discover_ollama_models(
            str(policy.get("ollama_base_url") or "http://127.0.0.1:11434"),
            timeout=float(policy.get("discovery_timeout_seconds", 1.0)),
        )
    )
    reg = load_merged_registry(config, eval_store_path=eval_store_path)
    eval_policy = get_eval_policy(config)
    allowed_types = [str(t) for t in (policy.get("allowed_task_types") or [])]

    discovered_details: list[dict[str, Any]] = []
    for m_name in disc.get("models") or []:
        canon, entry = resolve_model_alias(m_name, reg)
        quals = {
            tt: evaluate_model_qualification(entry, tt, eval_policy)
            for tt in allowed_types
        }
        discovered_details.append(
            {
                "runtime_name": m_name,
                "model_id": canon,
                "capability_tier": entry.get("capability_tier") if isinstance(entry, dict) else None,
                "allowed_task_qualifications": {
                    tt: {"status": q["status"], "score": q["composite_score"]}
                    for tt, q in quals.items()
                },
            }
        )

    return {
        "ok": True,
        "policy": policy,
        "status": status,
        "failure_history": state.get("failure_history") or [],
        "discovery": disc,
        "discovered_models": discovered_details,
    }
