#!/usr/bin/env node
/**
 * mlai-whoami.mjs - check that a device token still works and print reviewed account fields.
 *
 * Usage:
 *   node mlai-whoami.mjs [path-to-auth.json]    # explicit file wins over MLAI_TOKEN
 *   MLAI_TOKEN=... node mlai-whoami.mjs         # only when no file argument is given
 *
 * The issuer is pinned to MLAI_BASE (default https://code.ml.ai).
 */

import fs from "node:fs";
import os from "node:os";
import path from "node:path";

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

const base = normalizeOrigin(process.env.MLAI_BASE || "https://code.ml.ai");
if (!base) {
  console.error("MLAI_BASE must be an https origin (http only for a literal loopback address)");
  process.exit(1);
}

const fileArg = process.argv[2];
let token = "";
let server = base;
if (fileArg || !process.env.MLAI_TOKEN) {
  const file = fileArg || path.join(os.homedir(), ".mlai", "bridge-auth.json");
  let auth;
  try {
    if (fs.lstatSync(file).isSymbolicLink()) throw new Error("symlink");
    auth = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    console.error("auth file is missing or unreadable");
    process.exit(1);
  }
  token = typeof auth?.token === "string" ? auth.token : "";
  server = normalizeOrigin(auth?.server || "https://code.ml.ai");
} else {
  token = process.env.MLAI_TOKEN;
}
if (!token.startsWith("mlaid_")) {
  console.error("no device token found");
  process.exit(1);
}
if (server !== base) {
  console.error("token was issued by a server other than the trusted MLAI_BASE");
  process.exit(1);
}

const r = await fetch(base + "/api/laptop", {
  method: "POST",
  headers: {
    "Content-Type": "application/json",
    Accept: "application/json",
    "X-MLAI-Client": "laptop",
    "X-MLAI-Version": process.env.MLAI_CLIENT_VERSION || "0.3.40",
    "X-MLAI-Protocol": "1",
    Authorization: "Bearer " + token,
  },
  body: JSON.stringify({ action: "whoami" }),
  redirect: "error",
  signal: AbortSignal.timeout(20_000),
}).catch(() => null);
const j = r ? await r.json().catch(() => ({})) : {};
const hasIdentity = ["owner", "email"].some((k) => typeof j?.[k] === "string" && j[k].trim());
if (!r || !r.ok || !hasIdentity) {
  console.error("whoami failed" + (r ? " (HTTP " + r.status + ")" : ""));
  process.exit(2);
}
for (const k of ["owner", "email", "name"]) {
  if (typeof j[k] === "string" && j[k]) console.log(k + ": " + j[k]);
}
