"""Feedback source adapters."""

from __future__ import annotations

from typing import Callable

from workflow.feedback.adapters import (
    ai_playtest,
    discord,
    itch_io,
    playtest_notes_forms,
    social_comment_threads,
    steam_forums,
    steam_reviews,
)
from workflow.feedback.adapters.base import FeedbackAdapter, NotConfigured

REGISTERED_ADAPTERS: dict[str, Callable[[], FeedbackAdapter]] = {
    "ai_playtest": ai_playtest.AiPlaytestAdapter,
    "playtest_notes_forms": playtest_notes_forms.PlaytestNotesFormsAdapter,
    "itch_io": itch_io.ItchIoAdapter,
    "steam_reviews": steam_reviews.SteamReviewsAdapter,
    "steam_forums": steam_forums.SteamForumsAdapter,
    "discord": discord.DiscordAdapter,
    "social_comment_threads": social_comment_threads.SocialCommentThreadsAdapter,
}

STUB_ADAPTER_IDS = frozenset(
    {"steam_reviews", "steam_forums", "discord", "social_comment_threads"}
)

__all__ = [
    "REGISTERED_ADAPTERS",
    "STUB_ADAPTER_IDS",
    "FeedbackAdapter",
    "NotConfigured",
]