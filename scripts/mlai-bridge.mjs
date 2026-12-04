#!/usr/bin/env node
/**
 * ML AI Code (code.ml.ai) -> OpenAI-Compatible Direct Gateway Bridge
 *
 * Uses the official ML AI Code laptop client protocol (/api/laptop + /api/clients)
 * to acquire a run-scoped OpenAI-compatible gateway lease (https://code.ml.ai/api/model/v1)
 * and forwards /v1/chat/completions natively with full SSE streaming, native tool calling,
 * vision, reasoning_effort (low/high/max), and automatic lease lifecycle cleanup.
 */

import http from "node:http";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";

const PORT = Number(process.env.PORT || 18021);
const BIND_HOSTS = (process.env.BIND_HOSTS || process.env.HOST || "127.0.0.1")
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);
const API_KEY = (process.env.API_KEY || "").trim();
if (!API_KEY || API_KEY === "REPLACE_ME") throw new Error("Set a non-placeholder bridge API_KEY");
const READY_NONCE = process.env.MLAI_READY_NONCE || null;
let ready = false;
const AUTH_FILE = process.env.MLAI_AUTH_FILE || path.join(os.homedir(), ".mlai/bridge-auth.json");
const AUTH_REJECTED_FILE = path.join(path.dirname(AUTH_FILE), "bridge-auth-rejected.json");
const PROJECT_FILE = process.env.MLAI_PROJECT_FILE || path.join(os.homedir(), ".mlai/bridge-project-id");
const CLIENT_VERSION = process.env.MLAI_CLIENT_VERSION || "0.3.40";
const MAX_LEASES = (() => {
  const n = Number(process.env.MLAI_MAX_LEASES);
  return Number.isInteger(n) ? Math.max(1, Math.min(2, n)) : 2;
})();
const LEASE_IDLE_MS = Number(process.env.MLAI_LEASE_IDLE_MS || 600_000); // 10 min
const REQUEST_TIMEOUT_MS = Number(process.env.REQUEST_TIMEOUT_MS || 280_000);
const INCLUDE_FRONTIER = process.env.MLAI_INCLUDE_FRONTIER === "1";

// ---------- Shield: client rate limit, in-flight cap, upstream breaker ----------
// MLAI_RPM_LIMIT: max chat requests per peer per rolling minute (0 disables).
const RATE_LIMIT_RPM = (() => {
  const raw = process.env.MLAI_RPM_LIMIT;
  if (raw === undefined) return 60;
  const value = raw.trim();
  if (!/^[0-9]+$/.test(value)) throw new Error("MLAI_RPM_LIMIT must be a non-negative integer (0 disables it)");
  const n = Number(value);
  if (!Number.isSafeInteger(n)) throw new Error("MLAI_RPM_LIMIT must be a safe integer");
  return n;
})();
// MLAI_MAX_INFLIGHT: max simultaneous chat requests; extras fail fast instead of queueing.
const MAX_INFLIGHT = (() => {
  const n = Number(process.env.MLAI_MAX_INFLIGHT);
  return Number.isInteger(n) ? Math.max(1, n) : 8;
})();
// Breaker: after BREAKER_THRESHOLD consecutive upstream failures, reject calls for
// BREAKER_COOLDOWN_MS without touching the issuer (opencode2api-style cooldown).
const BREAKER_THRESHOLD = (() => {
  const n = Number(process.env.MLAI_BREAKER_THRESHOLD);
  return Number.isInteger(n) ? Math.max(1, n) : 3;
})();
const BREAKER_COOLDOWN_MS = (() => {
  const n = Number(process.env.MLAI_BREAKER_COOLDOWN_MS);
  return Number.isFinite(n) ? Math.max(1000, n) : 60_000;
})();
const breaker = { failures: 0, openUntil: 0 };
let inFlight = 0;
const KNOWN_EFFORTS = ["low", "medium", "high", "max"];
const DEFAULT_BASE = "https://code.ml.ai";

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

const TRUSTED_BASE = normalizeOrigin(process.env.MLAI_BASE || DEFAULT_BASE);
if (!TRUSTED_BASE) throw new Error("MLAI_BASE must be an https origin (http only for literal loopback)");

function isLoopbackUrl(u) {
  return u.hostname === "127.0.0.1" || u.hostname === "[::1]";
}

