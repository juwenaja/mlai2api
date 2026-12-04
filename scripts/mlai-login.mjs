#!/usr/bin/env node
/**
 * mlai-login.mjs - standalone PKCE device login for the ML AI device protocol.
 *
 * Starts a loopback listener, opens the approval page in a browser, exchanges the
 * returned code for a device token and stores it in a private file.
 *
 * Usage:
 *   node mlai-login.mjs [--out <file>] [--label <name>] [--no-open] [--timeout <sec>]
 *                       [--callback-port <port>] [--expected-email <email>]
 *
 * Env: MLAI_BASE (trusted issuer origin, default https://code.ml.ai), MLAI_CLIENT_VERSION
 */

import http from "node:http";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const args = process.argv.slice(2);
function argValue(flag) {
  const i = args.indexOf(flag);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : null;
}
const hasFlag = (f) => args.includes(f);

function normalizeOrigin(value) {
  let u;
  try {
    u = new URL(String(value));
  } catch {
    return null;
  }
  const loopback = u.hostname === "127.0.0.1" || u.hostname === "[::1]";
  if (u.protocol !== "https:" && !(u.protocol === "http:" && loopback)) return null;
  if (u.username || u.password || u.search || u.hash || (u.pathname !== "/" && u.pathname !== "")) return null;
  return u.origin;
}

const BASE = normalizeOrigin(process.env.MLAI_BASE || "https://code.ml.ai");
if (!BASE) {
  console.error("MLAI_BASE must be an https origin (http only for a literal loopback address)");
  process.exit(1);
}
const SURFACE = "laptop";
const LABEL = argValue("--label") || process.env.MLAI_LABEL || "mlai-bridge";
const CLIENT_VERSION = process.env.MLAI_CLIENT_VERSION || "0.3.40";
const OUT_FILE = argValue("--out") || path.join(os.homedir(), ".mlai-bridge-token.json");
const NO_OPEN = hasFlag("--no-open");
const EXPECTED_EMAIL_SET = hasFlag("--expected-email");
const EXPECTED_EMAIL_ARG = argValue("--expected-email");
if (EXPECTED_EMAIL_SET && (EXPECTED_EMAIL_ARG === null || !EXPECTED_EMAIL_ARG.trim() || EXPECTED_EMAIL_ARG.startsWith("--"))) {
  console.error("--expected-email needs a non-empty email address");
  process.exit(1);
}
const EXPECTED_EMAIL = EXPECTED_EMAIL_ARG === null ? null : EXPECTED_EMAIL_ARG.trim().toLowerCase();
const TIMEOUT_MS = (Number(argValue("--timeout")) || 240) * 1000;
const CALLBACK_PORT = argValue("--callback-port") === null ? 0 : Number(argValue("--callback-port"));
if (!Number.isInteger(CALLBACK_PORT) || CALLBACK_PORT < 0 || CALLBACK_PORT > 65535) {
  console.error("--callback-port must be 0..65535");
  process.exit(1);
}

const verifier = crypto.randomBytes(32).toString("base64url");
const state = crypto.randomBytes(24).toString("base64url");
const challenge = crypto.createHash("sha256").update(verifier).digest("base64url");

const apiHeaders = (token) => ({
  "Content-Type": "application/json",
  Accept: "application/json",
  "X-MLAI-Client": SURFACE,
  "X-MLAI-Version": CLIENT_VERSION,
  "X-MLAI-Protocol": "1",
  ...(token ? { Authorization: "Bearer " + token } : {}),
});

async function post(route, body, token) {
  const r = await fetch(BASE + route, {
    method: "POST",
    headers: apiHeaders(token),
    body: JSON.stringify(body),
    redirect: "error",
    signal: AbortSignal.timeout(30_000),
  });
  const j = await r.json().catch(() => ({}));
  return { ok: r.ok, status: r.status, json: j && typeof j === "object" ? j : {} };
}

function writePrivate(file, text) {
  const dir = path.dirname(file);
  fs.mkdirSync(dir, { recursive: true });
  try {
    if (fs.lstatSync(file).isSymbolicLink()) throw new Error("refusing to write through a symlink");
  } catch (e) {
    if (e.code !== "ENOENT") throw e;
  }
  const tmp = path.join(dir, "." + path.basename(file) + "." + crypto.randomBytes(6).toString("hex"));
  try {
    fs.writeFileSync(tmp, text, { mode: 0o600, flag: "wx" });
    fs.renameSync(tmp, file);
  } catch (e) {
    try { fs.unlinkSync(tmp); } catch {}
    throw e;
  }
}

function findOnPath(name) {
  for (const dir of (process.env.PATH || "").split(path.delimiter)) {
    if (!dir) continue;
    const p = path.join(dir, name);
    try {
      fs.accessSync(p, fs.constants.X_OK);
      return p;
    } catch {}
  }
  return null;
}

function openCandidates(url) {
  if (process.platform === "darwin") return [["/usr/bin/open", [url], false]];
  if (process.platform === "win32") {
    return [[path.join(process.env.SystemRoot || "C:\\Windows", "explorer.exe"), [url], true]];
  }
  const out = [];
  if (process.env.WSL_DISTRO_NAME) {
    const p = findOnPath("explorer.exe");
    if (p) out.push([p, [url], true]);
  }
  const xdg = findOnPath("xdg-open");
  if (xdg) out.push([xdg, [url], false]);
  const gio = findOnPath("gio");
  if (gio) out.push([gio, ["open", url], false]);
  return out;
}

