"""Disposable primary-location release control; no sender or worker."""

from catalog import AT, SELF, A

from spine.commands import handle


def run(fixture, install, request):
    with fixture(SELF, 0, edge=False, role=False) as x:
        install(x)
        body = x.event()
        draft = body["request"]
        draft["scheduled_time"].update(timezone="UTC", local_date="2026-12-01", local_time="12:00:00")
        draft["materialization"] = {"mode": "none"}
        draft["item"]["primary_location"] = {
            "mode": "create",
            "label": "School",
            "kind": "place",
            "provider_ref": "PRIVATE_LOCATION_PROVIDER",
        }
        created = x.run_command("schedule.create", body)["result"]
        assert created["scheduled_time"]["utc_instant"] == "2026-12-01T12:00:00Z"
        item = created["item_id"]
        # Fixed, resolved UTC posting only; not a zone-directory or write-path test.
        x.ids, x.size, x.lo = [item], 1, {item: A + 43200}
        with x.db:
            x.db.execute(
                "INSERT INTO calendar_item VALUES(?,1,?,?,1,'live','stable','','utc',?,?)",
                (item, *SELF, x.lo[item], x.lo[item]),
            )

        def clear():
            changed = x.ok(
                handle(
                    "schedule.update",
                    {
                        "contract_version": "spine.schedule-update.v2",
                        "command_id": "clear-place",
                        "actor_subject_id": "owner",
                        "item_id": item,
                        "target_version": "1",
                        "updated_at_utc": AT,
                        "materialization": {"mode": "none"},
                        "patch": {"primary_location": None},
                    },
                    x.ctx,
                )
            )
            assert changed["changed_dimensions"] == ["primary_location"]
            with x.db:
                x.db.execute("UPDATE calendar_item SET item_version=2 WHERE item_id=?", (item,))

        def location(tag):
            page, _ = request(x, tag, mode="all")
            (row,) = page["entries"]
            section = row["sections"]["primary_location"]
            assert row["item_id"] == item and section["availability"] == "available"
            assert "PRIVATE_LOCATION_PROVIDER" not in str(page)
            return section["value"]

        assert location("location-inline")["label"] == "School"
        request(x, "location-cleared-at-release", mode="all", race=clear, expected="access_changed")
        assert location("location-after-clear") is None
