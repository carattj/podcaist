"""Investigation step: fetch the README pages of the top HF items.

The podcast's "search" half of the 2-step digest: for the top 3 models,
3 datasets and 3 Spaces of the day, fetch the repo README (the source page),
strip badge noise, truncate to a budget, and skip anything unavailable.
Paper abstracts need no fetching - they arrive with the trends payload.
"""

from __future__ import annotations

from typing import Any

from . import http

CARD_CHAR_BUDGET = 4000
TOP_MODELS = 3
TOP_DATASETS = 3
TOP_SPACES = 3


def _readme_url(kind: str, repo_id: str) -> str:
    prefix = "" if kind == "models" else f"{kind}/"
    return f"https://huggingface.co/{prefix}{repo_id}/raw/main/README.md"


def clean_card(raw: str) -> str:
    """Truncate a README and strip badge/image noise lines."""
    kept = []
    for line in raw.splitlines():
        stripped = line.strip()
        if (
            stripped.startswith("[!")
            or "<img" in stripped
            or "img.shields.io" in stripped
            or "huggingface.co/badge" in stripped
        ):
            continue
        kept.append(line)
    return "\n".join(kept).strip()[:CARD_CHAR_BUDGET]


def fetch_cards(settings: Any, trends: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """Fetch READMEs for the day's top items. Returns (cards, skipped)."""
    cards: dict[str, str] = {}
    skipped: list[str] = []

    targets: list[tuple[str, str]] = []
    for m in trends.get("models", [])[:TOP_MODELS]:
        targets.append((m["id"], _readme_url("models", m["id"])))
    for d in trends.get("datasets", [])[:TOP_DATASETS]:
        targets.append((d["id"], _readme_url("datasets", d["id"])))
    for s in trends.get("spaces", [])[:TOP_SPACES]:
        targets.append((s["id"], _readme_url("spaces", s["id"])))

    for repo_id, url in targets:
        try:
            raw = http.get_text(url)
        except Exception:
            skipped.append(repo_id)
            continue
        card = clean_card(raw)
        if card:
            cards[repo_id] = card
        else:
            skipped.append(repo_id)

    print(
        f"investigation: {len(cards)} source pages fetched, "
        f"{len(skipped)} skipped" + (f" ({', '.join(skipped)})" if skipped else "")
    )
    return cards, skipped