const DEFAULT_MODELS = [
  { id: "pixis-opus", label: "Opus 5.5R", vision: true, frontier: false, efforts: ["low", "medium", "high", "max"] },
  { id: "pixis-sol", label: "GPT 6.1R Sol", vision: true, frontier: false, efforts: ["low", "medium", "high", "max"] },
  { id: "pixis", label: "Pixis", vision: true, frontier: false, efforts: ["low", "medium", "high", "max"] },
  { id: "ml-ai-forge", label: "ML.ai Forge", vision: false, frontier: false, efforts: ["low", "medium", "high"] },
];

let catalogModels = [...DEFAULT_MODELS];
let authState = null;
let authRejected = null;

function loadAuth() {
  if (process.env.MLAI_TOKEN) {
    return {
      server: TRUSTED_BASE,
      token: process.env.MLAI_TOKEN.trim(),
      expires: null,
      label: "env",
    };
  }
  try {
    const raw = JSON.parse(fs.readFileSync(AUTH_FILE, "utf8"));
    if (raw && typeof raw.token === "string" && raw.token.startsWith("mlaid_")) {
      if (normalizeOrigin(raw.server || DEFAULT_BASE) !== TRUSTED_BASE) {
        console.error("[mlai-bridge] stored token issuer does not match MLAI_BASE; ignoring it");
        return null;
      }
      return {
        server: TRUSTED_BASE,
        token: raw.token.trim(),
        expires: Number(raw.expires) || null,
        deviceId: raw.deviceId || null,
        label: raw.label || "mlai-bridge",
        surface: raw.surface || "laptop",
        projectId: typeof raw.projectId === "string" ? raw.projectId : null,
      };
    }
  } catch {}
  return null;
}

function saveAuth(next) {
  authState = next;
  if (authRejected && authTokenFingerprint(next?.token) !== authRejected.tokenSha256) authRejected = null;
  if (process.env.MLAI_TOKEN) return;
  try {
    fs.mkdirSync(path.dirname(AUTH_FILE), { recursive: true, mode: 0o700 });
    const tmp = AUTH_FILE + ".tmp." + process.pid + "." + crypto.randomBytes(4).toString("hex");
    fs.writeFileSync(tmp, JSON.stringify(next, null, 2), { mode: 0o600, flag: "wx" });
    fs.chmodSync(tmp, 0o600);
    fs.renameSync(tmp, AUTH_FILE);
  } catch (e) {
    console.error("[mlai-bridge] failed to persist refreshed auth:", e.message);
  }
}

function authTokenFingerprint(token) {
  return crypto.createHash("sha256").update(String(token || ""), "utf8").digest("hex");
}

function loadAuthRejection() {
  if (!authState?.token) return null;
  try {
    const raw = JSON.parse(fs.readFileSync(AUTH_REJECTED_FILE, "utf8"));
    if (
      raw?.version !== 1 ||
      ![401, 403].includes(raw.status) ||
      !/^[a-f0-9]{64}$/.test(String(raw.tokenSha256 || ""))
    ) return null;
    if (authTokenFingerprint(authState.token) !== raw.tokenSha256) return null;
    return { status: raw.status, tokenSha256: raw.tokenSha256 };
  } catch {}
  return null;
}

function currentAuthRejectedStatus() {
  if (!authRejected || !authState?.token) return 0;
  return authTokenFingerprint(authState.token) === authRejected.tokenSha256 ? authRejected.status : 0;
}

function markAuthRejected(status) {
  if (![401, 403].includes(status) || !authState?.token) return;
  const rejection = {
    version: 1,
    status,
    tokenSha256: authTokenFingerprint(authState.token),
  };
  authRejected = rejection;
  let tmp = null;
  try {
    fs.mkdirSync(path.dirname(AUTH_REJECTED_FILE), { recursive: true, mode: 0o700 });
    tmp = AUTH_REJECTED_FILE + ".tmp." + process.pid + "." + crypto.randomBytes(4).toString("hex");
    fs.writeFileSync(tmp, JSON.stringify(rejection) + "\n", { mode: 0o600, flag: "wx" });
    fs.chmodSync(tmp, 0o600);
    fs.renameSync(tmp, AUTH_REJECTED_FILE);
  } catch (e) {
    if (tmp) {
      try { fs.unlinkSync(tmp); } catch {}
    }
    console.error("[mlai-bridge] could not persist device-token rejection:", e.message);
  }
  console.error("[mlai-bridge] issuer rejected the device token; chat calls are blocked until authorization is resolved");
}

