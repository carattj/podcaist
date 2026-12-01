"""Compose and write the daily Astro post (markdown + YAML front matter)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import frontmatter
from .config import Settings


def slugify(text: str, max_words: int = 6) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return "-".join(words[:max_words]).strip("-") or "digest"


def post_stem(date_str: str, title: str) -> str:
    return f"{date_str}-{slugify(title)}"


def find_post(settings: Settings, date_str: str) -> Path | None:
    for md in settings.paths.posts.glob(f"{date_str}-*.md"):
        return md
    return None


def compose_markdown(
    settings: Settings, date_str: str, pack: dict[str, Any], now: datetime | None = None, with_audio: bool | None = None
) -> tuple[str, str]:
    """Return (filename_stem, full_markdown) for today's post."""
    stem = post_stem(date_str, pack["title"])
    now = now or datetime.now(timezone.utc)
    if with_audio is None:
        with_audio = settings.podcast_enabled
    meta = {
        "title": pack["title"],
        "description": pack["description"],
        "pubDate": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "tags": ["huggingface", "trends", "daily-digest"],
    }
    if with_audio:
        meta["audio"] = f"{date_str}.mp3"
    body = pack["post_body"].strip() + "\n"
    markdown = f"---\n{frontmatter.dump(meta)}\n---\n\n{body}"
    return stem, markdown


def write_post(settings: Settings, date_str: str, pack: dict[str, Any], with_audio: bool | None = None) -> Path:
    settings.paths.ensure()
    stem, markdown = compose_markdown(settings, date_str, pack, with_audio=with_audio)
    path = settings.paths.posts / f"{stem}.md"
    path.write_text(markdown, encoding="utf-8")
    return path
