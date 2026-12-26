"""Exercise the actual pilot CLI, SQLite ledger and Google HTTP requests across restarts."""

import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit

import pytest

from spine.commands import handle
from spine.runtime.google_calendar import main
from tests import test_trusted_web_runtime as web


class CalendarEndpoint:
    def __init__(self):
        self.events = {}
        self.writes = []
        self.lose_reply = False

    def open(self, request, timeout):
        path = unquote(urlsplit(request.full_url).path)
        assert request.get_header("Authorization") == "Bearer test-only"
        if path == "/calendar/v3/users/me/calendarList/family@calendar":
            return io.BytesIO(b'{"id":"family@calendar","accessRole":"owner","timeZone":"America/Toronto"}')
        prefix = "/calendar/v3/calendars/family@calendar/events"
        assert path == prefix or path.startswith(prefix + "/")
        event = path.removeprefix(prefix).strip("/")
        method = request.get_method()
        if method == "GET":
            if event not in self.events:
                raise HTTPError(path, 404, "absent", {}, None)
            return io.BytesIO(json.dumps(self.events[event]).encode())
        assert urlsplit(request.full_url).query == "sendUpdates=none"
        body = json.loads(request.data) if request.data else None
        if method == "POST":
            event = body["id"]
            assert event not in self.events
        else:
            assert request.get_header("If-match") == self.events[event]["etag"]
        self.writes.append((method, event))
        if method == "DELETE":
            del self.events[event]
            return io.BytesIO(b"")
        self.events[event] = {**body, "id": event, "etag": str(len(self.writes))}
        if self.lose_reply:
            self.lose_reply = False
            raise URLError("lost reply")
        return io.BytesIO(json.dumps(self.events[event]).encode())


@pytest.fixture
def family():
    ctx = web.TrustedWebRuntimeTests()
    ctx.setUp()
    try:
        ctx.ok(
            handle(
                "subject_group.upsert",
                dict(command_id="group", actor_subject_id="owner", group_id="family", display_name="Family Loop", updated_at_utc=web.AT),
                ctx.ctx,
            )
        )
        ctx.provision(
            memberships=[
                dict(operation="create", group_id="family", subject_id=s, role=role, starts_at_utc=web.AT)
                for s, role in (("owner", "owner"), ("other", "member"))
            ]
        )
        ctx.ok(
            handle(
                "delivery_target.upsert",
                dict(
                    command_id="group-route",
                    actor_subject_id="owner",
                    delivery_target_id="group-route",
                    owner_kind="subject_group",
                    owner_group_id="family",
                    channel="whatsapp",
                    adapter_name="openclaw",
                    target_ref="test-group",
                    updated_at_utc=web.AT,
                ),
                ctx.ctx,
            )
        )
        ids = []
        for kind, title in (("event", "Science class"), ("task", "School pickup")):
            body = ctx.event("create-" + kind)
            body["create_owner_scope"] = {"owner_kind": "subject_group", "owner_group_id": "family"}
            req = body["request"]
            req["item"] = {
                "item_type": kind,
                "title": title,
                "summary": "private booking reference",
                kind + "_detail": {"all_day": False} if kind == "event" else {},
            }
            if kind == "task":
                req["item"]["task_detail"]["subject_roles"] = [{"role": "assignee", "subject_id": "owner"}]
            req["scheduled_time"]["local_date"] = "2030-01-08"
            req["materialization"] = {"mode": "none"}
            req["delivery"] = {
                "recipient_kind": "subject_group",
                "recipient_group_id": "family",
                "channel": "whatsapp",
                "target": {"resolution": "explicit", "delivery_target_id": "group-route"},
            }
            ids.append(ctx.run_command("schedule.create", body)["result"]["item_id"])
        yield ctx, ids
    finally:
        ctx.doCleanups()


def test_publish_move_cancel_and_recover(family, monkeypatch):
    ctx, (class_id, pickup_id) = family
    endpoint = CalendarEndpoint()
    monkeypatch.setenv("SPINE_GOOGLE_ACCESS_TOKEN", "test-only")
    monkeypatch.delenv("SPINE_GOOGLE_AUTHORIZED_USER_FILE", raising=False)
    monkeypatch.setattr("spine.adapters.google_calendar.build_opener", lambda *args: endpoint)
    cli = ["--db", ctx.path]
    setup = ["bind", "--group", "family", "--calendar", "family@calendar", "--class-id", class_id, "--pickup-id", pickup_id]
    assert main(cli + setup + ["--actor", "other"]) == 1
    assert main(cli + setup + ["--actor", "owner"]) == 0
    endpoint.lose_reply = True
    assert main(cli + ["sync"]) == 1
    assert ctx.db.execute("SELECT COUNT(*) FROM side_effect_attempts WHERE attempt_status='started'").fetchone()[0] == 1
    assert main(cli + ["sync"]) == 0
    assert [m for m, _ in endpoint.writes] == ["POST", "POST"]
    by_title = {v["summary"]: k for k, v in endpoint.events.items()}
    class_event = by_title["Science class"]
    pickup_event = by_title["School pickup — owner"]
    original = endpoint.events[class_event]["start"]

    def epoch():
        return str(ctx.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0])

    move = {
        "contract_version": web.API,
        "expected_access_epoch": epoch(),
        "request": {
            "contract_version": "spine.schedule-update.v2",
            "command_id": "move-pickup",
            "actor_subject_id": "owner",
            "item_id": pickup_id,
            "target_version": "1",
            "updated_at_utc": web.AT,
            "patch": {
                "scheduled_time": {
                    "time_basis": "local_instant",
                    "local_date": "2030-01-08",
                    "local_time": "15:15:00",
                    "timezone": "America/Toronto",
                    "timezone_database_version": {"kind": "system_current"},
                }
            },
            "materialization": {"mode": "none"},
        },
    }
    ctx.ok(ctx.run_command("schedule.update", move))
    ctx.ok(
        ctx.run_command(
            "schedule.cancel",
            {
                "contract_version": web.API,
                "expected_access_epoch": epoch(),
                "request": {
                    "contract_version": "spine.schedule-cancel.v1",
                    "command_id": "cancel-class",
                    "actor_subject_id": "owner",
                    "item_id": class_id,
                    "target_version": "1",
                    "cancelled_at_utc": web.AT,
                    "reason_code": "operator_cancelled",
                },
            },
        )
    )
    assert main(cli + ["sync"]) == 0
    assert main(cli + ["sync"]) == 0
    assert endpoint.writes[2:] == [("PATCH", class_event), ("PATCH", pickup_event)]
    assert endpoint.events[class_event]["summary"] == "Canceled — Science class"
    assert endpoint.events[class_event]["start"] == original
    assert len(endpoint.events) == 2
    assert endpoint.events[class_event]["transparency"] == "transparent"
    assert endpoint.events[pickup_event]["start"]["dateTime"] == "2030-01-08T20:15:00+00:00"
    assert endpoint.events[pickup_event]["end"]["dateTime"] == "2030-01-08T20:30:00+00:00"
    assert endpoint.events[pickup_event]["transparency"] == "transparent"
    for event in endpoint.events.values():
        assert event["reminders"] == {"useDefault": False}
        assert "attendees" not in event and "private booking reference" not in json.dumps(event)
    assert ctx.db.execute("SELECT COUNT(*) FROM side_effect_attempts WHERE attempt_status='succeeded'").fetchone()[0] == 4