function loadOrCreateProjectUuid() {
  try {
    const existing = fs.readFileSync(PROJECT_FILE, "utf8").trim();
    if (UUID_RE.test(existing)) return existing;
  } catch {}
  const id = crypto.randomUUID();
  try {
    fs.mkdirSync(path.dirname(PROJECT_FILE), { recursive: true, mode: 0o700 });
    fs.writeFileSync(PROJECT_FILE, id + "\n", { mode: 0o600 });
  } catch {}
  return id;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
authState = loadAuth();
authRejected = loadAuthRejection();
if (authRejected) {
  console.error("[mlai-bridge] the current device token was previously rejected; chat calls are blocked until authorization is resolved");
}
const PROJECT_UUID = UUID_RE.test(String(authState?.projectId || "")) ? authState.projectId : loadOrCreateProjectUuid();

function mlaiHeaders(token) {
  return {
    "Content-Type": "application/json",
    Accept: "application/json",
    "X-MLAI-Client": "laptop",
    "X-MLAI-Version": CLIENT_VERSION,
    "X-MLAI-Protocol": "1",
    ...(token ? { Authorization: "Bearer " + token } : {}),
  };
}

async function mlaiJson(route, body, token, method = "POST") {
  const r = await fetch(TRUSTED_BASE + route, {
    method,
    redirect: "error",
    headers: mlaiHeaders(token),
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
    signal: AbortSignal.timeout(30_000),
  });
  const txt = await r.text();
  let json = {};
  try {
    json = JSON.parse(txt);
  } catch {
    json = { error: txt.slice(0, 300) };
  }
  return { status: r.status, ok: r.ok, json };
}

async function maybeRenewDeviceToken() {
  if (!authState?.token) authState = loadAuth();
  if (!authState?.token || process.env.MLAI_TOKEN) return;
  if (authState.expires == null) return;
  const exp = Number(authState.expires);
  if (!Number.isFinite(exp) || exp <= 0 || exp - Date.now() > 30 * 864e5) return;
  try {
    const res = await mlaiJson("/api/clients", { action: "renew" }, authState.token);
    if (res.ok && res.json?.renewed && typeof res.json.token === "string" && res.json.token.startsWith("mlaid_")) {
      saveAuth({ ...authState, token: res.json.token, expires: res.json.expires });
      console.log("[mlai-bridge] renewed device token; new expires=" + res.json.expires);
    }
  } catch (e) {
    console.error("[mlai-bridge] token renew check failed:", e.message);
  }
}

let catalogLoaded = false;

async function refreshCatalog() {
  try {
    const res = await mlaiJson("/api/clients", undefined, null, "GET");
    if (res.ok && Array.isArray(res.json?.models)) {
      catalogModels = res.json.models
        .filter((m) => m && m.id && m.available !== false && m.hidden !== true)
        .map((m) => {
          const efforts = Array.isArray(m.efforts)
            ? m.efforts.map((e) => String(e).toLowerCase()).filter((e) => KNOWN_EFFORTS.includes(e))
            : [];
          return {
            id: String(m.id),
            label: String(m.label || m.id),
            vision: m.vision !== false,
            frontier: Boolean(m.frontier),
            efforts: Array.isArray(m.efforts) ? efforts : ["low", "high", "max"],
          };
        });
      catalogLoaded = true;
    }
  } catch {}
}

function exposedModels() {
  const baseList = INCLUDE_FRONTIER ? catalogModels : catalogModels.filter((m) => !m.frontier);
  return catalogLoaded ? baseList : DEFAULT_MODELS;
}

function buildExposedModelList() {
  const out = [];
  const seen = new Set();

  const push = (id, ownedBy = "ml-ai-code") => {
    if (seen.has(id)) return;
    seen.add(id);
    out.push({ id, object: "model", created: 1735689600, owned_by: ownedBy });
  };

  for (const m of exposedModels()) {
    push(m.id);
    if (!m.frontier) {
      for (const eff of m.efforts) {
        push(`${m.id}-${eff}`);
      }
    }
  }
  return out;
}

function parseRequestedModel(rawModel) {
  let s = String(rawModel || "pixis-opus").trim();
  // Strip any leading provider prefix if passed through
  if (s.includes("/")) s = s.split("/").pop();

  let effort = null;
  const effMatch = s.match(/^(.*)-(low|medium|high|max)$/i);
  if (effMatch) {
    const candidateBase = effMatch[1];
    const known = new Set([...catalogModels.map((m) => m.id), ...DEFAULT_MODELS.map((m) => m.id)]);
    if (known.has(candidateBase)) {
      s = candidateBase;
      effort = effMatch[2].toLowerCase();
    }
  }
  return { baseModel: s || "pixis-opus", suffixEffort: effort };
}

function validateRequestedModel(baseModel, suffixEffort) {
  const model = exposedModels().find((m) => m.id === baseModel);
  if (!model) {
    const err = new Error("Unknown or unavailable model");
    err.status = 404;
    throw err;
  }
  if (suffixEffort && (model.frontier || !model.efforts.includes(suffixEffort))) {
    const err = new Error("Unsupported reasoning mode for this model");
    err.status = 400;
    throw err;
  }
}

function normalizeEffort(requested, capsEfforts) {
  const allowed = Array.isArray(capsEfforts) && capsEfforts.length ? capsEfforts.map((e) => String(e).toLowerCase()) : ["low", "high", "max"];
  let e = String(requested || "high").toLowerCase();
  if (e === "none" || e === "minimal") e = "low";
  if (e === "xhigh") e = "max";
  if (e === "medium" && !allowed.includes("medium")) e = allowed.includes("high") ? "high" : allowed[0];
  return allowed.includes(e) ? e : allowed.includes("high") ? "high" : allowed[0];
}

// ---------- Run Lease Manager ----------
// leases: live per-model leases; retired: leases no longer reusable but still referenced by streams.
const leases = new Map();
const retired = new Set();
let admissionChain = Promise.resolve();
let shuttingDown = false;

function withAdmission(fn) {
  const run = admissionChain.then(fn, fn);
  admissionChain = run.catch(() => {});
  return run;
}

async function finishLease(lease, state = "completed") {
  if (!lease || lease.finished) return;
  lease.finished = true;
  if (leases.get(lease.baseModel) === lease) {
    leases.delete(lease.baseModel);
  }
  retired.delete(lease);
  try {
    await mlaiJson("/api/laptop", { action: "finish", state }, lease.token);
  } catch {}
}

function retireLease(lease) {
  if (!lease || lease.finished) return;
  if (leases.get(lease.baseModel) === lease) leases.delete(lease.baseModel);
  if (lease.inFlight > 0) {
    lease.retired = true;
    retired.add(lease);
  } else {
    return finishLease(lease, "completed");
  }
}

function releaseLease(lease) {
  if (!lease) return;
  lease.inFlight = Math.max(0, lease.inFlight - 1);
  lease.lastUsed = Date.now();
  if (lease.retired && lease.inFlight === 0) finishLease(lease, "completed").catch(() => {});
}

function reuseLease(lease) {
  lease.inFlight++;
  lease.calls++;
  lease.lastUsed = Date.now();
  return lease;
}

function busyError() {
  const err = new Error("All sessions are busy; retry shortly");
  err.status = 503;
  err.code = "bridge_busy";
  return err;
}

// ---------- Shield enforcement ----------
// Sliding-window request counters per direct peer (no X-Forwarded-For trust:
// clients behind one proxy share its bucket, same as opencode2api).
const rateBuckets = new Map();

function rateCheck(req) {
  if (RATE_LIMIT_RPM === 0) return 0;
  const key = req.socket?.remoteAddress || "unknown";
  const now = Date.now();
  let bucket = rateBuckets.get(key);
  if (!bucket) rateBuckets.set(key, (bucket = []));
  while (bucket.length && bucket[0] <= now - 60_000) bucket.shift();
  if (bucket.length >= RATE_LIMIT_RPM) return Math.max(1, Math.ceil((bucket[0] + 60_000 - now) / 1000));
  bucket.push(now);
  return 0;
}

// Upstream health: 429/5xx, malformed sessions, and transport/timeout errors count;
// local capacity (bridge_busy) and client-side 4xx rejections do not.
function countsAsUpstreamFailure(e) {
  if (!e || e.code === "bridge_busy") return false;
  const s = Number(e.status);
  if (s === 429 || s >= 500) return true;
  return e.name === "AbortError" || e.name === "TimeoutError" || e instanceof TypeError;
}

function noteUpstreamFailure() {
  breaker.failures++;
  if (breaker.failures >= BREAKER_THRESHOLD && breaker.openUntil <= Date.now()) {
    breaker.openUntil = Date.now() + BREAKER_COOLDOWN_MS;
    console.error(`[mlai-bridge] shield: upstream breaker open ${Math.round(BREAKER_COOLDOWN_MS / 1000)}s after ${breaker.failures} consecutive failure(s)`);
  }
}

// Admission gate for POST /v1/chat/completions: breaker -> capacity -> rate.
// Returns true when the request slot was taken (caller must decrement inFlight).
function shieldAdmit(req, res) {
  const now = Date.now();
  const rejectedStatus = currentAuthRejectedStatus();
  if (rejectedStatus) {
    sendJson(res, rejectedStatus, {
      error: {
        message: "ML AI rejected this device token; resolve account access before retrying",
        code: "device_auth_rejected",
        type: "authentication_error",
      },
    });
    return false;
  }
  if (breaker.openUntil > now) {
    sendJson(res, 503, { error: { message: "Upstream is cooling down; retry shortly", code: "upstream_cooldown", type: "api_error" } }, { "Retry-After": String(Math.ceil((breaker.openUntil - now) / 1000)) });
    return false;
  }
  if (breaker.openUntil !== 0) {
    breaker.openUntil = 0;
    breaker.failures = 0;
  }
  if (inFlight >= MAX_INFLIGHT) {
    sendJson(res, 503, { error: { message: "Bridge is at capacity; retry shortly", code: "bridge_busy", type: "api_error" } }, { "Retry-After": "2" });
    return false;
  }
  const retryAfter = rateCheck(req);
  if (retryAfter > 0) {
    sendJson(res, 429, { error: { message: "Rate limit exceeded", code: "rate_limited", type: "rate_limit_error" } }, { "Retry-After": String(retryAfter) });
    return false;
  }
  inFlight++;
  return true;
}

async function acquireLease(baseModel, effort = "high", stale = null) {
  if (!authState?.token) authState = loadAuth();
  if (!authState?.token) {
    const err = new Error("ML AI Code device token not found");
    err.status = 401;
    throw err;
  }
  const rejectedStatus = currentAuthRejectedStatus();
  if (rejectedStatus) {
    const err = new Error("ML AI rejected this device token; resolve account access before retrying");
    err.status = rejectedStatus;
    err.code = "device_auth_rejected";
    throw err;
  }

  const usable = (l) => l && !l.finished && !l.retired && (l.expires || Infinity) - Date.now() > 5 * 60_000;
  const fast = leases.get(baseModel);
  if (!stale && usable(fast)) return reuseLease(fast);

  if (shuttingDown) throw busyError();
  return withAdmission(async () => {
    if (shuttingDown) throw busyError();
    const current = leases.get(baseModel);
    if (current && current === stale) {
      await retireLease(current);
    } else if (usable(current)) {
      return reuseLease(current);
    } else if (current) {
      await retireLease(current);
    }

    await maybeRenewDeviceToken();
    while (leases.size + retired.size >= MAX_LEASES) {
      let victim = null;
      for (const l of leases.values()) {
        if (l.inFlight > 0) continue;
        if (!victim || l.lastUsed < victim.lastUsed) victim = l;
      }
      if (!victim) throw busyError();
      await finishLease(victim, "completed");
    }

    const res = await mlaiJson(
      "/api/laptop",
      {
        action: "start",
        names: 2,
        project: PROJECT_UUID,
        folder: "mlai-bridge",
        title: "9Router Bridge (" + baseModel + ")",
        run: {
          task: "API session",
          mode: "auto",
          model: baseModel,
          effort: effort || "high",
          role: "engineer",
          planApproval: "off",
          askFirst: "never",
          steps: 160,
          requestId: crypto.randomUUID(),
        },
      },
      authState.token
    );

    let gw = null;
    try {
      gw = new URL(String(res.json?.gateway));
    } catch {}
    if (!res.ok) {
      const err = new Error(`ML AI start failed (HTTP ${res.status})`);
      err.status = res.status >= 400 && res.status < 500 ? res.status : 502;
      if ([401, 403].includes(res.status)) {
        err.code = "device_auth_rejected";
        markAuthRejected(res.status);
      } else {
        err.code = "start_failed";
      }
      throw err;
    }
    const plainOk = gw && gw.protocol === "http:" && gw.origin === TRUSTED_BASE && isLoopbackUrl(gw);
    if (
      !gw ||
      typeof res.json?.token !== "string" ||
      !res.json.token ||
      gw.username ||
      gw.password ||
      gw.search ||
      gw.hash ||
      (gw.protocol !== "https:" && !plainOk)
    ) {
      const err = new Error("ML AI start returned an unusable session");
      err.status = 502;
      err.code = "start_malformed";
      throw err;
    }

    const base = gw.toString().replace(/\/$/, "");
    const lease = {
      baseModel,
      runId: res.json.runId,
      token: res.json.token,
      chatUrl: base.endsWith("/chat/completions") ? base : base + "/chat/completions",
      caps: res.json.caps || { efforts: ["low", "high", "max"], nativeTools: true, stream: true, maxTokensField: "max_tokens", headers: {} },
      modelInfo: res.json.model || {},
      expires: Number(res.json.expires) || Date.now() + 3600_000,
      lastUsed: Date.now(),
      calls: 0,
      inFlight: 0,
      finished: false,
      retired: false,
    };
    leases.set(baseModel, lease);
    return reuseLease(lease);
  });
}

// Reap idle leases every 60s so no dangling sessions remain on code.ml.ai
const reaper = setInterval(() => {
  const now = Date.now();
  for (const l of [...leases.values()]) {
    if (l.inFlight === 0 && (now - l.lastUsed > LEASE_IDLE_MS || (l.expires && l.expires - now < 5 * 60_000))) {
      finishLease(l, "completed").catch(() => {});
    }
  }
  for (const [peer, bucket] of rateBuckets) {
    if (!bucket.length || bucket[bucket.length - 1] <= now - 60_000) rateBuckets.delete(peer);
  }
}, 60_000);
reaper.unref?.();

// ---------- HTTP Helpers ----------
function checkAuth(req) {
  const h = String(req.headers.authorization || "");
  const xk = String(req.headers["x-api-key"] || "");
  const got = h.startsWith("Bearer ") ? h.slice(7).trim() : xk.trim();
  const a = Buffer.from(got);
  const b = Buffer.from(API_KEY);
  if (!got || a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

function sendJson(res, status, obj, headers) {
  if (res.writableEnded) return;
  const body = JSON.stringify(obj);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Content-Length": Buffer.byteLength(body),
    ...(headers || {}),
  });
  res.end(body);
}

async function readBody(req, limitBytes = 20 * 1024 * 1024) {
  const chunks = [];
  let size = 0;
  for await (const c of req) {
    size += c.length;
    if (size > limitBytes) {
      const e = new Error("Payload too large");
      e.status = 413;
      throw e;
    }
    chunks.push(c);
  }
  return Buffer.concat(chunks).toString("utf8");
}

function buildUpstreamPayload(clientBody, lease, suffixEffort) {
  const caps = lease.caps || {};
  const payload = { ...clientBody };

  // Gateway binds the selected model to the run token and expects model="main"
  payload.model = "main";

  const stream = Boolean(payload.stream);
  if (stream) {
    payload.stream = true;
    payload.stream_options = { ...(payload.stream_options || {}), include_usage: true };
  }

  // Effort resolution: explicit request > model suffix > default "high"
  const eff = normalizeEffort(payload.reasoning_effort || suffixEffort || "high", caps.efforts);
  if (eff) payload.reasoning_effort = eff;

  // Map max_tokens / max_completion_tokens cleanly
  const maxField = caps.maxTokensField === "max_completion_tokens" ? "max_completion_tokens" : "max_tokens";
  const reqMax = payload.max_completion_tokens ?? payload.max_tokens;
  delete payload.max_tokens;
  delete payload.max_completion_tokens;
  payload[maxField] = Number.isFinite(Number(reqMax)) && Number(reqMax) > 0 ? Number(reqMax) : 16384;

  // Remove unknown/client-only fields that might confuse upstream
  if (caps.reasoningField === false) {
    delete payload.include_reasoning;
  }

  return payload;
}

async function callUpstreamOnce(lease, payload, stream, clientAbortSignal) {
  const caps = lease.caps || {};
  const headers = {
    ...(caps.headers || {}),
    "Content-Type": "application/json",
    Authorization: "Bearer " + lease.token,
    Accept: stream ? "text/event-stream" : "application/json",
  };
  const ac = new AbortController();
  const timer = setTimeout(() => ac.abort(), REQUEST_TIMEOUT_MS);
  const onClientAbort = () => ac.abort();
  if (clientAbortSignal?.aborted) ac.abort();
  clientAbortSignal?.addEventListener("abort", onClientAbort, { once: true });

  try {
    const resp = await fetch(lease.chatUrl, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
      redirect: "error",
      signal: ac.signal,
    });
    return { resp, clear: () => { clearTimeout(timer); clientAbortSignal?.removeEventListener("abort", onClientAbort); } };
  } catch (e) {
    clearTimeout(timer);
    clientAbortSignal?.removeEventListener("abort", onClientAbort);
    throw e;
  }
}

