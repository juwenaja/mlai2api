"""Shared fakes for the offline test-suite: fake issuer, fake 9Router, process helpers."""

import base64
import hashlib
import json
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

CATALOG = {
    "models": [
        {"id": "pixis", "label": "Pixis", "vision": True, "efforts": ["low", "high", "max"]},
        {"id": "ml-ai-forge", "label": "Forge", "vision": False, "efforts": ["low", "medium", "high"]},
        {"id": "pixis-sol", "label": "Sol", "vision": True, "efforts": ["low", "high", "max"]},
    ]
}


def b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def loopback_available():
    try:
        free_port()
        return True
    except OSError:
        return False


class Events:
    def __init__(self):
        self.items = []
        self.lock = threading.Lock()

    def add(self, *item):
        with self.lock:
            self.items.append(item)

    def index(self, pred):
        with self.lock:
            for i, item in enumerate(self.items):
                if pred(item):
                    return i
        return None


class _Server:
    handler_cls = None

    def start(self):
        owner = self

        class H(self.handler_cls):
            server_owner = owner

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _read_json(h):
    n = int(h.headers.get("Content-Length") or 0)
    try:
        return json.loads(h.rfile.read(n).decode("utf-8")) if n else {}
    except ValueError:
        return {}


def public(item):
    return {k: v for k, v in item.items() if k != "apiKey"}


def _send(h, status, obj, headers=None):
    body = json.dumps(obj).encode("utf-8")
    h.send_response(status)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(body)))
    for k, v in (headers or {}).items():
        h.send_header(k, v)
    h.end_headers()
    h.wfile.write(body)


class _IssuerHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        o = self.server_owner
        if self.path == "/api/clients":
            return _send(self, 200, CATALOG)
        _send(self, 404, {})

    def do_POST(self):
        o = self.server_owner
        body = _read_json(self)
        bearer = (self.headers.get("Authorization") or "")[7:]
        if self.path == "/api/clients" and body.get("action") == "exchange":
            o.exchanges.append(body)
            digest = b64url(hashlib.sha256(str(body.get("verifier")).encode()).digest())
            if o.challenge is None or digest != o.challenge:
                return _send(self, 400, {"error": "bad verifier"})
            token = "mlaid_" + secrets.token_urlsafe(24)
            o.valid.add(token)
            return _send(self, 200, {"token": token, "expires": int(time.time() * 1000) + 90 * 86400000, "deviceId": "fixture-device"})
        if self.path == "/api/laptop":
            action = body.get("action")
            if action == "whoami":
                o.events.add("issuer", "whoami")
                o.whoami_calls += 1
                if bearer in o.valid and o.whoami_ok:
                    return _send(self, 200, {"owner": "fixture-owner"})
                return _send(self, 401, {"error": "no"})
            if action == "finish":
                if bearer not in o.run_tokens:
                    return _send(self, 401, {"error": "no"})
                o.run_tokens.discard(bearer)
                o.finished += 1
                return _send(self, 200, {"ok": True})
            if bearer not in o.valid:
                return _send(self, 401, {"error": "no"})
            if action == "start":
                o.starts.append(body)
                time.sleep(o.start_delay)
                run = secrets.token_urlsafe(12)
                o.run_tokens.add(run)
                return _send(self, 200, {
                    "runId": "r" + run[:6], "gateway": o.url + "/gateway", "token": run,
                    "expires": int(time.time() * 1000) + 3600000,
                    "caps": {"efforts": ["low", "medium", "high", "max"]},
                })
        if self.path == "/gateway/chat/completions" and bearer in o.run_tokens:
            o.chats.append(body)
            time.sleep(o.chat_delay)
            if o.chat_status is not None:
                return _send(self, o.chat_status, {"error": "forced"})
            if body.get("stream"):
                data = b'data: {"model":"main","choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n'
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            return _send(self, 200, {"model": "main", "choices": [{"message": {"role": "assistant", "content": "ok"}}]})
        _send(self, 404, {})


class FakeIssuer(_Server):
    handler_cls = _IssuerHandler

    def __init__(self, events):
        self.events = events
        self.exchanges = []
        self.valid = set()
        self.run_tokens = set()
        self.starts = []
        self.chats = []
        self.finished = 0
        self.challenge = None
        self.whoami_ok = True
        self.whoami_calls = 0
        self.start_delay = 0.0
        self.chat_delay = 0.0
        self.chat_status = None

    def issue_token(self):
        token = "mlaid_" + secrets.token_urlsafe(24)
        self.valid.add(token)
        return token


