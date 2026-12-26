# Spine travel pilot · 0.1.0

A temporary test for one WhatsApp group and two explicitly selected senders.
The example names below are **synthetic profiles**. This changes neither
the actual family's timezones nor anything in the staging ledger.

## Try it once the operator opens the window

Wait for the operator's go-ahead. Send this as a new message, not as a quote:

```text
/travel Lynn will be in Toronto January 10 through 17, 2027. Update her timezone.
```

Check the proposed person and dates. Toronto midnight on January 18 is the
exclusive end, so the 17th is included. **Use WhatsApp Reply on that summary**
and type exactly `/travel approve` or `/travel decline`. Leave at least one
second after the summary; finish within 15 minutes of the request. No bare
“yes”, mention, extra punctuation or approval by the other tester.

The second tester can try:

```text
/travel Caleb will be in Toronto January 20 through 21, 2027. Update his timezone.
```

Only these two names, Toronto, full English month, inclusive same-month
dates and the shown grammar are supported. No model is involved. No
receipt? Stop and ask the operator to check the run; don't create another trip.

## Operator preflight (no WhatsApp traffic)

Use the private pilot wheel, **not** a stock Spine 0.17.0 wheel with the same
version. Record the artifact digest. Never upgrade the installed runtime.
Use an isolated Python 3.12+ environment with the wheel's dependencies and
a compatible local IANA provider (`tzdata.zi` and `America/Toronto`).
The service uses an absolute path ending in `/bin/python`. Only
`PYTHONTZPATH` (one absolute directory, if set) passes to the child. No
operator environment, credentials, database path or command text is passed
in its arguments. From the extracted bundle, with that wheel installed:

```sh
node tests/travel_plugin_flow.mjs /absolute/path/to/isolated/bin/python
```

This loads the extension and real child with a **synthetic** host, two fake
senders and a recorder. In the source checkout an offline test may set
`PYTHONTZPATH` to the absolute `tests/fixtures/timezones/2026e` path. Never
use a fixture provider to qualify a connected host.

## Operator-only: connected rehearsal requires separate approval

Use a dedicated handler instead of the room's ordinary privileged handler. Verify the current audience accepts the test. Approve the exact
account, group, two distinct participants, disposable build and change
window. Record and back up the original route before any change.

1. Use one exclusive owner and a dedicated reduced agent. Temporarily replace
   (do not duplicate) this room's binding; normal scheduling in that
   room pauses. No second login, parallel listener, fallback to a privileged
   default, broadcast, model spend, workspace sharing or access to shared
   state. Check effective policy including sender overrides, alternate
   executors, delegation, configuration edits, elevated access, logging
   and failure paths. A tools deny list alone is not evidence of isolation.
   If isolation would disrupt other routes or cannot be established, stop.
2. Pin the verified OpenClaw 2026.6.6 build and WhatsApp 2026.6.6.
   Use the approved account's exact group peer, command and sender allowlists,
   no debounce, no mention rewrite, quoting visible and send policy allowed
   for the test route only. Keep other rooms unchanged. Do not relax global
   visibility, authorization or listen-only protections. Turn off content
   tracing and ensure the channel does not log participant IDs or bodies.
3. In a new owner-only directory (0700), outside the agent workspace,
   prepare one 0600 binding file privately on the host. Replace all
   placeholders; never put the actual values in the repository. The sender
   slots map to synthetic Lynn then synthetic Caleb. Use exact runtime
   participant identifiers, never display names. `self` is the known
   quoted author of the sending account as projected by WhatsApp.

```json
{
  "python": "/absolute/path/to/isolated/bin/python",
  "agent": "travel-pilot",
  "account": "<exact-account-id>",
  "room": "<exact-group-jid>",
  "self": "<known-quoted-self-number-or-jid>",
  "senders": ["<tester-a>", "<tester-b>"]
}
```

4. Load this directory using `plugins.load.paths` on the isolated host.
   Preserve the WhatsApp plugin allowlist and explicitly allow
   `spine-travel-pilot`. These are **fragments**, not replacement config:

```json
{
  "plugins": {
    "entries": {
      "spine-travel-pilot": {
        "enabled": true,
        "config": { "pilotFile": "/private/new-window/binding.json" }
      }
    }
  },
  "agents": { "list": [{ "id": "travel-pilot", "tools": { "deny": ["*"] } }] },
  "bindings": [{
    "agentId": "travel-pilot",
    "match": {
      "channel": "whatsapp", "accountId": "<exact-account-id>",
      "peer": { "kind": "group", "id": "<exact-group-jid>" }
    }
  }]
}
```

## Verify and stop

- The service takes a one-run lock at `binding.json.used`. Before inviting
  testers, verify successful startup, zero counts, exact route and inert
  fallback. The registered command itself is an inert backstop. The
  `reply_dispatch` hook handles requests; plain yes/no stay ordinary.
- A forwarded initial text can only request a summary. Known forwarded
  decisions fail. The pin can omit forwarding metadata: the pilot trusts
  an explicit current-participant reply, not proof of original composition.
  Verify the native reply actually carries the summary ID, exact text and
  expected author. Adapter acceptance is not proof of handset receipt.
- Try crossing the replies, then decline the second summary and approve
  the first. The private marker should finish with
  `{"periods":1,"audits":1,"claims":2,"receipts":1}`. It is only an
  aggregate observation, not an audit backup. Unknown delivery, a clock
  fault, a missing owner, stale counts or unexpected disclosure: stop.
- Close the binding, stop the pilot service and verify no child or alternate
  writer remains before restoring the saved route and checking ordinary
  scheduling. The memory ledger, pending links and all synthetic grants
  vanish with the child. Do not remove the marker to force a restart;
  use a fresh approved run. No automatic recovery or production promotion.
