# Family Loop Google Calendar pilot

The trusted local command `spine-google-calendar` binds one group-owned, one-off class and one timed pickup to an existing dedicated secondary Google calendar. Use the calendar's exact ID from **Settings → Integrate calendar**. Use a staging ledger and items intended for the pilot. The command records the selection in that ledger. Running the same bind again reuses it.

## Connect on cortext1

Install the checkout with its Google dependencies in the staging virtual environment.

```sh
python -m pip install -e '.[google-calendar]'
```

Use a Google Cloud **Web application** OAuth client with the Calendar API enabled. Register the exact tailnet HTTPS redirect URI, including its port and `/google/callback`. Route a dedicated Tailscale Serve HTTPS listener on that host to `http://127.0.0.1:8765`, preserving the path. Limit access to the intended tailnet users. Place the client file and output grant in the staging operator's private directory. The callback listens only during the five-minute consent window.

```sh
spine-google-calendar authorize \
  --client-file "$GOOGLE_WEB_CLIENT_FILE" \
  --redirect-uri "$TAILNET_GOOGLE_REDIRECT_URI" \
  --output "$SPINE_GOOGLE_AUTHORIZED_USER_FILE"
```

Open the printed URL on a device with tailnet access and consent with an account that can write the target calendar. Export `SPINE_GOOGLE_AUTHORIZED_USER_FILE` for the publish command or its scheduler. An existing authorized-user grant with Calendar events write and calendar-list read access also works. A one-shot trial can supply `SPINE_GOOGLE_ACCESS_TOKEN` through the process environment.

## Bind and publish

Run these commands as the trusted staging ledger operator, on behalf of the consenting group owner or admin. The actor ID is a trusted-local assertion. The publisher checks active group authority in SQLite and destination write access in Google.

```sh
spine-google-calendar --db "$SPINE_DB" bind \
  --actor "$SPINE_ADMIN_SUBJECT_ID" --group "$FAMILY_LOOP_GROUP_ID" \
  --calendar "$GOOGLE_CALENDAR_ID" \
  --class-id "$CLASS_ITEM_ID" --pickup-id "$PICKUP_ITEM_ID"

spine-google-calendar --db "$SPINE_DB" sync
```

Move the pickup with Spine's usual schedule update and cancel the class with Spine's usual schedule cancellation. Run the same `sync` again, or invoke it once per minute from the staging scheduler with the same environment. Each invocation exits after checking both items. A confirmed, unchanged pair requires no Google requests. An overlapping invocation exits with an error. A failed publish returns a nonzero exit status and the next invocation reconciles the saved IDs.

In Google the same pickup moves to its new deadline and occupies 15 minutes marked Free. Current group assignees appear in its title. The class stays at its scheduled time, labeled “Canceled — ” and marked Free. Both have Google reminders disabled. The pilot exports titles and times, plus eligible assignee labels on the pickup. It omits locations, notes, facets and attendees. Any explicit event visibility other than public or group withholds the class. Losing group ownership or making the class private retires only the mapped entry.

## Verification

Run `python -m pytest tests/test_google_calendar_pilot.py` from the checkout. The tests drive the CLI against a disposable SQLite ledger, use Spine's protected scheduling commands, and simulate Google's HTTP responses. The OAuth test uses the real local callback with a simulated token exchange when the Google extra is installed.

For live verification, record the two calendar event IDs after initial publish. After the move and cancellation verify that the IDs are the same, the pickup shows the new time, and the class shows the cancellation label. Keep credentials and consent URLs out of evidence.