class _RouterHandler(BaseHTTPRequestHandler):
    def _authed(self):
        o = self.server_owner
        return o.password is None or "sid=fixture" in (self.headers.get("Cookie") or "")

    def do_GET(self):
        o = self.server_owner
        o.hits += 1
        if not self._authed():
            return _send(self, 401, {"error": "login"})
        routes = {
            "/api/provider-nodes": ("nodes", o.nodes),
            "/api/providers": ("connections", o.connections),
            "/api/models/custom": ("models", o.models),
        }
        if self.path in routes:
            key, items = routes[self.path]
            if o.bad_shape:
                return _send(self, 200, {key: {"oops": 1}})
            return _send(self, 200, {key: [public(i) for i in items]})
        _send(self, 404, {})

    def _mutate(self, method):
        o = self.server_owner
        o.hits += 1
        body = _read_json(self)
        if self.path == "/api/auth/login":
            o.logins += 1
            o.events.add("router", "login")
            if o.password is not None and body.get("password") == o.password and not o.deny_login:
                return _send(self, 200, {"success": True}, {"Set-Cookie": "sid=fixture; Path=/; HttpOnly"})
            return _send(self, 401, {"error": "bad"})
        if not self._authed():
            return _send(self, 401, {"error": "login"})
        if self.headers.get("Origin") != o.url:
            return _send(self, 403, {"error": "origin"})
        o.writes.append((method, self.path, body))
        o.events.add("router", method, self.path)
        if method == "POST" and self.path == "/api/provider-nodes":
            node = dict(body, id="openai-compatible-chat-" + uuid.uuid4().hex[:12])
            o.nodes.append(node)
            shown = dict(node, baseUrl="http://127.0.0.1:1/v1") if o.bad_ack == "node" else node
            return _send(self, 200, {"node": shown})
        if method == "POST" and self.path == "/api/providers":
            conn = dict(body, id=uuid.uuid4().hex[:12], authType="apikey", isActive=True)
            conn["provider"] = body.get("provider")
            o.connections.append(conn)
            shown = public(conn)
            if o.bad_ack == "connection":
                shown["provider"] = "elsewhere"
            return _send(self, 200, {"connection": shown})
        if method == "PUT" and self.path.startswith("/api/providers/"):
            cid = self.path.rsplit("/", 1)[-1]
            for c in o.connections:
                if c["id"] == cid:
                    c.update(body)
                    shown = public(c)
                    if o.bad_ack == "put":
                        shown["id"] = "other-id"
                    return _send(self, 200, {"connection": shown})
        if method == "POST" and self.path == "/api/models/custom":
            o.models.append(dict(body))
            return _send(self, 200, {"success": True})
        _send(self, 404, {})

    def do_POST(self):
        self._mutate("POST")

    def do_PUT(self):
        self._mutate("PUT")


class FakeRouter(_Server):
    handler_cls = _RouterHandler

    def __init__(self, events, password=None):
        self.events = events
        self.password = password
        self.nodes, self.connections, self.models = [], [], []
        self.writes = []
        self.logins = 0
        self.deny_login = False
        self.bad_shape = False
        self.bad_ack = None
        self.hits = 0


class Proc:
    """Subprocess with merged output captured line by line."""

    def __init__(self, argv, env, cwd=None):
        self.p = subprocess.Popen(
            argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        self.lines = []
        self.q = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self):
        for line in self.p.stdout:
            self.lines.append(line.rstrip("\n"))
            self.q.put(line.rstrip("\n"))
        self.q.put(None)

    def wait_for(self, prefix, timeout=60):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                line = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            if line is None:
                return None
            if line.startswith(prefix):
                return line
        return None

    def finish(self, timeout=30):
        try:
            return self.p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
            return None

    def stop(self):
        if self.p.poll() is None:
            self.p.terminate()
        rc = self.finish(15)
        try:
            self.p.stdout.close()
        except OSError:
            pass
        return rc

    @property
    def output(self):
        return "\n".join(self.lines)


def clean_env(home, **extra):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    env.update(extra)
    return env
