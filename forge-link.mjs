// Node 22+. No package dependencies. Mount only in a loopback development service.
import { createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { execFileSync } from "node:child_process";
import {
  existsSync,
  openSync,
  closeSync,
  constants,
  readFileSync,
  fstatSync,
  lstatSync,
} from "node:fs";
import { isAbsolute, join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";

const route = "/__failforge";
export const scenarios = ["dependency", "timeout", "recovery", "business"];
function key(port) {
  const dir = process.env.FORGE_LINKS;
  if (
    !dir ||
    !isAbsolute(dir) ||
    !Number.isInteger(port) ||
    port < 1024 ||
    port > 65535 ||
    [5173, 8711, 8712].includes(port)
  )
    throw Error("Invalid local pairing");
  const folder = lstatSync(dir);
  if (
    !folder.isDirectory() ||
    folder.uid !== process.getuid() ||
    folder.mode & 0o077
  )
    throw Error("Private directory required");
  const fd = openSync(
    join(dir, port + ".key"),
    constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK,
  );
  try {
    const st = fstatSync(fd);
    if (
      !st.isFile() ||
      st.uid !== process.getuid() ||
      st.mode & 0o077 ||
      st.size !== 32
    )
      throw Error("Invalid key");
    return readFileSync(fd);
  } finally {
    closeSync(fd);
  }
}
function snapshot(repo) {
  const state = { revision: null, changes: null };
  if (!repo || !existsSync(join(repo, ".git"))) return state;
  const git = (...args) =>
    execFileSync("git", args, {
      cwd: repo,
      env: {
        PATH: process.env.PATH,
        GIT_OPTIONAL_LOCKS: "0",
        GIT_NO_LAZY_FETCH: "1",
      },
      encoding: "utf8",
      timeout: 1000,
      stdio: ["ignore", "pipe", "ignore"],
    });
  try {
    const ref = git("rev-parse", "--verify", "HEAD").trim();
    if (!/^[a-f0-9]{40}([a-f0-9]{24})?$/.test(ref)) return state;
    state.revision = ref;
  } catch {
    /* A new repository may have no first commit. */
  }
  try {
    const changes = { staged: 0, unstaged: 0, untracked: 0 };
    for (const entry of git(
      "-c",
      "core.fsmonitor=false",
      "status",
      "--porcelain=v1",
      "-z",
      "--no-renames",
      "--untracked-files=normal",
    )
      .split("\0")
      .filter(Boolean)) {
      if (entry.startsWith("??")) {
        changes.untracked++;
        continue;
      }
      if (entry[0] !== " ") changes.staged++;
      if (entry[1] !== " ") changes.unstaged++;
    }
    state.changes = changes;
  } catch {
    /* Report unknown instead of assuming a clean checkout. */
  }
  return state;
}
const canonical = (_, v) =>
  v && typeof v === "object" && !Array.isArray(v)
    ? Object.fromEntries(
        Object.entries(v).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)),
      )
    : v;
export function createProbe({ port, enabled, sandbox, ready, repo }) {
  const secret = key(port),
    capabilities = [...new Set(enabled)].sort(),
    used = new Map(),
    git = snapshot(repo);
  if (!capabilities.length || !capabilities.every((c) => scenarios.includes(c)))
    throw Error("Select supported scenarios");
  const sign = (...parts) =>
    createHmac("sha256", secret)
      .update(JSON.stringify(parts, canonical))
      .digest("hex");
  let busy = false;
  async function exercise(action, signal) {
    if (action === "hello") return { enabled: capabilities, ...git };
    if (action === "recovery") return { ready: (await ready(signal)) === true };
    const checkout = sandbox(),
      id = randomBytes(16).toString("hex");
    let invoked = false,
      cancelled = false;
    async function dependency(deadline) {
      invoked = true;
      if (action === "dependency")
        throw Object.assign(Error("Synthetic failure"), {
          code: "DEMO_UNAVAILABLE",
        });
      if (action === "timeout") {
        try {
          await wait(250, null, {
            signal: deadline ? AbortSignal.any([signal, deadline]) : signal,
          });
        } catch (e) {
          cancelled = !!deadline?.aborted && !signal.aborted;
          throw e;
        }
      }
      return true;
    }
    const [status, count] = await checkout(id, dependency, signal);
    if (![status, count].every(Number.isSafeInteger)) throw Error();
    if (action === "business") {
      const [second, after] = await checkout(id, dependency, signal);
      if (![second, after].every(Number.isSafeInteger)) throw Error();
      return { status, count, second, after, invoked };
    }
    return { status, count, cancelled, invoked };
  }
  return async function probe(req, res) {
    const send = (code, data = {}) => {
      res.writeHead(code, {
        "Content-Type": "application/json",
        "Cache-Control": "no-store",
      });
      res.end(JSON.stringify(data));
    };
    const h = req.headers;
    if (
      req.method !== "GET" ||
      req.url !== route ||
      req.socket.remoteAddress !== "127.0.0.1" ||
      h.host !== "127.0.0.1:" + port ||
      "origin" in h
    )
      return send(403);
    const [action, nonce, stamp, mac] = ["action", "nonce", "time", "mac"].map(
      (k) => h["x-forge-" + k] || "",
    );
    const now = Date.now() / 1000;
    if (
      !/^[a-f0-9]{32}$/.test(nonce) ||
      !/^\d{10}$/.test(stamp) ||
      Math.abs(now - Number(stamp)) > 10 ||
      !/^[a-f0-9]{64}$/.test(mac) ||
      !timingSafeEqual(
        Buffer.from(mac),
        Buffer.from(sign("request", port, action, nonce, stamp)),
      ) ||
      !(action === "hello" || capabilities.includes(action))
    )
      return send(403);
    for (const [k, until] of used) if (until < now) used.delete(k);
    if (busy || used.has(nonce) || used.size >= 256) return send(409);
    used.set(nonce, now + 22);
    busy = true;
    const control = new AbortController();
    let timer, result;
    const work = exercise(action, control.signal).finally(() => {
      busy = false;
    });
    try {
      result = await Promise.race([
        work,
        new Promise((_, reject) => {
          timer = setTimeout(() => {
            control.abort();
            reject(Error());
          }, 650);
        }),
      ]);
    } catch {
      result = { error: "callback failed" };
    } finally {
      clearTimeout(timer);
    }
    send(200, { result, mac: sign("response", port, action, nonce, result) });
  };
}
export function mountExpress(app, options) {
  app.get(route, createProbe(options));
}
