"""One-time Google user consent on a loopback listener behind Tailscale Serve."""

from __future__ import annotations

import hmac
import os
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import parse_qs, urlsplit

from spine.adapters.google_calendar import CalendarError

SCOPES = ["https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.calendarlist.readonly"]


def authorize(client_file: Path, uri: str, port: int, output: Path):
    address = urlsplit(uri)
    if (
        address.scheme != "https"
        or not address.hostname
        or not address.hostname.endswith(".ts.net")
        or address.username
        or address.password
        or address.query
        or address.fragment
        or address.path != "/google/callback"
    ):
        raise CalendarError("register an exact HTTPS tailnet redirect URI ending in /google/callback")
    if output.exists():
        raise CalendarError("credential file already exists")
    try:
        from google_auth_oauthlib.flow import Flow
    except ImportError as exc:
        raise CalendarError("install spine-ledger[google-calendar] for Google consent") from exc
    flow = Flow.from_client_secrets_file(client_file, scopes=SCOPES, redirect_uri=uri, autogenerate_code_verifier=True)
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    response = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # The query string contains the one-time authorization code.

        def do_GET(self):
            path = urlsplit(self.path)
            query = parse_qs(path.query)
            supplied = query.get("state", [])
            if path.path != address.path or len(supplied) != 1 or not hmac.compare_digest(supplied[0].encode(), state.encode()):
                self.send_error(400)
                return
            response["code"] = query.get("code", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(b"Return to the Spine command for the result.")

    with HTTPServer(("127.0.0.1", port), Callback) as server:
        server.timeout = 1
        print("Open this link on a device connected to the tailnet:\n" + url, flush=True)
        deadline = time.monotonic() + 300
        while not response and time.monotonic() < deadline:
            server.handle_request()
    if not response.get("code"):
        raise CalendarError("consent timed out or was declined")
    try:
        flow.fetch_token(code=response["code"])
        credentials = flow.credentials
        if not credentials.refresh_token:
            raise CalendarError("offline grant unavailable")
    except Exception as exc:
        raise CalendarError("Google did not confirm an offline grant") from exc
    with NamedTemporaryFile(mode="w", dir=output.parent) as temp:
        temp.write(credentials.to_json())
        temp.flush()
        os.fsync(temp.fileno())
        os.link(temp.name, output)  # Atomic, 0600, and never overwrites an existing credential.
