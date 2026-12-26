// Draft §8, synthetic rehearsal only. No plugin manifest, tools, private
// imports or alternative executor. The host supplies serial admission,
// original event provenance and the protected pipe to the private owner.
export function registerPilot(api, scope, host) {
  const links = new Map();
  const stop = {handled:true, queuedFinal:false, counts:{tool:0,block:0,final:0}};
  const usable = v => typeof v === "string" && v.length <= 256 && !!v &&
    !/\s/u.test(v) && !/^(?:unknown|null|undefined)$/i.test(v);

  api.registerCommand({name:"travel", description:"Synthetic timezone rehearsal",
    channels:["whatsapp"], requireAuth:true, acceptsArgs:true, handler:()=>({})});

  api.on("reply_dispatch", async (event, context) => {
    const {ctx} = event;
    if (ctx.Provider !== "whatsapp" || ctx.ChatType !== "group" ||
        ctx.AccountId !== scope.account || ctx.From !== scope.room ||
        typeof ctx.RawBody !== "string") return;
    const raw = ctx.RawBody.trim();
    if (!/^\/travel(?=\s|:|@|$)/iu.test(raw)) return;
    const current = () => !context.abortSignal?.aborted && host.enabled() &&
      !event.suppressUserDelivery && event.sendPolicy === "allow" && !event.isTailDispatch &&
      event.originatingAccountId === scope.account && event.originatingChannel === "whatsapp" &&
      event.originatingTo === scope.room && event.originatingThreadId == null;
    if (!current()) return stop;

    const verb = /^\/travel (approve|decline)$/u.exec(raw)?.[1];
    const request = /^\/travel [A-Za-z]+ will be in Toronto [^\r\n]+$/u.test(raw);
    const id = ctx.ReplyToIdFull ?? ctx.ReplyToId;
    const record = links.get(id);
    const exactReply = !!record && record.sender === ctx.SenderId &&
      record.origin !== ctx.MessageSid && ctx.ReplyToSender === scope.self &&
      ctx.ReplyToBody === record.text && (ctx.ReplyToId == null || ctx.ReplyToId === id);
    const bare = id == null && !ctx.ReplyToBody && !ctx.ReplyToSender;
    // A label or quote is never proof. Check the original runtime event
    // and use the exact returned ID in this one immutable scope.
    const eligible = ctx.CommandAuthorized === true && host.original(event) &&
      scope.senders.has(ctx.SenderId) && usable(ctx.MessageSid) &&
      (!ctx.MessageSidFull || ctx.MessageSidFull === ctx.MessageSid) &&
      !ctx.MessageSids?.length && !ctx.MessageSidFirst && !ctx.MessageSidLast &&
      !ctx.ReplyToIsQuote && !ctx.ReplyToQuoteText &&
      !Object.keys(ctx).some(k => /^(?:ReplyTo)?Forwarded/.test(k) && ctx[k] != null) &&
      (request ? bare : !!verb && exactReply);

    await host.consume({
      account:scope.account, group:scope.room, message:ctx.MessageSid,
      sender:ctx.SenderId, timestamp:ctx.Timestamp, body:ctx.RawBody,
      kind:verb ?? "request", eligible, uncontested:host.uncontested(),
      replyHandle:eligible && verb ? id : null,
    }, async offer => {
      const [account, room, audience] = offer.route;
      if (!current() || !eligible || account !== scope.account || room !== scope.room ||
          audience !== scope.audience || !offer.text || offer.text.length > 4000 ||
          links.size >= 256) return null;
      const adapter = await api.runtime.channel.outbound.loadAdapter("whatsapp");
      if (!adapter?.sendText || !current()) return null;
      // Pilot acceptance is at the pinned adapter, not at a handset.
      const sent = await adapter.sendText({cfg:context.cfg,accountId:account,to:room,
        text:offer.text,replyToId:ctx.MessageSid});
      const key = sent?.messageId;
      if (!usable(key)) return null;
      const collision = links.has(key);
      links.set(key,null); // retain ambiguity; never reassign
      if (collision || sent.channel !== "whatsapp" || sent.toJid !== room ||
          sent.receipt || !current()) return null; // only the pinned single-result shape
      const at = await host.now();
      if (!at || !current()) return null;
      if (offer.response.outcome === "summary") {
        links.set(key,{origin:ctx.MessageSid,sender:ctx.SenderId,text:offer.text});
      }
      return {...offer,at,outboundId:key};
    });
    return stop;
  });
}
