// Opt-in experiment only. Inlined into the pinned, network-disabled
// openclaw_travel_connected.mjs driver instead of its original hook.
function registerTravel(api, scope, receive, sourceProof) {
  api.registerCommand({
    name: "travel", description: "Test a travel decision",
    channels: ["whatsapp"], requireAuth: true, acceptsArgs: true,
    handler: () => {
      if (active) active.commandCalls = (active.commandCalls ?? 0) + 1;
      return {}; // No Spine call, reply or continuation from the command.
    },
  });
  if (mode === "--explicit-command") return;
  api.on("reply_dispatch", async event => {
    const {ctx} = event;
    if (ctx.Provider !== "whatsapp" || ctx.ChatType !== "group" ||
        ctx.AccountId !== scope.account || ctx.From !== scope.group ||
        typeof ctx.RawBody !== "string") return;
    const raw = ctx.RawBody.trim();
    if (!/^\/travel(?=\s|:|@|$)/iu.test(raw)) return;
    const proof = sourceProof(event);
    const decision = /^\/travel (approve|decline)$/u.exec(raw)?.[1];
    // This lab only interprets full synthetic Toronto requests. An alias,
    // extra line, punctuation or a changed decision never becomes consent.
    const request = /^\/travel [A-Za-z]+ will be in Toronto [^\r\n]+$/u.test(raw);
    const handle = routing ? acceptedReply(ctx) : proof.replyHandle;
    const ids = [ctx.ReplyToId, ctx.ReplyToIdFull];
    const linked = typeof handle === "string" && handle.length > 0 &&
      ids.includes(handle) && ids.every(id => id == null || id === handle);
    const bare = handle == null && ids.every(id => id == null);
    const shape = request ? bare : !!decision && (linked || (mode === "--explicit-syntax" && bare));
    const eligible = shape && proof.original === true && proof.admitted === true &&
      ctx.CommandAuthorized === true && !ctx.ReplyToIsQuote &&
      (!ctx.ReplyToBody || (routing && linked && !!decision)) &&
      !ctx.MessageSidFirst && !ctx.MessageSidLast && event.originatingAccountId === scope.account &&
      event.originatingChannel === "whatsapp" && event.originatingTo === scope.group &&
      event.originatingThreadId == null;
    await receive({
      kind:decision ?? "request", eligible, uncontested:proof.uncontested === true,
      replyHandle:linked ? handle : null, otherPrompt:proof.otherPrompt === true,
      account:ctx.AccountId, group:ctx.From, sender:ctx.SenderId,
      message:ctx.MessageSid, timestamp:ctx.Timestamp, body:ctx.RawBody,
    });
    // The reserved namespace can stop even a decision with no pending turn.
    // This does not claim that a missing/failed hook can do the same.
    active.intercepted = true;
    return {handled:true, queuedFinal:false, counts:{tool:0,block:0,final:0}};
  });
}

// A recording resolver, not getReplyFromConfig or an agent. Exercise the
// installed command context/chain on the real dispatch context and observe
// shouldContinue. Stop there even on fallback. No session or model setup.
async function recordCommandResolution(ctx) {
  if (!ctx.RawBody.trim().startsWith("/")) {
    active.continuation = true; // ordinary non-command resolver control
    return;
  }
  pin(oc, {
    "dist/reset-authorization-CJyDN1tz.js":"981af960797e64ea43e45a3ca2c363a6c571a31a76172f34ab2c6407c38fa54b",
    "dist/command-auth-DXCDSe-J.js":"1e1801cebb80f2246073bc016dfb072d96054eb4b620a35262ecc01cde1c737d",
    "dist/mentions-LBCVNd9s.js":"c7768fd9ca73c8a30f826f21b2e16425733ab29feaa2ee22efdde15e91bd19b3",
    "dist/commands.runtime-CQQPedRQ.js":"5a073d72ba5133066dba40405c5e5082fe043d49b325b706bd549e5cb709d504",
    "dist/commands-text-routing-DTsstdzB.js":"87c962ff8c182e7fe1e4ebc55f26dc97941887fc3af6e317a82e2e16a95ac5cc",
    "dist/commands-handlers.runtime.js":"0896a77521eeed6421290ad73c5befb9849bb71a42eeba7a36744e1ef322423a",
  });
  const {n: buildCommandContext} = await import(oc+"/dist/reset-authorization-CJyDN1tz.js");
  const {handleCommands} = await import(oc+"/dist/commands.runtime-CQQPedRQ.js");
  const params = {ctx, cfg, agentId:"synthetic", sessionKey:"agent:synthetic:whatsapp:group:probe",
    isGroup:true, directives:{hasStatusDirective:false}, sessionCtx:ctx, commandAuthorized:ctx.CommandAuthorized === true,
    triggerBodyNormalized:ctx.CommandBody ?? ctx.RawBody};
  const command = buildCommandContext(params);
  const result = await handleCommands({...params, command});
  active.continuation = result.shouldContinue;
  active.reply = !!result.reply;
}
