#!/usr/bin/env python3
"""Director Proxy dual-scope decision log and tiered confidence policy."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from workflow.config_loader import (
    load_project_config,
    resolve_local_decision_log_path,
    resolve_portfolio_decision_log_path,
)
from workflow.tools.validate_handoff import validate_payload

DECISION_SCOPES = frozenset({"local", "portfolio", "both"})
RISK_CLASSES = frozenset({"low", "medium", "high"})

DEFAULT_ESCALATE_DOMAINS = frozenset(
    {
        "canon_override",
        "spend_budget",
        "external_publishing",
        "core_loop_pivot",
        "licensing_legal",
    }
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _director_proxy_cfg(config: dict[str, Any]) -> dict[str, Any]:
    return dict(config.get("director_proxy") or {})


def _thresholds(config: dict[str, Any]) -> tuple[float, float]:
    dp = _director_proxy_cfg(config)
    thr = dp.get("confidence_thresholds") or {}
    low = float(thr.get("low_risk_auto", 0.80))
    med = float(thr.get("medium_risk_auto", 0.90))
    return low, med


def _escalate_domains(config: dict[str, Any]) -> frozenset[str]:
    dp = _director_proxy_cfg(config)
    raw = dp.get("escalate_domains")
    if isinstance(raw, list) and raw:
        return frozenset(str(x).strip().lower() for x in raw if str(x).strip())
    return DEFAULT_ESCALATE_DOMAINS


def _veto_digest_path(repo_root: Path, config: dict[str, Any]) -> Path:
    dp = _director_proxy_cfg(config)
    rel = str(dp.get("medium_risk_veto_digest_path", "workflow/logs/director-veto-digest.jsonl"))
    repo = repo_root.resolve()
    path = (repo / rel).resolve()
    try:
        path.relative_to(repo)
    except ValueError as exc:
        raise ValueError(f"veto digest path escapes repo root: {path}") from exc
    return path


def _global_queue_path(repo_root: Path) -> Path:
    return repo_root.resolve() / "workflow" / "logs" / "global-queue.jsonl"


def evaluate_decision_policy(
    handoff: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Apply tiered confidence policy; returns flags without mutating handoff."""
    domain = str(handoff.get("domain", "")).strip().lower()
    confidence = handoff.get("confidence")
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
        raise ValueError("DirectorDecisionHandoff.confidence must be a number in [0, 1]")
    conf = float(confidence)
    if conf < 0.0 or conf > 1.0:
        raise ValueError("confidence must be between 0 and 1")

    risk = str(handoff.get("risk_class") or "medium").strip().lower()
    if risk not in RISK_CLASSES:
        raise ValueError(f"invalid risk_class: {risk!r}")

    escalate_domains = _escalate_domains(config)
    low_thr, med_thr = _thresholds(config)

    escalated = False
    auto_resolved = False
    veto_digest = False
    reasons: list[str] = []

    if domain in escalate_domains:
        escalated = True
        auto_resolved = False
        reasons.append(f"domain {domain!r} is in escalate_domains")
    elif risk == "high":
        escalated = True
        reasons.append("risk_class is high")
    elif risk == "low":
        if conf >= low_thr:
            auto_resolved = True
            escalated = False
        else:
            escalated = True
            reasons.append(f"low-risk confidence {conf:.3f} below threshold {low_thr:.3f}")
    else:  # medium default
        if conf >= med_thr:
            auto_resolved = True
            escalated = False
            veto_digest = True
        else:
            escalated = True
            reasons.append(f"medium-risk confidence {conf:.3f} below threshold {med_thr:.3f}")

    return {
        "escalated": escalated,
        "auto_resolved": auto_resolved,
        "veto_digest": veto_digest,
        "policy_reasons": reasons,
        "thresholds": {"low_risk_auto": low_thr, "medium_risk_auto": med_thr},
        "escalate_domains": sorted(escalate_domains),
    }


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _decision_log_entry(
    handoff: dict[str, Any],
    policy: dict[str, Any],
    *,
    director_proxy_run_id: str | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "decision_id": str(handoff.get("decision_id") or f"dec-{_utc_now()}-{uuid.uuid4().hex[:8]}"),
        "scope": str(handoff.get("scope", "local")),
        "project_id": str(handoff.get("project_id", "")),
        "domain": str(handoff.get("domain", "")),
        "question": str(handoff.get("question", "")),
        "chosen_option_id": str(handoff.get("chosen_option_id", "")),
        "confidence": float(handoff["confidence"]),
        "auto_resolved": bool(policy.get("auto_resolved")),
        "escalated": bool(policy.get("escalated")),
        "override_of": handoff.get("override_of"),
        "preference_citations": list(handoff.get("preference_citations") or []),
        "evidence_refs": list(handoff.get("evidence_refs") or []),
        "created_at": str(handoff.get("created_at") or _utc_now()),
        "director_proxy_run_id": director_proxy_run_id or handoff.get("director_proxy_run_id"),
        "risk_class": handoff.get("risk_class"),
    }


