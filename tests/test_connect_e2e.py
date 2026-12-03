import hashlib
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import time
import unittest
import unittest.mock
from unittest import mock
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import support
from support import FakeIssuer, FakeRouter, Events, Proc, clean_env, free_port

CONNECT = str(support.SCRIPTS / "connect.py")
PASSWORD = "fixture-password"


def http(url, body=None, key=None, method=None, timeout=20):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data is not None else "GET"))
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        try:
            return e.code, e.read().decode()
        finally:
            e.close()


@unittest.skipUnless(shutil.which("node") and support.loopback_available(), "needs node and loopback sockets")
class ConnectorBase(unittest.TestCase):
    password = PASSWORD

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.state = self.tmp / "state"
        self.events = Events()
        self.issuer = FakeIssuer(self.events).start()
        self.router = FakeRouter(self.events, password=self.password).start()
        self.bridge_port = free_port()
        self.cb_port = free_port()
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            p.stop()
        self.issuer.stop()
        self.router.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def env(self, **extra):
        e = clean_env(self.tmp, MLAI_BASE=self.issuer.url, NINEROUTER_PASSWORD=PASSWORD, API_KEY="ambient-must-not-leak",
                      MLAI_TOKEN="ambient-token-must-not-leak", NODE_OPTIONS="--no-warnings")
        e.update(extra)
        return e

    def start(self, *args, env=None):
        mode_args = list(args)
        if "--mode" not in mode_args:
            mode_args = ["--mode", "router"] + mode_args
        argv = [sys.executable, "-B", CONNECT, "--router-url", self.router.url, "--state-dir", str(self.state),
                "--port", str(self.bridge_port)] + mode_args
        p = Proc(argv, env or self.env())
        self.procs.append(p)
        return p

    def auth_url(self, proc):
        line = proc.wait_for("AUTH_URL ", 30)
        self.assertIsNotNone(line, proc.output)
        url = urllib.parse.urlsplit(line.split(" ", 1)[1])
        q = urllib.parse.parse_qs(url.query)
        self.issuer.challenge = q["challenge"][0]
        return q

    def callback(self, port, **params):
        return http("http://127.0.0.1:%d/callback?%s" % (port, urllib.parse.urlencode(params)))

    def no_router_writes(self):
        self.assertEqual(self.router.writes, [])

    def login_flow(self, proc, code="c" * 60):
        q = self.auth_url(proc)
        port = int(q["port"][0])
        self.assertEqual(self.callback(port, state="wrong", code=code)[0], 400)
        self.assertEqual(self.callback(port, state=q["state"][0], code=code)[0], 200)
        return q


