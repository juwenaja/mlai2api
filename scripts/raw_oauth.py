#!/usr/bin/env python3
"""Raw PKCE device login helpers for the ML AI device protocol (stdlib only)."""

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event

from console_ui import Spinner, banner, info, success_line

DEFAULT_BASE = "https://code.ml.ai"
SURFACE = "laptop"
CLIENT_VERSION = os.environ.get("MLAI_CLIENT_VERSION", "0.3.40")
MAX_RESPONSE = 1_000_000
PROJECT_ROOT = Path(__file__).resolve().parent.parent
IS_WINDOWS = sys.platform == "win32"
SENSITIVE_ENV = {"NINEROUTER_PASSWORD", "NINEROUTER_API_KEY", "API_KEY", "MLAI_TOKEN", "MLAI_BRIDGE_API_KEY"}
REPARSE_FLAG = 0x400
SYSTEM_CA_FILE = "/etc/ssl/cert.pem"
WHOAMI_FIELDS = ("owner", "email", "name")


class OAuthError(Exception):
    pass


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def is_loopback_literal(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def normalize_origin(url):
    try:
        p = urllib.parse.urlsplit(str(url).strip())
        port = p.port
    except ValueError:
        raise OAuthError("invalid server URL")
    host = p.hostname
    if p.scheme not in ("http", "https") or not host:
        raise OAuthError("server URL must be http(s) with a host")
    if p.username is not None or p.password is not None or p.query or p.fragment or p.path not in ("", "/"):
        raise OAuthError("server URL must be an origin only (no credentials, path, query or fragment)")
    if p.scheme == "http" and not is_loopback_literal(host):
        raise OAuthError("plain HTTP is only allowed for a literal loopback address")
    shown = "[%s]" % host if ":" in host else host
    default = 443 if p.scheme == "https" else 80
    suffix = "" if port in (None, default) else ":%d" % port
    return "%s://%s%s" % (p.scheme, shown, suffix)


def trusted_base():
    return normalize_origin(os.environ.get("MLAI_BASE") or DEFAULT_BASE)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def ssl_context():
    ctx = ssl.create_default_context()
    if (
        sys.platform == "darwin"
        and not os.environ.get("SSL_CERT_FILE")
        and not os.environ.get("SSL_CERT_DIR")
        and not ctx.get_ca_certs()
        and os.path.isfile(SYSTEM_CA_FILE)
    ):
        ctx.load_verify_locations(cafile=SYSTEM_CA_FILE)
    return ctx


def build_opener(*extra):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}), _NoRedirect, urllib.request.HTTPSHandler(context=ssl_context()), *extra
    )


def api_post(base, route, body, token=None, timeout=30):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-MLAI-Client": SURFACE,
        "X-MLAI-Version": CLIENT_VERSION,
        "X-MLAI-Protocol": "1",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(
        normalize_origin(base) + route,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with build_opener().open(req, timeout=timeout) as r:
            status, raw = r.status, r.read(MAX_RESPONSE)
    except urllib.error.HTTPError as e:
        status = e.code
        try:
            raw = e.read(MAX_RESPONSE)
        except OSError:
            raw = b""
    except (urllib.error.URLError, OSError, ValueError):
        raise OAuthError("could not reach the issuing server")
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        parsed = {}
    return status, parsed if isinstance(parsed, dict) else {}


def is_reparse(path):
    try:
        st = os.lstat(str(path))
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & REPARSE_FLAG) or stat.S_ISLNK(st.st_mode)


def ensure_private_dir(path):
    p = Path(os.path.abspath(os.path.expanduser(str(path))))
    if p.is_symlink():
        raise OAuthError("refusing symlinked state directory")
    resolved = p.resolve()
    root = PROJECT_ROOT.resolve()
    if resolved == Path.home().resolve() or resolved.parent == resolved or resolved == root or root in resolved.parents:
        raise OAuthError("choose a dedicated state directory outside your home root and this checkout")
    if is_reparse(p):
        raise OAuthError("refusing a linked state directory")
    if IS_WINDOWS:
        home = Path.home().resolve()
        if home not in resolved.parents:
            raise OAuthError("on Windows keep state inside your own user profile (default ~/.mlai)")
    if not p.exists():
        os.makedirs(str(p), mode=0o700, exist_ok=True)
    st = os.lstat(str(p))
    if not stat.S_ISDIR(st.st_mode):
        raise OAuthError("state path is not a directory")
    if not IS_WINDOWS and os.name == "posix":
        if st.st_uid != os.getuid():
            raise OAuthError("state directory is not owned by the current user")
        if st.st_mode & 0o077:
            raise OAuthError("choose a dedicated private directory (0700)")
    return p


