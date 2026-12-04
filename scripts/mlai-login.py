#!/usr/bin/env python3
"""
mlai-login.py - standalone PKCE device login for the ML AI device protocol.

Usage:
  python3 mlai-login.py [--out FILE] [--label NAME] [--no-open] [--timeout SEC]
                        [--callback-port PORT]
  python3 mlai-login.py --whoami [FILE]       # print reviewed account fields
  python3 mlai-login.py --import-token FILE   # verify a token file, install it to --out

Environment: MLAI_BASE (trusted issuer origin, default https://code.ml.ai),
MLAI_CLIENT_VERSION. The listener binds 127.0.0.1 only.
"""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import raw_oauth  # noqa: E402
from raw_oauth import OAuthError, _CallbackHandler  # noqa: E402,F401

DEFAULT_OUT = os.path.join(os.path.expanduser("~"), ".mlai-bridge-token.json")
DEFAULT_AUTH = os.path.join(os.path.expanduser("~"), ".mlai", "bridge-auth.json")


def cmd_whoami(path, expected_email=None):
    base = raw_oauth.trusted_base()
    auth = raw_oauth.load_auth(path)
    info = raw_oauth.verify_expected_email(raw_oauth.whoami(base, auth), expected_email)
    for key, value in info.items():
        print("%s: %s" % (key, value))
    return 0


def cmd_import(args):
    base = raw_oauth.trusted_base()
    candidate = raw_oauth.import_candidate(base, args.import_token, args.expected_email)
    out = raw_oauth.install_account(args.out, candidate)
    print("IMPORT_OK")
    print("WROTE " + str(Path(args.out).expanduser()))
    return 0 if out else 1


def cmd_login(args):
    base = raw_oauth.trusted_base()
    candidate = raw_oauth.login(base, args.label, args.callback_port, args.no_open, args.timeout)
    raw_oauth.verify_expected_email(raw_oauth.whoami(base, candidate), args.expected_email)
    raw_oauth.write_private(args.out, candidate)
    print("PKCE_OK")
    print("WROTE " + str(Path(args.out).expanduser()))
    return 0


def port_arg(value):
    n = int(value)
    if not 0 <= n <= 65535:
        raise argparse.ArgumentTypeError("port must be 0..65535")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description="ML AI device PKCE login")
    ap.add_argument("--out", default=None)
    ap.add_argument("--label", default=os.environ.get("MLAI_LABEL", "mlai-bridge"))
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--timeout", type=int, default=240)
    ap.add_argument("--callback-port", type=port_arg, default=0)
    ap.add_argument("--expected-email", help="require this exact email in the verified account")
    ap.add_argument("--whoami", nargs="?", const=DEFAULT_AUTH, help="check an existing token file")
    ap.add_argument("--import-token", metavar="FILE", help="verify FILE and install it with a fresh project ID")
    args = ap.parse_args(argv)
    try:
        if args.whoami is not None:
            return cmd_whoami(args.whoami, args.expected_email)
        if args.import_token:
            args.out = args.out or DEFAULT_AUTH
            return cmd_import(args)
        args.out = args.out or DEFAULT_OUT
        return cmd_login(args)
    except OAuthError as exc:
        print("Error: %s" % exc, file=sys.stderr)
        return 2
    except OSError as exc:
        print("Error: filesystem failure (%s)" % (exc.strerror or type(exc).__name__), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