function launch(cmd, argv, anyExit, cb) {
  let settled = false;
  let timer = null;
  const settle = (ok) => {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    cb(ok);
  };
  let child;
  try {
    const env = { ...process.env };
    for (const k of ["NINEROUTER_PASSWORD", "NINEROUTER_API_KEY", "API_KEY", "MLAI_TOKEN", "MLAI_BRIDGE_API_KEY"]) delete env[k];
    child = spawn(cmd, argv, { stdio: "ignore", detached: true, env });
  } catch {
    return settle(false);
  }
  child.once("error", () => settle(false));
  child.once("exit", (code) => settle(anyExit || code === 0));
  child.unref();
  timer = setTimeout(() => settle(true), 1500);
}

function openBrowser(url) {
  const candidates = openCandidates(url);
  const tryNext = (i) => {
    if (i >= candidates.length) {
      console.log("OPEN_FAILED: open AUTH_URL manually.");
      return;
    }
    const [cmd, argv, anyExit] = candidates[i];
    launch(cmd, argv, anyExit, (ok) => (ok ? console.log("BROWSER_OPENED") : tryNext(i + 1)));
  };
  tryNext(0);
}

let handled = false;
const timer = setTimeout(() => {
  console.error("PKCE_TIMEOUT (no callback in " + TIMEOUT_MS / 1000 + "s)");
  process.exit(1);
}, TIMEOUT_MS);

const finish = (code, msg) => {
  clearTimeout(timer);
  if (msg) console.error(msg);
  server.close();
  setTimeout(() => process.exit(code), 100);
};

async function exchangeAndStore(code) {
  const ex = await post("/api/clients", { action: "exchange", code, verifier });
  const token = ex.json.token;
  if (!ex.ok || typeof token !== "string" || !token.startsWith("mlaid_")) {
    return finish(3, "PKCE_EXCHANGE_FAIL (HTTP " + ex.status + ")");
  }
  const who = await post("/api/laptop", { action: "whoami" }, token);
  if (!who.ok || !((typeof who.json.owner === "string" && who.json.owner) || (typeof who.json.email === "string" && who.json.email))) {
    return finish(4, "PKCE_WHOAMI_FAIL (token not stored)");
  }
  if (EXPECTED_EMAIL && (typeof who.json.email !== "string" || who.json.email.trim().toLowerCase() !== EXPECTED_EMAIL)) {
    return finish(4, "PKCE_ACCOUNT_MISMATCH (token not stored)");
  }
  const payload = {
    server: BASE,
    token,
    expires: ex.json.expires ?? null,
    deviceId: ex.json.deviceId || ex.json.device?.id || null,
    label: LABEL,
    surface: SURFACE,
  };
  writePrivate(OUT_FILE, JSON.stringify(payload, null, 2));
  console.log("PKCE_OK");
  console.log("WROTE " + OUT_FILE);
  finish(0);
}

const server = http.createServer((req, res) => {
  const hdrs = { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" };
  let u;
  try {
    u = new URL(req.url, "http://127.0.0.1");
  } catch {
    res.writeHead(400, hdrs);
    res.end("Bad request");
    return;
  }
  const st = u.searchParams.get("state") || "";
  const code = u.searchParams.get("code") || "";
  const gotState = Buffer.from(st);
  const wantState = Buffer.from(state);
  const stateOk = gotState.length === wantState.length && crypto.timingSafeEqual(gotState, wantState);
  if (handled || req.method !== "GET" || u.pathname !== "/callback" || !stateOk) {
    res.writeHead(400, hdrs);
    res.end("Invalid callback");
    return;
  }
  handled = true;
  if (u.searchParams.get("error") || code.length < 50 || code.length > 3500) {
    res.writeHead(400, hdrs);
    res.end("Authorization cancelled or invalid.");
    finish(2, "PKCE_ERROR cancelled");
    return;
  }
  res.writeHead(200, hdrs);
  res.end("Code received; return to the terminal.");
  exchangeAndStore(code).catch(() => finish(3, "PKCE_EXCHANGE_FAIL"));
});
server.requestTimeout = 10_000;

server.listen(CALLBACK_PORT, "127.0.0.1", () => {
  const port = server.address().port;
  const authUrl = new URL("/clients/auth", BASE);
  authUrl.searchParams.set("port", String(port));
  authUrl.searchParams.set("state", state);
  authUrl.searchParams.set("challenge", challenge);
  authUrl.searchParams.set("surface", SURFACE);
  authUrl.searchParams.set("label", LABEL);
  console.log("PKCE_LISTENING port=" + port);
  console.log("AUTH_URL " + authUrl.toString());
  if (NO_OPEN) {
    console.log("NO_OPEN: open AUTH_URL in a browser signed in to the intended account.");
    return;
  }
  openBrowser(authUrl.toString());
});
server.on("error", () => {
  console.error("callback port is unavailable");
  process.exit(1);
});
