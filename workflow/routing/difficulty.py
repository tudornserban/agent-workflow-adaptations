"""Deterministic multi-signal task difficulty judging and task-type inference."""

from __future__ import annotations

import re
from typing import Any

TASK_TYPES: tuple[str, ...] = (
    "coordination",
    "planning",
    "coding",
    "debugging",
    "review",
    "design",
)
VALID_TASK_TYPES = frozenset(TASK_TYPES)
VALID_DIFFICULTIES = frozenset({"trivial", "low", "medium", "high", "critical"})

DEFAULT_ROLE_TO_TASK_TYPE: dict[str, str] = {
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

DEFAULT_THRESHOLDS: dict[str, int] = {
    "trivial_max": 0,
    "low_max": 2,
    "medium_max": 4,
    "high_max": 6,
}

DEFAULT_WEIGHTS: dict[str, int] = {
    "files_small": 1,
    "files_medium": 2,
    "files_large": 3,
    "modules_multi": 1,
    "modules_many": 2,
    "cross_cutting": 2,
    "high_confirmation_zone": 2,
    "many_acceptance_criteria": 1,
    "review_fail": 1,
    "debug_retry": 1,
    "wrong_assumptions": 1,
    "high_complexity_keyword": 2,
    "medium_complexity_keyword": 1,
    "trivial_keyword": -1,
}

_HIGH_COMPLEXITY_RE = re.compile(
    r"\b(architecture|architectural|concurrency|concurrent|deadlock|race condition|"
    r"security|auth(?:entication|orization)?|crypto(?:graphy)?|rollback|determinism|"
    r"ffi|memory safety|schema migration|migration|cross-cutting|distributed|protocol|"
    r"invariant|redesign)\b",
    re.IGNORECASE,
)
_MEDIUM_COMPLEXITY_RE = re.compile(
    r"\b(refactor|integration|integrate|state machine|fsm|multi-file|adapter|"
    r"pipeline|debug|root cause|regression|performance|optimize|review|audit|spec)\b",
    re.IGNORECASE,
)
_TRIVIAL_RE = re.compile(
    r"\b(typo|whitespace|formatting|format|comment|rename|readme|bump version|changelog)\b",
    re.IGNORECASE,
)


def infer_task_type(
    role: str,
    *,
    state: str = "",
    explicit_task_type: str | None = None,
    config: dict[str, Any] | None = None,
) -> str:
    """Resolve canonical task_type from explicit override, FSM state, or role mapping."""
    if isinstance(explicit_task_type, str) and explicit_task_type.strip():
        tt = explicit_task_type.strip().lower()
        if tt not in VALID_TASK_TYPES:
            raise ValueError(f"Invalid task_type {explicit_task_type!r}; expected one of {TASK_TYPES}")
        return tt
    if str(state or "").strip().upper() == "DEBUGGING":
        return "debugging"
    routing = (config or {}).get("routing") or {}
    role_map = routing.get("role_to_task_type")
    if isinstance(role_map, dict):
        mapped = role_map.get(str(role or "").strip())
        if isinstance(mapped, str) and mapped in VALID_TASK_TYPES:
            return mapped
    return DEFAULT_ROLE_TO_TASK_TYPE.get(str(role or "").strip(), "coding")


def judge_task_difficulty(
    *,
    role: str,
    objective: str,
    explicit_difficulty: str | None = None,
    files_count: int = 0,
    module_count: int = 0,
    cross_cutting: bool = False,
    high_confirmation_zone: bool = False,
    acceptance_criteria_count: int = 0,
    review_fail_count: int = 0,
    debug_retry_count: int = 0,
    wrong_assumptions_total: int = 0,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically score task difficulty from structural, risk, and lexical signals."""
    routing = (config or {}).get("routing") or {}
    ds_cfg = routing.get("difficulty_scoring") if isinstance(routing.get("difficulty_scoring"), dict) else {}
    thresholds = dict(DEFAULT_THRESHOLDS)
    if isinstance(ds_cfg.get("thresholds"), dict):
        for k, v in ds_cfg["thresholds"].items():
            if isinstance(v, int) and not isinstance(v, bool):
                thresholds[k] = v
    weights = dict(DEFAULT_WEIGHTS)
    if isinstance(ds_cfg.get("weights"), dict):
        for k, v in ds_cfg["weights"].items():
            if isinstance(v, int) and not isinstance(v, bool):
                weights[k] = v

    score = 0
    factors: list[str] = []

    fc = max(0, int(files_count or 0))
    if fc >= 10:
        w = weights["files_large"]
        score += w
        factors.append(f"files_count={fc} (+{w})")
    elif fc >= 4:
        w = weights["files_medium"]
        score += w
        factors.append(f"files_count={fc} (+{w})")
    elif fc >= 2:
        w = weights["files_small"]
        score += w
        factors.append(f"files_count={fc} (+{w})")

    mc = max(0, int(module_count or 0))
    if mc >= 3:
        w = weights["modules_many"]
        score += w
        factors.append(f"module_count={mc} (+{w})")
    elif mc == 2:
        w = weights["modules_multi"]
        score += w
        factors.append(f"module_count={mc} (+{w})")

    if bool(cross_cutting):
        w = weights["cross_cutting"]
        score += w
        factors.append(f"cross_cutting (+{w})")

    if bool(high_confirmation_zone):
        w = weights["high_confirmation_zone"]
        score += w
        factors.append(f"high_confirmation_zone (+{w})")

    ac = max(0, int(acceptance_criteria_count or 0))
    if ac >= 5:
        w = weights["many_acceptance_criteria"]
        score += w
        factors.append(f"acceptance_criteria_count={ac} (+{w})")

    rf = max(0, int(review_fail_count or 0))
    if rf > 0:
        w = weights["review_fail"]
        score += w
        factors.append(f"review_fail_count={rf} (+{w})")

    dr = max(0, int(debug_retry_count or 0))
    if dr >= 2:
        w = weights["debug_retry"]
        score += w
        factors.append(f"debug_retry_count={dr} (+{w})")

    wa = max(0, int(wrong_assumptions_total or 0))
    if wa > 0:
        w = weights["wrong_assumptions"]
        score += w
        factors.append(f"wrong_assumptions_total={wa} (+{w})")

    text = str(objective or "")
    high_hits = sorted({m.group(0).lower() for m in _HIGH_COMPLEXITY_RE.finditer(text)})
    if high_hits:
        w = weights["high_complexity_keyword"]
        score += w
        factors.append(f"high_complexity_keywords={high_hits[:4]} (+{w})")
    else:
        med_hits = sorted({m.group(0).lower() for m in _MEDIUM_COMPLEXITY_RE.finditer(text)})
        if med_hits:
            w = weights["medium_complexity_keyword"]
            score += w
            factors.append(f"medium_complexity_keywords={med_hits[:4]} (+{w})")

    if _TRIVIAL_RE.search(text) and not high_hits and fc <= 1 and mc <= 1 and not cross_cutting and not high_confirmation_zone:
        w = weights["trivial_keyword"]
        score += w
        factors.append(f"trivial_keyword ({w})")

    clamped = max(0, score)
    if clamped <= thresholds["trivial_max"]:
        computed = "trivial"
    elif clamped <= thresholds["low_max"]:
        computed = "low"
    elif clamped <= thresholds["medium_max"]:
        computed = "medium"
    elif clamped <= thresholds["high_max"]:
        computed = "high"
    else:
        computed = "critical"

    explicit = explicit_difficulty.strip().lower() if isinstance(explicit_difficulty, str) and explicit_difficulty.strip() else None
    if explicit is not None:
        if explicit not in VALID_DIFFICULTIES:
            raise ValueError(f"Invalid difficulty {explicit_difficulty!r}; expected one of {sorted(VALID_DIFFICULTIES)}")
        difficulty = explicit
        source = "explicit"
        factors.append(f"explicit_difficulty={explicit} (computed={computed}, score={clamped})")
    else:
        difficulty = computed
        source = "judged"

    return {
        "difficulty": difficulty,
        "computed_difficulty": computed,
        "source": source,
        "score": clamped,
        "raw_score": score,
        "role": str(role or ""),
        "factors": factors,
    }
