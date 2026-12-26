// Pin and exercise just the native WhatsApp journal and caches, not a gateway.
// The opt-in Python driver runs this twice in separate processes in one empty,
// private tmpfs directory. No test routing proof or Spine state crosses here.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { Socket } from "node:net";
import { pathToFileURL } from "node:url";

const [oc, wa, phase] = process.argv.slice(1);
const state = process.env.OPENCLAW_STATE_DIR;
assert.match(state, /^\/dev\/shm\/spine-travel-[a-zA-Z0-9_-]+$/);
assert.equal(process.permission.has("fs.write", oc), false);
assert.equal(process.permission.has("fs.write", wa), false);
assert.equal(process.permission.has("child"), false);
const block = () => { throw Error("offline only"); };
Socket.prototype.connect = block;
globalThis.fetch = block;
globalThis.WebSocket = class { constructor(){ block(); } };

const monitor = wa + "/dist/monitor-XrMJtolv.js";
const hashes = [
  [monitor, "ce162e84a3798ea79ee60dd407871d068352c304e3bd24deadbeed0ef1e90d39"],
  [wa+"/dist/runtime-BfAdAEYT.js", "69e25c3f1bef0534ec32a1f86051d97e4cd3c65f46d56947e27e4292b4a8b5e8"],
  [wa+"/dist/quoted-message-CveINB35.js", "857c9806fb107dfb1483871f3617471de8c2ed8344bd9f590aafa81ab178da15"],
  [oc+"/dist/ingress-queue-Bldjh-Jw.js", "59e67b54cb951a4735733167902b8ebf81b48d8c8d44420133be35fd9675f8e9"],
  [oc+"/dist/openclaw-state-db-ULtH_b7x.js", "b9e71c6bfd444a38c6ef102b762fe765fb7d23c19cb8b2292efb135089a81ea6"],
  [oc+"/dist/channel-outbound-D_QheAcr.js", "b16a2287c487bebdb6ff593addd2c5e36f95ce1b5024da2ec445013e2a1cbd2b"],
  [oc+"/dist/receipt-B3SXxhHV.js", "9cc6cbc385f1088921dd4e1f84364005f0a9d1ec80d6e398ce933fa42c768555"],
  [oc+"/dist/persistent-dedupe-tc3aSkBu.js", "347e5f87a74614a4f74e605f236cf64d305a307b5293f02ce5e5e25b95cb6662"],
  [oc+"/dist/gateway-lock-BQehKmw6.js", "b445ab9e9e4fc2a1714a987769b23a576e530573c32a20286466dd3eb52f69c3"],
];
for (const [file, hash] of hashes) {
  assert.equal(createHash("sha256").update(readFileSync(file)).digest("hex"), hash, file);
}

// Expose the private functions in this process only. No installed file changes.
const names = [
  "cacheInboundMessageMeta", "lookupInboundMessageMeta", "claimRecentInboundMessageDelivery",
  "commitRecentInboundMessage", "rememberRecentOutboundMessage", "isRecentOutboundMessage",
  "serializeWhatsAppDurableInboundMessage", "deserializeWhatsAppDurableInboundMessage",
  "createWhatsAppDurableInboundReceiveJournal", "createWhatsAppDurableInboundMessageId",
  "createWhatsAppReplyDeliveryReceipt", "parseWhatsAppTimestampSeconds",
];
registerHooks({
  load(url, ctx, next) {
    if (url.endsWith("/tmp-openclaw-dir-DOKojISm.js")) {
      return {format:"module",shortCircuit:true,source:"export const t="+JSON.stringify(state)+",n=()=>t;"};
    }
    const result = next(url, ctx);
    if (url !== pathToFileURL(monitor).href) return result;
    return {...result, source: result.source.toString()+"\nexport {"+names.join(",")+"};\n"};
  },
});
const {t: queue} = await import(oc+"/dist/ingress-queue-Bldjh-Jw.js");
const {r: setRuntime} = await import(wa+"/dist/runtime-BfAdAEYT.js");
const native = await import(monitor);
// Only the plugin's channel-bound state dependency is injected. Real SQLite,
// native monitor retention, no gateway config, credentials or message service.
setRuntime({state: {
  resolveStateDir: () => state,
  openChannelIngressQueue: options => {
    assert.equal(options.stateDir, state);
    return queue({...options, channelId:"whatsapp"});
  },
}});
const account = "ref_gateway", group = "10000000000-0000000000@g.us";
const sender = "12025550101@s.whatsapp.net";
const journal = native.createWhatsAppDurableInboundReceiveJournal(account);
const inboundId = id => native.createWhatsAppDurableInboundMessageId({remoteJid:group,id});
const readReceipt = id => ({remoteJid:group,id,participant:sender});
const outbound = {accountId:account,remoteJid:group,messageId:"synthetic-outbound"};
const prior = [account, group, "original"];
const claim = () => native.claimRecentInboundMessageDelivery(prior.join(":"));
const originalTime = 1893456000;
async function accept(id, timestamp) {
  const message = {key:{...readReceipt(id),fromMe:false},messageTimestamp:timestamp,message:{conversation:"synthetic"}};
  const payload = {message:native.serializeWhatsAppDurableInboundMessage(message),upsertType:"notify",receivedAt:Date.now()};
  return journal.accept(inboundId(id), payload, {metadata:{readReceipt:readReceipt(id)},receivedAt:timestamp*1000});
}
if (phase === "before") {
  assert.equal((await journal.pending()).length, 0);
  for (const id of ["original","pending"]) {
    assert.equal((await accept(id,originalTime)).kind, "accepted");
  }
  assert.equal(await claim(), "claimed");
  await native.commitRecentInboundMessage(prior.join(":"));
  assert.equal(await claim(), "duplicate");
  native.cacheInboundMessageMeta(...prior, {participant:sender,body:"synthetic",fromMe:false});
  assert.ok(native.lookupInboundMessageMeta(...prior));
  native.rememberRecentOutboundMessage(outbound);
  assert.ok(native.isRecentOutboundMessage(outbound));
  const receipt = native.createWhatsAppReplyDeliveryReceipt([
    {kind:"text",providerAccepted:true,receipt:{parts:[{platformMessageId:outbound.messageId}]}},
  ]);
  assert.deepEqual(receipt.platformMessageIds,[outbound.messageId]);
  await journal.complete(inboundId("original"), {metadata:{readReceipt:readReceipt("original")}});
  console.log("PASS native pending + completion, receipt ID and warm caches");
} else {
  assert.equal(phase, "after");
  const pending = await journal.pending();
  assert.equal(pending.length, 1);
  const event = native.deserializeWhatsAppDurableInboundMessage(pending[0].payload.message);
  assert.deepEqual(event.key, {...readReceipt("pending"),fromMe:false});
  assert.equal(native.parseWhatsAppTimestampSeconds(event.messageTimestamp), originalTime);
  assert.equal(pending[0].receivedAt, originalTime * 1000);
  const duplicate = await accept("original",originalTime);
  assert.equal(duplicate.kind, "completed");
  assert.deepEqual(duplicate.record.metadata,{readReceipt:readReceipt("original")});
  assert.deepEqual(Object.keys(duplicate.record).sort(), ["accountId","channelId","completedAt","id","metadata","queueName"]);
  assert.ok(!native.lookupInboundMessageMeta(...prior));
  assert.equal(native.isRecentOutboundMessage(outbound), false);
  assert.equal(await claim(), "claimed");
  console.log("PASS cold native pending retains source; completed duplicate has read metadata only; three caches cold");
}
