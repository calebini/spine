// Inlined only into the isolated, permission-restricted routing-direct probe.
// The account controller never connects. Its only socket is this recorder.
let directPlugin, cacheMeta, controllers, createSendApi;
async function prepareDirect() {
  pin(wa, {
    "dist/session-errors-CbsoQqoy.js":"e0f368d44940e05d67600e5b87d6428b821202985f61b0d20efd0d1058887a59",
    "dist/text-runtime-Dk37KYHj.js":"d3dd977959051a40cb1790884a328a80bf90cadc2d412f39a82164149889dddb",
  });
  ({t:directPlugin} = await import(wa+"/dist/channel-vkvN8oIW.js"));
  ({n:cacheMeta} = await import(wa+"/dist/quoted-message-CveINB35.js"));
  ({t:createSendApi} = await import(wa+"/dist/send-api-DpNGP5wd.js"));
  controllers = await import(wa+"/dist/session-errors-CbsoQqoy.js");
  assert.equal(controllers.r(account),null);
}

async function directHandoff(offer) {
  const {msg,input:{fault}} = active;
  const calls = [];
  const trace = active.direct = {attempts:0,clock:false,projected:false};
  active.native = {providerAccepted:false,exact:false};
  // Synthetic version of the monitor's inbound cache. The real channel
  // looks up this metadata itself using account, destination and source ID.
  cacheMeta(account,group,msg.id,{participant:msg.sender.jid,body:msg.body,fromMe:false});
  const id = ["same-id","collision-lost"].includes(fault) ? lastSummary : "ref_direct_" + ++sequence;
  // Only for synthetic attempts to use a failed key in a later reply.
  if (fault) trace.trialId = id;
  const sock = {
    sendPresenceUpdate: async (_state,jid) => assert.equal(jid,group),
    async sendMessage(jid,payload,options) {
      trace.attempts++;
      if (fault === "failed") throw Error("synthetic transport refusal");
      const key = {
        id:fault === "missing-id" ? undefined : fault === "unknown" ? "unknown" :
          fault === "padded-id" ? " "+id : id,
        remoteJid:fault === "wrong-route" ? elsewhere : fault === "missing-route" ? undefined : jid,
        fromMe:fault !== "wrong-author",
      };
      calls.push({jid,payload,quote:options?.quoted?.key,key});
      return {key};
    },
  };
  const api = createSendApi({
    sock,defaultAccountId:account,
    resolveOutboundMentions:async ({text}) => ({text:fault === "altered" ? text+"!" : text,mentionedJids:[]}),
  });
  let sendAccount, sent;
  const listener = {...api, async sendMessage(...args) {
    sendAccount = args[4]?.accountId;
    sent = await api.sendMessage(...args);
    if (fault === "lost-ack" || fault === "collision-lost") throw Error("synthetic transport refusal");
    return sent;
  }};
  const controller = {getActiveListener:()=>listener};
  assert.equal(controllers.r(account),null);
  controllers.i(account,controller);
  let result;
  try {
    assert.equal(controllers.r(account),controller);
    result = await directPlugin.outbound.sendText({cfg,to:group,accountId:account,text:offer.text,replyToId:msg.id});
  } catch (error) {
    // A key already observed below a failed channel return is ambiguous
    // even if the second summary never gets a positive acknowledgement.
    for (const {key} of calls) if (key.id) accepted.set(key.id.trim(),null);
    if (["failed","lost-ack","collision-lost"].includes(fault) && error.message === "synthetic transport refusal") return null;
    throw error;
  } finally {
    controllers.a(account,controller);
    assert.equal(controllers.r(account),null);
  }

  // Compare the channel's public result to the lower-level result *and*
  // the recorded socket call. Only this test process sees all three.
  assert.deepEqual(Object.keys(result).sort(),["channel","messageId","toJid"]);
  active.native.providerAccepted = sent.providerAccepted;
  trace.projected = result.channel === "whatsapp" && result.toJid === group &&
    !!result.messageId && result.messageId !== "unknown";
  const call = calls[0];
  const key = sent.keys[0];
  const ids = new Set([result.messageId,sent.messageId,...sent.keys.map(k=>k.id),
    ...calls.map(c=>c.key.id),...sent.receipt.platformMessageIds]);
  const conflict = [...ids].some(k=>accepted.has(k));
  for (const k of ids) if (k && k !== "unknown") accepted.set(k,null);
  if (conflict || ids.size !== 1 || !trace.projected || !sent.providerAccepted ||
      sent.kind !== "text" || sent.keys.length !== 1 || sent.receipt.platformMessageIds.length !== 1 ||
      calls.length !== 1 || trace.attempts !== 1 || sendAccount !== account ||
      call.jid !== group || call.key.remoteJid !== group || call.key.fromMe !== true ||
      key.remoteJid !== group || key.fromMe !== true || key.id.trim() !== key.id ||
      call.payload.text !== offer.text || Object.keys(call.payload).length !== 1 ||
      call.quote?.id !== msg.id || call.quote.remoteJid !== group ||
      call.quote.participant !== msg.sender.jid || call.quote.fromMe !== false ||
      msg.accountId !== account || msg.from !== group) return null;

  // Separate clock sample from the locked synthetic host AFTER the socket
  // and channel return. This is not a timestamp supplied by OpenClaw.
  write({sample:true});
  const {at} = await read();
  trace.clock = true;
  if (!at || at !== offer.at) return null;
  active.native.exact = true;
  return bindHandoff({...offer,at},key.id,call.payload.text);
}
