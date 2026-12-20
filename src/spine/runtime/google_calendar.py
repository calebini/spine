"""Trusted-local Family Loop calendar pilot. One reconciliation per sync invocation."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from spine.adapters.google_calendar import CalendarError, GoogleCalendar
from spine.core.errors import SpineValidationError
from spine.ledger import connect
from spine.runtime.google_calendar_consent import authorize
from spine.services.google_calendar import bind, sync


def google_client():
    filename = os.environ.get("SPINE_GOOGLE_AUTHORIZED_USER_FILE")
    if filename:
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
        except ImportError as exc:
            raise CalendarError("install spine-ledger[google-calendar] to refresh a Google user grant") from exc
        try:
            credentials = Credentials.from_authorized_user_file(filename)
            credentials.refresh(Request())
        except Exception as exc:
            raise CalendarError("could not refresh the configured Google user grant") from exc
        return GoogleCalendar(credentials.token)
    return GoogleCalendar(os.environ.get("SPINE_GOOGLE_ACCESS_TOKEN", ""))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, help="existing pilot ledger")
    sub = parser.add_subparsers(dest="command", required=True)
    consent = sub.add_parser("authorize", help="obtain an offline user grant through a tailnet-only HTTPS callback")
    consent.add_argument("--client-file", type=Path, required=True)
    consent.add_argument("--redirect-uri", required=True)
    consent.add_argument("--port", type=int, default=8765, help="loopback port behind Tailscale Serve")
    consent.add_argument("--output", type=Path, required=True)
    setup = sub.add_parser("bind", help="bind two group-owned items to a dedicated existing calendar")
    for name in ("group", "actor", "calendar", "class-id", "pickup-id"):
        setup.add_argument("--" + name, required=True)
    sub.add_parser("sync", help="publish current Spine facts once")
    args = parser.parse_args(argv)
    try:
        if args.command == "authorize":
            authorize(args.client_file, args.redirect_uri, args.port, args.output)
            print("Google credential saved.")
            return 0
        if args.db is None:
            parser.error("--db is required for bind and sync")
        path = args.db.resolve(strict=True)
        # One local publisher per ledger across restarts and overlapping invocations.
        with path.with_name(path.name + ".google-calendar.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with closing(connect(path)) as db:
                if args.command == "bind":
                    bind(
                        db,
                        google_client(),
                        group=args.group,
                        actor=args.actor,
                        calendar=args.calendar,
                        class_id=args.class_id,
                        pickup_id=args.pickup_id,
                    )
                    result = {"status": "bound"}
                else:
                    result = sync(db, google_client)
            print(json.dumps(result))
        return int(any(isinstance(value, dict) and "error" in value for value in result.values()))
    except BlockingIOError:
        print("another calendar publish is running", file=sys.stderr)
    except (CalendarError, SpineValidationError, OSError, sqlite3.Error, ZoneInfoNotFoundError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