class EndToEnd(ConnectorBase):
    def test_first_run_then_reuse(self):
        proc = self.start("--no-open", "--callback-port", str(self.cb_port))
        q = self.login_flow(proc)
        self.assertEqual(q["port"][0], str(self.cb_port))
        self.assertEqual(q["surface"][0], "laptop")
        ready = proc.wait_for("9Router ready:", 60)
        self.assertIsNotNone(ready, proc.output)
        self.assertTrue(ready.startswith("9Router ready: ml/"))

        verifier = self.issuer.exchanges[0]["verifier"]
        digest = hashlib.sha256(verifier.encode()).digest()
        self.assertEqual(support.b64url(digest), q["challenge"][0])

        auth_path = self.state / "bridge-auth.json"
        key_path = self.state / "bridge-api-key"
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o700)
        for p in (auth_path, key_path):
            self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        auth = json.loads(auth_path.read_text())
        self.assertTrue(auth["token"].startswith("mlaid_"))
        self.assertRegex(auth["projectId"], r"^[0-9a-f-]{36}$")
        key = key_path.read_text().strip()
        self.assertRegex(key, r"^[0-9a-f]{64}$")

        who = self.events.index(lambda e: e[:2] == ("issuer", "whoami"))
        first_write = self.events.index(lambda e: e[0] == "router" and e[1] in ("POST", "PUT") and e[2] != "/api/auth/login" or False)
        self.assertLess(who, first_write)
        self.assertNotIn(auth["token"], json.dumps(self.router.writes))
        self.assertNotIn(auth["token"], proc.output)
        self.assertNotIn(key, proc.output)
        self.assertNotIn("ambient", proc.output)

        self.assertEqual(len(self.router.nodes), 1)
        node = self.router.nodes[0]
        self.assertEqual(node["baseUrl"], "http://127.0.0.1:%d/v1" % self.bridge_port)
        self.assertEqual(len(self.router.connections), 1)
        conn = self.router.connections[0]
        self.assertEqual((conn["provider"], conn["apiKey"], conn["name"]), (node["id"], key, "mlai2api:ml"))
        ids = [m["id"] for m in self.router.models]
        self.assertTrue(all(m["providerAlias"] == node["id"] and m["type"] == "llm" for m in self.router.models))
        self.assertIn("ml-ai-forge-medium", ids)
        self.assertNotIn("ml-ai-forge-max", ids)
        self.assertIn("pixis-max", ids)

        base = "http://127.0.0.1:%d" % self.bridge_port
        self.assertEqual(http(base + "/ready")[0], 401)
        self.assertEqual(http(base + "/v1/models")[0], 401)
        status, text = http(base + "/ready", key=key)
        self.assertEqual((status, json.loads(text)["ready"]), (200, True))
        self.assertEqual(json.loads(http(base + "/health")[1]), {"status": "ok"})
        self.assertEqual(http(base + "/v1/models", key=key)[0], 200)

        chat = {"model": "pixis-high", "messages": [{"role": "user", "content": "hi"}]}
        status, text = http(base + "/v1/chat/completions", chat, key)
        self.assertEqual((status, json.loads(text)["model"]), (200, "pixis-high"))
        self.assertEqual(self.issuer.chats[-1]["model"], "main")
        self.assertEqual(self.issuer.chats[-1]["reasoning_effort"], "high")
        status, text = http(base + "/v1/chat/completions", dict(chat, stream=True), key)
        self.assertEqual(status, 200)
        self.assertIn('"model":"pixis-high"', text)
        self.assertIn("data: [DONE]", text)
        self.assertEqual(http(base + "/v1/chat/completions", dict(chat, model="ml-ai-forge-max"), key)[0], 400)
        self.assertEqual(http(base + "/v1/chat/completions", dict(chat, model="nope"), key)[0], 404)
        self.assertEqual(http(base + "/v1/chat/completions", {"model": "pixis"}, key)[0], 400)
        self.assertEqual(self.issuer.starts[0]["project"], auth["projectId"])

        self.assertEqual(proc.stop(), 0)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.bridge_port), timeout=1).close()

        exchanges, nodes, conns, models = len(self.issuer.exchanges), len(self.router.nodes), len(self.router.connections), len(self.router.models)
        again = self.start("--reuse-auth")
        self.assertIsNotNone(again.wait_for("9Router ready:", 60), again.output)
        self.assertNotIn("AUTH_URL", again.output)
        self.assertEqual(len(self.issuer.exchanges), exchanges)
        self.assertEqual((len(self.router.nodes), len(self.router.connections), len(self.router.models)), (nodes, conns, models))
        self.assertEqual(key_path.read_text().strip(), key)
        self.assertEqual(again.stop(), 0)