def write_private(path, data, private_dir=False):
    p = Path(path).expanduser()
    if private_dir:
        ensure_private_dir(p.parent)
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink() or is_reparse(p):
        raise OAuthError("refusing to write through a symlink")
    text = data if isinstance(data, str) else json.dumps(data, indent=2)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix="." + p.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, str(p))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return p


def read_private_text(path, limit=65536):
    p = Path(path).expanduser()
    if p.is_symlink() or is_reparse(p):
        raise OAuthError("refusing to read a symlinked secret file")
    st = os.stat(str(p))
    if not stat.S_ISREG(st.st_mode) or st.st_size > limit:
        raise OAuthError("unexpected file type or size")
    return p.read_text(encoding="utf-8")


def load_auth(path):
    try:
        raw = json.loads(read_private_text(path))
    except (OSError, ValueError):
        raise OAuthError("auth file is missing or unreadable")
    token = raw.get("token") if isinstance(raw, dict) else None
    if not isinstance(token, str) or not token.startswith("mlaid_"):
        raise OAuthError("auth file has no device token")
    return raw


def whoami(base, auth):
    base = normalize_origin(base)
    server = normalize_origin(auth.get("server") or DEFAULT_BASE)
    if server != base:
        raise OAuthError("token was issued by a server other than the trusted base")
    status, j = api_post(base, "/api/laptop", {"action": "whoami"}, auth.get("token"), timeout=20)
    if status != 200:
        raise OAuthError("whoami was rejected (HTTP %d)" % status)
    if not any(isinstance(j.get(k), str) and j[k].strip() for k in ("owner", "email")):
        raise OAuthError("whoami response has an unexpected shape")
    return {k: j[k] for k in WHOAMI_FIELDS if isinstance(j.get(k), str) and j[k]}


def verify_expected_email(info, expected_email):
    if expected_email is None:
        return info
    expected = expected_email.strip().casefold()
    actual = info.get("email") if isinstance(info, dict) else None
    if not expected or not isinstance(actual, str) or actual.strip().casefold() != expected:
        raise OAuthError("verified account does not match --expected-email")
    return info


def install_account(path, candidate):
    record = dict(candidate)
    record["projectId"] = str(uuid.uuid4())
    write_private(path, record, private_dir=True)
    return record


def import_candidate(base, file_path, expected_email=None):
    auth = load_auth(file_path)
    verify_expected_email(whoami(base, auth), expected_email)
    return {
        "server": normalize_origin(auth.get("server") or DEFAULT_BASE),
        "token": auth["token"],
        "expires": auth.get("expires"),
        "deviceId": auth.get("deviceId"),
        "label": auth.get("label"),
        "surface": auth.get("surface") or SURFACE,
    }


def _child_env():
    return {k: v for k, v in os.environ.items() if k not in SENSITIVE_ENV}


def _spawn_opener(argv, any_exit=False):
    try:
        proc = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=(os.name == "posix"), env=_child_env(),
        )
    except OSError:
        return False
    try:
        return proc.wait(timeout=1.5) == 0 or any_exit
    except subprocess.TimeoutExpired:
        return True


_WEBBROWSER_SNIPPET = "import sys,webbrowser;sys.exit(0 if webbrowser.open(sys.argv[1]) else 1)"


def open_browser(url):
    """Open the OS default browser with a single-argv launcher; never a shell."""
    candidates = []
    if sys.platform == "darwin":
        candidates = [["/usr/bin/open", url]]
    elif IS_WINDOWS:
        if hasattr(os, "startfile"):
            try:
                os.startfile(url)
                return True
            except OSError:
                pass
        explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
        candidates = [[explorer, url]]
    else:
        if os.environ.get("WSL_DISTRO_NAME"):
            explorer = shutil.which("explorer.exe")
            if explorer:
                candidates.append([explorer, url])
        for name, extra in (("xdg-open", []), ("gio", ["open"])):
            exe = shutil.which(name)
            if exe:
                candidates.append([exe] + extra + [url])
    for argv in candidates:
        if _spawn_opener(argv, any_exit=os.path.basename(argv[0]).lower() == "explorer.exe"):
            return True
    if IS_WINDOWS:
        return False
    return _spawn_opener([sys.executable, "-I", "-c", _WEBBROWSER_SNIPPET, url])