async function handleChatCompletions(req, res) {
  let body;
  try {
    body = JSON.parse(await readBody(req));
  } catch (e) {
    return sendJson(res, e.status || 400, { error: { message: e.status === 413 ? "Payload too large" : "Invalid JSON", type: "invalid_request_error" } });
  }
  if (!body || typeof body !== "object" || Array.isArray(body) || !Array.isArray(body.messages)) {
    return sendJson(res, 400, { error: { message: "Request body must be an object with a messages array", type: "invalid_request_error" } });
  }

  const requestedModel = String(body.model || "pixis-opus");
  const { baseModel, suffixEffort } = parseRequestedModel(requestedModel);
  try {
    validateRequestedModel(baseModel, suffixEffort);
  } catch (e) {
    return sendJson(res, e.status || 400, { error: { message: e.message, type: "invalid_request_error" } });
  }
  const stream = Boolean(body.stream);
  const clientAc = new AbortController();
  res.once("close", () => {
    if (!res.writableEnded) clientAc.abort();
  });

  let lease = null;
  let upstream = null;
  try {
    if (clientAc.signal.aborted) return;
    lease = await acquireLease(baseModel, suffixEffort || "high");
    if (clientAc.signal.aborted) return;

    let payload = buildUpstreamPayload(body, lease, suffixEffort);
    upstream = await callUpstreamOnce(lease, payload, stream, clientAc.signal);

    // If cached lease expired/invalidated on server (401/403/404), transparently renew once
    if ([401, 403, 404].includes(upstream.resp.status)) {
      try { await upstream.resp.body?.cancel(); } catch {}
      upstream.clear();
      const stale = lease;
      lease = null;
      releaseLease(stale);
      lease = await acquireLease(baseModel, suffixEffort || "high", stale);
      if (clientAc.signal.aborted) return;
      payload = buildUpstreamPayload(body, lease, suffixEffort);
      upstream = await callUpstreamOnce(lease, payload, stream, clientAc.signal);
    }

    const resp = upstream.resp;
    if (!resp.ok) {
      try { await resp.body?.cancel(); } catch {}
      const status = [401, 403, 404].includes(resp.status) ? 502 : resp.status;
      if (status === 429 || status >= 500) noteUpstreamFailure();
      const retryAfter = safeRetryAfter(resp.headers.get("retry-after"));
      const headers = retryAfter ? { "Retry-After": retryAfter } : {};
      return sendJson(res, status, { error: { message: `Upstream request failed (HTTP ${resp.status})`, type: "upstream_error" } }, headers);
    }
    breaker.failures = 0;

    if (!stream) {
      const raw = await resp.text();
      let data;
      try {
        data = JSON.parse(raw);
      } catch {
        data = null;
      }
      if (!data || typeof data !== "object" || Array.isArray(data)) {
        const err = new Error("Upstream returned a malformed response");
        err.status = 502;
        err.code = "upstream_malformed";
        throw err;
      }
      data.model = requestedModel;
      return sendJson(res, 200, data);
    }

    if (!resp.body) {
      const err = new Error("Upstream returned an empty stream");
      err.status = 502;
      err.code = "upstream_malformed";
      throw err;
    }
    // Native SSE streaming pass-through with model-name normalization
    res.writeHead(200, {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      Connection: "keep-alive",
      "X-Accel-Buffering": "no",
    });

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = "";

    const flushLine = (line) => {
      if (!line.startsWith("data:")) {
        res.write(line + "\n");
        return;
      }
      const dataStr = line.slice(5).trim();
      if (!dataStr || dataStr === "[DONE]") {
        res.write(line + "\n");
        return;
      }
      try {
        const obj = JSON.parse(dataStr);
        if (obj && typeof obj === "object") {
          obj.model = requestedModel;
          res.write("data: " + JSON.stringify(obj) + "\n");
          return;
        }
      } catch {}
      res.write(line + "\n");
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      let nl;
      while ((nl = buf.indexOf("\n")) !== -1) {
        const line = buf.slice(0, nl).replace(/\r$/, "");
        buf = buf.slice(nl + 1);
        flushLine(line);
      }
    }
    if (buf) flushLine(buf.replace(/\r$/, ""));
    if (!res.writableEnded) res.end();
  } catch (e) {
    if (clientAc.signal.aborted) {
      if (!res.writableEnded) res.end();
      return;
    }
    if (countsAsUpstreamFailure(e)) noteUpstreamFailure();
    const status = Number(e?.status) || 502;
    console.error(`[mlai-bridge] error (${status}): ${e.code || "bridge_error"}`);
    if (!res.headersSent) {
      const type = e.code === "device_auth_rejected" ? "authentication_error" : "api_error";
      sendJson(res, status, { error: { message: e.code ? e.message : "Bridge error", code: e.code || "bridge_error", type } });
    } else if (!res.writableEnded) {
      res.write(`data: ${JSON.stringify({ error: { message: "Stream interrupted" } })}\n\ndata: [DONE]\n\n`);
      res.end();
    }
  } finally {
    if (upstream) upstream.clear();
    releaseLease(lease);
  }
}

