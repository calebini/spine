// Optional lab extension to openclaw_travel_connected.mjs. No socket or
// listener. The host guard is deliberately independent of the travel plugin.
let nativeWA;
const selfJid = "12025550199@s.whatsapp.net";
const accepted = new Map(); // Volatile synthetic delivery records, not proposals.
let sequence = 0;
let lastSummary;
let failStop = false;

function pinRouting() {
  pin(wa, {
    "dist/send-api-DpNGP5wd.js":"3f15346a53ca2805eb6f0a09c8f5d9bfa09748a7a7b4f15696710bf7d4200441",
    "dist/send-kdW7I0kI.js":"b9969c57c6cdfe1e2be27142cb387e45daa2c91910c2c2ea08c53ab1aa8e160a",
    "dist/quoted-message-CveINB35.js":"857c9806fb107dfb1483871f3617471de8c2ed8344bd9f590aafa81ab178da15",
    "dist/channel-vkvN8oIW.js":"8f17d929e266370eafb5e79d39c50052aaa845b4cd4827140dd6f8ad19132c30",
  });
  pin(oc, {
    "dist/channel-send-result-Dn_C6AJS.js":"9c1325f9cb96243919ac0a7d4a9332283d0c1b3c60b7dd802960d68f41f1625a",
    "dist/send-deps-DjbvQHZ4.js":"cef8eeed029cd4000c8c55a78eed3fead71228ced546294f7987ce5c5f370011",
    "dist/reply-dispatcher.types-CKL81tAi.js":"ba3fd5f9b9c6e3c91b77c4474ad80113af07933e435de410baaedb81885d3bb9",
    "dist/context-visibility-C5CaKMWO.js":"dbcc582b6b0b65f522180c0c91fb4432e5e1a603faa57ef6ba700e132eca874a",
    "dist/channel-outbound-D_QheAcr.js":"b16a2287c487bebdb6ff593addd2c5e36f95ce1b5024da2ec445013e2a1cbd2b",
    "dist/receipt-B3SXxhHV.js":"9cc6cbc385f1088921dd4e1f84364005f0a9d1ec80d6e398ce933fa42c768555",
  });
}

async function installGuard() {
  nativeWA = await import(monitor);
  const guard = reg.createApi({...record, id:"host-stop", name:"Host stop", commands:[], hookNames:[]},
    {config:cfg, pluginConfig:{}, registrationMode:"full"});
  // Register FIRST so that the installed runner must prioritize the bridge.
  // Never call a writer, interpret a decision, deliver text or consult a model.
  guard.on("reply_dispatch", ({ctx}) => {
    if (ctx.Provider !== "whatsapp" || ctx.ChatType !== "group" ||
        ctx.AccountId !== account || ctx.From !== group) return;
    if (![ctx.RawBody,ctx.CommandBody].some(body =>
      typeof body === "string" && /^\/travel(?=\s|:|@|$)/iu.test(body.trim()))) return;
    if (failStop) {
      active.stopFault = true;
      throw new Error("synthetic stop failure");
    }
    active.guard = true;
    return {handled:true,queuedFinal:false,counts:{tool:0,block:0,final:0}};
  }, {priority:-100});
  assert.equal(reg.registry.diagnostics.length, 0);
  if (mode === "--explicit-routing") {
    await queueBoundary();
    await keyedBoundary();
  }
  if (mode === "--explicit-routing-direct") await prepareDirect();
}

// Separate lab control frames, never selected by a chat body. Replace only
// the isolated process's hook runner. No gateway config or service reload.
async function guardLifecycle(phase) {
  const {a:reset,r:has,n:registry} = await import(oc+"/dist/hook-runner-global-BnyQREr6.js");
  assert.equal(match("/travel approve",{channel:"whatsapp"}),null);
  if (phase === "fault") {
    assert.equal(registry(),reg.registry);
    assert.ok(has("reply_dispatch"));
    failStop = true;
  } else if (phase === "absent") {
    reset();
    assert.equal(registry(),null);
    assert.ok(!has("reply_dispatch"));
  } else {
    assert.equal(phase,"replaced");
    const replacement = createPluginRegistry({logger,runtime:{},activateGlobalSideEffects:false});
    const peer = replacement.createApi({...record,id:"other",commands:[],hookNames:[]},
      {config:cfg,pluginConfig:{},registrationMode:"full"});
    peer.on("reply_dispatch", () => {active.peer = true;});
    init(replacement.registry);
    assert.notEqual(registry(),reg.registry);
    assert.ok(has("reply_dispatch")); // a generic hook check still passes
  }
  write({phase});
}

// Separate interface control: no active listener. Inject a recording send
// dependency into the installed WhatsApp channel adapter. Do not equate
// this lower-level result with what reply_dispatch itself can observe.
async function keyedBoundary() {
  const {t:plugin} = await import(wa+"/dist/channel-vkvN8oIW.js");
  for (const id of ["ref_keyed","unknown"]) {
    const calls = [];
    const result = await plugin.outbound.sendText({
      cfg,accountId:account,to:group,text:"Synthetic summary",replyToId:"ref_origin",
      deps:{whatsapp:async (to,text,opts) => {
        calls.push([to,text,opts.accountId,opts.quotedMessageKey.id,opts.quotedMessageKey.remoteJid]);
        return {messageId:id,toJid:to};
      }},
    });
    assert.deepEqual(calls,[[group,"Synthetic summary",account,"ref_origin",group]]);
    assert.deepEqual(result,{channel:"whatsapp",messageId:id,toJid:group});
  }
}

