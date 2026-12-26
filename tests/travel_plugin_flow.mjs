// node tests/travel_plugin_flow.mjs /absolute/path/to/isolated/venv/bin/python
// The plugin, installed Spine child and private ledger are real; the gateway,
// incoming observations and WhatsApp adapter are synthetic. No network or SDK.
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { isAbsolute, join } from "node:path";
import { setTimeout as sleep } from "node:timers/promises";
import plugin from "../extensions/spine-travel-pilot/index.mjs";

const python = process.argv[2];
assert.ok(python && isAbsolute(python), "pass the isolated Python executable");
const account = "pilot", room = "123456789-12345@g.us", self = "+15550000000";
const senders = ["+15550000001", "+15550000002"], agent = "travel-pilot";
const [a, b] = senders;
const dir = mkdtempSync(join(tmpdir(), "spine-travel-plugin-"));
let pilotFile = join(dir, "binding.json");
const config = { pilotFile };
const match = { channel: "whatsapp", accountId: account, peer: { kind: "group", id: room } };
const sessionKey = `agent:${agent}:whatsapp:group:${room}`;
const cfg = {
  plugins: { entries: { "spine-travel-pilot": { enabled: true, config } } },
  bindings: [{ agentId: agent, match }],
  agents: { list: [{ id: agent, tools: { deny: ["*"] } }] },
};
const counts = () => JSON.parse(readFileSync(pilotFile + ".used", "utf8"));
const empty = { periods: 0, audits: 0, claims: 0, receipts: 0 };
const sent = [];
let fault;
const adapter = {
  async sendText(params) {
    const messageId = "summary-or-receipt-" + (sent.length + 1);
    sent.push({ ...params, messageId });
    if (fault === "wrong-room") return {channel:"whatsapp", toJid:"99999@g.us", messageId};
    if (fault === "lost") throw new Error("recording adapter lost the acknowledgement");
    if (fault === "collision" && params.replyToId === collisionTurn) {
      return {channel:"whatsapp", toJid:room, messageId:sent.at(-2).messageId};
    }
    return { channel: "whatsapp", toJid: params.to, messageId };
  },
};

async function register() {
  const host = {};
  plugin.register({
    registrationMode: "full", pluginConfig: config, config: cfg,
    registerCommand(command) { host.command = command; },
    registerService(service) { host.service = service; },
    on(name, fn) { if (name === "reply_dispatch") host.dispatch = fn; },
    runtime: {
      version: "2026.6.6",
      channel: {
        outbound: { loadAdapter: async id => id === "whatsapp" ? adapter : null },
        routing: { resolveAgentRoute({ channel, accountId, peer }) {
          assert.deepEqual({ channel, accountId, peer }, match);
          return { channel, accountId, agentId: agent, sessionKey, matchedBy: "binding.peer" };
        } },
      },
    },
  });
  assert.equal(host.command.name, "travel");
  assert.deepEqual(host.command.channels, ["whatsapp"]);
  assert.equal(host.command.requireAuth, true);
  assert.equal(host.command.acceptsArgs, true);
  assert.deepEqual(await host.command.handler({ args: "approve" }), {});
  return host;
}

let serial = 0, collisionTurn;
function turn(sender, body, quote, fields = {}) {
  const ctx = {
    Provider: "whatsapp", ChatType: "group", AccountId: account, From: room, SenderId: sender,
    RawBody: body, CommandBody: body, CommandAuthorized: true,
    MessageSid: "inbound-" + (++serial), Timestamp: Math.floor(Date.now() / 1000) * 1000,
    SessionKey: sessionKey,
    ...(quote && { ReplyToId: quote.messageId, ReplyToBody: quote.text, ReplyToSender: self }),
    ...fields,
  };
  return { ctx, sessionKey: ctx.SessionKey, originatingChannel: "whatsapp", originatingAccountId: account,
    originatingTo: ctx.From, sendPolicy: "allow" };
}

// Source times are whole seconds. A queued callback alone does not establish order.
const nextSecond = () => sleep(1010 - (Date.now() % 1000));
const approve = "/travel approve", decline = "/travel decline";
const first = "/travel Lynn will be in Toronto January 10 through 17, 2027. Update her timezone.";
const second = "/travel Caleb will be in Toronto January 20 through 21, 2027. Update his timezone.";
const ask = "Reply to this summary with /travel approve or /travel decline";
let host;
async function dispatch(event, expect = "silent") {
  const before = sent.length;
  const result = await host.dispatch(event, { cfg });
  assert.equal(Boolean(result?.handled), expect !== "ordinary");
  assert.equal(sent.length - before, expect === "send" ? 1 : 0);
  if (expect !== "send") return;
  const reply = sent[before];
  assert.equal(reply.accountId, account);
  assert.equal(reply.to, room);
  assert.equal(reply.replyToId, event.ctx.MessageSid);
  for (const secret of [room, self, ...senders, "ref_sender", "ledger_instance_"]) {
    assert.ok(!reply.text.includes(secret));
  }
  return reply;
}