function safeRetryAfter(value) {
  const raw = String(value || "").trim();
  if (!raw || raw.length > 128 || raw.includes("\r") || raw.includes("\n")) return null;
  if (/^[0-9]+$/.test(raw)) return Number.isSafeInteger(Number(raw)) ? raw : null;
  const timestamp = Date.parse(raw);
  return Number.isFinite(timestamp) ? new Date(timestamp).toUTCString() : null;
}

async function handleRequest(req, res) {

  const url = new URL(req.url || "/", "http://127.0.0.1");

  if (req.method === "GET" && (url.pathname === "/health" || url.pathname === "/")) {
    return sendJson(res, 200, { status: "ok" });
  }

  if (!checkAuth(req)) {
    return sendJson(res, 401, { error: { message: "Invalid API key", type: "authentication_error" } });
  }

  if (req.method === "GET" && url.pathname === "/ready") {
    if (!ready) return sendJson(res, 503, { ready: false });
    return sendJson(res, 200, { ready: true, instance: READY_NONCE });
  }

  if (req.method === "GET" && (url.pathname === "/v1/models" || url.pathname === "/models")) {
    return sendJson(res, 200, { object: "list", data: buildExposedModelList() });
  }

  if (req.method === "POST" && (url.pathname === "/v1/chat/completions" || url.pathname === "/chat/completions")) {
    if (!shieldAdmit(req, res)) return;
    try {
      return await handleChatCompletions(req, res);
    } finally {
      inFlight--;
    }
  }

  return sendJson(res, 404, { error: { message: `Not found: ${req.method} ${url.pathname}`, type: "invalid_request_error" } });
}

