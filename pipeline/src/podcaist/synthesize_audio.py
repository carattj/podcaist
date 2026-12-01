"""Synthesize the two-host episode with edge-tts and ffmpeg.

Real mode: one mp3 chunk per dialogue line (voice per speaker), then ffmpeg
concatenates and re-encodes to a compact mono mp3 with ID3 tags.
Dry-run mode: ffmpeg-generated silence chunks (no network, no TTS).
"""

from __future__ import annotations

import asyncio
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .config import Settings

AUDIO_BITRATE = "64k"
AUDIO_RATE = 44100


class AudioError(RuntimeError):
    pass


def _run(cmd: list[str]) -> None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise AudioError(
            f"{cmd[0]} not found - install ffmpeg (packages ffprobe with it)"
            " or set FFMPEG_BIN/FFPROBE_BIN"
        ) from None
    if proc.returncode != 0:
        raise AudioError(
            f"command failed ({proc.returncode}): {' '.join(cmd[:4])}...:\n{proc.stderr[-800:]}"
        )


def probe_duration(ffprobe_bin: str, path: Path) -> float:
    try:
        proc = subprocess.run(
            [
                ffprobe_bin,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise AudioError(
            f"{ffprobe_bin} not found - install ffmpeg (packages ffprobe with it)"
            " or set FFPROBE_BIN"
        ) from None
    if proc.returncode != 0:
        raise AudioError(f"ffprobe failed on {path}: {proc.stderr[-400:]}")
    try:
        return float(proc.stdout.strip())
    except ValueError as e:
        raise AudioError(f"could not parse duration for {path}: {proc.stdout!r}") from e


def format_duration(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60}:{total % 60:02d}"


def _voice_for(settings: Settings, speaker: str) -> str:
    return settings.hosts[speaker]["voice"]


SYNTH_ATTEMPTS = 3
SYNTH_BACKOFF_BASE = 2.0


async def _synth_line(text: str, voice: str, out: Path) -> None:
    """Synthesize one line, retrying transient service errors.

    edge-tts occasionally drops a connection before any audio arrives
    (ConnectionClosedBeforeAudio - documented as temporary/rate limiting).
    A fresh Communicate per attempt opens a fresh connection.
    """
    import edge_tts  # lazy: optional dependency in dry-run mode

    last_error: Exception | None = None
    for attempt in range(1, SYNTH_ATTEMPTS + 1):
        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(out))
            return
        except Exception as e:  # noqa: BLE001 - service errors are retryable
            last_error = e
            if attempt < SYNTH_ATTEMPTS:
                print(f"edge-tts attempt {attempt} failed for {voice!r}, retrying: {e}")
                await asyncio.sleep(SYNTH_BACKOFF_BASE * 2 ** (attempt - 1))
    raise AudioError(
        f"edge-tts failed after {SYNTH_ATTEMPTS} attempts for voice {voice!r}: {last_error}"
    )


def _silence_chunk(ffmpeg_bin: str, seconds: float, out: Path) -> None:
    _run(
        [
            ffmpeg_bin,
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={AUDIO_RATE}:cl=mono",
            "-t",
            f"{max(0.8, seconds):.2f}",
            "-ar",
            str(AUDIO_RATE),
            "-ac",
            "1",
            "-c:a",
            "libmp3lame",
            "-b:a",
            AUDIO_BITRATE,
            str(out),
            "-y",
        ]
    )


def _concat(ffmpeg_bin: str, chunks: list[Path], out: Path, title: str, artist: str) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for chunk in chunks:
            f.write(f"file '{chunk.as_posix()}'\n")
        list_path = Path(f.name)
    try:
        _run(
            [
                ffmpeg_bin,
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-ar",
                str(AUDIO_RATE),
                "-ac",
                "1",
                "-c:a",
                "libmp3lame",
                "-b:a",
                AUDIO_BITRATE,
                "-metadata",
                f"title={title}",
                "-metadata",
                f"artist={artist}",
                "-id3v2_version",
                "3",
                str(out),
                "-y",
            ]
        )
    finally:
        list_path.unlink(missing_ok=True)


def synthesize_episode(
    settings: Settings,
    *,
    date_str: str,
    script: list[dict[str, Any]],
    out_path: Path,
    title: str,
    stub: bool = False,
) -> dict[str, Any]:
    """Render the dialogue to an mp3 file. Returns duration metadata."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="podcaist-tts-") as tmp:
        tmp_dir = Path(tmp)
        chunks: list[Path] = []
        for i, turn in enumerate(script):
            chunk_path = tmp_dir / f"chunk_{i:03d}.mp3"
            speaker = turn["speaker"]
            line = turn["line"]
            if stub:
                seconds = len(line.split()) / 2.6 + 0.4
                _silence_chunk(settings.ffmpeg_bin, seconds, chunk_path)
            else:
                voice = _voice_for(settings, speaker)
                asyncio.run(_synth_line(line, voice, chunk_path))
            chunks.append(chunk_path)

        _concat(settings.ffmpeg_bin, chunks, out_path, title, settings.title)

    duration = probe_duration(settings.ffprobe_bin, out_path)
    return {"file": out_path, "bytes": out_path.stat().st_size, "duration": duration}
