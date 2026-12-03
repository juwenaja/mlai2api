import io
import json
import os
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
import urllib.request
from pathlib import Path
from unittest import mock
from threading import Event
from types import SimpleNamespace

import support
import raw_oauth
from raw_oauth import OAuthError


class Origin(unittest.TestCase):
    def test_accepts_and_rejects(self):
        self.assertEqual(raw_oauth.normalize_origin("https://issuer.invalid/"), "https://issuer.invalid")
        self.assertEqual(raw_oauth.normalize_origin("http://127.0.0.1:9"), "http://127.0.0.1:9")
        for bad in ("http://issuer.invalid", "https://u:p@issuer.invalid", "https://issuer.invalid/x",
                    "https://issuer.invalid/?q=1", "https://issuer.invalid/#f", "ftp://issuer.invalid", "http://localhost"):
            with self.assertRaises(OAuthError, msg=bad):
                raw_oauth.normalize_origin(bad)


class CallbackHandler(unittest.TestCase):
    def serve(self, query):
        cls = runpy.run_path(str(support.SCRIPTS / "mlai-login.py"))["_CallbackHandler"]
        h = cls.__new__(cls)
        h.command, h.request_version, h.requestline = "GET", "HTTP/1.1", "GET /callback HTTP/1.1"
        h.path = "/callback?" + query
        h.server = SimpleNamespace(expected_state="fixture", done=Event(), result={})
        h.wfile = io.BytesIO()
        h.do_GET()
        status_lines = [x for x in h.wfile.getvalue().split(b"\r\n") if x.startswith(b"HTTP/")]
        return h.server, status_lines

    def test_valid_callback_sends_one_200(self):
        server, lines = self.serve("state=fixture&code=" + "x" * 60)
        self.assertEqual(len(lines), 1)
        self.assertIn(b" 200 ", lines[0])
        self.assertTrue(server.done.is_set())
        self.assertEqual(server.result, {"code": "x" * 60})

    def test_wrong_state_is_ignored(self):
        server, lines = self.serve("state=other&code=" + "x" * 60)
        self.assertEqual(len(lines), 1)
        self.assertIn(b" 400 ", lines[0])
        self.assertFalse(server.done.is_set())

    def test_error_param_is_cancel(self):
        server, lines = self.serve("state=fixture&error=denied")
        self.assertIn(b" 400 ", lines[0])
        self.assertTrue(server.done.is_set())
        self.assertNotIn("code", server.result)


class CallbackServer(unittest.TestCase):
    def test_windows_bind_sets_exclusive_address(self):
        srv = raw_oauth._CallbackServer.__new__(raw_oauth._CallbackServer)
        srv.socket = mock.Mock()
        with mock.patch.object(raw_oauth, "IS_WINDOWS", True), \
                mock.patch.object(raw_oauth.socket, "SO_EXCLUSIVEADDRUSE", 0x100, create=True), \
                mock.patch.object(raw_oauth.HTTPServer, "server_bind"):
            srv.server_bind()
        srv.socket.setsockopt.assert_called_once_with(raw_oauth.socket.SOL_SOCKET, 0x100, 1)


class PrivateFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_write_private_mode_and_replace(self):
        target = self.tmp / "d" / "auth.json"
        raw_oauth.write_private(target, {"a": 1}, private_dir=True)
        raw_oauth.write_private(target, {"a": 2}, private_dir=True)
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(target.parent).st_mode), 0o700)
        self.assertEqual(json.loads(target.read_text()), {"a": 2})
        self.assertEqual([p.name for p in target.parent.iterdir()], ["auth.json"])

    def test_existing_unrelated_dir_is_never_chmodded(self):
        shared = self.tmp / "shared"
        shared.mkdir()
        os.chmod(shared, 0o755)
        with self.assertRaises(OAuthError):
            raw_oauth.ensure_private_dir(shared)
        with self.assertRaises(OAuthError):
            raw_oauth.write_private(shared / "auth.json", {"a": 1}, private_dir=True)
        self.assertEqual(stat.S_IMODE(os.stat(shared).st_mode), 0o755)
        self.assertEqual(list(shared.iterdir()), [])

    def test_home_root_and_checkout_are_refused(self):
        fake_root = self.tmp / "checkout"
        (fake_root / "sub").mkdir(parents=True)
        os.chmod(fake_root, 0o700)
        os.chmod(fake_root / "sub", 0o700)
        with mock.patch.object(raw_oauth, "PROJECT_ROOT", fake_root):
            for bad in (fake_root, fake_root / "sub", fake_root / "new"):
                with self.assertRaises(OAuthError, msg=str(bad)):
                    raw_oauth.ensure_private_dir(bad)
        self.assertEqual(sorted(p.name for p in fake_root.iterdir()), ["sub"])
        self.assertEqual(list((fake_root / "sub").iterdir()), [])
        with self.assertRaises(OAuthError):
            raw_oauth.ensure_private_dir(Path.home())
        with self.assertRaises(OAuthError):
            raw_oauth.ensure_private_dir("/")

    def test_relative_state_dir_becomes_absolute(self):
        cwd = os.getcwd()
        os.chdir(self.tmp)
        try:
            p = raw_oauth.ensure_private_dir("rel-state")
        finally:
            os.chdir(cwd)
        self.assertTrue(p.is_absolute())
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o700)

    def test_windows_state_must_live_in_profile_and_not_be_a_reparse_point(self):
        inside = self.tmp / "profile" / ".mlai"
        with mock.patch.object(raw_oauth, "IS_WINDOWS", True):
            with self.assertRaises(OAuthError):
                raw_oauth.ensure_private_dir(self.tmp / "elsewhere")
            with mock.patch.object(raw_oauth.Path, "home", return_value=self.tmp / "profile"):
                (self.tmp / "profile").mkdir()
                self.assertEqual(raw_oauth.ensure_private_dir(inside), inside)
                with mock.patch.object(raw_oauth, "is_reparse", return_value=True):
                    with self.assertRaises(OAuthError):
                        raw_oauth.ensure_private_dir(inside)
                    with self.assertRaises(OAuthError):
                        raw_oauth.write_private(inside / "x.json", {"a": 1})

    def test_refuses_symlink_target_and_dir(self):
        real = self.tmp / "real"
        real.write_text("keep")
        link = self.tmp / "link"
        link.symlink_to(real)
        with self.assertRaises(OAuthError):
            raw_oauth.write_private(link, {"a": 1})
        self.assertEqual(real.read_text(), "keep")
        dirlink = self.tmp / "dirlink"
        dirlink.symlink_to(self.tmp)
        with self.assertRaises(OAuthError):
            raw_oauth.ensure_private_dir(dirlink)
        with self.assertRaises(OAuthError):
            raw_oauth.load_auth(link)


SENSITIVE = {"NINEROUTER_PASSWORD": "x", "NINEROUTER_API_KEY": "x", "API_KEY": "x", "MLAI_TOKEN": "x",
             "MLAI_BRIDGE_API_KEY": "x"}


class FakeProc:
    def __init__(self, rc):
        self.rc = rc

    def wait(self, timeout=None):
        return self.rc