class DirectMode(ConnectorBase):
    password = None

    def test_direct_serves_api_without_any_router_traffic(self):
        proc = self.start("--mode", "direct", "--no-open", "--callback-port", str(self.cb_port))
        self.login_flow(proc)
        ready = proc.wait_for("API ready:", 60)
        self.assertIsNotNone(ready, proc.output)
        self.assertEqual(ready, "API ready: http://127.0.0.1:%d/v1" % self.bridge_port)
        model_line = proc.wait_for("Model:", 10)
        self.assertIn("bridge-api-key", model_line)
        model = model_line.split(";")[0].split(" ", 1)[1]
        self.assertNotIn("/", model)
        key = (self.state / "bridge-api-key").read_text().strip()
        base = "http://127.0.0.1:%d" % self.bridge_port
        self.assertEqual(http(base + "/v1/models")[0], 401)
        status, text = http(base + "/v1/models", key=key)
        ids = [m["id"] for m in json.loads(text)["data"]]
        self.assertEqual((status, model in ids, "ml-ai-forge-max" in ids), (200, True, False))
        chat = {"model": "pixis-high", "messages": [{"role": "user", "content": "hi"}]}
        self.assertEqual(http(base + "/v1/chat/completions", chat, key)[0], 200)
        status, text = http(base + "/v1/chat/completions", dict(chat, stream=True), key)
        self.assertIn("data: [DONE]", text)
        token = json.loads((self.state / "bridge-auth.json").read_text())["token"]
        self.assertNotIn(key, proc.output)
        self.assertNotIn(token, proc.output)
        self.assertEqual(self.router.hits, 0)
        self.assertEqual(proc.stop(), 0)

        exchanges = len(self.issuer.exchanges)
        again = self.start("--mode", "direct", "--reuse-auth")
        self.assertIsNotNone(again.wait_for("API ready:", 60), again.output)
        self.assertEqual((state_key := (self.state / "bridge-api-key").read_text().strip()), key)
        self.assertEqual(len(self.issuer.exchanges), exchanges)
        self.assertEqual(self.router.hits, 0)
        self.assertEqual(again.stop(), 0)


class Negative(ConnectorBase):
    def test_wrong_dashboard_password_aborts_before_oauth(self):
        p = self.start("--no-open", env=self.env(NINEROUTER_PASSWORD="wrong"))
        self.assertEqual(p.finish(), 1)
        self.assertNotIn("AUTH_URL", p.output)
        self.assertEqual(self.router.logins, 1)
        self.no_router_writes()
        self.assertFalse((self.state / "bridge-auth.json").exists())

    def test_duplicate_prefix_and_foreign_connection(self):
        for node in ({"id": "n1", "prefix": "ml", "type": "openai-compatible"}, {"id": "n2", "prefix": "ml", "type": "openai-compatible"}):
            self.router.nodes.append(node)
        p = self.start("--no-open")
        self.assertEqual(p.finish(), 1)
        self.assertNotIn("AUTH_URL", p.output)
        self.no_router_writes()

    def test_node_with_other_connections_is_ambiguous(self):
        url = "http://127.0.0.1:%d/v1" % self.bridge_port
        self.router.nodes.append({"id": "n1", "prefix": "ml", "type": "openai-compatible", "apiType": "chat", "baseUrl": url})
        self.router.connections.append({"id": "c1", "provider": "n1", "name": "someone-else", "authType": "apikey", "isActive": False})
        before = json.dumps(self.router.connections)
        p = self.start("--no-open")
        self.assertEqual(p.finish(), 1)
        self.assertNotIn("AUTH_URL", p.output)
        self.no_router_writes()
        self.assertEqual(json.dumps(self.router.connections), before)

    def test_whoami_failure_leaves_no_auth_and_no_writes(self):
        self.issuer.whoami_ok = False
        p = self.start("--no-open", "--callback-port", str(self.cb_port))
        self.login_flow(p)
        self.assertEqual(p.finish(), 1)
        self.assertFalse((self.state / "bridge-auth.json").exists())
        self.no_router_writes()
        self.assertNotIn("mlaid_", p.output)

    def test_denied_callback(self):
        p = self.start("--no-open")
        q = self.auth_url(p)
        status, _ = self.callback(int(q["port"][0]), state=q["state"][0], error="access_denied")
        self.assertEqual(status, 400)
        self.assertEqual(p.finish(), 1)
        self.assertEqual(self.issuer.exchanges, [])
        self.assertFalse((self.state / "bridge-auth.json").exists())
        self.no_router_writes()

    def test_occupied_port_never_registers(self):
        squatter = socket.socket()
        squatter.bind(("127.0.0.1", self.bridge_port))
        squatter.listen(1)
        try:
            p = self.start("--no-open")
            self.assertEqual(p.finish(), 1)
            self.assertIn("already in use", p.output)
            self.assertNotIn("AUTH_URL", p.output)
            self.no_router_writes()
        finally:
            squatter.close()

    def test_reuse_auth_without_file_never_opens_anything(self):
        p = self.start("--reuse-auth")
        self.assertEqual(p.finish(), 1)
        self.assertNotIn("AUTH_URL", p.output)
        self.assertEqual((self.issuer.whoami_calls, self.router.logins), (0, 0))

    def test_reuse_auth_refuses_other_issuer(self):
        self.state.mkdir(mode=0o700)
        token = self.issuer.issue_token()
        (self.state / "bridge-auth.json").write_text(json.dumps({"server": "https://other.invalid", "token": token}))
        p = self.start("--reuse-auth")
        self.assertEqual(p.finish(), 1)
        self.assertEqual(self.issuer.whoami_calls, 0)
        self.assertNotIn(token, p.output)
        self.no_router_writes()

    def test_reuse_auth_with_dashboard_login_required_does_not_prompt(self):
        self.state.mkdir(mode=0o700)
        token = self.issuer.issue_token()
        (self.state / "bridge-auth.json").write_text(json.dumps({"server": self.issuer.url, "token": token}))
        env = self.env()
        env.pop("NINEROUTER_PASSWORD")
        p = self.start("--reuse-auth", env=env)
        self.assertEqual(p.finish(), 1)
        self.assertEqual(self.router.logins, 0)
        self.no_router_writes()

    def test_mode_flags_are_exclusive(self):
        p = self.start("--login", "--reuse-auth")
        self.assertEqual(p.finish(), 2)


