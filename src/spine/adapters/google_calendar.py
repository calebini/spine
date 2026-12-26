"""Google Calendar v3 transport for the one-calendar pilot."""

from __future__ import annotations

import json
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener


class CalendarError(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class GoogleCalendar:
    def __init__(self, token: str):
        if not token:
            raise CalendarError("Google access token unavailable")
        self.token = token
        self.opener = build_opener(_NoRedirect())

    def request(self, method, path, body=None, *, etag=None, missing_ok=False):
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        if etag is not None:
            headers["If-Match"] = etag
        request = Request(
            "https://www.googleapis.com/calendar/v3/" + path,
            method=method,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            with self.opener.open(request, timeout=15) as result:
                data = result.read()
                return json.loads(data) if data else {}
        except HTTPError as exc:
            if missing_ok and exc.code == 404:
                return None
            raise CalendarError(f"Google Calendar {method} returned HTTP {exc.code}") from exc

    def destination(self, calendar):
        meta = self.request("GET", "users/me/calendarList/" + quote(calendar, safe=""))
        if (
            calendar == "primary"
            or meta.get("primary")
            or meta.get("deleted")
            or meta.get("id") != calendar
            or meta.get("accessRole") not in {"writer", "owner"}
        ):
            raise CalendarError("a writable dedicated secondary calendar ID is required")
        return meta["timeZone"]

    @staticmethod
    def path(calendar, event=None):
        path = "calendars/" + quote(calendar, safe="") + "/events"
        return path if event is None else path + "/" + quote(event, safe="")

    def get(self, calendar, event):
        return self.request("GET", self.path(calendar, event), missing_ok=True)

    def write(self, calendar, event, body, existing):
        if existing is None:
            return self.request("POST", self.path(calendar) + "?sendUpdates=none", {"id": event, **body})
        etag = existing.get("etag")
        if not etag:
            raise CalendarError("Google event version unavailable")
        method = "DELETE" if body is None else "PATCH"
        return self.request(method, self.path(calendar, event) + "?sendUpdates=none", body, etag=etag)
