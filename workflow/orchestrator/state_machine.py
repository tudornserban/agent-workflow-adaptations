#!/usr/bin/env python3
"""Deterministic 6+2 V2 workflow state machine (Python 3.10+ stdlib only)."""

from __future__ import annotations

import argparse
import json
import posixpath
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config
from workflow.knowledge.anomalies import capture_fsm_failure_note
from workflow.knowledge.promotion import build_feature_promotion_summary
from workflow.knowledge.schema import kb_paths, resolve_kb_dir
from workflow.knowledge.sync import list_episodic_log_paths
from workflow.playtest.runner import run_aspect1_verify
from workflow.tools.validate_handoff import validate_payload

ADVANCE_TRANSITIONS: dict[str, str] = {
    "PREFLIGHT": "SPEC_READY",
    "SPEC_READY": "IMPLEMENTING",
    "IMPLEMENTING": "VERIFYING",
    "VERIFYING": "REVIEWING",
    "DEBUGGING": "IMPLEMENTING",
    "REVIEWING": "FEATURE_READY",
}

STATE_DEFAULT_ROLE: dict[str, str] = {
    "PREFLIGHT": "coordinator",
    "SPEC_READY": "planner",
    "IMPLEMENTING": "implementer",
    "VERIFYING": "implementer",
    "DEBUGGING": "implementer",
    "REVIEWING": "reviewer",
    "FEATURE_READY": "coordinator",
    "ESCALATED": "coordinator",
}

DEFAULT_TIER_ORDER = ["nano", "fast", "balanced", "reasoning", "frontier"]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_feature_id(feature_id: str) -> str:
    if (
        not isinstance(feature_id, str)
        or not feature_id.strip()
        or feature_id != feature_id.strip()
        or "/" in feature_id
        or "\\" in feature_id
        or ".." in feature_id
        or feature_id in (".", "..")
        or any(ord(ch) < 32 for ch in feature_id)
    ):
        raise ValueError(f"Invalid feature_id (must be a single safe path segment): {feature_id!r}")
    return feature_id


def _state_path(repo_root: Path, feature_id: str, config: dict[str, Any]) -> Path:
    fid = _validate_feature_id(feature_id)
    specs_dir = str(config.get("specs_dir", "specs"))
    repo_res = repo_root.resolve()
    target = (repo_res / specs_dir / fid / "state.json").resolve()
    try:
        target.relative_to(repo_res)
    except ValueError as exc:
        raise ValueError(f"Resolved state path escapes repository root: {target}") from exc
    return target


def _append_event(repo_root: Path, event: dict[str, Any]) -> None:
    log_path = repo_root / "workflow" / "logs" / "events.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def _norm_prefix_ci(raw: str) -> str:
    norm = posixpath.normpath(raw.strip().replace("\\", "/"))
    while norm.startswith("./"):
        norm = norm[2:]
    return norm.rstrip("/").lower()


def _matches_prefix_ci(path_str: str, prefix: str) -> bool:
    p_norm = _norm_prefix_ci(prefix)
    target = _norm_prefix_ci(path_str)
    if not p_norm or p_norm == ".":
        return False
    return target == p_norm or target.startswith(p_norm + "/")


def compute_recommended_tier(
    role: str,
    difficulty: str,
    state_doc: dict[str, Any],
    config: dict[str, Any],
) -> str:
    routing = config.get("routing") or {}
    tier_order = list(routing.get("tier_order") or DEFAULT_TIER_ORDER)
    diff_map = routing.get("difficulty_to_tier") or {
        "trivial": "nano",
        "low": "fast",
        "medium": "balanced",
        "high": "reasoning",
        "critical": "frontier",
    }
    role_min_map = routing.get("role_minimum_tier") or {}
    risk = routing.get("risk_modifiers") or {}

    base_tier = str(diff_map.get(difficulty, "balanced"))
    role_min = str(role_min_map.get(role, "fast"))
    idx = max(
        tier_order.index(base_tier) if base_tier in tier_order else 2,
        tier_order.index(role_min) if role_min in tier_order else 1,
    )

    if bool((config.get("flags") or {}).get("AUTO_ESCALATE_MODEL_TIER", True)):
        if int(state_doc.get("review_fail_count", 0)) > 0:
            idx += int(risk.get("review_fail_bump", 1))
        if int(state_doc.get("debug_retry_count", 0)) >= int(risk.get("debug_retry_threshold", 2)):
            idx += int(risk.get("debug_retry_bump", 1))
        if int(state_doc.get("wrong_assumptions_total", 0)) > 0:
            idx += int(risk.get("wrong_assumptions_bump", 1))
        if bool(state_doc.get("high_confirmation_zone", False)):
            idx += int(risk.get("high_confirmation_bump", 1))

    idx = min(idx, len(tier_order) - 1)
    return tier_order[idx]