class StateDirBoundaries(ConnectorBase):
    def test_existing_shared_directory_is_left_alone(self):
        shared = self.tmp / "shared"
        shared.mkdir()
        os.chmod(shared, 0o755)
        p = self.start("--no-open", "--state-dir", str(shared))
        self.assertEqual(p.finish(), 1)
        self.assertIn("0700", p.output)
        self.assertEqual(stat.S_IMODE(os.stat(shared).st_mode), 0o755)
        self.assertEqual(list(shared.iterdir()), [])
        self.assertNotIn("AUTH_URL", p.output)
        self.no_router_writes()

    def test_home_is_refused(self):
        p = self.start("--no-open", "--state-dir", str(self.tmp))
        self.assertEqual(p.finish(), 1)
        self.assertEqual(self.router.logins, 0)
        self.assertNotIn("Traceback", p.output)


class Isolation(unittest.TestCase):
    def test_bridge_env_drops_dashboard_and_tls_overrides(self):
        import connect
        ambient = {k: "x" for k in ("NINEROUTER_PASSWORD", "NINEROUTER_API_KEY", "NODE_TLS_REJECT_UNAUTHORIZED",
                                    "API_KEY", "NODE_OPTIONS", "MLAI_TOKEN", "MLAI_SERVER", "MLAI_BRIDGE_API_KEY")}
        with unittest.mock.patch.dict(os.environ, ambient):
            env = connect.bridge_env("k" * 64, 1, ["127.0.0.1"], "/a", "/p", "n", "http://127.0.0.1:1")
        for name in ambient:
            if name != "API_KEY":
                self.assertNotIn(name, env)
        self.assertEqual(env["API_KEY"], "k" * 64)
        self.assertEqual(env["MLAI_READY_NONCE"], "n")

    def test_empty_model_list_fails_fast(self):
        import connect

        class Child:
            def poll(self):
                return None

        saved = connect.local_get
        connect.local_get = lambda *a: (200, {"ready": True, "instance": "n", "data": []})
        try:
            started = time.monotonic()
            with self.assertRaises(connect.ConnectError):
                connect.wait_ready(Child(), ["127.0.0.1"], 1, "k", "n")
            self.assertLess(time.monotonic() - started, 5)
        finally:
            connect.local_get = saved


