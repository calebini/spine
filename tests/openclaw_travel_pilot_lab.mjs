// Private pipes to qualify_openclaw_pilot.py. No network adapter is loaded.
// With OC_ROOT use the installed public SDK for context projection only.
import {createInterface} from "node:readline";
import {createRequire} from "node:module";
import {readFileSync} from "node:fs";
import {createHash} from "node:crypto";
import assert from "node:assert/strict";
import {registerPilot} from "./openclaw_travel_pilot.mjs";

const root = process.argv[1];
let project, finalize;
if (root) {
  const pkg = root+"/package.json";
  assert.equal(createHash("sha256").update(readFileSync(pkg)).digest("hex"),
    "63900a0874d6f16e622991557031d449a8fbcfddfbb3a6e10955b9ec9f48fa5b");
  const sdk = name => import(createRequire(pkg).resolve("openclaw/plugin-sdk/"+name));
  ({buildChannelInboundEventContext:project} = await sdk("channel-inbound"));
  ({finalizeInboundContext:finalize} = await sdk("reply-runtime"));
}
const write = data => console.log(JSON.stringify(data));
const lines = createInterface({input:process.stdin,crlfDelay:Infinity})[Symbol.asyncIterator]();
const read = async () => JSON.parse((await lines.next()).value);
const scope = {account:"ref_gateway",room:"ref_testroom",audience:"ref_family",
  self:"ref_self",senders:new Set(["ref_sender_a","ref_sender_b"])};
let hook, current, trace, serial=0, enabled=true;
const recorded = new Map();
const adapter = {
  async sendText({accountId,to,text,replyToId}) {
    assert.equal(accountId,scope.account);
    assert.equal(to,scope.room);
    assert.equal(replyToId,current.ctx.MessageSid);
    assert.equal(++trace.attempts,1);
    const fault = current.fault;
    if (fault === "transport") throw Error("synthetic delivery failure");
    const id = fault === "collision" ? "key1" : "key"+(++serial);
    recorded.set(id,fault === "changed" ? text+"!" : text);
    return {channel:"whatsapp",messageId:fault === "unknown" ? "unknown" : id,
      toJid:fault === "wrong-room" ? "other" : to};
  },
};
registerPilot({
  registerCommand:cmd=>assert.deepEqual(cmd.handler(),{}),
  on:(name,fn)=>{assert.equal(name,"reply_dispatch");hook=fn;},
  runtime:{channel:{outbound:{loadAdapter:async name=>{
    assert.equal(name,"whatsapp");
    return adapter;
  }}}},
},scope,{
  enabled:()=>enabled,
  original:({ctx})=>{
    if (current.fault === "throw") throw Error("synthetic host failure");
    return current.original && current.admitted &&
      ["AccountId","From","SenderId","RawBody","Timestamp","MessageSid"].every(k=>ctx[k]===current.ctx[k]);
  },
  uncontested:()=>current.uncontested,
  now:async()=>{write({sample:true});return (await read()).at;},
  async consume(turn,send) {
    trace.hooks++;
    write({turn});
    let result=await read();
    if (result?.offer) {
      trace.offered=true;
      let ack=null;
      try { ack=await send(result.offer); } catch { trace.failure=true; }
      if (!ack) enabled=false;
      write(ack);
      result=await read();
    }
    trace.consumed=result;
  },
});

write({ready:root ? "installed public SDK" : "local projection"});
for await (const line of lines) {
  current=JSON.parse(line);
  const c=current.ctx, id=c.ReplyToId;
  const quote=id ? {id,body:recorded.get(id) ?? "unrecognized",sender:scope.self} : undefined;
  const ctx=project ? await project({
    channel:"whatsapp",finalize,messageId:c.MessageSid,timestamp:c.Timestamp,
    from:c.From,sender:{id:c.SenderId},conversation:{kind:"group",id:c.From},
    route:{accountId:c.AccountId,agentId:"synthetic"},reply:{to:"self",originatingTo:c.From},
    message:{body:c.RawBody,rawBody:c.RawBody,commandBody:c.RawBody},
    access:{commands:{authorized:c.CommandAuthorized}},supplemental:{quote},
  }) : {...c,ReplyToBody:quote?.body,ReplyToSender:quote?.sender};
  trace={hooks:0,attempts:0,offered:false,sends:0};
  let result;
  if (current.fault === "missing") {
    // Fault injected at the registration boundary, not a live gateway.
    enabled=false;
  } else try {
    result=await hook({...current,ctx,sendPolicy:"allow"},{cfg:{}});
  } catch (error) {
    if (current.fault !== "throw" || error.message !== "synthetic host failure") throw error;
    enabled=false;
    trace.failure=true;
  }
  write({...trace,enabled,resolved:result?.handled ? 0 : 1});
}
