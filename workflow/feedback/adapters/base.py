"""Feedback adapter contract and FeedbackItem validation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

FINDING_SEVERITIES = frozenset({"fatal", "major", "minor"})
FEEDBACK_STATUSES = frozenset({"open", "linked", "resolved", "wontfix"})
ISO8601_UTC_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
)

PLAYTEST_FRICTION_SEVERITY_MAP = {
    "high": "major",
    "medium": "minor",
    "low": "minor",
}


class AdapterNotConfiguredError(Exception):
    """Raised when an adapter is enabled but lacks required configuration."""


class NotConfigured(AdapterNotConfiguredError):
    """Alias used by stub adapters per spec §8.2."""


@dataclass
class FeedbackItem:
    feedback_id: str
    source_adapter: str
    source_ref: str
    observed_at: str
    verbatim: str
    tags: list[str] = field(default_factory=list)
    severity: str | None = None
    episode_digest_tick: str | None = None
    dedupe_key: str = ""
    status: str = "open"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_dedupe_key(
    *,
    source_adapter: str,
    source_ref: str,
    verbatim: str,
    episode_digest_tick: str | None = None,
) -> str:
    norm = " ".join(verbatim.strip().lower().split())
    tick = episode_digest_tick or ""
    payload = f"{source_adapter}\0{source_ref}\0{tick}\0{norm}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def mint_feedback_id(dedupe_key: str) -> str:
    return f"fb-{dedupe_key[:12]}"


def validate_feedback_item(data: dict[str, Any] | FeedbackItem) -> list[str]:
    if isinstance(data, FeedbackItem):
        data = data.to_dict()
    errors: list[str] = []
    required = (
        "feedback_id",
        "source_adapter",
        "source_ref",
        "observed_at",
        "verbatim",
        "tags",
        "severity",
        "episode_digest_tick",
        "dedupe_key",
        "status",
    )
    for key in required:
        if key not in data:
            errors.append(f"missing required field {key!r}")
    if errors:
        return errors
    if not str(data["feedback_id"]).strip():
        errors.append("feedback_id must be non-empty")
    if not str(data["source_adapter"]).strip():
        errors.append("source_adapter must be non-empty")
    if not str(data["source_ref"]).strip():
        errors.append("source_ref must be non-empty")
    if not ISO8601_UTC_RE.match(str(data["observed_at"])):
        errors.append("observed_at must be ISO-8601 UTC with Z suffix")
    if not str(data["verbatim"]).strip():
        errors.append("verbatim must be non-empty")
    if not isinstance(data["tags"], list) or not all(isinstance(t, str) for t in data["tags"]):
        errors.append("tags must be an array of strings")
    sev = data["severity"]
    if sev is not None and sev not in FINDING_SEVERITIES:
        errors.append(f"severity must be one of {sorted(FINDING_SEVERITIES)} or null")
    edt = data["episode_digest_tick"]
    if edt is not None and not str(edt).strip():
        errors.append("episode_digest_tick must be non-empty string or null")
    if not str(data["dedupe_key"]).strip():
        errors.append("dedupe_key must be non-empty")
    if data["status"] not in FEEDBACK_STATUSES:
        errors.append(f"status must be one of {sorted(FEEDBACK_STATUSES)}")
    return errors


def normalize_feedback_item(
    *,
    source_adapter: str,
    source_ref: str,
    verbatim: str,
    observed_at: str | None = None,
    tags: list[str] | None = None,
    severity: str | None = None,
    episode_digest_tick: str | None = None,
    feedback_id: str | None = None,
    status: str = "open",
) -> FeedbackItem:
    obs = observed_at or utc_now_iso()
    dedupe = compute_dedupe_key(
        source_adapter=source_adapter,
        source_ref=source_ref,
        verbatim=verbatim,
        episode_digest_tick=episode_digest_tick,
    )
    fid = feedback_id or mint_feedback_id(dedupe)
    item = FeedbackItem(
        feedback_id=fid,
        source_adapter=source_adapter,
        source_ref=source_ref,
        observed_at=obs,
        verbatim=verbatim.strip(),
        tags=list(tags or []),
        severity=severity,
        episode_digest_tick=episode_digest_tick,
        dedupe_key=dedupe,
        status=status,
    )
    errs = validate_feedback_item(item)
    if errs:
        raise ValueError("; ".join(errs))
    return item


@runtime_checkable
class FeedbackAdapter(Protocol):
    adapter_id: str

    def ingest(self, config: dict[str, Any], repo_root: Path) -> list[FeedbackItem]: ...


def repo_relative_path(repo_root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()