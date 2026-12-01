"""Minimal stdlib HTTP JSON client (no third-party dependencies).

The whole pipeline deliberately avoids heavy SDKs; everything talks plain
JSON over HTTPS.  Calls retry with exponential backoff on transient errors.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "podcaist/0.1"
TIMEOUT = 60
RETRIES = 3


class HttpError(RuntimeError):
    def __init__(self, status: int, body: str, url: str) -> None:
        super().__init__(f"HTTP {status} for {url}: {body[:400]}")
        self.status = status
        self.body = body
        self.url = url


def _open(req: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read()


def json_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    payload: Any = None,
    timeout: int = TIMEOUT,
    retries: int = RETRIES,
) -> Any:
    """Perform a JSON request, retrying on 5xx / 429 / network errors."""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    last_error: Exception | None = None
    for attempt in range(max(1, retries)):
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            body = _open(req)
            if not body:
                return None
            return json.loads(body.decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                last_error = HttpError(e.code, body, url)
            else:
                raise HttpError(e.code, body, url) from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt >= retries - 1:
                raise
            last_error = e
        time.sleep(2**attempt)
    raise last_error  # type: ignore[misc]


def raw_request(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = 900,
) -> tuple[int, Any, bytes]:
    """Perform a raw request, returning (status, response_headers, body_bytes).

    Unlike :func:`json_request`, non-2xx statuses do not raise; callers decide.
    Used by the YouTube resumable upload flow which needs response headers.
    """
    req = urllib.request.Request(
        url,
        data=data,
        headers=headers or {"User-Agent": USER_AGENT},
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read()