try {
  const binding = JSON.stringify({ python, account, room, self, senders, agent });
  writeFileSync(pilotFile, binding, { mode: 0o600 });
  const inspection = {registrationMode:"discovery"};
  plugin.register(inspection); // no services, command registration or disk access on inspection
  for (const bad of [
    { ...cfg, bindings:[] },
    { ...cfg, agents:{list:[{id:agent,tools:{profile:"coding"}}]} },
    { ...cfg, broadcast:{[room]:["other"]} },
  ]) {
    host = await register();
    await assert.rejects(async () => host.service.start({config:bad}));
    assert.ok(!existsSync(pilotFile + ".used"));
  }
  host = await register();
  await host.service.start({ config: cfg });
  await nextSecond();
  const request = turn(a, first, null, { ForwardedFrom: "fixture" });
  const one = await dispatch(request, "send");
  assert.ok(one.text.includes(ask));
  assert.match(one.text, /Lynn.*America\/Toronto.*2027-01-10.*2027-01-18/);
  await dispatch(request); // an exact duplicate cannot mint another summary
  await nextSecond();
  const two = await dispatch(turn(b, second), "send");
  assert.ok(two.text.includes(ask));
  assert.match(two.text, /Caleb.*America\/Toronto.*2027-01-20.*2027-01-22/);
  assert.deepEqual(counts(), empty);
  await nextSecond();
  await dispatch(turn(a, "yes", one), "ordinary");
  await dispatch(turn(b, "no", two), "ordinary");
  await dispatch(turn(a, approve, one, { From: "55555@g.us" }), "ordinary");
  await dispatch(turn(a, approve));
  await dispatch(turn(a, "/travel@anchor approve", one));
  await dispatch(turn(a, "/travel approve now", one));
  await dispatch(turn(a, approve, one, { Timestamp: request.ctx.Timestamp }));
  await dispatch(turn(a, approve, one, { MessageSids:["m1","m2"] }));
  await dispatch(turn("+15550000003", approve, one));
  await dispatch(turn(b, approve, one));
  await dispatch(turn(a, decline, two));
  await dispatch(turn(a, approve, one, { ReplyToIdFull: two.messageId }));
  await dispatch(turn(a, approve, one, { ReplyToSender: "unknown sender" }));
  await dispatch(turn(a, approve, one, { ReplyToBody: undefined }));
  await dispatch(turn(a, approve, one, { ReplyToBody: one.text + "!" }));
  await dispatch(turn(a, approve, one, { ForwardedFrom: "fixture" }));
  await dispatch(turn(a, approve, one, { CommandAuthorized: false }));
  await nextSecond();
  const no = turn(b, decline, two);
  assert.match((await dispatch(no, "send")).text, /declined/i);
  await dispatch(no);
  await dispatch(turn(b, approve, two));
  assert.deepEqual(counts(), empty);
  await nextSecond();
  const yes = turn(a, approve, one);
  const receipt = await dispatch(yes, "send");
  assert.match(receipt.text, /Receipt T-[a-f0-9]{32}/);
  assert.match(receipt.text, /Lynn.*America\/Toronto.*2027-01-10.*2027-01-18/);
  await dispatch(yes);
  await dispatch(turn(a, approve, one));
  assert.equal(sent.length, 4);
  const committed = { periods: 1, audits: 1, claims: 2, receipts: 1 };
  assert.deepEqual(counts(), committed);
  await host.service.stop({ config: cfg });
  host = await register();
  await assert.rejects(async () => host.service.start({ config: cfg }));
  assert.deepEqual(counts(), committed);
  console.log("PASS: two summaries, one decline, one receipt, one write, two claims; one-shot restart refused");
  for (fault of ["wrong-room", "lost", "collision"]) {
    pilotFile = config.pilotFile = join(dir, fault + ".json");
    writeFileSync(pilotFile, binding, {mode:0o600});
    host = await register();
    await host.service.start({config:cfg});
    await nextSecond();
    const old = fault === "collision" ? await dispatch(turn(a, first), "send") : one;
    const attempt = turn(b, second);
    collisionTurn = attempt.ctx.MessageSid;
    await dispatch(attempt, "send"); // recorded attempt, not a valid ACK
    await nextSecond();
    await dispatch(turn(b, approve, sent.at(-1)));
    await dispatch(turn(a, approve, old));
    assert.deepEqual(counts(), empty);
    await host.service.stop({config:cfg});
  }
  console.log("PASS: wrong destination, lost ACK and key collision fenced; old and new decisions failed closed");
  pilotFile = config.pilotFile = join(dir, "after-commit.json");
  writeFileSync(pilotFile, binding, {mode:0o600});
  host = await register();
  await host.service.start({config:cfg});
  await nextSecond();
  fault = null;
  const prompt = await dispatch(turn(b, first), "send");
  await nextSecond();
  fault = "lost";
  const decision = turn(b, approve, prompt);
  await dispatch(decision, "send");
  await dispatch(decision);
  assert.deepEqual(counts(), committed);
  console.log("PASS: lost receipt did not hide the committed write or open another decision");
} finally {
  try {
    await host?.service.stop({ config: cfg });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
