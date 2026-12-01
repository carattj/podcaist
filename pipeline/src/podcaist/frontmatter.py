"""Tiny YAML front-matter writer/reader for the generated Astro posts.

Only a flat subset of YAML is supported: string scalars and lists of strings.
The writer is the single producer of front matter in this codebase, so the
parser only needs to read what we (and Astro's YAML parser) write.
"""

from __future__ import annotations

import re
from typing import Any


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def dump(data: dict[str, Any]) -> str:
    """Serialize a flat dict to YAML text (values: str / int / list[str])."""
    lines = []
    for key, value in data.items():
        if isinstance(value, (list, tuple)):
            if not value:
                lines.append(f"{key}: []")
                continue
            lines.append(f"{key}:")
            for item in value:
                lines.append(f'  - "{_escape(str(item))}"')
        elif isinstance(value, bool):
            lines.append(f"{key}: {'true' if value else 'false'}")
        else:
            lines.append(f'{key}: "{_escape(str(value))}"')
    return "\n".join(lines)


def _unescape(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            if nxt in ('"', "\\"):
                out.append(nxt)
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_scalar(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in inner.split(",")]
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        return _unescape(raw[1:-1])
    if raw in ("true", "false"):
        return raw == "true"
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    return raw


def parse(text: str) -> dict[str, Any]:
    """Parse front-matter text (without the --- fences) into a dict."""
    data: dict[str, Any] = {}
    current_list_key: str | None = None
    for line in text.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        m = re.match(r"^- (.+)$", line.strip())
        if m and current_list_key:
            data[current_list_key].append(_parse_scalar(m.group(1)))
            continue
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", line)
        if not m:
            continue
        key, raw = m.group(1), m.group(2)
        if raw == "":
            data[key] = []
            current_list_key = key
        else:
            data[key] = _parse_scalar(raw)
            current_list_key = None
    return data


def split_markdown(markdown: str) -> tuple[dict[str, Any], str]:
    """Split a full markdown file into (frontmatter_dict, body).

    Raises ValueError if no front-matter block is present.
    """
    if not markdown.startswith("---"):
        raise ValueError("markdown does not start with front matter")
    parts = markdown.split("---", 2)
    if len(parts) < 3:
        raise ValueError("unterminated front matter")
    return parse(parts[1]), parts[2].lstrip("\n")