class _CallbackHandler(BaseHTTPRequestHandler):
    timeout = 5

    def _reply(self, status, text):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = urllib.parse.parse_qs(u.query)
        got = q.get("state", [""])[0].encode("utf-8", "replace")
        if u.path != "/callback" or not hmac.compare_digest(got, self.server.expected_state.encode("utf-8")):
            self._reply(400, "Invalid callback")
            return
        code = q.get("code", [""])[0]
        if q.get("error") or not (50 <= len(code) <= 3500):
            self.server.result = {"error": "cancelled"}
            self._reply(400, "Authorization cancelled or invalid.")
            self.server.done.set()
            return
        self.server.result = {"code": code}
        self._reply(200, "Code received; return to the terminal.")
        self.server.done.set()

    def log_message(self, *args):
        pass


class _CallbackServer(HTTPServer):
    # On Windows SO_REUSEADDR lets a second process bind a port that is still
    # in use; keep the callback socket exclusive there. POSIX keeps reuse for
    # the --callback-port case after a previous listener closed.
    allow_reuse_address = not IS_WINDOWS

    def server_bind(self):
        if IS_WINDOWS and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        HTTPServer.server_bind(self)


def _say(line):
    print(line, flush=True)


def login(base, label, callback_port=0, no_open=False, timeout=240, say=_say):
    base = normalize_origin(base)
    verifier = b64url(secrets.token_bytes(32))
    state = b64url(secrets.token_bytes(24))
    challenge = b64url(hashlib.sha256(verifier.encode("ascii")).digest())

    try:
        srv = _CallbackServer(("127.0.0.1", int(callback_port)), _CallbackHandler)
    except OSError:
        raise OAuthError("callback port is unavailable")
    srv.expected_state = state
    srv.done = Event()
    srv.result = {}
    srv.timeout = 0.5
    port = srv.server_address[1]
    try:
        auth_url = base + "/clients/auth?" + urllib.parse.urlencode(
            {"port": port, "state": state, "challenge": challenge, "surface": SURFACE, "label": label}
        )
        if say is _say:
            banner("ML AI Code sign-in", "Approve the request in your browser")
            info("Callback listener: 127.0.0.1:%d" % port)
        if no_open:
            if say is _say:
                info("Open this URL in a browser signed in to the intended account:")
            say("AUTH_URL " + auth_url)
        elif open_browser(auth_url):
            if say is _say:
                success_line("Approval page opened in the default browser.")
        else:
            if say is _say:
                info("The browser could not be opened. Copy this URL into a browser:")
            say("AUTH_URL " + auth_url)
        progress = Spinner("Waiting for browser approval", enabled=say is _say).start()
        outcome = ("Approval stopped", False)
        deadline = time.monotonic() + timeout
        try:
            while not srv.done.is_set():
                if time.monotonic() >= deadline:
                    outcome = ("Approval timed out", False)
                    raise OAuthError("timed out waiting for browser approval")
                srv.handle_request()
            outcome = (
                ("Approval received", True)
                if "code" in srv.result
                else ("Approval cancelled", False)
            )
        finally:
            progress.stop(*outcome)
    finally:
        srv.server_close()
    if "code" not in srv.result:
        raise OAuthError("authorization was cancelled or denied")

    progress = Spinner("Exchanging authorization code", enabled=say is _say).start()
    try:
        status, j = api_post(base, "/api/clients", {"action": "exchange", "code": srv.result["code"], "verifier": verifier})
    except BaseException:
        progress.stop("Authorization exchange failed", success=False)
        raise
    token = j.get("token")
    if status != 200 or not isinstance(token, str) or not token.startswith("mlaid_"):
        progress.stop("Authorization exchange failed", success=False)
        raise OAuthError("code exchange failed (HTTP %d)" % status)
    progress.stop("Authorization accepted", success=True)
    device = j.get("device") if isinstance(j.get("device"), dict) else {}
    expires = j.get("expires")
    return {
        "server": base,
        "token": token,
        "expires": expires if isinstance(expires, (int, float)) and not isinstance(expires, bool) else None,
        "deviceId": j.get("deviceId") or device.get("id"),
        "label": label,
        "surface": SURFACE,
    }
