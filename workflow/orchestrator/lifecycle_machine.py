#!/usr/bin/env python3
"""Global game lifecycle FSM (orthogonal modifiers + gated phase transitions)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import load_project_config

LIFECYCLE_PHASES: tuple[str, ...] = (
    "M0_CONCEPT",
    "M1_VERTICAL_SLICE",
    "M2_PRODUCTION",
    "M3_PLAYTEST_POLISH",
    "M4_LAUNCH_PREP",
    "M5_LIVE_OPS",
)

FORWARD_TRANSITION: dict[str, str] = {
    "M0_CONCEPT": "M1_VERTICAL_SLICE",
    "M1_VERTICAL_SLICE": "M2_PRODUCTION",
    "M2_PRODUCTION": "M3_PLAYTEST_POLISH",
    "M3_PLAYTEST_POLISH": "M4_LAUNCH_PREP",
    "M4_LAUNCH_PREP": "M5_LIVE_OPS",
}

BACKWARD_TRANSITIONS: dict[str, frozenset[str]] = {
    "M1_VERTICAL_SLICE": frozenset({"M0_CONCEPT"}),
    "M2_PRODUCTION": frozenset({"M1_VERTICAL_SLICE"}),
    "M3_PLAYTEST_POLISH": frozenset({"M2_PRODUCTION"}),
    "M4_LAUNCH_PREP": frozenset({"M3_PLAYTEST_POLISH"}),
    "M5_LIVE_OPS": frozenset({"M3_PLAYTEST_POLISH", "M2_PRODUCTION"}),
}

# Minimum gate IDs recorded in gates_satisfied (spec §4.3).
REQUIRED_GATES: dict[tuple[str, str], frozenset[str]] = {
    ("M0_CONCEPT", "M1_VERTICAL_SLICE"): frozenset(
        {"critic_verdict_no_fatal", "director_decision_core_loop"}
    ),
    ("M1_VERTICAL_SLICE", "M2_PRODUCTION"): frozenset(
        {"mechanic_spec_accepted", "visual_assets_ready", "engineering_slice_feature_ready"}
    ),
    ("M2_PRODUCTION", "M3_PLAYTEST_POLISH"): frozenset(
        {"content_complete_checklist", "canon_check_shipping_strings"}
    ),
    ("M3_PLAYTEST_POLISH", "M4_LAUNCH_PREP"): frozenset(
        {"feedback_digest_no_fatal", "store_copy_canon_check"}
    ),
    ("M4_LAUNCH_PREP", "M5_LIVE_OPS"): frozenset({"human_launch_checklist_approved"}),
}

HUMAN_CONFIRM_ADVANCE: frozenset[tuple[str, str]] = frozenset(
    {("M4_LAUNCH_PREP", "M5_LIVE_OPS")}
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lifecycle_state_path(repo_root: Path, config: dict[str, Any]) -> Path:
    lc = config.get("lifecycle") or {}
    rel = str(lc.get("state_path", "workflow/lifecycle/state.json"))
    repo = repo_root.resolve()
    target = (repo / rel).resolve()
    try:
        target.relative_to(repo)
    except ValueError as exc:
        raise ValueError(f"lifecycle state path escapes repository root: {target}") from exc
    return target


def default_lifecycle_doc(config: dict[str, Any]) -> dict[str, Any]:
    lc = config.get("lifecycle") or {}
    default_phase = str(lc.get("default_phase", "M0_CONCEPT"))
    if default_phase not in LIFECYCLE_PHASES:
        raise ValueError(f"invalid lifecycle.default_phase: {default_phase!r}")
    now = _utc_now()
    return {
        "schema_version": 2,
        "project_id": str(config.get("project_id", "unknown")),
        "lifecycle_state": default_phase,
        "paused": False,
        "escalated": False,
        "archived": False,
        "entered_at": now,
        "gates_satisfied": [],
        "active_sub_workflows": [],
        "notes": "",
    }


def _load_lifecycle(repo_root: Path, config: dict[str, Any]) -> dict[str, Any]:
    path = lifecycle_state_path(repo_root, config)
    if not path.is_file():
        raise FileNotFoundError(
            f"lifecycle state not initialized at {path}; run lifecycle init first"
        )
    doc = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"invalid lifecycle state JSON at {path}")
    return doc


def _save_lifecycle(repo_root: Path, config: dict[str, Any], doc: dict[str, Any]) -> Path:
    if doc.get("archived"):
        phase = doc.get("lifecycle_state")
        if phase not in LIFECYCLE_PHASES:
            raise ValueError("archived lifecycle state must retain a valid lifecycle_state phase")
    path = lifecycle_state_path(repo_root, config)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    _append_lifecycle_event(repo_root, {"action": "save", "at": _utc_now(), "lifecycle_state": doc.get("lifecycle_state")})
    return path


def _append_lifecycle_event(repo_root: Path, event: dict[str, Any]) -> None:
    log_path = repo_root / "workflow" / "logs" / "events.jsonl"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"kind": "lifecycle", **event}, ensure_ascii=False) + "\n")


def init_lifecycle(repo_root: Path, config: dict[str, Any] | None = None, force: bool = False) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    lc = cfg.get("lifecycle") or {}
    if not lc.get("enabled", False):
        raise ValueError("lifecycle.enabled is false in project config; enable it before init")
    path = lifecycle_state_path(repo_root, cfg)
    if path.is_file() and not force:
        raise FileExistsError(f"lifecycle state already exists at {path} (use --force to replace)")
    doc = default_lifecycle_doc(cfg)
    _save_lifecycle(repo_root, cfg, doc)
    return doc


def get_lifecycle_status(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    cur = str(doc.get("lifecycle_state", ""))
    forward = FORWARD_TRANSITION.get(cur)
    backward = sorted(BACKWARD_TRANSITIONS.get(cur, frozenset()))
    missing_forward: list[str] = []
    if forward:
        required = REQUIRED_GATES.get((cur, forward), frozenset())
        satisfied = set(doc.get("gates_satisfied") or [])
        missing_forward = sorted(g for g in required if g not in satisfied)
    return {
        **doc,
        "state_path": str(lifecycle_state_path(repo_root, cfg)),
        "allowed_forward": forward,
        "allowed_backward": backward,
        "missing_gates_for_forward": missing_forward,
    }


def mark_gate(
    repo_root: Path,
    gate_id: str,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    if doc.get("archived"):
        raise ValueError("cannot mark gates on archived lifecycle (metadata-only fixes allowed separately)")
    gates = list(doc.get("gates_satisfied") or [])
    gid = gate_id.strip()
    if not gid:
        raise ValueError("gate_id must be non-empty")
    if gid not in gates:
        gates.append(gid)
        doc["gates_satisfied"] = gates
        _save_lifecycle(repo_root, cfg, doc)
    return doc


def _resolve_target(current: str, target: str | None) -> str:
    if target is None:
        nxt = FORWARD_TRANSITION.get(current)
        if not nxt:
            raise ValueError(f"no default forward transition from {current!r}")
        return nxt
    if target not in LIFECYCLE_PHASES:
        raise ValueError(f"invalid lifecycle target {target!r}")
    return target


def _transition_allowed(current: str, target: str) -> bool:
    if FORWARD_TRANSITION.get(current) == target:
        return True
    return target in BACKWARD_TRANSITIONS.get(current, frozenset())


def advance_lifecycle(
    repo_root: Path,
    *,
    to_state: str | None = None,
    human_confirm: bool = False,
    dry_run: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    if doc.get("archived"):
        raise ValueError("lifecycle is archived; advancement blocked")
    if doc.get("paused"):
        raise ValueError("lifecycle is paused; resume before advancing")
    current = str(doc.get("lifecycle_state", ""))
    if current not in LIFECYCLE_PHASES:
        raise ValueError(f"invalid current lifecycle_state: {current!r}")
    target = _resolve_target(current, to_state)
    if not _transition_allowed(current, target):
        raise ValueError(f"transition not allowed: {current} -> {target}")
    is_forward = FORWARD_TRANSITION.get(current) == target
    if is_forward:
        required = REQUIRED_GATES.get((current, target), frozenset())
        satisfied = set(doc.get("gates_satisfied") or [])
        missing = sorted(g for g in required if g not in satisfied)
        if missing:
            raise ValueError(f"advance blocked; missing gates: {', '.join(missing)}")
    if (current, target) in HUMAN_CONFIRM_ADVANCE and not human_confirm:
        raise ValueError(
            f"human confirmation required for {current} -> {target}; pass --human-confirm"
        )
    preview = {
        **doc,
        "lifecycle_state": target,
        "entered_at": _utc_now(),
        "from_state": current,
        "dry_run": dry_run,
    }
    if dry_run:
        return preview
    doc["lifecycle_state"] = target
    doc["entered_at"] = preview["entered_at"]
    _save_lifecycle(repo_root, cfg, doc)
    _append_lifecycle_event(
        repo_root,
        {
            "action": "advance",
            "at": doc["entered_at"],
            "from_state": current,
            "to_state": target,
            "forward": is_forward,
        },
    )
    return doc


def pause_lifecycle(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    if doc.get("archived"):
        raise ValueError("cannot pause archived lifecycle")
    doc["paused"] = True
    _save_lifecycle(repo_root, cfg, doc)
    _append_lifecycle_event(repo_root, {"action": "pause", "at": _utc_now()})
    return doc


def resume_lifecycle(repo_root: Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    if doc.get("archived"):
        raise ValueError("cannot resume archived lifecycle")
    doc["paused"] = False
    _save_lifecycle(repo_root, cfg, doc)
    _append_lifecycle_event(repo_root, {"action": "resume", "at": _utc_now()})
    return doc


def archive_lifecycle(
    repo_root: Path,
    *,
    human_confirm: bool = False,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not human_confirm:
        raise ValueError("archiving requires human confirmation; pass --human-confirm")
    cfg = config or load_project_config(repo_root.resolve())
    doc = _load_lifecycle(repo_root, cfg)
    doc["archived"] = True
    doc["paused"] = False
    _save_lifecycle(repo_root, cfg, doc)
    _append_lifecycle_event(repo_root, {"action": "archive", "at": _utc_now()})
    return doc


def gates_satisfied(doc: dict[str, Any], from_state: str, to_state: str) -> bool:
    required = REQUIRED_GATES.get((from_state, to_state), frozenset())
    satisfied = set(doc.get("gates_satisfied") or [])
    return all(g in satisfied for g in required)


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo-root", default=".", help="Consumer repository root")
    common.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    common.add_argument("--json", action="store_true", help="Emit JSON only (default for most commands)")

    parser = argparse.ArgumentParser(description="Global game lifecycle FSM", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="Initialize lifecycle state file", parents=[common])
    p_init.add_argument("--force", action="store_true", help="Replace existing state")

    sub.add_parser("status", help="Show lifecycle status and pending gates", parents=[common])

    p_adv = sub.add_parser("advance", help="Advance lifecycle phase (forward default or --to)", parents=[common])
    p_adv.add_argument("--to", dest="to_state", default=None, help="Explicit target phase")
    p_adv.add_argument("--dry-run", action="store_true")
    p_adv.add_argument("--human-confirm", action="store_true")

    sub.add_parser("pause", help="Pause lifecycle (orthogonal modifier)", parents=[common])
    sub.add_parser("resume", help="Resume from paused", parents=[common])
    p_arch = sub.add_parser("archive", help="Archive lifecycle (terminal, read-only)", parents=[common])
    p_arch.add_argument("--human-confirm", action="store_true", required=True)

    p_gate = sub.add_parser("mark-gate", help="Record a satisfied gate ID", parents=[common])
    p_gate.add_argument("gate_id")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    try:
        if args.command == "init":
            out = init_lifecycle(repo, config=cfg, force=args.force)
        elif args.command == "status":
            out = get_lifecycle_status(repo, config=cfg)
        elif args.command == "advance":
            out = advance_lifecycle(
                repo,
                to_state=args.to_state,
                human_confirm=args.human_confirm,
                dry_run=args.dry_run,
                config=cfg,
            )
        elif args.command == "pause":
            out = pause_lifecycle(repo, config=cfg)
        elif args.command == "resume":
            out = resume_lifecycle(repo, config=cfg)
        elif args.command == "archive":
            out = archive_lifecycle(repo, human_confirm=args.human_confirm, config=cfg)
        elif args.command == "mark-gate":
            out = mark_gate(repo, args.gate_id, config=cfg)
        else:
            raise ValueError(f"unknown command: {args.command}")
    except (ValueError, FileNotFoundError, FileExistsError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())