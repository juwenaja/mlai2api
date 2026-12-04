# Troubleshooting

[English](troubleshooting.md) | [Bahasa Indonesia](troubleshooting.id.md)

## Setup and runtime

- **Python or Node.js is missing.** On macOS and Ubuntu, `setup.sh` checks Python and offers the supported installation step when needed; `first_run.py` can download a pinned Node.js runtime after you approve the plan. On Windows, `setup-windows.bat` can offer Python or Node.js installation through `winget`. Without `winget`, install the runtime from its official site and rerun the launcher. No 9Router installation is performed.
- **A runtime is still missing after installation.** Open a new terminal so the updated `PATH` is loaded, then rerun the platform launcher. On Windows, the launcher reports when it cannot rediscover an installed runtime in the current process.
- **`--check` reports a missing runtime.** This is a read-only inspection. It does not install runtimes, create state, or open a browser. Rerun the launcher without `--check` to continue setup.
- **The launcher says not to run as root.** Run it as the account that will own the bridge state. Do not use `sudo` for the connector.

## Login and callback

- **The browser did not open or the callback timed out.** The connector uses the system default browser. Open the `AUTH_URL` printed by the waiting terminal. Sign in to the intended account and approve the request yourself.
- **Login from an Ubuntu host without a desktop.** Keep an SSH loopback tunnel open between the laptop and host. The forwarded port must match `--callback-port`; see [Ubuntu without a desktop](../README.md#ubuntu-without-a-desktop).
- **Login was cancelled or the callback code expired.** Start a new authorization flow. Do not reuse a previous callback URL or code.
- **The issuer rejects a device token.** `401` or `403` during session start blocks further chat requests for that token. Resolve access through the official provider flow, then authorize a valid session. Do not switch accounts to work around a restriction.

## Direct mode and 9Router mode

- **Direct mode should not contact 9Router.** Run the launcher without a mode option, or pass `--mode direct`. Direct clients use `http://127.0.0.1:18021/v1`, the bridge key in `~/.mlai/bridge-api-key`, and a model ID returned by `GET /v1/models`.
- **The connector says 9Router is not running.** Router mode requires your existing 9Router dashboard to be available at `--router-url`. Start and manage your own 9Router instance. The connector does not install, start, stop, or restart it, and does not switch to Direct automatically.
- **The address is occupied by a different process.** Stop a process you own or choose another router URL. The connector does not terminate an unknown process.
- **The dashboard rejects authentication.** Confirm that `--router-url` points to the dashboard, not the inference endpoint. Use the dashboard credentials through the supported local prompt or environment setting. Do not use the dashboard password as an inference key.
- **A provider or connection conflicts with an existing entry.** Choose a distinct `--prefix`. The connector does not re-enable a connection disabled by an operator. If setup is interrupted, rerun with the same router URL, prefix, and state directory.
- **The bridge port is already in use.** The default is `18021`; startup checks the requested bind addresses and stops if one is occupied. Stop only a process you own, or select another port with `python3 scripts/connect.py --mode direct --port 18022`. On Windows, use `py -3 scripts/connect.py --mode direct --port 18022`. In router mode, pass the same `--port`; the connector derives its default bridge URL from that port.
- **A model is listed but chat fails in router mode.** Confirm that 9Router can reach the bridge URL. A container's `127.0.0.1` refers to the container itself, not the host. Then check model access and account status with the provider. A model listing alone does not prove inference works.

## API, rate limits, and state

- **The bridge returns `401`.** Use the bridge key in Direct mode or the 9Router client key in router mode. A device token and dashboard password are not client API keys.
- **The bridge returns `429 rate_limited`, `503 bridge_busy`, or `503 upstream_cooldown`.** Respect `Retry-After`. Local limits are controlled by `MLAI_RPM_LIMIT`, `MLAI_MAX_INFLIGHT`, `MLAI_BREAKER_THRESHOLD`, and `MLAI_BREAKER_COOLDOWN_MS`; see [Security](security.md). They do not set the provider's account quota.
- **`--state-dir` is rejected.** Use a dedicated private directory outside the repository and do not point it at the home directory itself. On POSIX, use restrictive ownership and permissions. On Windows, state must be inside the resolved user profile; the connector does not inspect or set Windows ACLs.
- **TLS certificate errors on macOS.** Use the system CA bundle if available, for example `SSL_CERT_FILE=/etc/ssl/cert.pem python3 scripts/connect.py`. Do not disable TLS verification.
- **Windows does not detect Python or Node after `winget`.** Close the current terminal, open a new one, and rerun `setup-windows.bat`. See [Windows setup](windows.md).