def append_decision_logs(
    repo_root: Path,
    handoff: dict[str, Any],
    policy: dict[str, Any],
    config: dict[str, Any],
    *,
    director_proxy_run_id: str | None = None,
) -> dict[str, Any]:
    scope = str(handoff.get("scope", "local"))
    if scope not in DECISION_SCOPES:
        raise ValueError(f"invalid decision scope: {scope!r}")

    entry = _decision_log_entry(handoff, policy, director_proxy_run_id=director_proxy_run_id)
    paths_written: list[str] = []

    if scope in ("local", "both"):
        local_path = resolve_local_decision_log_path(repo_root, config)
        _append_jsonl(local_path, entry)
        paths_written.append(str(local_path))

    if scope in ("portfolio", "both"):
        port_path = resolve_portfolio_decision_log_path(repo_root, config)
        _append_jsonl(port_path, entry)
        paths_written.append(str(port_path))

    repo = repo_root.resolve()
    if policy.get("veto_digest"):
        veto_rec = {**entry, "veto_kind": "medium_risk_auto", "logged_at": _utc_now()}
        vd_path = _veto_digest_path(repo, config)
        _append_jsonl(vd_path, veto_rec)

    if policy.get("escalated"):
        queue_rec = {
            "schema_version": 2,
            "kind": "director_decision_escalation",
            "decision_id": entry["decision_id"],
            "project_id": entry["project_id"],
            "domain": entry["domain"],
            "question": entry["question"],
            "confidence": entry["confidence"],
            "created_at": _utc_now(),
            "policy_reasons": policy.get("policy_reasons") or [],
        }
        _append_jsonl(_global_queue_path(repo), queue_rec)

    return {"entry": entry, "paths_written": paths_written, "policy": policy}


def load_handoff(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("handoff file must contain a JSON object")
    return data


def propose_decision(
    repo_root: Path,
    handoff_path: Path,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    handoff = load_handoff(handoff_path)
    errs = validate_payload(handoff, cfg)
    if errs:
        raise ValueError("handoff validation failed: " + "; ".join(errs))
    policy = evaluate_decision_policy(handoff, cfg)
    return {"handoff": handoff, "policy": policy}


def log_decision(
    repo_root: Path,
    handoff_path: Path,
    config: dict[str, Any] | None = None,
    *,
    director_proxy_run_id: str | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    handoff = load_handoff(handoff_path)
    errs = validate_payload(handoff, cfg)
    if errs:
        raise ValueError("handoff validation failed: " + "; ".join(errs))
    policy = evaluate_decision_policy(handoff, cfg)
    # Synchronize handoff flags with policy evaluation
    handoff = dict(handoff)
    handoff["auto_resolved"] = policy["auto_resolved"]
    handoff["escalated"] = policy["escalated"]
    result = append_decision_logs(
        repo_root,
        handoff,
        policy,
        cfg,
        director_proxy_run_id=director_proxy_run_id,
    )
    return result


def read_veto_digest(repo_root: Path, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = config or load_project_config(repo_root.resolve())
    path = _veto_digest_path(repo_root, cfg)
    if not path.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        try:
            doc = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict):
            out.append(doc)
    return out


def clear_veto_digest(repo_root: Path, config: dict[str, Any] | None = None) -> Path:
    cfg = config or load_project_config(repo_root.resolve())
    path = _veto_digest_path(repo_root, cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("", encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo-root", default=".", help="Consumer repository root")
    common.add_argument("--workflow-root", default=None, help="Explicit AgentWorkflowAdaptations root")
    common.add_argument("--run-id", default=None, help="director_proxy_run_id for log entries")

    parser = argparse.ArgumentParser(description="Director Proxy decision log CLI", parents=[common])
    sub = parser.add_subparsers(dest="command", required=True)

    p_prop = sub.add_parser("propose", help="Validate handoff and evaluate confidence policy", parents=[common])
    p_prop.add_argument("handoff", help="Path to DirectorDecisionHandoff JSON")

    p_log = sub.add_parser("log", help="Validate, evaluate, and append decision log(s)", parents=[common])
    p_log.add_argument("handoff", help="Path to DirectorDecisionHandoff JSON")

    p_veto = sub.add_parser("veto-digest", help="Inspect or clear medium-risk veto digest", parents=[common])
    p_veto.add_argument("--clear", action="store_true", help="Clear digest file after printing")

    args = parser.parse_args(argv)
    repo = Path(args.repo_root).resolve()
    cfg = load_project_config(repo, workflow_root=args.workflow_root)

    try:
        if args.command == "propose":
            out = propose_decision(repo, Path(args.handoff), config=cfg)
        elif args.command == "log":
            out = log_decision(repo, Path(args.handoff), config=cfg, director_proxy_run_id=args.run_id)
        elif args.command == "veto-digest":
            items = read_veto_digest(repo, config=cfg)
            if args.clear:
                clear_veto_digest(repo, config=cfg)
            out = {"count": len(items), "items": items, "cleared": bool(args.clear)}
        else:
            raise ValueError(f"unknown command: {args.command}")
    except (ValueError, FileNotFoundError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())