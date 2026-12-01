"""Central configuration for the podcaist pipeline.

Identity/site metadata lives in ``site/site.config.json`` (shared with the
Astro site).  Secrets come from environment variables.  Repo paths are derived
from this file's location so the package works when run via ``uv run`` from
anywhere in the repo.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(RuntimeError):
    pass


def _default_root() -> Path:
    # pipeline/src/podcaist/config.py -> repo root
    return Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Paths:
    root: Path
    site: Path
    posts: Path
    audio: Path
    public: Path
    data: Path

    def ensure(self) -> None:
        for p in (self.posts, self.audio, self.data):
            p.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class Settings:
    site_url: str
    title: str
    tagline: str
    author: str
    description: str
    language: str
    podcast_title: str
    podcast_category: str
    podcast_explicit: bool
    podcast_owner_email: str
    hosts: dict[str, dict[str, str]]
    paths: Paths
    anthropic_key: str | None = field(default=None, repr=False)
    gemini_key: str | None = field(default=None, repr=False)
    podcast_enabled: bool = True
    claude_model: str = "claude-haiku-4-5"
    gemini_model: str = "gemini-4-hydrogen"
    tts_engine: str = "edge"
    tts_gemini_model: str = "gemini-3.1-flash-tts-preview"
    tts_gemini_voice_a: str = "Kore"
    tts_gemini_voice_b: str = "Puck"
    ffmpeg_bin: str = "ffmpeg"
    ffprobe_bin: str = "ffprobe"
    hf_api_base: str = "https://huggingface.co/api"

    @property
    def host_a(self) -> str:
        return self.hosts["a"]["name"]

    @property
    def host_b(self) -> str:
        return self.hosts["b"]["name"]

    def audio_url(self, date: str) -> str:
        return f"{self.site_url}/audio/{date}.mp3"

    def post_url(self, slug: str) -> str:
        return f"{self.site_url}/posts/{slug}"


def load(root: Path | None = None) -> Settings:
    root = Path(root or os.environ.get("PODCAIST_ROOT") or _default_root())
    config_file = root / "site" / "site.config.json"
    if not config_file.exists():
        raise ConfigError(f"site config not found: {config_file}")
    raw = json.loads(config_file.read_text(encoding="utf-8"))

    site = root / "site"
    paths = Paths(
        root=root,
        site=site,
        posts=site / "src" / "content" / "posts",
        audio=site / "public" / "audio",
        public=site / "public",
        data=root / "pipeline" / "data",
    )

    podcast = raw.get("podcast", {})
    hosts = raw.get("hosts", {})
    tts = raw.get("tts", {})

    def env(name: str) -> str | None:
        value = os.environ.get(name)
        return value or None

    return Settings(
        site_url=str(raw.get("siteUrl", "")).rstrip("/"),
        title=raw.get("title", "Podcaist"),
        tagline=raw.get("tagline", ""),
        author=raw.get("author", ""),
        description=raw.get("description", ""),
        language=raw.get("language", "en-us"),
        podcast_title=podcast.get("title", raw.get("title", "Podcaist")),
        podcast_category=podcast.get("category", "Technology"),
        podcast_explicit=bool(podcast.get("explicit", False)),
        podcast_owner_email=podcast.get("ownerEmail", ""),
        podcast_enabled=bool(podcast.get("enabled", True)),
        hosts=hosts,
        paths=paths,
        anthropic_key=env("ANTHROPIC_API_KEY"),
        gemini_key=env("GEMINI_API_KEY"),
        claude_model=os.environ.get("PODCAIST_CLAUDE_MODEL", "claude-haiku-4-5"),
        gemini_model=os.environ.get("PODCAIST_GEMINI_MODEL", "gemini-4-hydrogen"),
        tts_engine=str(tts.get("engine", "edge")).lower(),
        tts_gemini_model=str(tts.get("gemini_model", "gemini-3.1-flash-tts-preview")),
        tts_gemini_voice_a=str(tts.get("gemini_voice_a", "Kore")),
        tts_gemini_voice_b=str(tts.get("gemini_voice_b", "Puck")),
        ffmpeg_bin=os.environ.get("FFMPEG_BIN", "ffmpeg"),
        ffprobe_bin=os.environ.get("FFPROBE_BIN", "ffprobe"),
        hf_api_base=os.environ.get("PODCAIST_HF_API_BASE", "https://huggingface.co/api"),
    )