def _extract_registered_modules(registry_path: Path) -> set[str]:
    data = json.loads(registry_path.read_text(encoding="utf-8"))
    found: set[str] = set()
    if isinstance(data, dict):
        mods = data.get("modules")
        if isinstance(mods, list):
            for item in mods:
                if isinstance(item, str):
                    found.add(item)
                elif isinstance(item, dict):
                    mid = item.get("id") or item.get("name") or item.get("module_id")
                    if isinstance(mid, str):
                        found.add(mid)
        elif isinstance(mods, dict):
            found.update(str(k) for k in mods.keys())
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, str):
                found.add(item)
            elif isinstance(item, dict) and isinstance(item.get("id"), str):
                found.add(item["id"])
    return found


def init_feature(
    repo_root: Path,
    feature_id: str,
    epic_id: str = "epic-default",
    difficulty: str = "medium",
    module_id: str | None = None,
    cross_cutting: bool = False,
    high_confirmation: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)

    mod_cfg = cfg.get("module_workflow") or {}
    if bool(mod_cfg.get("enabled", False)) and bool(mod_cfg.get("single_module_default", True)):
        if not cross_cutting and not module_id:
            raise ValueError(
                "module_workflow is enabled with single_module_default=true: pass --module <id> or --cross-cutting"
            )
        reg_rel = str(mod_cfg.get("registry_path") or "").strip()
        if module_id and reg_rel:
            reg_file = repo / reg_rel
            if reg_file.is_file():
                valid_modules = _extract_registered_modules(reg_file)
                if valid_modules and module_id not in valid_modules:
                    raise ValueError(
                        f"Unknown module_id {module_id!r}; expected one of: {', '.join(sorted(valid_modules))}"
                    )

    now = _utc_now()
    state_doc: dict[str, Any] = {
        "schema_version": 2,
        "feature_id": feature_id,
        "epic_id": epic_id,
        "state": "PREFLIGHT",
        "task_difficulty": difficulty,
        "module_id": module_id,
        "cross_cutting": bool(cross_cutting),
        "high_confirmation_zone": bool(high_confirmation),
        "debug_retry_count": 0,
        "review_fail_count": 0,
        "wrong_assumptions_total": 0,
        "created_at": now,
        "updated_at": now,
        "history": [{"at": now, "action": "init", "to_state": "PREFLIGHT"}],
    }
    state_doc["next_recommended_tier"] = compute_recommended_tier(
        STATE_DEFAULT_ROLE["PREFLIGHT"], difficulty, state_doc, cfg
    )

    st_file = _state_path(repo, feature_id, cfg)
    st_file.parent.mkdir(parents=True, exist_ok=True)
    st_file.write_text(json.dumps(state_doc, indent=2) + "\n", encoding="utf-8")
    _append_event(
        repo,
        {
            "at": now,
            "action": "init",
            "feature_id": feature_id,
            "state": "PREFLIGHT",
            "module_id": module_id,
            "cross_cutting": bool(cross_cutting),
        },
    )
    return state_doc


def _load_state(repo_root: Path, feature_id: str, config: dict[str, Any]) -> dict[str, Any]:
    st_file = _state_path(repo_root, feature_id, config)
    if not st_file.is_file():
        raise FileNotFoundError(f"Feature state not found: {st_file}")
    return json.loads(st_file.read_text(encoding="utf-8"))


def _save_state(repo_root: Path, feature_id: str, state_doc: dict[str, Any], config: dict[str, Any]) -> None:
    st_file = _state_path(repo_root, feature_id, config)
    st_file.parent.mkdir(parents=True, exist_ok=True)
    st_file.write_text(json.dumps(state_doc, indent=2) + "\n", encoding="utf-8")