class BrowserAndTls(unittest.TestCase):
    URL = "https://issuer.invalid/clients/auth?x=1"

    def run_open(self, platform, rcs, which=None, env=None, windows=False):
        calls = []

        def popen(argv, **kw):
            calls.append((argv, kw.get("env")))
            return FakeProc(rcs[min(len(calls), len(rcs)) - 1])

        with mock.patch.object(raw_oauth.sys, "platform", platform), \
                mock.patch.object(raw_oauth, "IS_WINDOWS", windows), \
                mock.patch.dict(os.environ, dict(SENSITIVE, **(env or {}))), \
                mock.patch.object(raw_oauth.subprocess, "Popen", popen), \
                mock.patch.object(raw_oauth.shutil, "which", which or (lambda n: None)):
            ok = raw_oauth.open_browser(self.URL)
        return ok, calls

    def test_macos_uses_system_default_browser_not_chrome(self):
        ok, calls = self.run_open("darwin", [0])
        self.assertTrue(ok)
        self.assertEqual([c[0] for c in calls], [["/usr/bin/open", self.URL]])
        self.assertFalse(set(SENSITIVE) & set(calls[0][1]))

    def test_linux_prefers_xdg_open_then_gio_then_webbrowser(self):
        tools = {"xdg-open": "/x/xdg-open", "gio": "/x/gio"}
        ok, calls = self.run_open("linux", [1, 0], which=tools.get)
        self.assertTrue(ok)
        self.assertEqual([c[0] for c in calls], [["/x/xdg-open", self.URL], ["/x/gio", "open", self.URL]])
        ok, calls = self.run_open("linux", [1, 1, 0], which=tools.get)
        self.assertEqual(calls[-1][0][1:3], ["-I", "-c"])
        self.assertEqual(calls[-1][0][-1], self.URL)
        for _, env in calls:
            self.assertFalse(set(SENSITIVE) & set(env))

    def test_wsl_uses_explorer_with_single_argv_even_on_nonzero_exit(self):
        ok, calls = self.run_open("linux", [1], which=lambda n: "/x/explorer.exe" if n == "explorer.exe" else None,
                                  env={"WSL_DISTRO_NAME": "Ubuntu"})
        self.assertTrue(ok)
        self.assertEqual(calls[0][0], ["/x/explorer.exe", self.URL])

    def test_windows_uses_startfile_then_fixed_explorer_never_a_shell(self):
        started = []
        with mock.patch.object(raw_oauth.sys, "platform", "win32"), mock.patch.object(raw_oauth, "IS_WINDOWS", True), \
                mock.patch.object(raw_oauth.os, "startfile", side_effect=started.append, create=True):
            self.assertTrue(raw_oauth.open_browser(self.URL))
        self.assertEqual(started, [self.URL])
        ok, calls = self.run_open("win32", [1], env={"SystemRoot": "C:\\Fake"}, windows=True)
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0][0].lower().endswith("explorer.exe"))
        self.assertEqual(calls[0][0][1:], [self.URL])

    def test_no_browser_probing_and_no_open_never_launches(self):
        for name in ("mlai-login.mjs", "raw_oauth.py"):
            text = (support.SCRIPTS / name).read_text()
            for word in ("Google Chrome", "chromium", "google-chrome", "chrome.exe"):
                self.assertNotIn(word, text, name)
        issuer = support.FakeIssuer(support.Events()).start()
        self.addCleanup(issuer.stop)
        lines = []
        result = {}
        import threading
        port = support.free_port()

        def work():
            with mock.patch.object(raw_oauth, "open_browser", side_effect=AssertionError("must not open")):
                result["auth"] = raw_oauth.login(issuer.url, "fixture", port, True, 30, say=lines.append)

        t = threading.Thread(target=work)
        t.start()
        for _ in range(100):
            if any(l.startswith("AUTH_URL ") for l in lines):
                break
            import time
            time.sleep(0.05)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit([l for l in lines if l.startswith("AUTH_URL ")][0].split(" ", 1)[1]).query)
        issuer.challenge = q["challenge"][0]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        opener.open("http://127.0.0.1:%d/callback?state=%s&code=%s" % (port, q["state"][0], "c" * 60), timeout=10).close()
        t.join(30)
        self.assertTrue(result["auth"]["token"].startswith("mlaid_"))

    def test_system_ca_bundle_only_when_default_store_is_empty(self):
        class Ctx:
            def __init__(self, certs):
                self.certs, self.loaded = certs, []

            def get_ca_certs(self):
                return self.certs

            def load_verify_locations(self, cafile=None):
                self.loaded.append(cafile)

        env = {k: v for k, v in os.environ.items() if k not in ("SSL_CERT_FILE", "SSL_CERT_DIR")}
        for certs, platform, extra, expect in (
            ([], "darwin", {}, ["/etc/ssl/cert.pem"]),
            ([{"x": 1}], "darwin", {}, []),
            ([], "linux", {}, []),
            ([], "darwin", {"SSL_CERT_FILE": "/tmp/own.pem"}, []),
        ):
            ctx = Ctx(certs)
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.dict(os.environ, extra), \
                    mock.patch.object(raw_oauth.sys, "platform", platform), \
                    mock.patch.object(raw_oauth.os.path, "isfile", return_value=True), \
                    mock.patch.object(raw_oauth.ssl, "create_default_context", return_value=ctx):
                raw_oauth.ssl_context()
            self.assertEqual(ctx.loaded, expect, (platform, extra))


