"""Read-only itch.io comment ingest from cache snapshots or optional fetch."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from workflow.feedback.adapters.base import (
    NotConfigured,
    FeedbackItem,
    normalize_feedback_item,
    repo_relative_path,
    utc_now_iso,
)


class _CommentTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self._chunks.append(text)

    def text(self) -> str:
        return " ".join(self._chunks).strip()


def _parse_html_comments(html: str) -> list[str]:
    comments: list[str] = []
    for block in re.findall(r'<div[^>]*class="[^"]*comment[^"]*"[^>]*>(.*?)</div>', html, flags=re.I | re.S):
        parser = _CommentTextParser()
        parser.feed(block)
        if parser.text():
            comments.append(parser.text())
    if not comments:
        parser = _CommentTextParser()
        parser.feed(html)
        if parser.text():
            comments.append(parser.text())
    return comments


class ItchIoAdapter:
    adapter_id = "itch_io"

    def ingest(self, config: dict[str, Any], repo_root: Path) -> list[FeedbackItem]:
        hub = config.get("feedback_hub") or {}
        adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
        acfg = adapters_cfg.get(self.adapter_id) if isinstance(adapters_cfg.get(self.adapter_id), dict) else {}
        repo = repo_root.resolve()
        cache_dir = repo / "workflow" / "feedback" / "cache"
        items: list[FeedbackItem] = []
        observed = utc_now_iso()

        cache_glob = str(acfg.get("cache_glob", "workflow/feedback/cache/itch_io*"))
        for path in sorted(repo.glob(cache_glob)):
            if not path.is_file():
                continue
            source_ref = repo_relative_path(repo, path)
            items.extend(self._parse_snapshot(source_ref, path, observed))

        allow_fetch = bool(acfg.get("fetch_enabled", False))
        page_url = acfg.get("page_url")
        if allow_fetch and isinstance(page_url, str) and page_url.strip():
            items.extend(self._fetch_comments(page_url.strip(), observed))
        elif not items and not cache_dir.exists():
            if acfg.get("enabled") and not page_url and not list(repo.glob(cache_glob)):
                raise NotConfigured(
                    "itch_io adapter enabled but no cache snapshots and page_url unset; "
                    "add workflow/feedback/cache/ snapshots or configure page_url"
                )
        return items

    def _parse_snapshot(self, source_ref: str, path: Path, observed: str) -> list[FeedbackItem]:
        raw = path.read_text(encoding="utf-8")
        comments: list[dict[str, Any]] = []
        if path.suffix.lower() == ".json":
            try:
                doc = json.loads(raw)
            except json.JSONDecodeError:
                return []
            if isinstance(doc, dict) and isinstance(doc.get("comments"), list):
                comments = [c for c in doc["comments"] if isinstance(c, dict)]
            elif isinstance(doc, list):
                comments = [c for c in doc if isinstance(c, dict)]
        else:
            for text in _parse_html_comments(raw):
                comments.append({"body": text})
        out: list[FeedbackItem] = []
        for idx, c in enumerate(comments):
            body = str(c.get("body") or c.get("text") or c.get("verbatim") or "").strip()
            if not body:
                continue
            sev = c.get("severity")
            severity = sev if sev in {"fatal", "major", "minor"} else None
            out.append(
                normalize_feedback_item(
                    source_adapter=self.adapter_id,
                    source_ref=source_ref,
                    verbatim=body,
                    observed_at=str(c.get("observed_at") or observed),
                    tags=["itch_io", "player_comment"],
                    severity=severity,
                    episode_digest_tick=str(c["id"]) if c.get("id") else None,
                )
            )
        return out

    def _fetch_comments(self, page_url: str, observed: str) -> list[FeedbackItem]:
        req = Request(page_url, headers={"User-Agent": "AgentWorkflowAdaptations-FeedbackHub/1.0"})
        try:
            with urlopen(req, timeout=30) as resp:
                html = resp.read().decode("utf-8", errors="replace")
        except (URLError, OSError, TimeoutError) as exc:
            raise NotConfigured(f"itch_io fetch failed (read-only): {exc}") from exc
        out: list[FeedbackItem] = []
        for text in _parse_html_comments(html):
            out.append(
                normalize_feedback_item(
                    source_adapter=self.adapter_id,
                    source_ref=page_url,
                    verbatim=text,
                    observed_at=observed,
                    tags=["itch_io", "player_comment", "fetched"],
                )
            )
        return out