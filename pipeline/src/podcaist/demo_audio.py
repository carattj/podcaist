"""Voice auditioning: turn a dialogue script into audio without the daily pipeline.

Script formats accepted by :func:`parse_script`:

* Simple text - one turn per line, prefixed with ``A:`` or ``B:`` (also the
  configured host names, case-insensitive).  Lines without a prefix are
  continuations of the previous turn - so wrapped chatbot output pastes
  cleanly.
* JSON array - the content-pack format ``[{"speaker": "a", "line": "..."}]``.
"""

from __future__ import annotations

import dataclasses
import json
import re
from pathlib import Path
from typing import Any

from . import synthesize_audio
from .config import Settings


class DemoScriptError(ValueError):
    pass


def _speaker_from_name(name: str, host_names: dict[str, str]) -> str | None:
    lowered = name.lower()
    for speaker, host_name in host_names.items():
        if host_name.lower() == lowered:
            return speaker
    return None


def parse_script(text: str, host_names: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Parse a dialogue script into turns of {"speaker": "a"|"b", "line": str}."""
    host_names = host_names or {}
    stripped = text.strip()
    if not stripped:
        raise DemoScriptError("script is empty")

    if stripped.startswith("["):
        try:
            raw = json.loads(stripped)
        except json.JSONDecodeError as e:
            raise DemoScriptError(f"script looks like JSON but is malformed: {e}") from None
        if not isinstance(raw, list) or not raw:
            raise DemoScriptError("JSON script must be a non-empty array of turns")
        turns: list[dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, dict):
                raise DemoScriptError(f"JSON turn must be an object: {item!r:.120}")
            speaker = str(item.get("speaker", "")).lower()
            line = str(item.get("line", "")).strip()
            if speaker not in ("a", "b") or not line:
                raise DemoScriptError(f"invalid JSON turn: {item!r:.120}")
            turns.append({"speaker": speaker, "line": line})
        return turns

    turns = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m = re.match(r"^(a|b)\s*:\s*(.*)$", line, re.IGNORECASE)
        speaker: str | None = None
        if m:
            speaker = m.group(1).lower()
            content = m.group(2).strip()
        else:
            m = re.match(r"^([A-Za-z][A-Za-z ]*?)\s*:\s*(.*)$", line)
            if m and _speaker_from_name(m.group(1), host_names):
                speaker = _speaker_from_name(m.group(1), host_names)
                content = m.group(2).strip()
        if speaker is not None:
            turns.append({"speaker": speaker, "line": content})
        elif turns:
            turns[-1]["line"] = (turns[-1]["line"] + " " + line).strip()
        else:
            raise DemoScriptError(
                f"first line must start with 'A:' or 'B:' (got: {line[:60]!r})"
            )

    if not turns:
        raise DemoScriptError("no dialogue lines found")
    return turns


def render_demo(
    settings: Settings,
    script: list[dict[str, Any]],
    out_path: Path,
    *,
    voice_a: str | None = None,
    voice_b: str | None = None,
    stub: bool = False,
    title: str = "Podcaist voice demo",
) -> dict[str, Any]:
    """Synthesize a script with optional Gemini voice overrides. Returns metadata."""
    hosts = dict(settings.hosts)
    if voice_a:
        hosts["a"] = {**hosts.get("a", {"name": "A"}), "voice": voice_a}
    if voice_b:
        hosts["b"] = {**hosts.get("b", {"name": "B"}), "voice": voice_b}
    effective = dataclasses.replace(settings, hosts=hosts)

    meta = synthesize_audio.synthesize_episode(
        effective,
        date_str="demo",
        script=script,
        out_path=out_path,
        title=title,
        stub=stub,
    )
    meta["voice_a"] = effective.hosts["a"]["voice"]
    meta["voice_b"] = effective.hosts["b"]["voice"]
    return meta
