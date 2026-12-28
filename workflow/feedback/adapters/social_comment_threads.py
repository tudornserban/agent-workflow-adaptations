from __future__ import annotations

from pathlib import Path
from typing import Any

from workflow.feedback.adapters.base import FeedbackItem, NotConfigured


class SocialCommentThreadsAdapter:
    adapter_id = "social_comment_threads"

    def ingest(self, config: dict[str, Any], repo_root: Path) -> list[FeedbackItem]:
        hub = config.get("feedback_hub") or {}
        adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
        acfg = adapters_cfg.get(self.adapter_id) if isinstance(adapters_cfg.get(self.adapter_id), dict) else {}
        if acfg.get("enabled"):
            raise NotConfigured("social_comment_threads adapter is stubbed in PR 3")
        return []