await refreshCatalog();
setInterval(() => refreshCatalog().catch(() => {}), 30 * 60_000).unref?.();

const servers = [];
let listening = 0;
for (const host of BIND_HOSTS) {
  const srv = http.createServer((req, res) => {
    handleRequest(req, res).catch((e) => {
      console.error("[mlai-bridge] unhandled:", e);
      sendJson(res, 500, { error: { message: "Internal error" } });
    });
  });
  srv.keepAliveTimeout = 65_000;
  srv.headersTimeout = 70_000;
  srv.on("error", (err) => {
    console.error(`[mlai-bridge] bind error on ${host}:${PORT}: ${err.message}`);
    process.exit(1);
  });
  srv.listen(PORT, host, () => {
    listening++;
    if (listening === BIND_HOSTS.length) ready = true;
    if (process.env.MLAI_CLI_MANAGED !== "1") {
      console.log(
        `[mlai-gateway-bridge v1.0.0] listening on http://${host}:${PORT} (auth=${Boolean(authState?.token)}, models=${buildExposedModelList().length}, max_leases=${MAX_LEASES}, rpm=${RATE_LIMIT_RPM}, inflight=${MAX_INFLIGHT}, breaker=${BREAKER_THRESHOLD}/${Math.round(BREAKER_COOLDOWN_MS / 1000)}s)`
      );
    }
  });
  servers.push(srv);
}

async function shutdown(sig) {
  if (shuttingDown) return;
  shuttingDown = true;
  ready = false;
  console.log(`[mlai-bridge] received ${sig}, closing ${leases.size + retired.size} active lease(s)...`);
  clearInterval(reaper);
  for (const s of servers) s.close();
  await Promise.race([admissionChain.catch(() => {}), new Promise((r) => setTimeout(r, 5000))]);
  const all = [...new Set([...leases.values(), ...retired])];
  await Promise.allSettled(all.map((l) => finishLease(l, "completed")));
  process.exit(0);
}
process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGTERM", () => shutdown("SIGTERM"));
if (process.platform === "win32") process.on("SIGBREAK", () => shutdown("SIGBREAK"));
