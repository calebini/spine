// Private pipe, not an RPC server. No CLI, tool calls, ambient credentials
// or database argument. Reusing an old session after a failure is forbidden.
import {spawn} from "node:child_process";
import {closeSync, ftruncateSync, lstatSync, openSync, readFileSync, writeSync} from "node:fs";
import {dirname, isAbsolute} from "node:path";
import {createInterface} from "node:readline";

export function requireSafe(condition) {
  if (!condition) throw new Error("Spine travel pilot unavailable");
}

export function readScope(path) {
  requireSafe(typeof path === "string" && isAbsolute(path));
  const folder = lstatSync(dirname(path));
  const file = lstatSync(path);
  const own = stat => stat.uid === process.getuid() && !(stat.mode & 0o077);
  requireSafe(own(folder) && folder.isDirectory() && own(file) && file.isFile() && file.size <= 4096);
  const scope = JSON.parse(readFileSync(path, "utf8"));
  const {account, room, self, senders, agent, python} = scope;
  const exact = x => typeof x === "string" && /^[a-z0-9][a-z0-9_-]{0,62}$/.test(x);
  const person = x => typeof x === "string" && /^(?:\+[1-9]\d{6,14}|\d{5,24}@(lid|s\.whatsapp\.net))$/.test(x);
  requireSafe(Object.keys(scope).sort().join() === "account,agent,python,room,self,senders");
  requireSafe(exact(account) && exact(agent) && typeof room === "string" && /^\d{5,30}(-\d{1,20})?@g\.us$/.test(room));
  requireSafe(Array.isArray(senders) && senders.length === 2 && senders.every(person) &&
    person(self) && new Set([self, ...senders]).size === 3);
  requireSafe(typeof python === "string" && isAbsolute(python) && python.endsWith("/bin/python"));
  return scope;
}

export async function bounded(action, timeoutMs) {
  let timer;
  try {
    return await Promise.race([action(), new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("pilot timeout")), timeoutMs);
    })]);
  } finally {
    clearTimeout(timer);
  }
}

// The private .used file is both an exclusive one-run interlock and a
// synthetic count readout. It never contains a message, key or proposal.
export function startOwner(python, path, onLoss) {
  const marker = openSync(path + ".used", "wx", 0o600);
  let child;
  try {
    // Let an isolated operator pin a single local TZif provider. Do not
    // inherit credentials, Python search paths or Spine database settings.
    const root = process.env.PYTHONTZPATH;
    if (root != null) requireSafe(isAbsolute(root) && !root.includes(":"));
    child = spawn(python, ["-I", "-B", "-u", "-m", "spine.runtime.travel_pilot"], {
      cwd: "/", env: root ? {PYTHONTZPATH:root} : {}, stdio: ["pipe", "pipe", "ignore"],
    });
  } catch (error) {
    closeSync(marker);
    throw error;
  }
  const lines = createInterface({input: child.stdout, crlfDelay: Infinity});
  const replies = lines[Symbol.asyncIterator]();
  let stopped = false;
  function stop() {
    if (stopped) return;
    stopped = true;
    lines.close();
    child.stdin.destroy();
    child.kill();
    closeSync(marker);
    onLoss();
  }
  child.once("error", stop);
  child.once("exit", stop);
  child.stdin.on("error", stop);
  child.stdout.on("error", stop);

  async function read() {
    const {value, done} = await replies.next();
    requireSafe(!done && !stopped && value.length <= 4096);
    return JSON.parse(value);
  }
  function send(frame) {
    const line = JSON.stringify(frame) + "\n";
    requireSafe(!stopped && Buffer.byteLength(line) <= 4096);
    child.stdin.write(line);
  }
  function update({periods, audits, claims, receipts}) {
    requireSafe(!stopped && Number.isSafeInteger(periods) && periods >= 0 &&
      periods === audits && periods === receipts && claims === 2 * periods);
    const line = JSON.stringify({periods, audits, claims, receipts}) + "\n";
    requireSafe(writeSync(marker, line, 0) === line.length);
    ftruncateSync(marker, line.length);
  }
  return {
    stop,
    async ready() {
      const hello = await read();
      requireSafe(hello.ready === "spine.travel-pilot.v1" && hello.counts.periods === 0);
      update(hello.counts);
    },
    async consume(turn, deliver) {
      send(turn);
      let result = await read();
      if (result.offer) {
        update(result.counts);
        await deliver(result);
        send({accepted:true});
        result = await read();
      }
      requireSafe(result.done === true);
      update(result.counts);
    },
  };
}
