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

## Login on one machine, run the bridge on another

Run the PKCE helper on the computer that has the browser profile signed in to the intended account. The callback listener must remain running there while you approve the newest URL:

```sh
node scripts/mlai-login.mjs --no-open --expected-email you@example.com \
  --out ~/.mlai-bridge-token.json
```

Open the printed `AUTH_URL` in that signed-in browser. The helper checks `whoami` and the expected email before it writes the token file. If the listener restarts, use the new URL; the previous state and challenge are single-use.

On the bridge host, install the file through an SSH alias that can read it from the browser host:

```sh
MLAI_EXPECTED_EMAIL=you@example.com \
  scripts/switch-account.sh browser-host --remote .mlai-bridge-token.json
```

The importer verifies the account again and assigns a fresh project ID before replacing the installed auth file. A mismatch leaves the installed auth unchanged. `switch-account.sh` does not start or restart a service. Restart your own bridge process only after the import succeeds. If SSH pull is unavailable, transfer the file over a secure channel and pass its local path to `scripts/switch-account.sh`.

The token file is a bearer credential. Do not paste it into chat, commit it, or leave extra copies behind after installation. The expected email is optional; when provided, it must match the verified email exactly, ignoring letter case.

For SSH without a desktop, the browser and connector may run on different machines only when the callback can return through a correctly configured tunnel. See [Ubuntu without a desktop](../README.md#ubuntu-without-a-desktop).
