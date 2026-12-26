// Opt-in SPINE-114 probe. Only run with qualify_openclaw_travel.py.
// Pin both package manifests and the admission / dispatch code under test.
import { createInterface } from "node:readline";
import { registerTravel } from "./openclaw_travel_hook.mjs";
import {registerHooks} from "node:module";
import {Socket} from "node:net";
import {pathToFileURL} from "node:url";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import assert from "node:assert/strict";
const oc = process.argv[1], wa = process.argv[2], state = oc+"/.spine-probe-no-state";
const netBlock=()=>{throw new Error("offline only")};
Socket.prototype.connect=netBlock;
globalThis.fetch=netBlock;
globalThis.WebSocket=class{ constructor(){netBlock()} };
assert.equal(process.permission.has("fs.write"), false);
assert.equal(process.permission.has("child"), false);
function pin(root, files) {
  for (const [file, hash] of Object.entries(files)) {
    assert.equal(createHash("sha256").update(readFileSync(root+"/"+file)).digest("hex"), hash, file);
  }
  assert.equal(JSON.parse(readFileSync(root+"/package.json", "utf8")).version, "2026.6.6");
}
pin(oc, {
  "package.json": "63900a0874d6f16e622991557031d449a8fbcfddfbb3a6e10955b9ec9f48fa5b",
  "dist/dispatch-Csra4Iof.js": "a0428ec98555f704829136fa3fd0bbbdeb61038a031572db21d3f43643b87a09",
  "dist/hook-runner-global-BnyQREr6.js": "152962e1a7523a1655753340fd16bb65d7381366a7ef41baf6e761c86169e619",
  "dist/registry-DnETWI20.js": "1308f93882fb96c70cfbab47b6ccd2c02cd59fb7a131f2187c98c5d593beb9a7",
  "dist/command-registration-Bp1_oQY0.js": "ecddfaf1f78266cdf71607cad3a4e159cf8ed68a7c2754e264f0d8a27daeb1cf",
  "dist/kernel-DBQQQtPM.js": "5986ccf18763b4a682226ed0c7dca8dfaf95b46d69ad6fd70a72e8cd389653e3",
  "dist/inbound-debounce-k9j7XKN1.js": "2d998d0b4b565caaacaf1858a7fc9811288704373b055c3346edae0eda631333",
  "dist/inbound-dedupe-BsUoqBlI.js": "c4b1c6ea9b96c6d2ea9b09759375c9a6415ea54d20e5bbf0ea99068e28c71fed",
  "dist/commands-DyJcvPoT.js": "ab0cefd07919b768242937105e6447722f984be23f74efb82de3faf37ebc55b0",
  "dist/command-detection-DHWQhwrx.js": "77e3ddafbbaaddcefc836acc3b18c9f5f680401ce438e3a20642ebf5c3d156ca",
  "dist/commands-registry-normalize-BaKkdwrE.js": "bb3fbaebe6f0a0e2f69ec0b76b79e658da62da258d400fbc6615e7a22955613a",
  "dist/commands-handlers.runtime-Dq7Aq2md.js": "a5f55f734d6c8327d7784cfd6616ed37cff8c1bd2a998e91a17f77e81ab37534",
});
pin(wa, {
  "package.json": "d20a570176bc41cff37b126ee95f5ac970d15bda721c62fcdfc429cbeaa1a7ab",
  "dist/monitor-XrMJtolv.js": "ce162e84a3798ea79ee60dd407871d068352c304e3bd24deadbeed0ef1e90d39",
  "dist/access-control-C53zKYSN.js": "b7c860d7981eaa84db1e40f93a7dc0466e838ce5e9b04efb2573622a391ca255",
  "dist/identity-xoLLdqEv.js": "809a1af8c1ff73fc646b5aa7d792f8144ae3c851638b40da45396ba9bffab28a",
});
// No installed files changed: expose private monitor helpers in memory and
// substitute only temp-directory selection to avoid any state directory.
const monitor = wa + "/dist/monitor-XrMJtolv.js";
const mode = process.argv[3];
const routing = mode?.startsWith("--explicit-routing");
const helpers = [
  "buildWhatsAppInboundContext", "parseWhatsAppTimestampSeconds", "getPrimaryIdentityId", "getSenderIdentity",
  "resolveWhatsAppCommandAuthorized", "checkInboundAccessControl", "shouldComputeCommandAuthorized", "isControlCommandMessage$1",
];
if (routing) {
  pinRouting();
  helpers.push("deliverWebReply", "normalizeWhatsAppSendResult", "describeReplyContext",
    "resolveVisibleWhatsAppReplyContext", "extractText", "whatsAppReplyDeliveryVisibility");
}
registerHooks({
  load(url, ctx, next) {
    if (url.endsWith("/tmp-openclaw-dir-DOKojISm.js")) {
      const source = "export const t=" + JSON.stringify(state) + ",n=()=>t;";
      return {format: "module", shortCircuit: true, source};
    }
    const out = next(url, ctx);
    if (url !== pathToFileURL(monitor).href) return out;
    return {...out, source: out.source.toString() + "\nexport { " + helpers.join(", ") + " };\n"};
  },
});

