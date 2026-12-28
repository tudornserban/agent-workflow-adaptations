"""Append-only feedback ledger and FeedbackDigestHandoff builder."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from workflow.config_loader import load_project_config
from workflow.feedback.adapters import REGISTERED_ADAPTERS, STUB_ADAPTER_IDS
from workflow.feedback.adapters.base import (
    AdapterNotConfiguredError,
    FeedbackItem,
    utc_now_iso,
    validate_feedback_item,
)
from workflow.tools.validate_handoff import validate_payload


def ledger_path(repo_root: Path, config: dict[str, Any]) -> Path:
    hub = config.get("feedback_hub") or {}
    rel = str(hub.get("ledger_path", "workflow/feedback/ledger.jsonl"))
    repo = repo_root.resolve()
    target = (repo / rel).resolve()
    try:
        target.relative_to(repo)
    except ValueError as exc:
        raise ValueError(f"feedback ledger path escapes repository root: {target}") from exc
    return target


def load_ledger(repo_root: Path, config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cfg = config or load_project_config(repo_root.resolve())
    path = ledger_path(repo_root, cfg)
    if not path.is_file():
        return []
    items: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            doc = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(doc, dict):
            items.append(doc)
    return items


def _open_ticket_ids(config: dict[str, Any]) -> set[str]:
    hub = config.get("feedback_hub") or {}
    raw = hub.get("open_ticket_ids") or hub.get("dedupe_ticket_ids") or []
    if not isinstance(raw, list):
        return set()
    return {str(x).strip() for x in raw if str(x).strip()}


def filter_new_items(
    candidates: list[FeedbackItem],
    existing: list[dict[str, Any]],
    open_tickets: set[str] | None = None,
) -> tuple[list[FeedbackItem], list[str]]:
    seen_keys = {str(row.get("dedupe_key", "")) for row in existing if row.get("dedupe_key")}
    seen_keys.update(open_tickets or set())
    accepted: list[FeedbackItem] = []
    skipped_ids: list[str] = []
    for item in candidates:
        if item.dedupe_key in seen_keys:
            skipped_ids.append(item.feedback_id)
            continue
        seen_keys.add(item.dedupe_key)
        accepted.append(item)
    return accepted, skipped_ids


def append_feedback_items(
    repo_root: Path,
    items: list[FeedbackItem],
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    existing = load_ledger(repo_root, cfg)
    open_tickets = _open_ticket_ids(cfg)
    new_items, skipped = filter_new_items(items, existing, open_tickets)
    path = ledger_path(repo_root, cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for item in new_items:
            fh.write(json.dumps(item.to_dict(), ensure_ascii=False) + "\n")
    return {
        "ledger_path": str(path),
        "appended": len(new_items),
        "skipped_duplicates": len(skipped),
        "skipped_feedback_ids": skipped,
    }


def _adapter_enabled(config: dict[str, Any], adapter_id: str) -> bool:
    hub = config.get("feedback_hub") or {}
    if not hub.get("enabled", False):
        return False
    adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
    acfg = adapters_cfg.get(adapter_id)
    if not isinstance(acfg, dict):
        return False
    return bool(acfg.get("enabled", False))


def ingest_adapters(
    repo_root: Path,
    *,
    adapter_id: str | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    hub = cfg.get("feedback_hub") or {}
    if not hub.get("enabled", False):
        raise ValueError("feedback_hub.enabled is false; enable it before ingest")

    targets = [adapter_id] if adapter_id else sorted(REGISTERED_ADAPTERS.keys())
    if adapter_id and adapter_id not in REGISTERED_ADAPTERS:
        raise ValueError(f"unknown adapter_id: {adapter_id!r}")

    collected: list[FeedbackItem] = []
    per_adapter: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []

    for aid in targets:
        if not _adapter_enabled(cfg, aid):
            per_adapter.append({"adapter_id": aid, "enabled": False, "ingested": 0, "stubbed": aid in STUB_ADAPTER_IDS})
            continue
        factory = REGISTERED_ADAPTERS[aid]
        adapter = factory()
        try:
            batch = adapter.ingest(cfg, repo_root.resolve())
        except AdapterNotConfiguredError as exc:
            errors.append({"adapter_id": aid, "error": str(exc)})
            per_adapter.append(
                {"adapter_id": aid, "enabled": True, "ingested": 0, "stubbed": aid in STUB_ADAPTER_IDS, "not_configured": True}
            )
            continue
        collected.extend(batch)
        per_adapter.append(
            {"adapter_id": aid, "enabled": True, "ingested": len(batch), "stubbed": aid in STUB_ADAPTER_IDS}
        )

    append_result = append_feedback_items(repo_root, collected, config=cfg)
    return {
        "adapters": per_adapter,
        "errors": errors,
        **append_result,
        "ingested_total": len(collected),
    }


def _parse_observed_at(obs: str) -> datetime | None:
    try:
        return datetime.strptime(obs, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None


def _sentiment_for_cluster(items: list[dict[str, Any]]) -> str:
    neg_markers = ("bounce", "confus", "friction", "slow", "broken", "bug", "crash", "negative")
    text = " ".join(str(i.get("verbatim", "")).lower() for i in items)
    if any(m in text for m in neg_markers):
        return "negative"
    return "neutral"


def _cluster_severity(items: list[dict[str, Any]]) -> str:
    order = {"fatal": 3, "major": 2, "minor": 1}
    best = "minor"
    score = 0
    for row in items:
        sev = row.get("severity")
        if sev in order and order[sev] > score:
            score = order[sev]
            best = sev
    return best


def build_feedback_digest(
    repo_root: Path,
    config: dict[str, Any] | None = None,
    *,
    digest_id: str | None = None,
    status_filter: str = "open",
) -> dict[str, Any]:
    cfg = config or load_project_config(repo_root.resolve())
    rows = load_ledger(repo_root, cfg)
    if status_filter:
        rows = [r for r in rows if str(r.get("status", "open")) == status_filter]

    by_adapter: dict[str, list[dict[str, Any]]] = defaultdict(list)
    episode_refs: set[str] = set()
    for row in rows:
        by_adapter[str(row.get("source_adapter", "unknown"))].append(row)
        tick = row.get("episode_digest_tick")
        if isinstance(tick, str) and tick.startswith("workflow/"):
            episode_refs.add(tick)
        if str(row.get("source_adapter")) == "ai_playtest":
            ref = str(row.get("source_ref", ""))
            handoff_path = (repo_root / ref).resolve()
            try:
                handoff_path.relative_to(repo_root.resolve())
            except ValueError:
                handoff_path = None  # type: ignore[assignment]
            if handoff_path and handoff_path.is_file():
                try:
                    hdoc = json.loads(handoff_path.read_text(encoding="utf-8"))
                    dm = hdoc.get("digest_metrics") if isinstance(hdoc.get("digest_metrics"), dict) else {}
                    dp = dm.get("digest_path")
                    if isinstance(dp, str) and dp.strip():
                        episode_refs.add(dp.strip())
                except (json.JSONDecodeError, OSError):
                    pass

    sources: list[dict[str, Any]] = []
    for adapter, group in sorted(by_adapter.items()):
        times: list[datetime] = []
        for row in group:
            obs = _parse_observed_at(str(row.get("observed_at", "")))
            if obs:
                times.append(obs)
        if times:
            tr = f"{min(times).strftime('%Y-%m-%d')}/{max(times).strftime('%Y-%m-%d')}"
        else:
            tr = "unknown"
        sources.append({"adapter": adapter, "item_count": len(group), "time_range": tr})

    # Cluster by primary tag + severity bucket
    clusters_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        tags = row.get("tags") if isinstance(row.get("tags"), list) else []
        theme = str(tags[0]) if tags else "general"
        key = f"{theme}|{row.get('severity') or 'minor'}"
        clusters_map[key].append(row)

    clusters: list[dict[str, Any]] = []
    for key, group in sorted(clusters_map.items()):
        theme = key.split("|", 1)[0]
        clusters.append(
            {
                "theme": theme.replace("_", " "),
                "sentiment": _sentiment_for_cluster(group),
                "severity": _cluster_severity(group),
                "linked_feedback_ids": [str(r["feedback_id"]) for r in group if r.get("feedback_id")],
            }
        )

    recommended_routes: list[dict[str, Any]] = []
    for cluster in clusters:
        if cluster["severity"] in {"fatal", "major"}:
            objective = f"Address clustered feedback theme: {cluster['theme']}"
            to_role = "coordinator" if cluster["theme"] in {"recurring", "friction"} else "designer"
            recommended_routes.append(
                {"to_role": to_role, "priority": cluster["severity"], "objective": objective}
            )

    lc_state = None
    lc_path = (repo_root / "workflow" / "lifecycle" / "state.json").resolve()
    if lc_path.is_file():
        try:
            lc_doc = json.loads(lc_path.read_text(encoding="utf-8"))
            lc_state = lc_doc.get("lifecycle_state")
        except (json.JSONDecodeError, OSError):
            lc_state = None

    open_tickets = sorted(_open_ticket_ids(cfg))
    handoff: dict[str, Any] = {
        "handoff_schema": "FeedbackDigestHandoff",
        "schema_version": 2,
        "digest_id": digest_id or f"fd-{utc_now_iso()[:10]}-ledger",
        "project_id": str(cfg.get("project_id", "unknown")),
        "sources": sources,
        "clusters": clusters,
        "episode_digest_refs": sorted(episode_refs),
        "deduped_ticket_ids": open_tickets,
        "recommended_routes": recommended_routes,
        "from_role": "playtest-lead",
        "created_at": utc_now_iso(),
    }
    if lc_state:
        handoff["lifecycle_state"] = lc_state

    errs = validate_payload(handoff, config=cfg)
    if errs:
        raise ValueError("FeedbackDigestHandoff validation failed: " + "; ".join(errs))
    return handoff


def validate_ledger_items(repo_root: Path, config: dict[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    for idx, row in enumerate(load_ledger(repo_root, config or load_project_config(repo_root.resolve()))):
        errs = validate_feedback_item(row)
        for e in errs:
            errors.append(f"line {idx + 1}: {e}")
    return errors