# Client configuration

[English](clients.md) | [Bahasa Indonesia](clients.id.md)

The bridge exposes `GET /v1/models` and `POST /v1/chat/completions`. It does not implement `/v1/responses`, Anthropic Messages, or embeddings. Tool calling, image input, and server-sent events depend on model support.

| | Direct (`--mode direct`) | Through 9Router (`--mode router`) |
|---|---|---|
| Base URL | `http://127.0.0.1:18021/v1` | Your 9Router URL, commonly `http://127.0.0.1:20128/v1` |
| Client key | Bridge key at `~/.mlai/bridge-api-key` | 9Router client key |
| Model ID | An ID returned by `/v1/models`, such as `pixis` if available | Registered ID such as `ml/pixis` if available |

Other OpenAI-compatible clients need the selected base URL, an `Authorization: Bearer <key>` header, and a model ID returned by the relevant server. Cloud clients cannot reach a loopback address. See [Security](security.md).

## OpenCode

The setup script can add the current bridge models to OpenCode's global config. OpenCode CLI 1.14.19+ or 2.0.18+ must already be installed and available on `PATH`.

```sh
# Direct mode. Does not contact 9Router.
bash setup.sh --opencode

# Register with your running 9Router and configure OpenCode to use it.
bash setup.sh --mode router --opencode
```

On Windows, use `setup-windows.bat --opencode` or `setup-windows.bat --router --opencode`.

The connector detects the OpenCode major version and updates the global config file OpenCode is using. `OPENCODE_CONFIG` selects an explicit config file; otherwise `OPENCODE_CONFIG_DIR` selects the config directory, followed by `$XDG_CONFIG_HOME/opencode` or `~/.config/opencode`. It updates `opencode.json` or `opencode.jsonc`, choosing the higher-precedence file when both exist, and creates `opencode.jsonc` if neither exists. It adds the `mlai2api` provider and model IDs returned by the bridge. It preserves unrelated settings, does not change your default model, backs up an existing config before updating it, and refuses to take over an unrelated provider that already uses the `mlai2api` ID. The API key stays in its separate key file; the OpenCode config contains a file reference. If `OPENCODE_CONFIG_CONTENT` is set, setup stops instead of guessing how an in-memory config will merge.

In Direct mode, OpenCode uses the bridge key and bridge endpoint. In router mode, it uses the 9Router URL, 9Router client key, and model IDs with the router prefix. The connector prompts for the 9Router client key without echoing it and stores it separately at `~/.mlai/9router-client-api-key` (or in the selected state directory). You can instead set `NINEROUTER_API_KEY` before running setup. The dashboard password is only for router administration. The bridge key is sent to 9Router when the provider is registered. The ML AI device token stays on the bridge host.

Use the generated provider ID in OpenCode's model picker. For example, `mlai2api/pixis` targets the bridge when `pixis` appears in `/v1/models`; through 9Router, the model may be `mlai2api/ml/pixis`. OpenCode adds its provider ID for selection. The model ID sent upstream remains the ID listed in the bridge or registered with 9Router.

When the available model list changes, stop the bridge and start setup again with the same mode and client flag. Startup status confirms provider registration or config writing, not successful inference. A chat reply is the check that inference works.

If you prefer to merge a config yourself, the version-specific references are [`opencode-v1.json`](../examples/opencode-v1.json) and [`opencode-v2.json`](../examples/opencode-v2.json). OpenCode documents [global config](https://opencode.ai/docs/config/) and [custom providers](https://opencode.ai/docs/providers/).

## T3 Code

Use `--t3code` to write the same global OpenCode provider config for T3 Code:

```sh
bash setup.sh --t3code
bash setup.sh --mode router --t3code
```

Windows examples are `setup-windows.bat --t3code` and `setup-windows.bat --router --t3code`.

T3 Code runs OpenCode in its environment. OpenCode must be installed on that machine, and the connector must run as the same user so both processes use the same global config and state files. If T3 Code runs remotely, run this setup in its server environment.

T3 Code requires OpenCode 1.14.19+ or 2.0.18+. After setup, enable OpenCode under **Settings > Providers** and refresh provider status. T3 Code documents this provider switch as a UI action and has no supported config API for the connector to change it. Leave the Server URL empty to let T3 Code start its local OpenCode process. That URL is for an OpenCode server, not the bridge's `/v1` endpoint. This repository's T3 Code UI flow has not been tested directly.

See T3 Code's current guide for [using OpenCode as a provider](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-opencode.md).

## Paradev

The documented route is to run OpenCode from Paradev's workspace terminal on the same machine as the bridge, then use the OpenCode config above. This route has not been tested directly in Paradev. Paradev's built-in Anthropic provider uses a different protocol.
