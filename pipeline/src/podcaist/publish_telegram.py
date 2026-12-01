"""Publish the episode to a Telegram channel with native inline audio.

Requires a bot created via @BotFather and added as an admin to a public
channel (see SETUP.md).  Uses the Bot API ``sendAudio`` with the dated
episode art as the audio thumbnail (JPEG, converted via ffmpeg - Telegram
does not accept PNG thumbnails).  Skips gracefully when unconfigured.
"""

from __future__ import annotations

import html
import json
import subprocess
import tempfile
import uuid
from pathlib import Path

from . import http
from .config import Settings

CAPTION_LIMIT = 1024
THUMBNAIL_MAX_BYTES = 200 * 1024


class TelegramError(RuntimeError):
    pass


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def build_caption(title: str, body: str, link: str, limit: int = CAPTION_LIMIT) -> str:
    """Compose the HTML caption: bold title, digest body, episode link.

    Length is enforced on the plain text (excluding HTML tags), conservative
    relative to Telegram's 1024-char after-entities limit.
    """
    title = (title or "").strip()
    body = (body or "").strip()
    link = (link or "").strip()

    overhead = 4  # two "\n\n" separators
    if len(title) + len(body) + len(link) + overhead > limit and body:
        max_body = limit - len(title) - len(link) - overhead - 1
        body = body[: max(max_body, 0)].rstrip() + "\u2026"

    parts = [f"<b>{_escape(title)}</b>"]
    if body:
        parts.append(_escape(body))
    if link:
        parts.append(_escape(link))
    return "\n\n".join(parts)


def multipart_encode(
    fields: dict[str, str],
    files: dict[str, tuple[str, bytes, str]],
) -> tuple[bytes, str]:
    """Build a multipart/form-data body with stdlib only."""
    boundary = "----podcaist" + uuid.uuid4().hex
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"'
                f"\r\n\r\n{value}\r\n"
            ).encode("utf-8")
        )
    for name, (filename, data, content_type) in files.items():
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}";'
                f' filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'
            ).encode("utf-8")
        )
        parts.append(data)
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), boundary


def jpeg_thumbnail(settings: Settings, art_path: Path, max_bytes: int = THUMBNAIL_MAX_BYTES) -> bytes | None:
    """Convert the episode art PNG to a JPEG thumbnail (or None on failure)."""
    if not art_path.exists():
        return None
    try:
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            thumb_path = Path(f.name)
        try:
            proc = subprocess.run(
                [settings.ffmpeg_bin, "-y", "-i", str(art_path), "-q:v", "5", str(thumb_path)],
                capture_output=True,
            )
            if proc.returncode != 0:
                return None
            data = thumb_path.read_bytes()
        finally:
            thumb_path.unlink(missing_ok=True)
        return data if data.startswith(b"\xff\xd8") and len(data) <= max_bytes else None
    except Exception:
        return None


def publish(
    settings: Settings,
    *,
    title: str,
    performer: str,
    caption: str,
    audio_path: Path,
    art_path: Path,
) -> str:
    """Send the episode audio; returns the t.me permalink when available."""
    from .config import require_secrets

    require_secrets(settings, "telegram_bot_token", "telegram_chat")
    if not audio_path.exists():
        raise TelegramError(f"episode audio missing: {audio_path}")

    fields = {
        "chat_id": settings.telegram_chat or "",
        "caption": caption,
        "parse_mode": "HTML",
        "title": (title or "").strip()[:64],
        "performer": (performer or "").strip()[:64],
    }
    files: dict[str, tuple[str, bytes, str]] = {
        "audio": (audio_path.name, audio_path.read_bytes(), "audio/mpeg"),
    }
    thumb = jpeg_thumbnail(settings, art_path)
    if thumb is None:
        print("warning: no Telegram thumbnail (art missing or JPEG conversion failed)")
    else:
        files["thumbnail"] = ("thumbnail.jpg", thumb, "image/jpeg")

    body, boundary = multipart_encode(fields, files)
    status, _headers, response = http.raw_request(
        f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendAudio",
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        data=body,
    )
    data = json.loads(response.decode("utf-8") or "{}")
    if status != 200 or not data.get("ok"):
        raise TelegramError(
            f"sendAudio failed ({status}): {data.get('description') or response[:200]!r}"
        )
    result = data.get("result") or {}
    message_id = result.get("message_id")
    username = (result.get("chat") or {}).get("username")
    if username and message_id:
        return f"https://t.me/{username}/{message_id}"
    return "sent"


def send_message(settings: Settings, text: str) -> str:
    """Send a plain HTML message (lite mode notification: DM or channel).

    Used when there is no episode audio - e.g. the daily post digest sent to
    your personal chat.
    """
    from .config import require_secrets

    require_secrets(settings, "telegram_bot_token", "telegram_chat")
    payload = {
        "chat_id": settings.telegram_chat or "",
        "text": text,
        "parse_mode": "HTML",
    }
    status, _headers, response = http.raw_request(
        f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
        method="POST",
        headers={"Content-Type": "application/json"},
        data=json.dumps(payload).encode("utf-8"),
    )
    data = json.loads(response.decode("utf-8") or "{}")
    if status != 200 or not data.get("ok"):
        raise TelegramError(
            f"sendMessage failed ({status}): {data.get('description') or response[:200]!r}"
        )
    result = data.get("result") or {}
    message_id = result.get("message_id")
    username = (result.get("chat") or {}).get("username")
    if username and message_id:
        return f"https://t.me/{username}/{message_id}"
    return "sent"