def _validate_handoff_if_present(handoff_path: Path | None, config: dict[str, Any]) -> dict[str, Any] | None:
    if handoff_path is None:
        return None
    payload = json.loads(handoff_path.read_text(encoding="utf-8"))
    if bool((config.get("flags") or {}).get("STRICT_HANDOFF_VALIDATION", True)):
        errs = validate_payload(payload, config)
        if errs:
            raise ValueError(f"Handoff validation failed ({handoff_path}): " + "; ".join(errs))
    return payload


def _maybe_capture_failure_note(
    repo: Path,
    cfg: dict[str, Any],
    feature_id: str,
    *,
    kb_dir: Path | None,
    at: str,
    from_state: str,
    to_state: str,
    reason: str,
    state_doc: dict[str, Any],
    event_doc: dict[str, Any],
) -> None:
    """Fail-open capture of an episodic failure_postmortem when a KB is active or explicit."""
    km_cfg = cfg.get("knowledge_memory") or {}
    if km_cfg.get("enabled") is False:
        return
    try:
        wf_meta = (cfg.get("_meta") or {}).get("workflow_root")
        resolved_kb_dir = resolve_kb_dir(
            repo_root=repo,
            workflow_root=Path(wf_meta) if wf_meta else None,
            explicit_kb_dir=kb_dir,
        )
        paths = kb_paths(resolved_kb_dir)
        kb_exists = paths["db_path"].is_file() or bool(list_episodic_log_paths(resolved_kb_dir))
        if not kb_exists:
            return
        project_id = str(cfg.get("project_id") or repo.name.lower())
        note = capture_fsm_failure_note(
            resolved_kb_dir,
            config=cfg,
            project_id=project_id,
            feature_id=feature_id,
            at=at,
            from_state=from_state,
            to_state=to_state,
            reason=reason,
            debug_retry_count=int(state_doc.get("debug_retry_count", 0)),
            review_fail_count=int(state_doc.get("review_fail_count", 0)),
            module_id=state_doc.get("module_id"),
        )
    except (OSError, ValueError, sqlite3.Error):
        return
    if note is not None:
        state_doc["captured_failure_note_id"] = note["note_id"]
        event_doc["captured_failure_note_id"] = note["note_id"]


def _maybe_attach_promotion_summary(
    repo: Path,
    cfg: dict[str, Any],
    feature_id: str,
    *,
    kb_dir: Path | None,
    require_candidate_or_postmortem: bool,
    state_doc: dict[str, Any],
    event_doc: dict[str, Any],
) -> None:
    """Attach non-blocking episodic promotion summary to return/event payloads if active notes exist."""
    try:
        wf_meta = (cfg.get("_meta") or {}).get("workflow_root")
        resolved_kb_dir = resolve_kb_dir(
            repo_root=repo,
            workflow_root=Path(wf_meta) if wf_meta else None,
            explicit_kb_dir=kb_dir,
        )
        project_id = str(cfg.get("project_id") or repo.name.lower())
        specs_dir = str(cfg.get("specs_dir", "specs"))
        summary = build_feature_promotion_summary(
            resolved_kb_dir,
            project_id,
            feature_id,
            specs_dir=specs_dir,
            require_candidate_or_postmortem=require_candidate_or_postmortem,
        )
    except (OSError, ValueError, sqlite3.Error):
        return
    if summary is not None:
        state_doc["episodic_promotion_summary"] = summary
        event_doc["episodic_promotion_summary"] = summary


