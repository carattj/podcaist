"""Publish the episode to YouTube: render a video and upload via the Data API.

Flow: refresh OAuth token -> ffmpeg static-cover render -> resumable upload
-> set thumbnail.  The one-time OAuth dance is handled by ``auth_youtube``.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import urllib.parse
from pathlib import Path
from typing import Any

from . import http
from .config import Settings

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
YOUTUBE_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
CATEGORY_TECH = "28"  # Science & Technology

TITLE_LIMIT = 100


class YouTubeError(RuntimeError):
    pass


def refresh_access_token(settings: Settings) -> str:
    from .config import require_secrets

    require_secrets(settings, "google_client_id", "google_client_secret", "youtube_refresh_token")
    form = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "refresh_token": settings.youtube_refresh_token,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
        }
    ).encode("utf-8")
    status, _headers, body = http.raw_request(
        TOKEN_URL,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=form,
    )
    data = json.loads(body.decode("utf-8"))
    if status != 200 or not data.get("access_token"):
        raise YouTubeError(f"token refresh failed ({status}): {body.decode('utf-8')[:300]}")
    return data["access_token"]


def render_video(settings: Settings, audio_path: Path, image_path: Path, out_path: Path) -> None:
    """Render a 1280x720 static-image video from the episode audio."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        settings.ffmpeg_bin,
        "-loop", "1",
        "-i", str(image_path),
        "-i", str(audio_path),
        "-vf",
        "scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
        "-shortest",
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", "28",
        "-c:a", "aac",
        "-b:a", "96k",
        "-movflags", "+faststart",
        str(out_path),
        "-y",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise YouTubeError(f"ffmpeg video render failed:\n{proc.stderr[-800:]}")


def upload_video(
    settings: Settings,
    video_path: Path,
    *,
    access_token: str,
    title: str,
    description: str,
) -> str:
    """Resumable upload; returns the video id."""
    title = title.strip()[:TITLE_LIMIT]
    metadata = {
        "snippet": {
            "title": title,
            "description": description[:4900],
            "categoryId": CATEGORY_TECH,
            "defaultLanguage": "en",
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    init_url = f"{UPLOAD_URL}?uploadType=resumable&part=snippet,status"
    status, headers, body = http.raw_request(
        init_url,
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "X-Upload-Content-Length": str(video_path.stat().st_size),
            "X-Upload-Content-Type": "video/mp4",
        },
        data=json.dumps(metadata).encode("utf-8"),
    )
    if status != 200:
        raise YouTubeError(f"upload init failed ({status}): {body.decode('utf-8')[:300]}")
    location = headers.get("Location") or headers.get("location")
    if not location:
        raise YouTubeError("upload init returned no Location header")

    status, _headers, body = http.raw_request(
        location,
        method="PUT",
        headers={"Content-Type": "video/mp4"},
        data=video_path.read_bytes(),
    )
    data: dict[str, Any] = json.loads(body.decode("utf-8") if body else "{}")
    if status not in (200, 201) or not data.get("id"):
        raise YouTubeError(f"upload failed ({status}): {body.decode('utf-8')[:300]}")
    return data["id"]


def set_thumbnail(settings: Settings, video_id: str, thumb_path: Path, access_token: str) -> None:
    status, _headers, body = http.raw_request(
        f"{THUMBNAIL_URL}?videoId={video_id}",
        method="POST",
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "image/png",
        },
        data=thumb_path.read_bytes(),
    )
    if status not in (200, 201):
        raise YouTubeError(f"thumbnail upload failed ({status}): {body.decode('utf-8')[:200]}")


def publish(
    settings: Settings,
    *,
    title: str,
    description: str,
    audio_path: Path,
    date_str: str,
) -> str:
    """Render + upload today's episode. Returns the YouTube watch URL."""
    from . import cover_art

    access_token = refresh_access_token(settings)
    cover_path = settings.paths.public / "cover.png"
    if not cover_path.exists():
        raise YouTubeError(f"cover art missing: {cover_path}")

    with tempfile.TemporaryDirectory(prefix="podcaist-yt-") as tmp:
        video_path = Path(tmp) / f"{date_str}.mp4"
        image_path = Path(tmp) / f"{date_str}.png"
        try:
            cover_art.render_youtube_banner(date_str, image_path)
        except Exception as e:
            print(f"warning: dated banner failed ({e}); falling back to static cover")
            image_path = cover_path
        render_video(settings, audio_path, image_path, video_path)
        video_id = upload_video(
            settings,
            video_path,
            access_token=access_token,
            title=title,
            description=description,
        )
        try:
            set_thumbnail(settings, video_id, image_path, access_token)
        except YouTubeError as e:
            print(f"warning: thumbnail not set: {e}")
    return f"https://www.youtube.com/watch?v={video_id}"