const cfg = {agents: {defaults: {workspace: state+"/workspace"}}, plugins: {enabled: false}};
const logger = {info(){}, debug(){}, warn(){}, error(){}};
const {t: createPluginRegistry} = await import(oc+"/dist/registry-DnETWI20.js");
const {i: init} = await import(oc+"/dist/hook-runner-global-BnyQREr6.js");
const {i: dispatch} = await import(oc+"/dist/dispatch-Csra4Iof.js");
const {r: match} = await import(oc+"/dist/commands-DyJcvPoT.js");
const {t: debounce} = await import(oc+"/dist/inbound-debounce-k9j7XKN1.js");
const {i: resetDedupe} = await import(oc+"/dist/inbound-dedupe-BsUoqBlI.js");
const {
  buildWhatsAppInboundContext: build, parseWhatsAppTimestampSeconds, getPrimaryIdentityId, getSenderIdentity,
  resolveWhatsAppCommandAuthorized, checkInboundAccessControl, shouldComputeCommandAuthorized, isControlCommandMessage$1,
} = await import(monitor);

// Process-local registry only. Validation mode alone doesn't exercise command dispatch.
const reg = createPluginRegistry({logger, runtime: {}, activateGlobalSideEffects: true});
const record = {
  id: "travel-probe", name: "Travel probe", enabled: true, status: "loaded",
  origin: "workspace", source: "synthetic", commands: [], hookNames: [], hookCount: 0,
};
const api = reg.createApi(record, {config: cfg, pluginConfig: {}, registrationMode: "full"});
const lines = createInterface({input: process.stdin, crlfDelay: Infinity})[Symbol.asyncIterator]();
const read = async () => JSON.parse((await lines.next()).value);
const write = value => console.log(JSON.stringify(value));
const account = "ref_gateway", group = "10000000000-0000000000@g.us";
const elsewhere = "10000000000-0000000001@g.us";
const participants = {ref_sender_a:"+12025550101", ref_sender_b:"+12025550102"};
cfg.channels = {whatsapp: {
  dmPolicy: "disabled", groupPolicy: "allowlist", groupAllowFrom: Object.values(participants),
  groups: {[group]: {requireMention:false}, [elsewhere]: {requireMention:false}},
}};

let active;
function proof(event) {
  const {input, source, phone} = active;
  if (input.fault === "throw") {
    active.injected = true;
    throw new Error("synthetic interception failure");
  }
  const {ctx} = event;
  const exact = !!source.MessageSid && !!source.Timestamp && ctx.SenderId === phone && ctx.MessageSid === source.MessageSid &&
    ctx.Timestamp === source.Timestamp && ctx.RawBody === source.RawBody &&
    ctx.AccountId === account && ctx.From === group && event.originatingAccountId === account &&
    event.originatingChannel === "whatsapp" && event.originatingTo === group && event.originatingThreadId == null;
  active.exact = exact;
  active.nativeReply = !!source.ReplyToId && [ctx.ReplyToId, ctx.ReplyToIdFull].includes(source.ReplyToId);
  // This independent observation (including competing-prompt status) is
  // simulated, not evidence that a running gateway supplies such a proof.
  return {
    original: exact && input.original, admitted: active.allowed, uncontested: input.uncontested,
    replyHandle: input.replyHandle, otherPrompt: exact && input.otherPrompt,
  };
}

async function receive(turn) {
  active.hooks++;
  // Only translate the test phone and group into the fixture's opaque refs.
  const ref = Object.keys(participants).find(k => participants[k] === turn.sender);
  write({turn: {...turn, group: turn.group === group ? "ref_testroom" : null, sender: ref}});
  let result = await read();
  if (result?.offer) {
    // Recorder inside the live callback, with Python's private fence held.
    // Negative tests perturb the acknowledgement, never send a real payload.
    const {offer} = result;
    const fault = active.input.fault;
    const pinned = active.exact && turn.eligible && offer.route[0] === account &&
      offer.route[1] === "ref_testroom" && offer.route[2] === active.input.audience;
    active.offered = true;
    if (routing) write(pinned ? await recordHandoff(offer) : null);
    else if (!pinned || fault === "lost") write(null);
    else if (fault === "queued") write({queued:true});
    else if (fault === "altered") write({...offer, text:"changed"});
    else if (fault === "misrouted") write({...offer, route:[account,"ref_elsewhere",offer.route[2]]});
    else write(offer);
    result = await read();
  }
  active.consumed = result;
  return result;
}

