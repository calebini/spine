// SPINE-114: one explicitly bound group, one synthetic owner, no model tools.
import {createHmac, randomBytes} from "node:crypto";
import {bounded, readScope, requireSafe, startOwner} from "./owner.mjs";

const id = "spine-travel-pilot";
const stopReply = () => ({handled:true, queuedFinal:false, counts:{tool:0, block:0, final:0}});
const usable = key => typeof key === "string" && key.length > 0 && key.length <= 256 &&
  !/[\s\x00-\x1f\x7f]/u.test(key) && !/^(?:unknown|null|undefined)$/i.test(key);

function checkRoute(api, cfg, scope, path) {
  const {account, room, agent} = scope;
  const entry = cfg.plugins?.entries?.[id];
  requireSafe(entry?.enabled === true && entry.config?.pilotFile === path);
  const target = cfg.agents?.list?.filter(a => a.id === agent);
  requireSafe(target?.length === 1 && target[0].tools?.deny?.includes("*"));
  const matches = cfg.bindings?.filter(({match}) => match?.channel === "whatsapp" &&
    match.accountId === account && match.peer?.kind === "group" && match.peer.id === room);
  requireSafe(matches?.length === 1 && matches[0].agentId === agent && !cfg.broadcast?.[room]);
  const route = api.runtime.channel.routing.resolveAgentRoute({
    cfg, channel:"whatsapp", accountId:account, peer:{kind:"group", id:room},
  });
  requireSafe(route?.matchedBy === "binding.peer" && route.agentId === agent &&
    route.accountId === account && route.channel === "whatsapp" && usable(route.sessionKey));
  return route.sessionKey;
}

