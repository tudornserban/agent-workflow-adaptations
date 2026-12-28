"""Ingest friction findings from PlaytestVerdictHandoff JSON under workflow/playtest/."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from workflow.feedback.adapters.base import (
    PLAYTEST_FRICTION_SEVERITY_MAP,
    FeedbackItem,
    normalize_feedback_item,
    repo_relative_path,
)


class AiPlaytestAdapter:
    adapter_id = "ai_playtest"

    def ingest(self, config: dict[str, Any], repo_root: Path) -> list[FeedbackItem]:
        hub = config.get("feedback_hub") or {}
        adapters_cfg = hub.get("adapters") if isinstance(hub.get("adapters"), dict) else {}
        acfg = adapters_cfg.get(self.adapter_id) if isinstance(adapters_cfg.get(self.adapter_id), dict) else {}
        glob_pat = str(acfg.get("handoff_glob", "workflow/playtest/**/*-handoff.json"))
        repo = repo_root.resolve()
        items: list[FeedbackItem] = []
        digest_refs: set[str] = set()

        for path in sorted(repo.glob(glob_pat)):
            if not path.is_file():
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                continue
            if doc.get("handoff_schema") != "PlaytestVerdictHandoff":
                continue
            source_ref = repo_relative_path(repo, path)
            created = str(doc.get("created_at", ""))
            dm = doc.get("digest_metrics") if isinstance(doc.get("digest_metrics"), dict) else {}
            digest_path = dm.get("digest_path")
            if isinstance(digest_path, str) and digest_path.strip():
                digest_refs.add(digest_path.strip())

            for rec in doc.get("recurring_issue_candidates") or []:
                if not isinstance(rec, str) or not rec.strip():
                    continue
                items.append(
                    normalize_feedback_item(
                        source_adapter=self.adapter_id,
                        source_ref=source_ref,
                        verbatim=rec.strip(),
                        observed_at=created or None,
                        tags=["recurring", "ai_playtest"],
                        severity="major",
                    )
                )

            for pv in doc.get("persona_verdicts") or []:
                if not isinstance(pv, dict):
                    continue
                persona_id = str(pv.get("persona_id", "persona"))
                for ff in pv.get("friction_findings") or []:
                    if not isinstance(ff, dict):
                        continue
                    desc = str(ff.get("description", "")).strip()
                    if not desc:
                        continue
                    raw_sev = str(ff.get("severity", "medium"))
                    severity = PLAYTEST_FRICTION_SEVERITY_MAP.get(raw_sev, "minor")
                    category = str(ff.get("category", "friction")).strip()
                    evidence_ref = str(ff.get("evidence_ref", "")).strip()
                    tick = evidence_ref or None
                    if not tick:
                        re_ex = pv.get("review_exercise") if isinstance(pv.get("review_exercise"), dict) else {}
                        ticks = re_ex.get("cited_evidence_ticks") or []
                        if isinstance(ticks, list) and ticks:
                            tick = str(ticks[0])
                    tags = [category, persona_id, "friction"]
                    items.append(
                        normalize_feedback_item(
                            source_adapter=self.adapter_id,
                            source_ref=source_ref,
                            verbatim=desc,
                            observed_at=created or None,
                            tags=tags,
                            severity=severity,
                            episode_digest_tick=tick,
                        )
                    )
        return items