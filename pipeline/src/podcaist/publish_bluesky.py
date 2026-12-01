"""Publish the daily digest to Bluesky via the atproto HTTP API."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from . import http
from .config import Settings

BSKY_BASE = "https://bsky.social/xrpc"
POST_LIMIT = 296  # hard ceiling below Bluesky's 300 to leave safety margin


class BlueskyError(RuntimeError):
    pass


def build_record(text: str, link: str) -> dict[str, Any]:
    """Compose the post record with a link facet (proper byte ranges)."""
    full = f"{text.strip()}\n\n{link}"
    while len(full) > POST_LIMIT:
        text = text.strip().rsplit(maxsplit=1)[0]
        full = f"{text}\n\n{link}"
        if not text:
            raise BlueskyError("episode link alone exceeds the Bluesky post limit")

    link_bytes = link.encode("utf-8")
    start = full.encode("utf-8").find(link_bytes)
    if start == -1:
        raise BlueskyError("link missing from composed post text")
    facet = {
        "index": {"byteStart": start, "byteEnd": start + len(link_bytes)},
        "features": [{"$type": "app.bsky.richtext.facet#link", "uri": link}],
    }
    return {
        "$type": "app.bsky.feed.post",
        "text": full,
        "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "langs": ["en-US"],
        "facets": [facet],
    }


def publish(settings: Settings, text: str, link: str) -> str:
    """Post the digest; returns the web URL of the created post."""
    from .config import require_secrets

    require_secrets(
        settings, "bluesky_identifier", "bluesky_app_password", "site_url"
    )
    record = build_record(text, link)

    session = http.json_request(
        f"{BSKY_BASE}/com.atproto.server.createSession",
        method="POST",
        payload={
            "identifier": settings.bluesky_identifier,
            "password": settings.bluesky_app_password,
        },
    )
    token = session.get("access_token")
    did = session.get("did")
    if not token or not did:
        raise BlueskyError("Bluesky createSession failed: no token/did in response")

    created = http.json_request(
        f"{BSKY_BASE}/com.atproto.repo.createRecord",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
        payload={
            "repo": did,
            "collection": "app.bsky.feed.post",
            "record": record,
        },
    )
    uri = created.get("uri") or ""
    rkey = uri.rsplit("/", 1)[-1] if uri else ""
    if not uri or not rkey:
        raise BlueskyError(f"unexpected createRecord response: {created}")
    return f"https://bsky.app/profile/{did}/post/{rkey}"