function register(api) {
  if (api.registrationMode !== "full") return;
  const path = api.pluginConfig?.pilotFile;
  const links = new Map(), inbound = new Set();
  const key = randomBytes(32);
  // One binding per process. Message identity is independent of sender.
  const opaque = raw => "ref_" + createHmac("sha256", key).update(raw).digest("hex");
  let scope, owner, session, running = false, spent = false, queued = 0, tail = Promise.resolve();

  function disable() {
    running = false;
    spent = true;
    links.clear();
    inbound.clear();
    owner?.stop();
  }

  api.registerCommand({
    name:"travel", description:"Synthetic timezone pilot", channels:["whatsapp"],
    requireAuth:true, acceptsArgs:true, handler:() => ({}), // never a second executor
  });
  api.registerService({
    id,
    async start({config}) {
      try {
        requireSafe(!spent && !owner && api.runtime.version === "2026.6.6");
        scope = readScope(path);
        session = checkRoute(api, config, scope, path);
        owner = startOwner(scope.python, path, disable);
        await bounded(() => owner.ready(), 15000);
        requireSafe(!spent);
        running = true;
      } catch {
        disable();
        throw new Error("Spine travel pilot not started; verify private setup");
      }
    },
    stop: disable,
  });

  // Capture before any await. The hook supplies metadata; the text cannot
  // select a route, an identity, an earlier message or a pending proposal.
  function intercept(event, context) {
    const {ctx} = event;
    if (!scope || ctx.Provider !== "whatsapp" || ctx.ChatType !== "group" ||
        ctx.AccountId !== scope.account || ctx.From !== scope.room ||
        typeof ctx.RawBody !== "string" || !/^\/travel(?=\s|:|@|$)/iu.test(ctx.RawBody.trim())) return;
    if (!running) return stopReply();

    const {account, room, senders, self} = scope;
    const source = ctx.MessageSid;
    const timestamp = ctx.Timestamp;
    const body = ctx.RawBody.trim();
    const slot = senders.indexOf(ctx.SenderId);
    function current() {
      requireSafe(running && !context.abortSignal?.aborted && !event.isTailDispatch &&
        !event.suppressUserDelivery && event.sendPolicy === "allow" &&
        ctx.SessionKey === session && checkRoute(api, context.cfg, scope, path) === session &&
        event.originatingAccountId === account && event.originatingChannel === "whatsapp" &&
        event.originatingTo === room && event.originatingThreadId == null);
    }
    current();
    requireSafe(usable(source) && Number.isSafeInteger(timestamp) && timestamp > 0 &&
      timestamp % 1000 === 0 && timestamp <= Date.now());
    const message = opaque(source);
    if (inbound.has(message)) return stopReply(); // no second offer even on changed retry
    requireSafe(inbound.size < 256 && !links.has(source));
    inbound.add(message);

    const decision = body === "/travel approve" || body === "/travel decline";
    const reply = ctx.ReplyToIdFull ?? ctx.ReplyToId;
    const link = links.get(reply);
    const forwarded = Object.keys(ctx).some(k => /^(?:ReplyTo)?Forwarded/.test(k) && ctx[k] != null);
    const direct = decision && !forwarded && link && !link.used && link.slot === slot &&
      link.origin !== message && timestamp > link.accepted && timestamp - link.source < 900000 &&
      ctx.ReplyToSender === self && ctx.ReplyToBody === link.text &&
      (ctx.ReplyToId == null || ctx.ReplyToId === reply);
    // Initial text may have been forwarded. Never take instructions from
    // quoted text. Unknown composition provenance is not proof of authorship.
    const request = !decision && body.length <= 160 && reply == null && ctx.ReplyToBody == null && ctx.ReplyToSender == null &&
      /^\/travel (Lynn|Caleb) will be in Toronto [A-Za-z]+ [0-9]{1,2} through [0-9]{1,2}, [0-9]{4}\. Update (her|his|their) timezone\.$/u.test(body);
    const eligible = ctx.CommandAuthorized === true && slot >= 0 &&
      (ctx.MessageSidFull == null || ctx.MessageSidFull === source) &&
      !ctx.MessageSids?.length && !ctx.MessageSidFirst && !ctx.MessageSidLast &&
      !ctx.ReplyToIsQuote && !ctx.ReplyToQuoteText && !ctx.MediaPath && !ctx.MediaUrl &&
      !ctx.MediaPaths?.length && !ctx.MediaUrls?.length && !ctx.IsEdit && !ctx.Edited &&
      (request || direct);
    const turn = eligible ? {timestamp, slot, message, body, origin:decision ? link.origin : null} : {timestamp};
    if (eligible && decision) link.used = true; // never select another link after a refusal

    const deliver = async ({offer, text}) => {
      requireSafe(eligible && typeof text === "string" && text.length > 0 && text.length < 1000 &&
        !/[\r\n@]/u.test(text) && links.size < 256);
      const adapter = await api.runtime.channel.outbound.loadAdapter("whatsapp");
      current();
      const sent = await adapter.sendText({cfg:context.cfg, accountId:account, to:room, text, replyToId:source});
      const accepted = Date.now();
      current();
      const out = sent?.messageId;
      requireSafe(usable(out) && sent.channel === "whatsapp" && sent.toJid === room &&
        Object.keys(sent).sort().join() === "channel,messageId,toJid" && !links.has(out) && !inbound.has(opaque(out)));
      // Reserve every output ID, including non-confirmable replies. The
      // return is adapter acceptance, not proof of receipt on a handset.
      links.set(out, offer === "summary" && request ?
        {slot, text, origin:message, source:timestamp, accepted, used:false} : null);
    };

    // Serialize the entire turn, including handoff, with bounded waiting.
    // A reply already in flight cannot acquire a link created later.
    requireSafe(queued < 4);
    queued++;
    const abort = () => disable();
    context.abortSignal?.addEventListener("abort", abort, {once:true});
    const work = tail.then(async () => {
      current();
      await owner.consume(turn, deliver);
    });
    tail = work.catch(disable);
    return bounded(() => work, 4500).then(stopReply, () => {
      disable();
      return stopReply();
    }).finally(() => {
      queued--;
      context.abortSignal?.removeEventListener("abort", abort);
    });
  }

  api.on("reply_dispatch", (event, context) => {
    try {
      return intercept(event, context);
    } catch {
      disable();
      return stopReply();
    }
  }, {timeoutMs:6000});
}

export default {id, name:"Spine travel pilot", description:"Disposable travel confirmations", register};