def advance_feature(
    repo_root: Path,
    feature_id: str,
    handoff_path: Path | None = None,
    config: dict[str, Any] | None = None,
    kb_dir: Path | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    state_doc = _load_state(repo, feature_id, cfg)

    cur = state_doc["state"]
    if cur not in ADVANCE_TRANSITIONS:
        raise ValueError(f"Cannot advance from terminal or invalid state {cur!r}")

    payload = _validate_handoff_if_present(handoff_path, cfg)
    if payload is not None:
        if payload.get("feature_id") != feature_id:
            raise ValueError(
                f"Handoff feature_id {payload.get('feature_id')!r} does not match target feature_id {feature_id!r}"
            )
        if payload.get("handoff_schema") == "TaskHandoff":
            write_paths = (payload.get("scope") or {}).get("allowed_write_paths") or []
            hc_paths = list(cfg.get("high_confirmation_paths") or [])
            for wp in write_paths:
                if any(_matches_prefix_ci(wp, hc) for hc in hc_paths):
                    state_doc["high_confirmation_zone"] = True
                    break
        elif payload.get("handoff_schema") == "ResultHandoff":
            if payload.get("status") != "success":
                raise ValueError(
                    f"Cannot advance with ResultHandoff.status={payload.get('status')!r}; use 'fail' instead"
                )
        elif payload.get("handoff_schema") == "ReviewHandoff":
            if payload.get("verdict") != "pass":
                raise ValueError("Cannot advance from REVIEWING unless ReviewHandoff.verdict == 'pass'")
        elif payload.get("handoff_schema") == "PlaytestVerdictHandoff":
            aspect = payload.get("aspect")
            if aspect == "aspect2_qualitative":
                state_doc.setdefault("advisory_playtest_verdicts", []).append(
                    {
                        "run_id": payload.get("run_id"),
                        "milestone": payload.get("milestone"),
                        "status": payload.get("status"),
                        "handoff_path": str(handoff_path) if handoff_path else None,
                    }
                )
            elif aspect == "aspect1_deterministic" and cur == "VERIFYING":
                if payload.get("status") != "pass":
                    pt_hooks = ((cfg.get("playtest") or {}).get("fsm_hooks")) or {}
                    if bool(pt_hooks.get("aspect1_blocks_reviewing", True)):
                        failed_doc = fail_feature(
                            repo,
                            feature_id,
                            reason=f"Aspect 1 deterministic playtest failed: {payload.get('summary', 'threshold breach')}",
                            config=cfg,
                            kb_dir=kb_dir,
                        )
                        failed_doc["last_aspect1_passed"] = False
                        failed_doc["aspect1_gate_blocked"] = True
                        _save_state(repo, feature_id, failed_doc, cfg)
                        return failed_doc
                else:
                    state_doc["last_aspect1_passed"] = True
                    state_doc["aspect1_gate_blocked"] = False
        elif "telemetry_schema_version" in payload:
            state_doc["wrong_assumptions_total"] = int(state_doc.get("wrong_assumptions_total", 0)) + int(
                payload.get("wrong_assumptions_count", 0)
            )

    # Automatic Aspect 1 deterministic playtest gate inside VERIFYING
    provided_passing_a1 = (
        payload is not None
        and payload.get("handoff_schema") == "PlaytestVerdictHandoff"
        and payload.get("aspect") == "aspect1_deterministic"
        and payload.get("status") == "pass"
    )
    pt_cfg = cfg.get("playtest") or {}
    a1_cfg = pt_cfg.get("aspect1_deterministic") or {}
    pt_hooks = pt_cfg.get("fsm_hooks") or {}
    if (
        cur == "VERIFYING"
        and not provided_passing_a1
        and bool(pt_cfg.get("enabled", False))
        and bool(a1_cfg.get("enabled", False))
        and bool(pt_hooks.get("aspect1_in_verifying", True))
    ):
        a1_res = run_aspect1_verify(repo, cfg, feature_id=feature_id)
        if not a1_res["ok"] and bool(pt_hooks.get("aspect1_blocks_reviewing", True)):
            summary = ((a1_res.get("handoff") or {}).get("summary")) or "Aspect 1 verification failed"
            failed_doc = fail_feature(repo, feature_id, reason=summary, config=cfg, kb_dir=kb_dir)
            failed_doc["last_aspect1_passed"] = False
            failed_doc["aspect1_gate_blocked"] = True
            failed_doc["last_aspect1_handoff"] = a1_res.get("handoff_path")
            _save_state(repo, feature_id, failed_doc, cfg)
            return failed_doc
        state_doc["last_aspect1_passed"] = bool(a1_res["ok"])
        state_doc["aspect1_gate_blocked"] = False
        state_doc["last_aspect1_handoff"] = a1_res.get("handoff_path")

    nxt = ADVANCE_TRANSITIONS[cur]
    now = _utc_now()
    state_doc["state"] = nxt
    state_doc["updated_at"] = now
    state_doc["next_recommended_tier"] = compute_recommended_tier(
        STATE_DEFAULT_ROLE.get(nxt, "coordinator"),
        str(state_doc.get("task_difficulty", "medium")),
        state_doc,
        cfg,
    )
    state_doc.setdefault("history", []).append(
        {"at": now, "action": "advance", "from_state": cur, "to_state": nxt}
    )
    _save_state(repo, feature_id, state_doc, cfg)
    event_doc: dict[str, Any] = {
        "at": now,
        "action": "advance",
        "feature_id": feature_id,
        "from_state": cur,
        "to_state": nxt,
        "high_confirmation_zone": state_doc["high_confirmation_zone"],
        "next_recommended_tier": state_doc["next_recommended_tier"],
    }
    if nxt == "FEATURE_READY":
        _maybe_attach_promotion_summary(
            repo,
            cfg,
            feature_id,
            kb_dir=kb_dir,
            require_candidate_or_postmortem=False,
            state_doc=state_doc,
            event_doc=event_doc,
        )
    _append_event(repo, event_doc)
    return state_doc


def fail_feature(
    repo_root: Path,
    feature_id: str,
    reason: str,
    handoff_path: Path | None = None,
    wrong_assumptions: int = 0,
    config: dict[str, Any] | None = None,
    kb_dir: Path | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    state_doc = _load_state(repo, feature_id, cfg)
    payload = _validate_handoff_if_present(handoff_path, cfg)
    if payload is not None and payload.get("feature_id") != feature_id:
        raise ValueError(
            f"Handoff feature_id {payload.get('feature_id')!r} does not match target feature_id {feature_id!r}"
        )

    cur = state_doc["state"]
    if cur == "FEATURE_READY":
        raise ValueError("Cannot fail a feature that is already in terminal state 'FEATURE_READY'")
    if (
        payload is not None
        and payload.get("handoff_schema") == "PlaytestVerdictHandoff"
        and payload.get("aspect") == "aspect2_qualitative"
        and cur in ("IMPLEMENTING", "VERIFYING", "DEBUGGING", "REVIEWING")
    ):
        raise ValueError(
            "Aspect 2 qualitative playtest critiques are non-blocking and cannot fail engineering loop states; "
            "convert recurring issues into new TaskHandoff tickets."
        )

    if wrong_assumptions > 0:
        state_doc["wrong_assumptions_total"] = int(state_doc.get("wrong_assumptions_total", 0)) + int(wrong_assumptions)
    if payload and "telemetry_schema_version" in payload:
        state_doc["wrong_assumptions_total"] = int(state_doc.get("wrong_assumptions_total", 0)) + int(
            payload.get("wrong_assumptions_count", 0)
        )

    flags = cfg.get("flags") or {}
    max_debug = int(flags.get("MAX_DEBUG_RETRIES", 3))
    max_review = int(flags.get("MAX_REVIEW_RETRIES", 2))

    if cur in ("IMPLEMENTING", "VERIFYING", "DEBUGGING"):
        state_doc["debug_retry_count"] = int(state_doc.get("debug_retry_count", 0)) + 1
        nxt = "ESCALATED" if state_doc["debug_retry_count"] > max_debug else "DEBUGGING"
    elif cur == "REVIEWING":
        state_doc["review_fail_count"] = int(state_doc.get("review_fail_count", 0)) + 1
        nxt = "ESCALATED" if state_doc["review_fail_count"] > max_review else "IMPLEMENTING"
    else:
        nxt = "ESCALATED"

    now = _utc_now()
    state_doc["state"] = nxt
    state_doc["updated_at"] = now
    state_doc["last_failure_reason"] = reason
    state_doc["next_recommended_tier"] = compute_recommended_tier(
        STATE_DEFAULT_ROLE.get(nxt, "coordinator"),
        str(state_doc.get("task_difficulty", "medium")),
        state_doc,
        cfg,
    )
    state_doc.setdefault("history", []).append(
        {"at": now, "action": "fail", "from_state": cur, "to_state": nxt, "reason": reason}
    )
    _save_state(repo, feature_id, state_doc, cfg)
    event_doc: dict[str, Any] = {
        "at": now,
        "action": "fail",
        "feature_id": feature_id,
        "from_state": cur,
        "to_state": nxt,
        "reason": reason,
        "debug_retry_count": state_doc["debug_retry_count"],
        "review_fail_count": state_doc["review_fail_count"],
    }
    _maybe_attach_promotion_summary(
        repo,
        cfg,
        feature_id,
        kb_dir=kb_dir,
        require_candidate_or_postmortem=(nxt != "ESCALATED"),
        state_doc=state_doc,
        event_doc=event_doc,
    )
    _maybe_capture_failure_note(
        repo,
        cfg,
        feature_id,
        kb_dir=kb_dir,
        at=now,
        from_state=cur,
        to_state=nxt,
        reason=reason,
        state_doc=state_doc,
        event_doc=event_doc,
    )
    _append_event(repo, event_doc)
    return state_doc


def get_status(
    repo_root: Path,
    feature_id: str,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    return _load_state(repo, feature_id, cfg)


def run_dry_run(
    repo_root: Path,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute a complete 6+2 FSM + retry + escalation simulation in a temp dir."""
    cfg = config or load_project_config(repo_root.resolve())
    with tempfile.TemporaryDirectory() as tmp:
        sim_repo = Path(tmp)
        sim_cfg = dict(cfg)
        sim_cfg["module_workflow"] = dict(cfg.get("module_workflow") or {}, enabled=False)
        sim_cfg["playtest"] = dict(cfg.get("playtest") or {}, enabled=False)
        st = init_feature(sim_repo, "dry-run-feat", difficulty="low", config=sim_cfg)
        path = [st["state"]]
        for _ in range(5):
            st = advance_feature(sim_repo, "dry-run-feat", config=sim_cfg)
            path.append(st["state"])
        return {
            "ok": path == ["PREFLIGHT", "SPEC_READY", "IMPLEMENTING", "VERIFYING", "REVIEWING", "FEATURE_READY"],
            "visited_states": path,
            "project_id": cfg.get("project_id"),
            "project_type": cfg.get("project_type"),
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="V2 Deterministic Workflow State Machine")
    parser.add_argument("--repo-root", default=".", help="Consumer repository root")
    parser.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("dry-run", help="Simulate the full 6+2 FSM in a temporary directory")

    p_init = sub.add_parser("init", help="Initialize a feature in PREFLIGHT")
    p_init.add_argument("feature_id")
    p_init.add_argument("--epic-id", default="epic-default")
    p_init.add_argument("--difficulty", default="medium", choices=["trivial", "low", "medium", "high", "critical"])
    p_init.add_argument("--module", dest="module_id", default=None)
    p_init.add_argument("--cross-cutting", action="store_true")
    p_init.add_argument("--high-confirmation", action="store_true")

    p_adv = sub.add_parser("advance", help="Advance a feature to its next state")
    p_adv.add_argument("feature_id")
    p_adv.add_argument("--handoff", default=None)
    p_adv.add_argument("--kb-dir", default=None)

    p_fail = sub.add_parser("fail", help="Record a failure/retry or escalation")
    p_fail.add_argument("feature_id")
    p_fail.add_argument("--reason", required=True)
    p_fail.add_argument("--handoff", default=None)
    p_fail.add_argument("--kb-dir", default=None)

    p_stat = sub.add_parser("status", help="Show current feature state")
    p_stat.add_argument("feature_id")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    try:
        if args.command == "dry-run":
            out = run_dry_run(repo, config=cfg)
        elif args.command == "init":
            out = init_feature(
                repo,
                args.feature_id,
                epic_id=args.epic_id,
                difficulty=args.difficulty,
                module_id=args.module_id,
                cross_cutting=args.cross_cutting,
                high_confirmation=args.high_confirmation,
                config=cfg,
            )
        elif args.command == "advance":
            out = advance_feature(
                repo,
                args.feature_id,
                handoff_path=Path(args.handoff) if args.handoff else None,
                config=cfg,
                kb_dir=Path(args.kb_dir) if args.kb_dir else None,
            )
        elif args.command == "fail":
            out = fail_feature(
                repo,
                args.feature_id,
                reason=args.reason,
                handoff_path=Path(args.handoff) if args.handoff else None,
                config=cfg,
                kb_dir=Path(args.kb_dir) if args.kb_dir else None,
            )
        else:
            out = get_status(repo, args.feature_id, config=cfg)
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(out, indent=2))
    if args.command == "advance" and out.get("aspect1_gate_blocked"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