class WindowsAdapters(unittest.TestCase):
    """Windows code paths exercised through mocked adapters; not a Windows run."""

    def test_sigterm_and_sigbreak_both_raise_terminate(self):
        import connect
        seen = []
        with mock.patch.object(connect.signal, "SIGBREAK", 99, create=True), \
                mock.patch.object(connect.signal, "signal", side_effect=lambda sig, fn: seen.append((sig, fn))):
            connect.install_termination_handler()
        self.assertEqual([sig for sig, _ in seen], [connect.signal.SIGTERM, 99])
        for _, handler in seen:
            with self.assertRaises(connect.Terminate):
                handler()

    def test_lock_uses_nonblocking_byte_range_and_holds_the_fd(self):
        import connect
        tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        seen = []

        class Ms:
            LK_NBLCK = 2

            @staticmethod
            def locking(fd, mode, n):
                seen.append((mode, n, os.lseek(fd, 0, os.SEEK_CUR)))

        with mock.patch.object(connect, "IS_WINDOWS", True), mock.patch.object(connect, "msvcrt", Ms, create=True):
            fd = connect.acquire_lock(tmp)
            os.fstat(fd)
            os.close(fd)
        self.assertEqual(seen, [(2, 1, 0)])

        class Busy(Ms):
            @staticmethod
            def locking(fd, mode, n):
                seen.append(fd)
                raise OSError("locked")

        with mock.patch.object(connect, "IS_WINDOWS", True), mock.patch.object(connect, "msvcrt", Busy, create=True):
            with self.assertRaises(connect.ConnectError):
                connect.acquire_lock(tmp)
        with self.assertRaises(OSError):
            os.fstat(seen[-1])

    def test_popen_flags_and_ctrl_break_shutdown(self):
        import connect
        with mock.patch.object(connect, "IS_WINDOWS", True), \
                mock.patch.object(connect.subprocess, "CREATE_NEW_PROCESS_GROUP", 512, create=True):
            self.assertEqual(connect.bridge_popen_kwargs(), {"creationflags": 512})
        self.assertEqual(connect.bridge_popen_kwargs(), {"start_new_session": True})

        class Child:
            def __init__(self, hang=False):
                self.log, self.hang = [], hang

            def poll(self):
                return None

            def send_signal(self, sig):
                self.log.append(("signal", sig))

            def terminate(self):
                self.log.append("terminate")

            def kill(self):
                self.log.append("kill")

            def wait(self, timeout=None):
                if self.hang and "terminate" not in self.log:
                    raise connect.subprocess.TimeoutExpired("x", timeout)

        with mock.patch.object(connect, "IS_WINDOWS", True), mock.patch.object(connect.signal, "CTRL_BREAK_EVENT", 21, create=True):
            child = Child()
            connect.stop_child(child)
            self.assertEqual(child.log, [("signal", 21)])
            slow = Child(hang=True)
            connect.stop_child(slow)
            self.assertEqual(slow.log, [("signal", 21), "terminate"])

    def test_bridge_handles_sigbreak_only_on_windows(self):
        text = (support.SCRIPTS / "mlai-bridge.mjs").read_text()
        self.assertIn('process.platform === "win32") process.on("SIGBREAK"', text)


class ReadinessUnit(unittest.TestCase):
    def test_wrong_instance_is_never_ready(self):
        import connect

        class Child:
            def poll(self):
                return None

        saved = (connect.local_get, connect.READY_TIMEOUT)
        connect.local_get = lambda *a: (200, {"ready": True, "instance": "someone-else", "data": []})
        connect.READY_TIMEOUT = 0.6
        try:
            with self.assertRaises(connect.ConnectError):
                connect.wait_ready(Child(), ["127.0.0.1"], 1, "k", "mine")
        finally:
            connect.local_get, connect.READY_TIMEOUT = saved


if __name__ == "__main__":
    unittest.main()
