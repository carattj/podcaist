"""Fetch top Hugging Face trends via the public API.

Sources:
  * /api/models     sorted by trendingScore
  * /api/datasets   sorted by trendingScore
  * /api/spaces     sorted by trendingScore
  * /api/daily_papers

The result is a compact JSON archive committed to ``pipeline/data/``.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from . import http
from .config import Settings

MODELS_LIMIT = 10
DATASETS_LIMIT = 5
SPACES_LIMIT = 5
PAPERS_LIMIT = 5


def _url(settings: Settings, path: str, **params: Any) -> str:
    from urllib.parse import urlencode

    base = settings.hf_api_base.rstrip("/") + path
    qs = urlencode({k: v for k, v in params.items() if v is not None})
    return f"{base}?{qs}" if qs else base


def _num(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _model_url(model_id: str) -> str:
    return f"https://huggingface.co/{model_id}"


def _dataset_url(dataset_id: str) -> str:
    return f"https://huggingface.co/datasets/{dataset_id}"


def _space_url(space_id: str) -> str:
    return f"https://huggingface.co/spaces/{space_id}"


def _paper_url(paper_id: str) -> str:
    return f"https://huggingface.co/papers/{paper_id}"


def parse_models(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize raw /api/models entries into compact trend records."""
    out = []
    for it in items:
        repo_id = it.get("id") or it.get("modelId") or ""
        if not repo_id:
            continue
        out.append(
            {
                "id": repo_id,
                "url": _model_url(repo_id),
                "likes": _num(it.get("likes")),
                "downloads": _num(it.get("downloads") or it.get("downloadsAllTime")),
                "pipeline_tag": it.get("pipeline_tag"),
                "trending_score": it.get("trendingScore"),
                "created_at": it.get("createdAt"),
                "tags": [t for t in (it.get("tags") or []) if isinstance(t, str)][:12],
            }
        )
    return out


def parse_datasets(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        repo_id = it.get("id") or ""
        if not repo_id:
            continue
        out.append(
            {
                "id": repo_id,
                "url": _dataset_url(repo_id),
                "likes": _num(it.get("likes")),
                "downloads": _num(it.get("downloads") or it.get("downloadsAllTime")),
                "trending_score": it.get("trendingScore"),
                "tags": [t for t in (it.get("tags") or []) if isinstance(t, str)][:12],
            }
        )
    return out


def parse_spaces(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for it in items:
        repo_id = it.get("id") or ""
        if not repo_id:
            continue
        out.append(
            {
                "id": repo_id,
                "url": _space_url(repo_id),
                "likes": _num(it.get("likes")),
                "sdk": it.get("sdk"),
                "trending_score": it.get("trendingScore"),
                "tags": [t for t in (it.get("tags") or []) if isinstance(t, str)][:12],
            }
        )
    return out


def parse_papers(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize /api/daily_papers entries.

    Each entry nests a ``paper`` object; upvotes may live at either level
    depending on API revision, so both are checked.
    """
    out = []
    for it in items:
        paper = it.get("paper") or {}
        paper_id = paper.get("id") or it.get("paperId") or ""
        title = paper.get("title") or it.get("title") or ""
        if not paper_id and not title:
            continue
        authors = [
            a.get("name") for a in (paper.get("authors") or []) if isinstance(a, dict) and a.get("name")
        ]
        out.append(
            {
                "id": paper_id,
                "url": _paper_url(paper_id) if paper_id else "",
                "title": title,
                "upvotes": _num(it.get("upvotes") or paper.get("upvotes")),
                "summary": (paper.get("summary") or it.get("summary") or "")[:1500],
                "authors": authors[:6],
                "published_at": paper.get("publishedAt") or it.get("publishedAt"),
            }
        )
    return out


def _fetch_json(settings: Settings, path: str, **params: Any) -> Any:
    url = _url(settings, path, **params)
    return http.json_request(url)


def fetch_trends(settings: Settings, day: date | None = None) -> dict[str, Any]:
    """Fetch all trend sources and return the archive record for ``day``."""
    day = day or datetime.now(timezone.utc).date()
    params = {"sort": "trendingScore", "direction": -1, "limit": MODELS_LIMIT}

    models = parse_models(_fetch_json(settings, "/models", **params) or [])

    ds_params = {"sort": "trendingScore", "direction": -1, "limit": DATASETS_LIMIT}
    datasets = parse_datasets(_fetch_json(settings, "/datasets", **ds_params) or [])
    spaces = parse_spaces(_fetch_json(settings, "/spaces", **ds_params) or [])

    papers_raw = _fetch_json(settings, "/daily_papers", day=day.isoformat()) or []
    papers = parse_papers(papers_raw)
    papers.sort(key=lambda p: p["upvotes"], reverse=True)
    papers = papers[:PAPERS_LIMIT]

    if not models and not datasets and not spaces and not papers:
        raise RuntimeError("all Hugging Face trend sources returned empty payloads")

    return {
        "date": day.isoformat(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "models": models,
        "datasets": datasets,
        "spaces": spaces,
        "papers": papers,
    }