// Invoke the real monitor delivery path with only the final msg.reply
// transport replaced. A synthetic socket key is NOT a live provider ACK.
async function deliver(text, origin, fault) {
  const calls = [];
  const result = await nativeWA.deliverWebReply({
    cfg, replyResult:{text,replyToId:origin.id}, textLimit:4000, skipLog:true,
    replyLogger:logger, connectionId:"test", msg:{...origin,chatId:origin.from,
      senderJid:origin.sender.jid,reply:async (chunk, options) => {
        calls.push({chunk, key:options?.quoted?.key});
        const id = fault === "same-id" ? lastSummary : "ref_out_" + ++sequence;
        const key = {id,remoteJid:fault === "wrong-route" ? elsewhere : origin.from,fromMe:true};
        return nativeWA.normalizeWhatsAppSendResult(fault === "missing-id" ? {} : {key}, "text");
      }},
  });
  return {calls,result};
}

async function queueBoundary() {
  const {n:create} = await import(oc+"/dist/reply-dispatcher.types-CKL81tAi.js");
  // Same enqueue result whether delivery later has a platform ID or not.
  for (const fault of [null,"missing-id"]) {
    let delivery;
    const queue = create({deliver:async payload => {
      delivery = await deliver(payload.text, {id:"ref_probe",accountId:account,from:group,
        chatType:"group",sender:{jid:selfJid}},fault);
      return delivery.result;
    }});
    assert.equal(queue.sendFinalReply({text:"Synthetic summary"}),true);
    assert.equal(delivery,undefined);
    queue.markComplete();
    assert.equal(await queue.waitForIdle(),undefined);
    assert.equal(delivery.result.providerAccepted,!fault);
    assert.deepEqual(nativeWA.whatsAppReplyDeliveryVisibility(!fault),{visibleReplySent:!fault});
  }
}

async function recordHandoff(offer) {
  const {msg, input} = active;
  if (mode === "--explicit-routing-direct") return await directHandoff(offer);
  const {calls,result} = await deliver(offer.text, msg, input.fault);
  const sent = result.results[0];
  const key = sent?.keys?.[0];
  const quoted = calls[0]?.key;
  active.native = {providerAccepted:result.providerAccepted,exact:false};
  if (accepted.has(key?.id)) {
    accepted.set(key.id,null); // neither side of a collision may be used
    return null;
  }
  if (!result.providerAccepted || !sent.providerAccepted || calls.length !== 1 ||
      calls[0].chunk !== offer.text || result.results.length !== 1 ||
      quoted?.id !== msg.id || quoted.remoteJid !== group || quoted.participant !== msg.sender.jid ||
      key?.fromMe !== true || key.remoteJid !== group || sent.keys.length !== 1 ||
      !key.id || key.id === "unknown" ||
      result.receipt?.platformMessageIds?.length !== 1 || result.receipt.platformMessageIds[0] !== key.id ||
      msg.accountId !== account || msg.from !== group) return null;
  active.native.exact = true;
  return bindHandoff(offer,key.id,calls[0].chunk);
}

function bindHandoff(offer,id,text) {
  const {msg} = active;
  if (offer.response.outcome === "summary") lastSummary = id;
  // This binding belongs to the recorder, NOT to the native dispatcher.
  accepted.set(id,{account:msg.accountId, chat:msg.from, sender:msg.sender.jid,
    origin:msg.id, text, kind:offer.response.outcome, at:offer.at});
  return {...offer, outboundId:id};
}

function shapeInbound(msg,input) {
  assert.equal(input.replyHandle,undefined); // never inject a protected handle
  const id = input.ctx.ReplyToId;
  const quote = accepted.get(id);
  const contextInfo = id ? {
    stanzaId:id, participant:input.fault === "foreign-author" ? msg.sender.jid : selfJid,
    quotedMessage:input.fault === "id-only" ? undefined :
      {conversation:input.fault === "false-body" ? "Not the summary" : quote?.text ?? "Unknown reply"},
  } : undefined;
  const wire = {extendedTextMessage:{text:msg.body,contextInfo}};
  msg.body = nativeWA.extractText(wire);
  msg.replyTo = nativeWA.describeReplyContext(wire);
  if (msg.replyTo) assert.equal(msg.replyTo.id,id);
  msg.replyTo = nativeWA.resolveVisibleWhatsAppReplyContext({
    msg, groupPolicy:"allowlist",groupAllowFrom:Object.values(participants),
    mode:input.fault === "filtered" ? "allowlist" : "all",
  });
}

// Never use quoted text or a client-supplied ID as proof of approval.
// The current participant is separate from the author of the quoted message.
function acceptedReply(ctx) {
  const {msg,source} = active;
  const id = msg.replyTo?.id;
  const record = accepted.get(id);
  if (!record || record.kind !== "summary" || !id || source.ReplyToId !== id ||
      msg.replyTo.sender.jid !== selfJid || msg.replyTo.body !== record.text ||
      ctx.ReplyToBody !== record.text || ctx.RawBody !== msg.body ||
      record.account !== msg.accountId || record.chat !== msg.from ||
      record.sender !== msg.sender.jid || record.origin === msg.id) return;
  active.captured = true;
  return id;
}
