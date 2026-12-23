"""Idempotent anomaly-to-episodic harvester and live FSM failure capture."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from workflow.config_loader import discover_workflow_root, load_project_config
from workflow.knowledge.episodic import maybe_pull_and_replay, write_note
from workflow.knowledge.schema import kb_paths, open_kb_connection
from workflow.knowledge.sync import is_sync_active, list_episodic_log_paths
from workflow.tools.evaluate_runs import (
    _discover_telemetry_files,
    _load_failure_events,
    is_playtest_telemetry,
)
from workflow.tools.validate_handoff import ROLE_IDS

_ANOMALY_TAG_PREFIX = "anomaly_key:"
_MAX_TITLE_CHARS = 110


def _normalize_text(text: str) -> str:
    return " ".join(str(text or "").split()).strip()


def _truncate_title(prefix: str, text: str, limit: int = _MAX_TITLE_CHARS) -> str:
    clean_text = _normalize_text(text)
    full = f"{prefix}: {clean_text}" if prefix else clean_text
    if len(full) <= limit:
        return full
    return full[: limit - 3].rstrip() + "..."


def compute_anomaly_key(
    project_id: str,
    source_type: str,
    feature_id: str | None,
    discriminator: str,
    text: str,
) -> str:
    """Compute a deterministic 16-hex-char dedupe key for an anomaly candidate."""
    payload = {
        "project_id": str(project_id or "").strip().lower(),
        "source_type": str(source_type or "").strip().lower(),
        "feature_id": str(feature_id or "").strip(),
        "discriminator": str(discriminator or "").strip(),
        "text": _normalize_text(text).lower(),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _load_existing_anomaly_keys(kb_dir: Path, *, allow_create: bool) -> set[str]:
    paths = kb_paths(kb_dir)
    has_store = paths["db_path"].is_file() or bool(list_episodic_log_paths(kb_dir)) or is_sync_active(kb_dir)
    if not has_store and not allow_create:
        return set()
    if not has_store:
        return set()

    conn = open_kb_connection(paths["db_path"])
    try:
        maybe_pull_and_replay(kb_dir, conn)
        rows = conn.execute("SELECT tags_json FROM episodic_notes").fetchall()
    finally:
        conn.close()

    keys: set[str] = set()
    for row in rows:
        try:
            tags = json.loads(row["tags_json"] or "[]")
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(tags, list):
            continue
        for tag in tags:
            t = str(tag).strip()
            if t.startswith(_ANOMALY_TAG_PREFIX):
                keys.add(t[len(_ANOMALY_TAG_PREFIX) :])
    return keys


def _safe_author_role(raw_role: Any, default: str = "coordinator") -> str:
    role = str(raw_role or "").strip()
    return role if role in ROLE_IDS else default


def _collect_repo_anomaly_candidates(repo_root: Path, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    repo = repo_root.resolve()
    project_id = str(cfg.get("project_id") or repo.name.lower()).strip()
    project_name = str(cfg.get("project_name") or repo.name).strip()
    project_type = str(cfg.get("project_type") or "game").strip()
    universe = cfg.get("universe")
    specs_dir = str(cfg.get("specs_dir", "specs"))

    candidates: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    def _add_candidate(cand: dict[str, Any]) -> None:
        key = cand["anomaly_key"]
        if key in seen_keys:
            return
        seen_keys.add(key)
        candidates.append(cand)

    # 1. Engineering V2 telemetry wrong_assumptions and errors / failed runs
    for fpath in _discover_telemetry_files(repo, specs_dir=specs_dir):
        try:
            doc = json.loads(fpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(doc, dict) or doc.get("telemetry_schema_version") != 2:
            continue
        if is_playtest_telemetry(fpath, doc, repo_root=repo):
            continue

        try:
            rel_path = fpath.resolve().relative_to(repo).as_posix()
        except ValueError:
            rel_path = fpath.name

        feature_id = str(doc.get("feature_id") or "").strip() or None
        run_id = str(doc.get("run_id") or fpath.stem).strip() or fpath.stem
        state = str(doc.get("state") or "").strip() or "UNKNOWN"
        role = _safe_author_role(doc.get("role"), default="implementer")
        module_id = str(doc.get("module_id") or "").strip() or None
        discriminator = f"{run_id}|{state}"
        evidence = f"telemetry:{rel_path} run_id={run_id} state={state} role={role}"

        wrong_items = [
            _normalize_text(x)
            for x in (doc.get("wrong_assumptions") or [])
            if _normalize_text(str(x))
        ]
        for item in wrong_items:
            key = compute_anomaly_key(project_id, "wrong_assumption", feature_id, discriminator, item)
            _add_candidate(
                {
                    "anomaly_key": key,
                    "source_type": "wrong_assumption",
                    "project_id": project_id,
                    "project_name": project_name,
                    "project_type": project_type,
                    "universe": universe,
                    "author_role": role,
                    "kind": "debugging_lesson",
                    "title": _truncate_title(feature_id or run_id, item),
                    "body": f"Wrong assumption recorded during {state} ({role}, run `{run_id}`): {item}",
                    "evidence": evidence,
                    "module_id": module_id,
                    "feature_id": feature_id,
                    "run_id": run_id,
                    "tags": [
                        "anomaly",
                        "wrong-assumption",
                        f"role:{role}",
                        f"{_ANOMALY_TAG_PREFIX}{key}",
                    ],
                    "promotion_candidate": True,
                    "suggested_target": "runbook",
                }
            )

        err_items = [
            _normalize_text(x)
            for x in (doc.get("errors") or [])
            if _normalize_text(str(x))
        ]
        if not err_items and str(doc.get("status") or "").lower() in ("fail", "blocked"):
            err_items = [f"Run {run_id} ended with status={doc.get('status')} in state={state}."]

        for err_text in err_items:
            key = compute_anomaly_key(project_id, "telemetry_error", feature_id, discriminator, err_text)
            _add_candidate(
                {
                    "anomaly_key": key,
                    "source_type": "telemetry_error",
                    "project_id": project_id,
                    "project_name": project_name,
                    "project_type": project_type,
                    "universe": universe,
                    "author_role": role,
                    "kind": "failure_postmortem",
                    "title": _truncate_title(feature_id or run_id, err_text),
                    "body": f"Run failure recorded during {state} ({role}, run `{run_id}`): {err_text}",
                    "evidence": evidence,
                    "module_id": module_id,
                    "feature_id": feature_id,
                    "run_id": run_id,
                    "tags": [
                        "anomaly",
                        "telemetry-failure",
                        f"role:{role}",
                        f"{_ANOMALY_TAG_PREFIX}{key}",
                    ],
                    "promotion_candidate": True,
                    "suggested_target": "runbook",
                }
            )

    # 2. FSM events.jsonl fail / ESCALATED transitions
    for ev in _load_failure_events(repo):
        reason = _normalize_text(str(ev.get("reason") or ""))
        if not reason:
            continue
        feature_id = str(ev.get("feature_id") or "").strip() or None
        at = str(ev.get("at") or "").strip()
        from_state = str(ev.get("from_state") or "UNKNOWN").strip()
        to_state = str(ev.get("to_state") or "UNKNOWN").strip()
        debug_retries = int(ev.get("debug_retry_count", 0) or 0)
        review_fails = int(ev.get("review_fail_count", 0) or 0)
        author_role = "reviewer" if from_state.upper() == "REVIEWING" else "coordinator"
        discriminator = f"{at}|{from_state}->{to_state}"
        key = compute_anomaly_key(project_id, "fsm_fail", feature_id, discriminator, reason)
        tags = [
            "anomaly",
            "fsm-fail",
            f"from:{from_state.lower()}",
            f"{_ANOMALY_TAG_PREFIX}{key}",
        ]
        if to_state.upper() == "ESCALATED":
            tags.append("escalated")
        _add_candidate(
            {
                "anomaly_key": key,
                "source_type": "fsm_fail",
                "project_id": project_id,
                "project_name": project_name,
                "project_type": project_type,
                "universe": universe,
                "author_role": author_role,
                "kind": "failure_postmortem",
                "title": _truncate_title(feature_id or from_state, reason),
                "body": (
                    f"FSM transition {from_state} -> {to_state} failed"
                    f" (debug_retries={debug_retries}, review_fails={review_fails}): {reason}"
                ),
                "evidence": (
                    f"events.jsonl at={at} {from_state}->{to_state} "
                    f"debug_retries={debug_retries} review_fails={review_fails}"
                ),
                "module_id": None,
                "feature_id": feature_id,
                "run_id": None,
                "tags": tags,
                "promotion_candidate": True,
                "suggested_target": "runbook",
            }
        )

    return candidates


def capture_fsm_failure_note(
    kb_dir: Path,
    *,
    config: dict[str, Any],
    project_id: str,
    feature_id: str,
    at: str,
    from_state: str,
    to_state: str,
    reason: str,
    debug_retry_count: int = 0,
    review_fail_count: int = 0,
    module_id: str | None = None,
) -> dict[str, Any] | None:
    """Capture a deduplicated failure_postmortem episodic note directly on FSM failure."""
    clean_reason = _normalize_text(reason)
    if not clean_reason:
        return None
    discriminator = f"{at}|{from_state}->{to_state}"
    key = compute_anomaly_key(project_id, "fsm_fail", feature_id, discriminator, clean_reason)
    existing = _load_existing_anomaly_keys(kb_dir, allow_create=False)
    if key in existing:
        return None

    is_escalated = to_state.upper() == "ESCALATED"
    author_role = "reviewer" if from_state.upper() == "REVIEWING" else "coordinator"
    tags = [
        "anomaly",
        "fsm-fail",
        f"from:{from_state.lower()}",
        f"{_ANOMALY_TAG_PREFIX}{key}",
    ]
    if is_escalated:
        tags.append("escalated")

    return write_note(
        kb_dir,
        author_role=author_role,
        project_id=project_id,
        project_name=str(config.get("project_name") or project_id),
        project_type=str(config.get("project_type") or "game"),
        universe=config.get("universe"),
        kind="failure_postmortem" if is_escalated else "debugging_lesson",
        title=_truncate_title(feature_id or from_state, clean_reason),
        body=(
            f"FSM transition {from_state} -> {to_state} failed"
            f" (debug_retries={debug_retry_count}, review_fails={review_fail_count}): {clean_reason}"
        ),
        evidence=(
            f"events.jsonl at={at} {from_state}->{to_state} "
            f"debug_retries={debug_retry_count} review_fails={review_fail_count}"
        ),
        module_id=module_id,
        feature_id=feature_id,
        tags=tags,
        promotion_candidate=is_escalated,
        suggested_target="runbook",
    )


def harvest_repo_anomalies(
    repo_root: Path,
    kb_dir: Path,
    *,
    config: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Scan one repo for telemetry/event anomalies and ingest new episodic notes idempotently."""
    repo = repo_root.resolve()
    cfg = config or load_project_config(repo)
    project_id = str(cfg.get("project_id") or repo.name.lower()).strip()

    candidates = _collect_repo_anomaly_candidates(repo, cfg)
    existing_keys = _load_existing_anomaly_keys(kb_dir, allow_create=False)

    created_notes: list[dict[str, Any]] = []
    planned_notes: list[dict[str, Any]] = []
    skipped_existing = 0

    for cand in candidates:
        if cand["anomaly_key"] in existing_keys:
            skipped_existing += 1
            continue
        if dry_run:
            planned_notes.append(
                {
                    "anomaly_key": cand["anomaly_key"],
                    "source_type": cand["source_type"],
                    "project_id": cand["project_id"],
                    "kind": cand["kind"],
                    "feature_id": cand["feature_id"],
                    "title": cand["title"],
                }
            )
            continue
        note = write_note(
            kb_dir,
            author_role=cand["author_role"],
            project_id=cand["project_id"],
            project_name=cand["project_name"],
            project_type=cand["project_type"],
            universe=cand["universe"],
            kind=cand["kind"],
            title=cand["title"],
            body=cand["body"],
            evidence=cand["evidence"],
            module_id=cand["module_id"],
            feature_id=cand["feature_id"],
            run_id=cand["run_id"],
            tags=cand["tags"],
            promotion_candidate=cand["promotion_candidate"],
            suggested_target=cand["suggested_target"],
        )
        existing_keys.add(cand["anomaly_key"])
        created_notes.append(
            {
                "note_id": note["note_id"],
                "anomaly_key": cand["anomaly_key"],
                "source_type": cand["source_type"],
                "project_id": note["project_id"],
                "kind": note["kind"],
                "feature_id": note["feature_id"],
                "title": note["title"],
            }
        )

    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "project_id": project_id,
        "repo_root": str(repo),
        "kb_dir": str(kb_dir.resolve()),
        "candidates_found": len(candidates),
        "created_count": len(created_notes),
        "skipped_existing_count": skipped_existing,
        "created_notes": created_notes,
        "planned_notes": planned_notes,
    }


