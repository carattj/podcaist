"""One-time local helper to obtain a long-lived YouTube refresh token.

Usage (on your laptop, once):

    uv run --project pipeline podcaist auth-youtube

Requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in the environment
(from a Google Cloud OAuth client of type "Web application" with redirect
URI ``http://localhost:8975`` - see SETUP.md).  Opens the browser, waits for
the consent callback, prints the refresh token to store as the
YOUTUBE_REFRESH_TOKEN secret.
"""

from __future__ import annotations

import json
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import http
from .config import Settings
from .publish_youtube import TOKEN_URL, YOUTUBE_SCOPE

PORT = 8975


def _auth_url(client_id: str) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": f"http://localhost:{PORT}",
        "response_type": "code",
        "scope": YOUTUBE_SCOPE,
        "access_type": "offline",
        "prompt": "consent",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


def run(settings: Settings) -> str:
    from .config import require_secrets

    require_secrets(settings, "google_client_id", "google_client_secret")
    code_holder: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - http.server API
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            code = qs.get("code", [""])[0]
            code_holder["code"] = code
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = (
                "<h2>podcaist: consent received</h2><p>You can close this tab "
                "and go back to your terminal.</p>"
                if code
                else "<h2>podcaist: no code received</h2>"
            )
            self.wfile.write(msg.encode("utf-8"))

        def log_message(self, *args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", PORT), Handler)
    url = _auth_url(settings.google_client_id or "")
    print(f"Opening browser for Google consent:\n  {url}\n")
    try:
        webbrowser.open(url)
    except Exception:
        print("Could not open a browser; open the URL above manually.")

    timer = threading.Timer(300, server.shutdown)  # give up after 5 minutes
    timer.daemon = True
    timer.start()
    server.serve_forever()
    server.server_close()
    timer.cancel()

    code = code_holder.get("code")
    if not code:
        raise RuntimeError("no OAuth code received (timeout or denied consent)")

    form = urllib.parse.urlencode(
        {
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": f"http://localhost:{PORT}",
            "grant_type": "authorization_code",
        }
    ).encode("utf-8")
    status, _headers, body = http.raw_request(
        TOKEN_URL,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data=form,
    )
    data = json.loads(body.decode("utf-8"))
    if status != 200 or not data.get("refresh_token"):
        raise RuntimeError(
            "token exchange failed: "
            + (data.get("error_description") or body.decode("utf-8")[:300])
        )
    return data["refresh_token"]