// Modes are fixed at process startup, never selected by a chat message.
const explicit = mode?.startsWith("--explicit-");
if (routing) await installGuard();
if (mode === "--explicit-absent" || mode === "--explicit-routing-only") {
  assert.equal(match("/travel approve",{channel:"whatsapp"}), null);
  if (routing) init(reg.registry);
} else {
  registerTravel(api, {account: mode === "--explicit-routing-mismatch" ? "unbound" : account,group}, receive, proof);
  assert.equal(reg.registry.diagnostics.length, 0);
  assert.deepEqual(record.commands, ["travel"]);
  assert.ok(match("/travel example",{channel:"whatsapp"}));
  assert.ok(!match("/traveler",{channel:"whatsapp"}));
  assert.ok(!match("/travel",{channel:"telegram"}));
  const first = match("/travel",{channel:"whatsapp"}).command;
  assert.ok(first && first.requireAuth && first.acceptsArgs);
  assert.deepEqual(await first.handler(), {});
  api.registerCommand({name:"travel", description:"collision", handler:()=>{throw Error("collision")}});
  assert.equal(reg.registry.diagnostics.length, 1);
  assert.deepEqual(record.commands, ["travel"]);
  assert.equal(match("/travel",{channel:"whatsapp"}).command, first);
  if (mode !== "--command-only" && mode !== "--explicit-command") init(reg.registry);
}
const counts = () => ({tool:0,block:0,final:0});
function reject() { active.sends++; throw Error("offline only"); }
const dispatcher = {sendToolResult:reject,sendBlockReply:reject,sendFinalReply:reject,
  waitForIdle:async()=>{},getQueuedCounts:counts,getFailedCounts:counts,markComplete:()=>{}};

// Reproduce the pinned monitor's choice of command auth and turn, not an
// unconditional CommandAuthorized=true. Stop at a recording default resolver.
const inbox = debounce({
  debounceMs:0, buildKey: msg => msg.from,
  onFlush: async entries => {
    assert.equal(entries.length, 1);
    const [msg] = entries;
    const authorized = shouldComputeCommandAuthorized(msg.body,cfg)
      ? await resolveWhatsAppCommandAuthorized({cfg,msg}) : undefined;
    const control = isControlCommandMessage$1(msg.body,cfg);
    const ctx = await build({
      msg, sender:{id:getPrimaryIdentityId(getSenderIdentity(msg))}, commandAuthorized:authorized,
      commandTurn: control
        ? {kind:"text-slash",source:"text",authorized:Boolean(authorized),body:msg.body}
        : {kind:"normal",source:"message",authorized:false,body:msg.body},
      conversationId:msg.from, route:{accountId:msg.accountId,agentId:"synthetic"},
      rawBody:msg.body, combinedBody:msg.body, commandBody:msg.body, visibleReplyTo:msg.replyTo,
    });
    active.authorized = ctx.CommandAuthorized === true;
    active.control = control;
    await dispatch({ctx,cfg,dispatcher,replyResolver:async(inbound)=>{
      active.resolved++;
      if (explicit) await recordCommandResolution(inbound);
    }});
    active.dispatched = true;
  },
  onError: error => {
    active.failed = true;
    if (explicit) console.error(error.name, error.code, error.message.slice(0,200));
  },
});

write({ready:process.version});
for await (const line of lines) {
  const input = JSON.parse(line);
  if (mode === "--explicit-routing-only" && !input.ctx && input.guardPhase) {
    await guardLifecycle(input.guardPhase);
    continue;
  }
  if (input.cold) resetDedupe(); // isolated in-process cache only
  const source = input.ctx;
  const from = source.From === "ref_testroom" ? group : elsewhere;
  const phone = participants[source.SenderId] ?? "+12025550103";
  const msg = {id:source.MessageSid,accountId:source.AccountId,chatType:"group",from,chatId:from,to:"self",
    sender:{jid:phone.slice(1)+"@s.whatsapp.net"}, body:source.RawBody,
    timestamp:source.Timestamp ? parseWhatsAppTimestampSeconds(source.Timestamp/1000)*1000 : undefined,
    replyTo:source.ReplyToId ? {id:source.ReplyToId,body:input.replyHandle ? undefined : "quoted synthetic text"} : undefined};
  if (routing) shapeInbound(msg, input);
  const access = await checkInboundAccessControl({cfg,accountId:msg.accountId,group:true,from,remoteJid:from,
    selfE164:null,senderE164:getSenderIdentity(msg).e164,isFromMe:false});
  active = {input,source,phone,allowed:access.allowed,hooks:0,resolved:0,sends:0,offered:false};
  if (routing) active.msg = msg;
  if (active.allowed) await inbox.enqueue(msg);
  const {allowed,dispatched,failed,authorized,control,hooks,exact,consumed,offered,resolved,sends} = active;
  assert.ok(!failed && (!allowed || dispatched));
  assert.equal(sends,0);
  assert.equal(!!active.injected, input.fault === "throw");
  write({allowed,authorized,control,hooks,exact,consumed,offered,resolved,sends,nativeReply:active.nativeReply,
    ...(routing && {guard:!!active.guard, native:active.native, visible:!!msg.replyTo, captured:!!active.captured}),
    ...(routing && {stopFault:!!active.stopFault,peer:!!active.peer}),
    ...(routing && active.direct && {direct:active.direct}),
    ...(explicit && {commandCalls:active.commandCalls ?? 0, continuation:active.continuation, reply:active.reply,
      injected:!!active.injected, intercepted:!!active.intercepted})});
}
