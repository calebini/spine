# Trusted Anchor travel CLI (SPINE-114)

**Private candidate · `spine.travel-cli.v1` · disabled by default.** This is an
alternative to the [OpenClaw hook experiment](openclaw-travel-periods.md),
not a fallback from it. Neither is enabled. No plugin, slash command, new
service, public registry entry, grant type, table or migration.

## Trust decision

Anchor interprets ordinary conversation and is trusted to report the
configured room, observed sender, original message identifiers and times,
the exact summary it handed off, and the explicit reply to that summary.
Spine checks consistency; it cannot tell whether Anchor told the truth.
There is no independent proof of a WhatsApp event, delivery, human receipt,
forwarding status or consent. A user with the agent's shell/ledger access
is inside this trust boundary. This is suitable only for a group the
operator trusts to request changes for **any** eligible person.

This candidate varies **admission and confirmation**, not the authority,
period semantics, audit transaction or disclosure rules of
[confirmed travel](trusted-agent-travel-periods.md). In particular it does
**not** satisfy the independently protected observations and handoff of
[private v1 §3](trusted-agent-travel-period-contracts.md#3-shared-correlation-and-confirmation).
Do not reinterpret those requirements, mix owners, advertise a protected
gateway, or treat a failed hook as permission to invoke this path. Reserve
the `cli:` binding-ID prefix in private evidence for this attestation mode.
The requester remains `agent_observed`, `verified:false`, not an authority.

The installed binding, not the request, selects one integration, room,
audience, agent, ledger, realm and adopted group. Require the exact
`subject_timezone.travel.manage` agent grant and ordinary agent membership.
Select the target by unique active-person name and current membership in
that group, not a caller-supplied ID. No home update, preference listing,
grant management, schedule edit or other recipient. The existing
`subject_timezone update` restrictions remain in force.

## Two calls

Use [the CLI schema](../contracts/schemas/travel-cli.v1.schema.json) and
[Anchor procedure](../docs/SUBJECT_TIMEZONES.md#anchor-travel-pilot).
Require `spine-command --db <absolute-path> --openclaw-whatsapp --input -`
with either verb below. Only `--pretty` is optional. No file input, dry
run, command-ID generation or delivery options. One UTF-8 object, ≤65,536
bytes, no duplicate keys. Private preflight requires an existing catalog-
and history-verified schema **28** matching the bound ledger. Never prepare
a ledger on the command path.

1. `subject_timezone travel propose`: supply the observed message, exact
   person and either a complete [v1 instruction](../contracts/schemas/trusted-agent-travel-periods/request.v1.schema.json)
   or a named timezone with inclusive first and last dates. The latter adds
   a period from local midnight to local midnight **after** the last date,
   using the installed timezone rules, not a fixed number of seconds.
   Existing gap/fold, overlap and receipt-selector rules apply. Clarify
   unresolved terms with a fresh request; clarification is not consent.
   No preference, receipt or ledger reservation is written.
2. A `summary` includes **private** `confirmation_token`, `issued_at_utc`
   and exclusive `expires_at_utc` siblings of the safe `reply`. Local
   issuance is not a chat handoff. Anchor must relay the exact meaning
   to that same chat and retain the original input, token and actual
   handoff time privately. Do not accept an ambiguous, edited or forwarded
   decision. Changed terms need a fresh summary.
3. `subject_timezone travel decide`: distinct, subsequent observation
   from the same mapped sender and conversation; echo the exact original
   input and token, report the first successful summary handoff timestamp,
   and explicitly select `approve` or `decline`. Require origin ≤ issuance
   ≤ handoff ≤ answer ≤ trusted now, all before origin + 900 seconds.
   Equal seconds rely on Anchor's causal order. Never infer consent from
   a token, a date or the latest room message.

Only `reply` is chat-safe. `ok:true` means a projection is available,
not that the update committed. `receipt` or `historical_receipt` names the
only confirmed result. A denial or missing response is not proof of rollback.
Use the same-channel receipt selector for correction or withdrawal, never
a period ID. Preserve the uniform unusable-reference response. Unsupported
flags, unusable session or malformed envelope return a generic CLI denial.

## Lifetime and failure

One operator-initialized local runtime session for this ledger. Run no
other chat admission owner (including scheduling, plugin or a second
configuration) concurrently. This is an operator prerequisite, not a
claim that a file lock confines the rest of the system.

- Serialize each invocation on the same local POSIX file through the
  ledger operation and private response preparation. Cap at 256 live
  message markers including refusals, decisions and closed requests.
  Protect the bounded file with a keyed MAC over the configuration,
  random session epoch and state. Store keyed message, sender, input and
  token fingerprints, original grant ID, time bounds and consumption
  markers only. No pending proposal, message text, trip terms or token.
- A new admitted request closes this sender's previous pending token,
  never another sender's. Reusing an observation for changed input fails.
  An exact pending retry keeps its original deadline. Regenerate the
  proposal privately with the **original** grant ID; verify the token
  against the entire snapshot and safe summary, not just displayed fields.
  The token authenticates the proposed terms, **not** the human.
- Consume a matching decision before entering the writer. Decline cannot
  write. Approval uses the existing transaction and checks the live grant,
  membership, revisions and unchanged proposal again. A repeated approval
  can only disclose its already committed receipt under current authority;
  no receipt means no second attempt. Session loss, expiry, corrupt state,
  uncertain handoff or unresolved result: stop and verify privately. No
  automatic reinitialization, takeover or restoring pending decisions.

[Separate-process checks](../tests/test_travel_cli.py) and
[session and wire checks](../tests/test_travel_cli_session.py) use disposable
ledgers only. Activation and release sequencing are separate decisions.
