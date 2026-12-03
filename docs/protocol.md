# HTTP protocol reference

[English](protocol.md) | [Bahasa Indonesia](protocol.id.md)

The default issuer is `https://code.ml.ai`. Device API requests include `Content-Type: application/json`, `Accept: application/json`, `X-MLAI-Client: laptop`, `X-MLAI-Version`, and `X-MLAI-Protocol: 1`. Use the same issuer from login through revocation.

- `GET /api/clients`: discovers the catalog and model capabilities. The [sample catalog](../references/catalog.json) does not guarantee that an account can use every model.
- `GET /clients/auth`: serves the browser approval page. See [PKCE flow](oauth-flow.md) for state and challenge handling.
- `POST /api/clients` with `action: exchange`: sends the authorization `code` and `verifier`. The response includes the device `token`, expiry in epoch milliseconds, and device information.
- `POST /api/laptop` with `action: whoami`: authenticates with the device token and verifies the account with the issuer.
- `POST /api/clients` with `action: renew`: renews eligible device tokens. Store the replacement token privately before relying on it after a restart.
- `POST /api/laptop` with `action: start`: sends the current project ID and selected model. The response contains a gateway URL, session token, capabilities, and expiry. Do not reuse a project ID from another account.
- `POST <gateway>/chat/completions`: sends the chat request with the session token and `model: main`. The bridge maps the client model name to that session and forwards the JSON or SSE response.
- `POST /api/laptop` with `action: finish`: releases the session with its session token when the run is complete.

## What 9Router receives

This section applies only in router mode. A running dashboard receives an `openai-compatible` provider node with `apiType: chat`. Its connection stores the **bridge API key**, not the device token or PKCE code. Client model names use the registered prefix, such as `ml/pixis`; the custom model registration uses the provider node ID as `providerAlias`.

9Router does not return `apiKey` in provider listings or connection responses. On each connector start, the connector sends one `PUT` containing `{apiKey}` only to its dedicated connection, named `mlai2api:<prefix>`. The operation is repeatable and does not add another node, connection, or model. The connector uses the [9Router v0.5.123 API source](https://github.com/decolua/9router/tree/v0.5.123/src/app/api) as its reference. This is not 9Router's built-in OAuth login.

## Direct mode

Direct mode sends no request to 9Router or its dashboard. The client calls the local bridge with `GET /v1/models` or `POST /v1/chat/completions` and uses the bridge key. `GET /health` is a liveness check; `/ready` and the API endpoints require the bridge key.