def test_restricted_class_retires_only_its_copy(family, monkeypatch):
    ctx, (class_id, pickup_id) = family
    endpoint = CalendarEndpoint()
    monkeypatch.setattr("spine.adapters.google_calendar.build_opener", lambda *args: endpoint)
    monkeypatch.setenv("SPINE_GOOGLE_ACCESS_TOKEN", "test-only")
    monkeypatch.delenv("SPINE_GOOGLE_AUTHORIZED_USER_FILE", raising=False)
    args = ["--db", ctx.path]
    setup = ["bind", "--group", "family", "--calendar", "family@calendar", "--actor", "owner"]
    assert main(args + setup + ["--class-id", class_id, "--pickup-id", class_id]) == 1
    assert ctx.db.execute("SELECT COUNT(*) FROM external_projections").fetchone()[0] == 0
    assert main(args + setup + ["--class-id", class_id, "--pickup-id", pickup_id]) == 0
    assert main(args + ["sync"]) == 0
    original = next(e["id"] for e in endpoint.events.values() if e["summary"] == "Science class")
    endpoint.events["manual"] = {"summary": "Science class"}
    ctx.ok(
        ctx.run_command(
            "schedule.update",
            {
                "contract_version": web.API,
                "expected_access_epoch": str(ctx.db.execute("SELECT access_epoch FROM ledger_access_state").fetchone()[0]),
                "request": {
                    "contract_version": "spine.schedule-update.v2",
                    "command_id": "restrict-class",
                    "actor_subject_id": "owner",
                    "item_id": class_id,
                    "target_version": "1",
                    "updated_at_utc": web.AT,
                    "patch": {"item": {"event_detail": {"visibility": "private"}}},
                    "materialization": {"mode": "none"},
                },
            },
        )
    )
    assert main(args + ["sync"]) == 0
    assert endpoint.writes[-1] == ("DELETE", original)
    assert len(endpoint.events) == 2 and "manual" in endpoint.events


def test_tailnet_consent_rejects_foreign_state_and_saves_private_grant(tmp_path, monkeypatch):
    from http.client import HTTPConnection

    from spine.runtime import google_calendar_consent as consent

    flow_module = pytest.importorskip("google_auth_oauthlib.flow")
    client = tmp_path / "web.json"
    redirect = "https://cortext1.example.ts.net/google/callback"
    client.write_text(
        json.dumps(
            {
                "web": {
                    "client_id": "pilot",
                    "client_secret": "fixture",
                    "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                    "token_uri": "https://oauth2.googleapis.com/token",
                    "redirect_uris": [redirect],
                }
            }
        )
    )
    destination = tmp_path / "grant"
    state = {}
    original = flow_module.Flow.authorization_url

    def authorization_url(flow, **kwargs):
        url, value = original(flow, **kwargs)
        assert "code_challenge=" in url
        state["value"] = value
        return url, value

    def fetch_token(flow, *, code):
        assert code == "good" and flow.redirect_uri == redirect
        flow.oauth2session.token = {"access_token": "fixture", "refresh_token": "offline", "expires_at": 2000000000}

    class CallbackServer(consent.HTTPServer):
        def handle_request(self):
            client = HTTPConnection(*self.server_address, timeout=2)
            nonce = state["value"] if state.get("rejected") else "foreign"
            client.request("GET", "/google/callback?code=good&state=" + nonce)
            super().handle_request()
            response = client.getresponse()
            assert response.status == (200 if state.get("rejected") else 400)
            state["rejected"] = True
            response.read()
            client.close()

    monkeypatch.setattr(flow_module.Flow, "authorization_url", authorization_url)
    monkeypatch.setattr(flow_module.Flow, "fetch_token", fetch_token)
    monkeypatch.setattr(consent, "HTTPServer", CallbackServer)
    assert main(["authorize", "--client-file", str(client), "--redirect-uri", redirect, "--port", "0", "--output", str(destination)]) == 0
    assert json.loads(destination.read_text())["refresh_token"] == "offline"
    assert destination.stat().st_mode & 0o777 == 0o600
