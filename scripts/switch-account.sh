#!/usr/bin/env bash
# switch-account.sh - verify a token file and install it as the bridge login.
#
# Usage:
#   ./switch-account.sh <token.json>
#   ./switch-account.sh <ssh-alias> --remote [remote-relative-path]
#
# Verifies the candidate against the trusted issuer (MLAI_BASE) before touching the
# installed auth, then writes one private auth JSON containing the token and a fresh
# project ID. Does not restart anything and never deletes the source (local or remote).
# Restart your own bridge service afterwards.
#
# Env: AUTH_DIR (default ~/.mlai), MLAI_BASE, MLAI_EXPECTED_EMAIL

set -euo pipefail
umask 077

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AUTH_DIR="${AUTH_DIR:-$HOME/.mlai}"
AUTH_FILE="$AUTH_DIR/bridge-auth.json"
SRC="${1:?usage: switch-account.sh <token.json> | <ssh-alias> --remote [path]}"
unset MLAI_TOKEN

TMP_DIR=""
cleanup() { if [ -n "$TMP_DIR" ]; then rm -rf "$TMP_DIR"; fi; }
trap cleanup EXIT

CANDIDATE="$SRC"
if [ "${2:-}" = "--remote" ]; then
  REMOTE_PATH="${3:-.mlai-bridge-token.json}"
  if ! printf '%s' "$SRC" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$'; then
    echo "invalid ssh alias" >&2
    exit 2
  fi
  if ! printf '%s' "$REMOTE_PATH" | grep -Eq '^[A-Za-z0-9._][A-Za-z0-9._/-]*$'; then
    echo "invalid remote path" >&2
    exit 2
  fi
  TMP_DIR="$(mktemp -d)"
  chmod 700 "$TMP_DIR"
  CANDIDATE="$TMP_DIR/candidate.json"
  echo "[1/2] copying candidate from remote (source left in place)"
  scp -q -o BatchMode=yes -- "$SRC:$REMOTE_PATH" "$CANDIDATE"
fi

echo "[2/2] verifying and installing"
IMPORT_ARGS=()
if [ -n "${MLAI_EXPECTED_EMAIL:-}" ]; then
  IMPORT_ARGS+=(--expected-email "$MLAI_EXPECTED_EMAIL")
fi
python3 -B "$HERE/mlai-login.py" --import-token "$CANDIDATE" --out "$AUTH_FILE" "${IMPORT_ARGS[@]}"
echo "Done. Restart your own bridge service to use the new login."
