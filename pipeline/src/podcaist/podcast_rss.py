"""Build the podcast RSS (podcast.xml) and blog RSS (blog.xml).

Episodes are reconstructed from the committed posts (front matter) plus the
audio files in site/public/audio/, so feeds can always be regenerated from
the repository state alone.
"""

from __future__ import annotations

import email.utils
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from . import frontmatter, synthesize_audio
from .config import Settings


class RssError(RuntimeError):
    pass


@dataclass(frozen=True)
class Episode:
    date: str
    slug: str
    title: str
    description: str
    pub_date: datetime
    audio_path: Path | None
    audio_url: str
    audio_bytes: int
    duration: str
    image_url: str | None


def _parse_pub_date(raw: str) -> datetime:
    dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def scan_episodes(settings: Settings) -> list[Episode]:
    """Scan posts + audio dirs, newest first. Requires ffprobe for duration."""
    posts_dir = settings.paths.posts
    audio_dir = settings.paths.audio
    episodes: list[Episode] = []

    for md in sorted(posts_dir.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        try:
            meta, _body = frontmatter.split_markdown(text)
        except ValueError:
            raise RssError(f"unreadable front matter in {md.name}") from None
        date = md.name[:10]
        if not date or not meta.get("pubDate"):
            raise RssError(f"missing pubDate in {md.name}")

        audio_path = audio_dir / f"{date}.mp3"
        if audio_path.exists():
            duration = synthesize_audio.format_duration(
                synthesize_audio.probe_duration(settings.ffprobe_bin, audio_path)
            )
            audio_bytes = audio_path.stat().st_size
        else:
            duration = "0:00"
            audio_bytes = 0
            audio_path = None

        episode_art = audio_dir.parent / "episodes" / f"{date}.png"
        image_url = settings.site_url + f"/episodes/{date}.png" if episode_art.exists() else None

        episodes.append(
            Episode(
                date=date,
                slug=md.stem,
                title=str(meta.get("title", md.stem)),
                description=str(meta.get("description", "")),
                pub_date=_parse_pub_date(meta["pubDate"]),
                audio_path=audio_path,
                audio_url=settings.audio_url(date),
                audio_bytes=audio_bytes,
                duration=duration,
                image_url=image_url,
            )
        )

    episodes.sort(key=lambda e: e.pub_date, reverse=True)
    return episodes


def _rfc822(dt: datetime) -> str:
    return email.utils.format_datetime(dt.astimezone(timezone.utc), usegmt=True)


def build_podcast_rss(settings: Settings, episodes: list[Episode]) -> str:
    site = escape(settings.site_url)
    image = f"{settings.site_url}/cover.png"
    lines: list[str] = []
    lines.append('<?xml version="1.0" encoding="UTF-8"?>')
    lines.append(
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
        'xmlns:atom="http://www.w3.org/2005/Atom" xmlns:podcast="https://podcastindex.org/namespace/1.0">'
    )
    lines.append("  <channel>")
    lines.append(f"    <title>{escape(settings.podcast_title)}</title>")
    lines.append(f"    <link>{site}</link>")
    lines.append(f"    <language>{escape(settings.language)}</language>")
    lines.append(f"    <copyright>&#169; {escape(settings.author)}</copyright>")
    lines.append(f"    <description>{escape(settings.description)}</description>")
    lines.append(
        f'    <atom:link rel="self" type="application/rss+xml" href="{escape(settings.site_url)}/podcast.xml"/>'
    )
    lines.append(f"    <itunes:author>{escape(settings.author)}</itunes:author>")
    lines.append("    <itunes:owner>")
    lines.append(f"      <itunes:name>{escape(settings.author)}</itunes:name>")
    lines.append(f"      <itunes:email>{escape(settings.podcast_owner_email)}</itunes:email>")
    lines.append("    </itunes:owner>")
    lines.append(f'    <itunes:image href="{escape(image)}"/>')
    lines.append(f'    <itunes:category text="{escape(settings.podcast_category)}"/>')
    lines.append(f"    <itunes:explicit>{'true' if settings.podcast_explicit else 'false'}</itunes:explicit>")
    lines.append(f'    <podcast:locked owner="{escape(settings.podcast_owner_email)}">yes</podcast:locked>')

    for ep in episodes:
        if ep.audio_path is None:
            continue
        lines.append("    <item>")
        lines.append(f"      <title>{escape(ep.title)}</title>")
        lines.append(f"      <link>{escape(settings.post_url(ep.slug))}</link>")
        lines.append(f"      <guid isPermaLink=\"false\">podcaist-{ep.date}</guid>")
        lines.append(f"      <pubDate>{_rfc822(ep.pub_date)}</pubDate>")
        lines.append(f"      <description>{escape(ep.description)}</description>")
        lines.append(
            f'      <enclosure url="{escape(ep.audio_url)}" length="{ep.audio_bytes}" type="audio/mpeg"/>'
        )
        if ep.image_url:
            lines.append(f'      <itunes:image href="{escape(ep.image_url)}"/>')
        lines.append(f"      <itunes:duration>{ep.duration}</itunes:duration>")
        lines.append("    </item>")

    lines.append("  </channel>")
    lines.append("</rss>")
    return "\n".join(lines) + "\n"


def build_blog_rss(settings: Settings, episodes: list[Episode]) -> str:
    lines: list[str] = []
    lines.append('<?xml version="1.0" encoding="UTF-8"?>')
    lines.append('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">')
    lines.append("  <channel>")
    lines.append(f"    <title>{escape(settings.title)}</title>")
    lines.append(f"    <link>{escape(settings.site_url)}</link>")
    lines.append(f"    <description>{escape(settings.description)}</description>")
    lines.append(
        f'    <atom:link rel="self" type="application/rss+xml" href="{escape(settings.site_url)}/blog.xml"/>'
    )
    for ep in episodes:
        url = escape(settings.post_url(ep.slug))
        lines.append("    <item>")
        lines.append(f"      <title>{escape(ep.title)}</title>")
        lines.append(f"      <link>{url}</link>")
        lines.append(f"      <guid>{url}</guid>")
        lines.append(f"      <pubDate>{_rfc822(ep.pub_date)}</pubDate>")
        lines.append(f"      <description>{escape(ep.description)}</description>")
        lines.append("    </item>")
    lines.append("  </channel>")
    lines.append("</rss>")
    return "\n".join(lines) + "\n"


def validate_xml(text: str) -> None:
    try:
        ET.fromstring(text)
    except ET.ParseError as e:
        raise RssError(f"generated XML is not well-formed: {e}") from None


def write_feeds(settings: Settings) -> tuple[Path | None, Path, int]:
    """Regenerate feeds in site/public/.

    blog.xml is always written. podcast.xml is only written when the podcast
    is enabled AND at least one episode has audio (an empty channel feed
    would be invalid and useless).
    """
    episodes = scan_episodes(settings)
    blog = build_blog_rss(settings, episodes)
    validate_xml(blog)
    settings.paths.public.mkdir(parents=True, exist_ok=True)
    blog_path = settings.paths.public / "blog.xml"
    blog_path.write_text(blog, encoding="utf-8")

    podcast_path: Path | None = None
    if settings.podcast_enabled and any(e.audio_path is not None for e in episodes):
        podcast = build_podcast_rss(settings, episodes)
        validate_xml(podcast)
        podcast_path = settings.paths.public / "podcast.xml"
        podcast_path.write_text(podcast, encoding="utf-8")

    return podcast_path, blog_path, len(episodes)