@unittest.skipUnless(shutil.which("node") and support.loopback_available(), "needs node and loopback sockets")
class NodeLoginCli(unittest.TestCase):
    def test_login_smoke(self):
        tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        issuer = support.FakeIssuer(support.Events()).start()
        self.addCleanup(issuer.stop)
        out = tmp / "token.json"
        port = support.free_port()
        proc = support.Proc(["node", str(support.SCRIPTS / "mlai-login.mjs"), "--no-open", "--callback-port", str(port),
                             "--out", str(out)], support.clean_env(tmp, MLAI_BASE=issuer.url))
        self.addCleanup(proc.stop)
        line = proc.wait_for("AUTH_URL ", 30)
        self.assertIsNotNone(line, proc.output)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(line.split(" ", 1)[1]).query)
        issuer.challenge = q["challenge"][0]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:%d/callback?state=%s&code=%s" % (port, q["state"][0], "c" * 60), timeout=20) as r:
            self.assertEqual(r.status, 200)
        self.assertEqual(proc.finish(), 0, proc.output)
        data = json.loads(out.read_text())
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600)
        self.assertEqual(data["server"], issuer.url)
        self.assertTrue(data["token"].startswith("mlaid_"))
        self.assertNotIn(data["token"], proc.output)
        self.assertEqual(len(issuer.exchanges), 1)


class Whoami(unittest.TestCase):
    def setUp(self):
        self.events = support.Events()
        self.issuer = support.FakeIssuer(self.events).start()
        self.addCleanup(self.issuer.stop)

    def test_whitelisted_fields_only(self):
        token = self.issuer.issue_token()
        info = raw_oauth.whoami(self.issuer.url, {"server": self.issuer.url, "token": token})
        self.assertEqual(info, {"owner": "fixture-owner"})

    def test_other_server_never_receives_token(self):
        token = self.issuer.issue_token()
        with self.assertRaises(OAuthError):
            raw_oauth.whoami(self.issuer.url, {"server": "https://other.invalid", "token": token})
        self.assertEqual(self.issuer.whoami_calls, 0)

    def test_legacy_file_without_server_assumes_default_issuer_only(self):
        token = self.issuer.issue_token()
        with self.assertRaises(OAuthError):
            raw_oauth.whoami(self.issuer.url, {"token": token})
        self.assertEqual(self.issuer.whoami_calls, 0)

    def test_rejection_and_bad_shape(self):
        with self.assertRaises(OAuthError):
            raw_oauth.whoami(self.issuer.url, {"server": self.issuer.url, "token": "mlaid_unknown"})
        self.issuer.whoami_ok = False
        with self.assertRaises(OAuthError):
            raw_oauth.whoami(self.issuer.url, {"server": self.issuer.url, "token": self.issuer.issue_token()})

    def test_import_installs_fresh_project_id(self):
        tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        token = self.issuer.issue_token()
        src = tmp / "candidate.json"
        src.write_text(json.dumps({"server": self.issuer.url, "token": token}))
        cand = raw_oauth.import_candidate(self.issuer.url, src)
        dest = tmp / "state" / "bridge-auth.json"
        rec = raw_oauth.install_account(dest, cand)
        self.assertEqual(json.loads(dest.read_text())["projectId"], rec["projectId"])
        self.assertTrue(src.exists())
        bad = tmp / "bad.json"
        bad.write_text(json.dumps({"server": self.issuer.url, "token": "mlaid_unknown"}))
        before = dest.read_text()
        with self.assertRaises(OAuthError):
            raw_oauth.import_candidate(self.issuer.url, bad)
        self.assertEqual(dest.read_text(), before)


if __name__ == "__main__":
    unittest.main()
