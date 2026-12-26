// Offline SPINE-114 probe. No OpenClaw dependency, plugin manifest or network.
import assert from "node:assert/strict";
import { createInterface } from "node:readline";

import { registerTravel } from "./openclaw_travel_hook.mjs";

// Fake SDK and lockstep, test-only driver. The parent owns the one private
// ledger and recording transport. No reply is returned to generic dispatch.
const lines = createInterface({ input: process.stdin, crlfDelay: Infinity })[Symbol.asyncIterator]();
const read = async () => JSON.parse((await lines.next()).value);
let hook;
registerTravel({
  registerCommand(command) {
    assert.equal(command.name, "travel");
    assert.deepEqual(command.handler(), {});
  },
  on(name, fn) {
    assert.equal(name, "reply_dispatch");
    hook = fn;
  },
}, await read(), async (turn) => {
  console.log(JSON.stringify({ turn }));
  return await read();
});
for await (const line of lines) {
  const result = await hook(JSON.parse(line));
  console.log(JSON.stringify({ handled: result?.handled === true }));
}
