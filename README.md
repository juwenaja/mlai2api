# mlai2api

[English](README.md) | [Bahasa Indonesia](README.id.md)

![API](https://img.shields.io/badge/API-OpenAI%20Chat%20Completions-blue)
![Auth](https://img.shields.io/badge/Auth-PKCE%20S256-green)
![Default mode](https://img.shields.io/badge/Default%20mode-direct-informational)
![Runtime](https://img.shields.io/badge/Runtime-Python%203.8%2B%20%7C%20Node.js%2018%2B-lightgrey)
![Platforms](https://img.shields.io/badge/Platforms-macOS%20%7C%20Ubuntu%20%7C%20Windows-lightgrey)

mlai2api connects an ML AI Code device session to local clients through an OpenAI-compatible Chat Completions API. It completes PKCE sign-in in your default browser, keeps the device token on the bridge host, and serves the API on loopback by default.

Use your [ML AI Code account](https://code.ml.ai/) and approve the device through its [sign-in page](https://code.ml.ai/sign-in). Review the [ML AI Code Terms of Service](https://code.ml.ai/terms) before connecting. The project source is on [GitHub](https://github.com/juwenaja/mlai2api).

Authentication uses device OAuth approval; this project does not issue a public ML AI API key. The device token stays on the bridge host. Clients authenticate to the bridge with a separate local key.

> ⚠️ **Risk Notice:** This community project uses an ML AI Code subscription/OAuth session through a local proxy or router. The published [ML.AI Terms of Service](https://code.ml.ai/terms) do not explicitly approve this use and prohibit attempts to bypass plan limits. Account access may be restricted, suspended, or blocked. Use at your own risk.

Model access, plan terms, credits, and usage limits remain those of the account that approves the login. The bridge does not add access or bypass plan limits.

## Requirements

- Python 3.8 or later
- Node.js 18 or later
- macOS, Ubuntu, or Windows 10/11 on x64 or ARM64
- An ML AI Code account with access to the requested model

The bridge has no pip or npm package dependencies. If Python or Node.js is missing, setup offers supported installation steps and waits for your approval.

## Get the project

Clone the repository, then run setup from its directory:

```sh
git clone https://github.com/juwenaja/mlai2api.git
cd mlai2api
```

If Git is not installed, [download the source archive](https://github.com/juwenaja/mlai2api/archive/refs/heads/main.zip), extract it, and open a terminal in the extracted `mlai2api-main` directory. There is no build step and no `pip install` or `npm install` step.

The setup scripts check for Python 3.8+ and Node.js 18+. On macOS and Ubuntu, setup can offer to install a pinned Node.js runtime in the user setup directory. On Windows, the launcher can offer Python and Node.js installation through `winget`. Review each prompt before approving it. See [Windows setup](docs/windows.md) for native Windows details.

## Choose a mode

| | Direct | 9Router |
|---|---|---|
| Default | Yes | No |
| 9Router connection | None. Direct mode does not contact 9Router. | Registers with a 9Router dashboard that is already running. |
| Client base URL | `http://127.0.0.1:18021/v1` | Your 9Router URL, commonly `http://127.0.0.1:20128/v1` |
| Client model ID | An ID returned by `GET /v1/models`, such as `pixis` if available | A registered name such as `ml/pixis` if available |
| Client key | Bridge key at `~/.mlai/bridge-api-key` | Client key from the 9Router dashboard |

Running setup without a mode starts Direct. Use the router option only when your 9Router instance is running. Setup never installs, starts, stops, or restarts 9Router. If router registration fails, setup stops and reports the error. It does not switch modes.

The bridge now uses port `18021` by default. Update clients configured for the previous `8091` port. If `18021` is occupied, pass another value with `--port` to `setup.sh`; on Windows, use `py -3 scripts/connect.py --mode direct --port 18022` after installing the required runtimes.

## Quick start

### macOS and Ubuntu

```sh
bash setup.sh
```

This starts Direct mode. To register with an existing 9Router instance, run `bash setup.sh --mode router`. Add `--check` to inspect requirements without installing runtimes or writing state.

### Windows

```powershell
.\setup-windows.bat
```

This starts Direct mode in native Windows. To use an existing 9Router instance, run `setup-windows.bat --router`. Add `--check` to inspect requirements.

```powershell
.\setup-windows.bat --router
.\setup-windows.bat --check
```

Setup requests approval before installing Python or Node.js. The first run opens the ML AI approval page in your default browser. Sign in to the intended account and approve the request yourself. If the browser does not open, copy `AUTH_URL` from the waiting terminal into a browser.

After approval, the connector verifies the account and starts the bridge in the foreground. Press `Ctrl+C` to stop it. Later runs reuse the stored login; pass `--login` when a fresh authorization is required.

### Configure OpenCode or T3 Code

Add `--opencode` to write the available models into the global OpenCode config. Use `--t3code` to prepare the same config for T3 Code's OpenCode provider:

```sh
bash setup.sh --opencode
bash setup.sh --mode router --t3code
```

On Windows, use `setup-windows.bat --opencode` or `setup-windows.bat --router --t3code`. Router mode still requires your own 9Router instance to be running. The script does not install or upgrade OpenCode. It requires OpenCode 1.14.19+ or 2.0.18+ on the same machine and user profile that run the client.

For T3 Code, enable OpenCode once in **Settings > Providers**, then refresh provider status. T3 Code does not expose a supported setting for another program to toggle that provider. The script prepares its OpenCode config but cannot enable the UI switch. If T3 Code runs on another machine, run setup in that server environment.

`API ready` means the Direct bridge is listening. `9Router ready` means provider registration completed. Neither message proves that inference works. Query the model list and send one chat request to verify the account and model.

## Direct API

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/v1/models` | List available model IDs |
| `POST` | `/v1/chat/completions` | Send a chat request as JSON or SSE |

The bridge does not provide `/v1/responses`, Anthropic `/v1/messages`, or embeddings. Tool calling, image input, and streaming depend on model support.

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"

curl --fail --silent --show-error http://127.0.0.1:18021/v1/models \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY"

curl --fail --silent --show-error http://127.0.0.1:18021/v1/chat/completions \
  -H "Authorization: Bearer $MLAI_BRIDGE_API_KEY" \
  -H "Content-Type: application/json" \
  --data-binary '{"model":"pixis","messages":[{"role":"user","content":"Reply with OK."}]}'
```

Use a model ID returned by `GET /v1/models`. `pixis` is an example and may not be available to every account. Chat requests may consume account credits or usage allowance.

## Model IDs

The bridge fetches the ML AI model catalog at startup and refreshes it periodically. These four IDs are the built-in fallback entries used if that catalog cannot be loaded:

| Model ID | Display name |
|---|---|
| `pixis` | Pixis |
| `pixis-opus` | Opus 5.5R |
| `pixis-sol` | GPT 6.1R Sol |
| `ml-ai-forge` | ML.ai Forge |

The live catalog may return a different list. The bridge does not expose frontier models by default, and the bundled [catalog reference](references/catalog.json) is not a promise that an account can use every listed model. Use the IDs returned by your running bridge's `GET /v1/models`; that response is the source for client configuration. The endpoint may also list supported reasoning-effort variants such as `pixis-high`.

The bundled reference also names frontier models that are not exposed by default: `gpt-6-astra` (GPT 6 Astra), `grok-4.7` (Grok 4.7), `kimi-k3` (ML.ai Coder), `glm-5.3` (GLM 5.3), `claude-sonnet-5.5` (Claude Sonnet 5.5), and `claude-fable-5.2` (Claude Fable 5.2). Treat these as catalog references, not models available to your bridge or account.

## 9Router mode

Start your own 9Router instance before running the connector:

```sh
python3 scripts/connect.py --mode router --router-url http://127.0.0.1:20128
```

The connector registers an OpenAI-compatible provider, connection, and models through the dashboard API. The 9Router client uses its own client key and a model ID such as `ml/pixis`. The bridge device token stays on the bridge host; 9Router receives a separate bridge API key. The dashboard password is for administration and is not an inference key.

## Local rate controls

The bridge applies local limits to requests reaching the process. These settings do not know ML.AI account thresholds and do not guarantee that an account will avoid restrictions.

- `MLAI_RPM_LIMIT`: requests per direct peer in a rolling 60-second window; default `60`, and `0` disables the limit
- `MLAI_MAX_INFLIGHT`: concurrent chat requests; default `8`
- `MLAI_BREAKER_THRESHOLD` and `MLAI_BREAKER_COOLDOWN_MS`: open the upstream circuit after three consecutive failures for 60 seconds by default

Invalid `MLAI_RPM_LIMIT` values stop startup. Local overload returns `429` or `503` with `Retry-After`. See [Security](docs/security.md) for the exact behavior.

## Ubuntu without a desktop

Forward the callback port over SSH and keep the tunnel open while approving the login.

On the laptop:

```sh
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:8765:127.0.0.1:8765 bridge-host
```

On Ubuntu:

```sh
bash setup.sh --no-open --callback-port 8765
```

Open `AUTH_URL` on the laptop and approve the login. Use the same callback port in both commands. For a persistent systemd user service, see [Ubuntu service setup](docs/ubuntu-service.md).

## Client configuration

OpenAI-compatible clients use the Direct base URL, a Bearer bridge key, and a model ID from `GET /v1/models`. UI provider names may add a prefix that is not sent to the bridge. The setup script can add the provider to OpenCode's global config and prepare the config used by T3 Code. See [Client configuration](docs/clients.md) for the one-time T3 Code provider toggle and manual setup options.

## Security

- The bridge binds to `127.0.0.1` by default. Do not expose it on a public interface.
- The bridge key, device token, 9Router client key, and dashboard password are separate credentials. For OpenCode through 9Router, the script asks for the client key without echoing it and stores it separately at `~/.mlai/9router-client-api-key`.
- Keep the `~/.mlai` state directory private. On Windows, the connector does not inspect or change filesystem ACLs; protect the user profile with the permissions appropriate for your machine.
- Do not paste device tokens, bridge keys, passwords, approval URLs, or callback URLs into chat or public issues.
- Revoke unused device sessions through the provider account controls.

See [Security](docs/security.md), [OAuth flow](docs/oauth-flow.md), and [HTTP protocol](docs/protocol.md).

## Testing status

On an earlier revision, 114 automated tests passed with no skips using a simulated ML AI issuer and 9Router dashboard. They did not use live credentials or prove live inference. The new OpenCode config writer and its Windows launcher options have not been exercised on native Windows or in the OpenCode and T3 Code UIs. No live account, 9Router client key, or inference request was used for this change.

## Documentation

- [Windows setup and PowerShell examples](docs/windows.md)
- [Client configuration](docs/clients.md)
- [Security](docs/security.md)
- [OAuth flow](docs/oauth-flow.md)
- [HTTP protocol](docs/protocol.md)
- [Ubuntu systemd service](docs/ubuntu-service.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Source distribution and publishing](docs/publishing.md)

## License

[MIT](LICENSE).
