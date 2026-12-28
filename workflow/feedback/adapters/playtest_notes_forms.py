"""Parse human playtest notes (Markdown) and CSV form exports."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from workflow.feedback.adapters.base import FeedbackItem, normalize_feedback_item, repo_relative_path

_SEVERITY_PREFIX = re.compile(r"^\s*\[(?:fatal|major|minor)\]\s*", re.I)
_HEADING = re.compile(r"^#{1,6}\s+(.+)$")
_BULLET = re.compile(r"^[\-\*]\s+(.+)$")


def _expand_brace_glob(pattern: str) -> list[str]:
    if "{" not in pattern or "}" not in pattern:
        return [pattern]
    pre, rest = pattern.split("{", 1)
    options, post = rest.split("}", 1)
    return [f"{pre}{opt}{post}" for opt in options.split(",")]


def _glob_paths(repo: Path, pattern: str) -> list[Path]:
    out: list[Path] = []
    for pat in _expand_brace_glob(pattern):
        out.extend(sorted(repo.glob(pat)))
    return [p for p in out if p.is_file()]


def _parse_severity_and_text(line: str) -> tuple[str | None, str]:
    m = _SEVERITY_PREFIX.match(line)
    if m:
        tag = m.group(0).strip("[] ").lower()
        return tag, line[m.end() :].strip()
    lower = line.lower()
    for sev in ("fatal", "major", "minor"):
        if lower.startswith(sev + ":") or lower.startswith(sev + " "):
            parts = line.split(":", 1)
            if len(parts) == 2:
                return sev, parts[1].strip()
    return None, line.strip()


class PlaytestNotesFormsAdapter:
    adapter_id = "playtest_notes_forms"

    def ingest(self, config: dict[str, Any], repo_root: Path) -> list[FeedbackItem]:
        hub = config.get("feedback_hub") or {}
        adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
        acfg = adapters_cfg.get(self.adapter_id) if isinstance(adapters_cfg.get(self.adapter_id), dict) else {}
        inbox_glob = str(acfg.get("inbox_glob", "workflow/feedback/imports/*.{md,csv}"))
        repo = repo_root.resolve()
        items: list[FeedbackItem] = []

        for path in _glob_paths(repo, inbox_glob):
            rel = repo_relative_path(repo, path)
            if path.suffix.lower() == ".md":
                items.extend(self._parse_markdown(rel, path))
            elif path.suffix.lower() == ".csv":
                items.extend(self._parse_csv(rel, path))
        return items

    def _parse_markdown(self, source_ref: str, path: Path) -> list[FeedbackItem]:
        items: list[FeedbackItem] = []
        theme = "playtest_notes"
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            hm = _HEADING.match(line)
            if hm:
                theme = hm.group(1).strip().lower().replace(" ", "_")
                continue
            bm = _BULLET.match(line)
            if not bm:
                continue
            body = bm.group(1).strip()
            severity, verbatim = _parse_severity_and_text(body)
            if not verbatim:
                continue
            items.append(
                normalize_feedback_item(
                    source_adapter=self.adapter_id,
                    source_ref=source_ref,
                    verbatim=verbatim,
                    tags=["human_playtest", theme],
                    severity=severity,
                )
            )
        return items

    def _parse_csv(self, source_ref: str, path: Path) -> list[FeedbackItem]:
        items: list[FeedbackItem] = []
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            if not reader.fieldnames:
                return items
            fields = {f.lower(): f for f in reader.fieldnames}
            text_key = fields.get("feedback") or fields.get("verbatim") or fields.get("comment")
            sev_key = fields.get("severity")
            tag_key = fields.get("tags") or fields.get("theme")
            for row in reader:
                if not text_key:
                    continue
                verbatim = str(row.get(text_key, "")).strip()
                if not verbatim:
                    continue
                severity = None
                if sev_key:
                    raw = str(row.get(sev_key, "")).strip().lower()
                    if raw in {"fatal", "major", "minor"}:
                        severity = raw
                tags = ["human_playtest", "form_export"]
                if tag_key:
                    extra = str(row.get(tag_key, "")).strip()
                    if extra:
                        tags.extend(t.strip() for t in extra.replace(";", ",").split(",") if t.strip())
                items.append(
                    normalize_feedback_item(
                        source_adapter=self.adapter_id,
                        source_ref=source_ref,
                        verbatim=verbatim,
                        tags=tags,
                        severity=severity,
                    )
                )
        return items