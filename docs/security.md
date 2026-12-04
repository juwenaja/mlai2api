# Security

[English](security.md) | [Bahasa Indonesia](security.id.md)

## Controls

- `GET /health` returns `{"status":"ok"}` as a liveness check. `/ready`, `/v1/models`, and `/v1/chat/completions` require the bridge key. Key comparison uses byte lengths and `timingSafeEqual`.
- The bridge refuses to start without a non-placeholder `API_KEY`. When launched by the connector, it binds to `127.0.0.1` and optionally to one numeric private address that you requested. The connector strips `BIND_HOSTS`, `HOST`, and `PORT` from the child environment. A bridge launched directly accepts `BIND_HOSTS` and `HOST`; do not set them to `0.0.0.0` or expose the port to the public internet.
- The device token is sent only to the configured issuer, pinned by `MLAI_BASE` (default `https://code.ml.ai`). Credentialed requests do not follow redirects or use ambient HTTP proxy settings.

## Local request limits

- `POST /v1/chat/completions` passes through the circuit breaker, in-flight limit, and per-peer request limit before contacting the issuer. `GET /v1/models`, `/ready`, and `/health` are not counted.
- **RPM:** `MLAI_RPM_LIMIT` defaults to 60 requests per rolling minute for each direct peer. Set it to `0` to disable the limit. Clients behind one reverse proxy share its peer bucket; the bridge does not trust `X-Forwarded-For`. Excess requests receive `429` with `Retry-After`. A negative, fractional, or unsafe integer value stops bridge startup.
- **In-flight:** `MLAI_MAX_INFLIGHT` defaults to 8 simultaneous chat requests. The bridge does not queue excess requests. It returns `503 bridge_busy` with `Retry-After`.
- **Circuit breaker:** `MLAI_BREAKER_THRESHOLD` defaults to 3 consecutive upstream failures. HTTP 429/5xx, malformed start sessions, timeouts, and transport errors open the circuit for `MLAI_BREAKER_COOLDOWN_MS`, which defaults to 60 seconds. While open, the bridge returns `503 upstream_cooldown` without contacting the issuer. A successful request or an expired cooldown closes it. Local capacity errors, malformed client bodies, and client validation errors do not count.
- The connector forwards these four shield settings when they are set in its environment. Other `MLAI_*` variables are stripped. These are local traffic controls, not provider quota limits or a guarantee against account restrictions.
- Valid upstream `Retry-After` headers are passed back to the client.

## Rejected device tokens

If the issuer returns `401` or `403` from the session start endpoint, the bridge blocks further chat requests using that device token. It writes a SHA-256 fingerprint, not the token, to `bridge-auth-rejected.json` beside the auth file. The block remains after a restart when the marker was saved. If marker persistence fails, the bridge still blocks the current process and logs the write failure.

Resolve account access through the official ML.AI flow before installing a valid replacement token. This guard stops repeated requests; it does not bypass provider restrictions.

## Login and account state

- PKCE uses a random 32-byte `verifier` and 24-byte `state`. The callback listener binds only to `127.0.0.1`, checks the path and state, and accepts one valid callback. The browser page confirms receipt of a code, not that login succeeded.
- The connector verifies a new token with `whoami` before installing it. Automated output does not print the account identity. Each account uses a distinct project ID in the auth file.
- `--expected-email` optionally requires an exact, case-insensitive match against the verified email. A mismatch stops installation before the auth file is replaced.
- A token file used for cross-machine login is a bearer credential. Transfer it over a secure channel and remove temporary copies after installation.
- For an SSH callback, forward the loopback port with `ssh -L 127.0.0.1:PORT:127.0.0.1:PORT` and pass the same value with `--callback-port`. Do not open the callback port in a firewall.
- The connector does not handle account passwords or automate OTP entry.

## Keys and state files

- The bridge key contains 32 random bytes. The connector stores it in `bridge-api-key` with POSIX mode `0600` and prints only the path. Remove the file to generate a replacement; clients must then be updated.
- OpenCode configs refer to the bridge key by file path. In router mode, the 9Router client key is stored separately as `9router-client-api-key`; the connector does not print its contents. The dashboard password is never used as an inference key.
- Use a separate `--state-dir` for each authorized account. Do not copy state files between accounts.
- Revoke unused device sessions through the provider controls. Never post tokens, keys, approval URLs, or `whoami` output in a public issue or chat.
- On POSIX, the state directory must belong to the current user and use mode `0700`; the connector rejects broader permissions. On Windows, state must be under the resolved user profile, and the connector rejects reparse points or symlinks for the state directory, auth file, bridge key, and lock. It does not inspect or change Windows ACLs and does not detect profiles redirected to network storage. Set the profile ACLs to restrict access.

## Cloud clients

A client on another server cannot reach your `127.0.0.1`. Do not bind the bridge publicly or send its key to an unrelated cloud service. Use a local client or a private tunnel that you control.
