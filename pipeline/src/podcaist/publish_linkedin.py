"""Best-effort LinkedIn publisher.

Requires a LinkedIn developer app with the "Share on LinkedIn" product and a
member access token (see SETUP.md).  Access tokens expire (~60 days): when
expired, the pipeline skips LinkedIn with a warning instead of failing.
"""

from __future__ import annotations

import json
import os
from typing import Any

from . import http
from .config import Settings

POSTS_URL = "https://api.linkedin.com/rest/posts"
DEFAULT_API_VERSION = "202601"


class LinkedInError(RuntimeError):
    pass


def build_payload(author_urn: str, commentary: str, link: str) -> dict[str, Any]:
    return {
        "author": author_urn,
        "commentary": f"{commentary.strip()}\n\n{link}"[:2950],
        "visibility": "PUBLIC",
        "distribution": {
            "feedDistribution": "MAIN_FEED",
            "targetEntities": [],
            "thirdPartyDistributionChannels": [],
        },
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False,
    }


def publish(settings: Settings, commentary: str, link: str) -> str:
    from .config import require_secrets

    require_secrets(settings, "linkedin_access_token", "linkedin_author_urn")
    api_version = os.environ.get("LINKEDIN_API_VERSION", DEFAULT_API_VERSION)
    payload = build_payload(settings.linkedin_author_urn, commentary, link)
    status, headers, body = http.raw_request(
        POSTS_URL,
        method="POST",
        headers={
            "Authorization": f"Bearer {settings.linkedin_access_token}",
            "Content-Type": "application/json",
            "LinkedIn-Version": api_version,
            "X-Restli-Protocol-Version": "2.0.0",
        },
        data=json.dumps(payload).encode("utf-8"),
    )
    if status not in (200, 201):
        raise LinkedInError(f"LinkedIn post failed ({status}): {body.decode('utf-8')[:300]}")
    urn = headers.get("x-restli-id") or headers.get("X-Restli-Id") or ""
    if urn:
        return f"https://www.linkedin.com/feed/update/{urn}"
    return "https://www.linkedin.com/feed/"
