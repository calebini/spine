// Shared offline hook: fake-SDK regression and pinned-module qualification.
const stop = { handled: true, queuedFinal: false, counts: { tool: 0, block: 0, final: 0 } };

export function registerTravel(api, scope, receive, sourceProof = (event) => event) {
  // A missed invocation cannot open a second path to Spine.
  api.registerCommand({
    name: "travel", description: "Propose a temporary timezone",
    channels: ["whatsapp"], requireAuth: true, acceptsArgs: true,
    handler: () => ({}),
  });
  api.on("reply_dispatch", async (event) => {
    const { ctx } = event;
    if (ctx.Provider !== "whatsapp" || ctx.ChatType !== "group" ||
        ctx.AccountId !== scope.account || ctx.From !== scope.group) return;

    if (typeof ctx.RawBody !== "string") return;
    const raw = ctx.RawBody.trim();
    const entry = /^\/travel(?=\s|$)/u.test(raw);
    // Guard normalized matches without admitting aliases as fresh requests.
    const alias = !entry && /^\/travel(?=\s|:|@|$)/iu.test(raw);
    const word = raw.toLowerCase();
    const kind = entry || alias ? "request"
      : /^dates: /iu.test(raw) ? "answer"
      : ["approve", "yes"].includes(word) ? "approve"
      : ["decline", "no"].includes(word) ? "decline"
      : /^(approve|yes|decline|no)\b/u.test(word) ? "amend" : null;
    if (!kind) return;

    // In this fixture, the host supplies opaque references and a separate
    // original-event attestation. Neither is derived from the command text.
    const proof = sourceProof(event);
    // A native reply to the recorder is transport metadata, not a quoted
    // instruction. The host still needs to match its exact acknowledged handle.
    const handle = proof.replyHandle;
    const linked = !entry && typeof handle === "string" && handle.length > 0 &&
      [ctx.ReplyToId, ctx.ReplyToIdFull].includes(handle) &&
      [ctx.ReplyToId, ctx.ReplyToIdFull].every(id => id == null || id === handle);
    const bare = handle == null && ctx.ReplyToId == null && ctx.ReplyToIdFull == null;
    const eligible = !alias && proof.original === true && proof.admitted === true &&
      (bare || linked) && !ctx.ReplyToIsQuote &&
      !ctx.ReplyToBody && !ctx.MessageSidFirst && !ctx.MessageSidLast &&
      (!entry || ctx.CommandAuthorized === true) &&
      event.originatingAccountId === scope.account && event.originatingTo === scope.group &&
      event.originatingChannel === "whatsapp" && event.originatingThreadId == null;
    const consumed = await receive({
      kind, eligible, uncontested: proof.uncontested === true,
      replyHandle: linked ? handle : null, otherPrompt: proof.otherPrompt === true,
      account: ctx.AccountId, group: ctx.From,
      sender: ctx.SenderId, message: ctx.MessageSid, timestamp: ctx.Timestamp,
      // The replay fingerprint must bind the full original, not normalized text.
      body: ctx.RawBody,
    });
    if (consumed || entry || alias) return stop;
  });
}
