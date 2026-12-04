# Client configuration

[English](clients.md) | [Bahasa Indonesia](clients.id.md)

All integrations use the Chat Completions API. The bridge exposes only `/v1/models` and `/v1/chat/completions`; it does not provide `/v1/responses`, Anthropic `/v1/messages`, or embeddings. Tool calling, image input, and SSE depend on model support. Configure each client yourself. The connector does not edit client configuration files.

| | Direct to bridge (`--mode direct`) | Through 9Router (`--mode router`) |
|---|---|---|
| Base URL | `http://127.0.0.1:18021/v1` | `http://127.0.0.1:20128/v1`, or your 9Router URL |
| Key | Bridge key at `~/.mlai/bridge-api-key` | Client key from the 9Router dashboard |
| Model | An ID listed by `/v1/models`, for example `pixis` if available | Registered model name, for example `ml/pixis` if available |

Other OpenAI-compatible clients need the `/v1` base URL, an `Authorization: Bearer <key>` header, and a model ID from the bridge. Cloud clients cannot reach your loopback address. See [Security](security.md).

## OpenCode

Check the installed version with `opencode --version`. Use one configuration example that matches the version. Do not merge both files:

- OpenCode 2.x: [`opencode-v2.json`](../examples/opencode-v2.json)
- OpenCode 1.x: [`opencode-v1.json`](../examples/opencode-v1.json)

Merge the selected example into your project `opencode.json` without replacing unrelated settings. Provide the bridge key to the process that runs OpenCode:

```sh
export MLAI_BRIDGE_API_KEY="$(cat "$HOME/.mlai/bridge-api-key")"
opencode run --model mlai/pixis "Reply OK."
```

You can also select a model in the picker. `mlai/pixis` is the provider name plus the model in OpenCode; the model sent to the bridge is only `pixis`. Use an ID returned by `/v1/models`.

For 9Router, set the client base URL to `http://127.0.0.1:20128/v1`, provide the 9Router client key, and use the registered model name such as `ml/pixis`. In OpenCode, the full model name may be `mlai/ml/pixis`.

OpenCode documentation: [Providers](https://opencode.ai/docs/providers/). The 1.x example follows the [v1.14.19 provider documentation](https://github.com/anomalyco/opencode/blob/v1.14.19/packages/web/src/content/docs/providers.mdx). The examples are configuration references; they do not establish that every OpenCode UI path has been tested live.

## Paradev

Paradev documentation: [Agent integration](https://docs.paradev.com/agent-integration) and [Providers](https://docs.paradev.com/providers). The documented route is to run OpenCode in the Paradev workspace terminal on the same machine as the bridge, then use the OpenCode configuration above. This route is conditional and has not been tested directly in Paradev. Paradev's built-in Anthropic provider does not use the OpenAI Chat Completions API exposed by this bridge.

## T3 Code

T3 Code documentation: [Using OpenCode as a provider](https://github.com/pingdotgg/t3code/blob/main/docs/user/providers-opencode.md). In Settings > Providers > OpenCode, use a version supported by that guide, such as OpenCode 1.14.19 or later, or a compatible 2.x release.

Leave the OpenCode Server URL field empty unless you run an OpenCode server. That field is for the OpenCode server, not the bridge `/v1` URL. Configure the model on the machine that runs OpenCode and provide the key to that process. Refresh the provider status or model list before selecting a model. This UI flow has not been tested directly.