def harvest_workspace_anomalies(
    workspace_root: Path,
    kb_dir: Path,
    *,
    workflow_root: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Scan all portfolio repos under workspace_root and ingest new anomaly notes idempotently."""
    ws = workspace_root.resolve()
    wf_root = discover_workflow_root(ws, explicit=workflow_root)

    candidate_repos: list[Path] = []
    for sub in ("GameSeeds", "Apps"):
        d = ws / sub
        if d.is_dir():
            candidate_repos.extend(sorted(p for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")))
    if (ws / "CoreEngine").is_dir():
        candidate_repos.append(ws / "CoreEngine")

    repo_results: list[dict[str, Any]] = []
    all_created: list[dict[str, Any]] = []
    all_planned: list[dict[str, Any]] = []
    total_candidates = 0
    total_skipped = 0

    for repo in candidate_repos:
        cfg = load_project_config(repo, workflow_root=wf_root)
        res = harvest_repo_anomalies(repo, kb_dir, config=cfg, dry_run=dry_run)
        total_candidates += int(res["candidates_found"])
        total_skipped += int(res["skipped_existing_count"])
        all_created.extend(res["created_notes"])
        all_planned.extend(res["planned_notes"])
        if res["candidates_found"] > 0:
            repo_results.append(
                {
                    "project_id": res["project_id"],
                    "repo_root": res["repo_root"],
                    "candidates_found": res["candidates_found"],
                    "created_count": res["created_count"],
                    "skipped_existing_count": res["skipped_existing_count"],
                }
            )

    return {
        "ok": True,
        "dry_run": bool(dry_run),
        "workspace_root": str(ws),
        "kb_dir": str(kb_dir.resolve()),
        "repos_scanned": len(candidate_repos),
        "candidates_found": total_candidates,
        "created_count": len(all_created),
        "skipped_existing_count": total_skipped,
        "created_notes": all_created,
        "planned_notes": all_planned,
        "repos": repo_results,
    }
