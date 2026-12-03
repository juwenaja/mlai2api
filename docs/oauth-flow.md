# Device login with PKCE

[English](oauth-flow.md) | [Bahasa Indonesia](oauth-flow.id.md)

Use the standalone login command to test the authorization-code exchange without starting 9Router. Choose one implementation. The command writes the token outside the repository:

```sh
python3 scripts/mlai-login.py --out ~/.mlai-bridge-token.json
# or, when Node.js is available:
node scripts/mlai-login.mjs --out ~/.mlai-bridge-token.json
```

1. The client generates a random 32-byte `verifier`, a random 24-byte `state`, and `challenge = base64url(SHA256(verifier))` without padding. The callback listener binds only to `127.0.0.1`.
2. The system default browser opens `/clients/auth` on the ML AI server with the port, state, challenge, surface, and label. Select the intended account and approve the request yourself. The connector does not handle the account password.
3. The browser returns to `/callback` on the loopback port. The client checks the callback path and state. A cancelled login does not install a token. The authorization code is single-use.
4. The client sends the code and verifier directly to the issuer and receives a device token. The code and token are not 9Router credentials. Do not post approval URLs, callback URLs, or account identity output in public issues.
5. To verify the account and start the local API, run `python3 scripts/connect.py` for Direct mode. To register with a running 9Router instance, pass `--mode router`. The connector stores auth state in a private directory. Revoke device access through the provider when the session is no longer needed.

For SSH without a desktop, the browser and connector may run on different machines only when the callback can return through a correctly configured tunnel. See [Ubuntu without a desktop](../README.md#ubuntu-without-a-desktop).
