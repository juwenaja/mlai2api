import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import support
from support import Events, FakeIssuer, Proc, clean_env, free_port

BRIDGE = str(support.SCRIPTS / "mlai-bridge.mjs")
KEY = "f" * 64


def post(url, body, key=KEY):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        e.close()
        return e.code


@unittest.skipUnless(shutil.which("node") and support.loopback_available(), "needs node and loopback sockets")
class BridgeDirect(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.issuer = FakeIssuer(Events()).start()
        self.addCleanup(self.issuer.stop)
        self.port = free_port()

    def launch(self, **extra):
        auth = self.tmp / "auth.json"
        auth.write_text(json.dumps({"server": self.issuer.url, "token": self.issuer.issue_token()}))
        env = clean_env(self.tmp, API_KEY=KEY, PORT=str(self.port), BIND_HOSTS="127.0.0.1", MLAI_BASE=self.issuer.url,
                        MLAI_AUTH_FILE=str(auth), MLAI_PROJECT_FILE=str(self.tmp / "project"), MLAI_READY_NONCE="n",
                        MLAI_MAX_LEASES="2")
        env.update(extra)
        proc = Proc(["node", BRIDGE], env)
        self.addCleanup(proc.stop)
        return proc

    def test_refuses_missing_or_placeholder_key(self):
        for key in ("", "REPLACE_ME"):
            proc = self.launch(API_KEY=key)
            self.assertNotEqual(proc.finish(), 0)

    def test_issuer_mismatch_means_no_auth(self):
        proc = self.launch(MLAI_BASE="http://127.0.0.1:%d" % free_port())
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        status = post("http://127.0.0.1:%d/v1/chat/completions" % self.port,
                      {"model": "pixis", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(status, 401)
        self.assertEqual(self.issuer.starts, [])

    def test_shutdown_finishes_idle_lease(self):
        proc = self.launch()
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        status = post("http://127.0.0.1:%d/v1/chat/completions" % self.port,
                      {"model": "pixis", "messages": [{"role": "user", "content": "x"}]})
        self.assertEqual(status, 200)
        self.assertEqual(self.issuer.finished, 0)
        self.assertEqual(proc.stop(), 0)
        self.assertEqual(self.issuer.finished, 1)

    def test_session_cap_is_never_exceeded(self):
        self.issuer.start_delay = 0.2
        self.issuer.chat_delay = 2.0
        proc = self.launch()
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        results = []

        def call(model):
            results.append(post("http://127.0.0.1:%d/v1/chat/completions" % self.port,
                                {"model": model, "messages": [{"role": "user", "content": "x"}]}))

        threads = []
        for model in ("pixis", "ml-ai-forge", "pixis-sol"):
            t = threading.Thread(target=call, args=(model,))
            t.start()
            threads.append(t)
        for t in threads:
            t.join(40)
        self.assertEqual(sorted(results), [200, 200, 503])
        self.assertEqual(len(self.issuer.starts), 2)

    def test_rpm_limit_returns_429_with_retry_after(self):
        proc = self.launch(MLAI_RPM_LIMIT="2")
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        url = "http://127.0.0.1:%d/v1/chat/completions" % self.port
        body = {"model": "pixis", "messages": [{"role": "user", "content": "x"}]}
        self.assertEqual(post(url, body), 200)
        self.assertEqual(post(url, body), 200)
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + KEY})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            opener.open(req, timeout=30)
            self.fail("expected 429")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 429)
            self.assertIn("Retry-After", e.headers)
            self.assertGreaterEqual(int(e.headers["Retry-After"]), 1)
            e.close()
        self.assertEqual(len(self.issuer.chats), 2)

    def test_rpm_limit_zero_disables(self):
        proc = self.launch(MLAI_RPM_LIMIT="0")
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        url = "http://127.0.0.1:%d/v1/chat/completions" % self.port
        body = {"model": "pixis", "messages": [{"role": "user", "content": "x"}]}
        for _ in range(3):
            self.assertEqual(post(url, body), 200)
        self.assertEqual(len(self.issuer.chats), 3)

    def test_inflight_cap_rejects_without_queueing(self):
        self.issuer.chat_delay = 3.0
        proc = self.launch(MLAI_MAX_INFLIGHT="1")
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        url = "http://127.0.0.1:%d/v1/chat/completions" % self.port
        body = {"model": "pixis", "messages": [{"role": "user", "content": "x"}]}
        results = []
        t = threading.Thread(target=lambda: results.append(post(url, body)))
        t.start()
        second = post(url, body)
        t.join(40)
        self.assertEqual(sorted(results + [second]), [200, 503])
        self.assertEqual(len(self.issuer.chats), 1)

    def test_upstream_breaker_opens_and_fails_fast(self):
        self.issuer.chat_status = 500
        proc = self.launch(MLAI_BREAKER_THRESHOLD="2", MLAI_BREAKER_COOLDOWN_MS="30000")
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        url = "http://127.0.0.1:%d/v1/chat/completions" % self.port
        body = {"model": "pixis", "messages": [{"role": "user", "content": "x"}]}
        self.assertEqual(post(url, body), 500)
        self.assertEqual(post(url, body), 500)
        self.assertEqual(post(url, body), 503)
        self.assertEqual(len(self.issuer.chats), 2)
        self.assertIn("upstream breaker open", proc.output)

    def test_client_4xx_does_not_trip_breaker(self):
        proc = self.launch(MLAI_BREAKER_THRESHOLD="2", MLAI_BREAKER_COOLDOWN_MS="30000")
        self.assertIsNotNone(proc.wait_for("[mlai-gateway-bridge", 30), proc.output)
        url = "http://127.0.0.1:%d/v1/chat/completions" % self.port
        bad = {"model": "no-such-model", "messages": [{"role": "user", "content": "x"}]}
        self.assertEqual(post(url, bad), 404)
        self.assertEqual(post(url, bad), 404)
        good = {"model": "pixis", "messages": [{"role": "user", "content": "x"}]}
        self.assertEqual(post(url, good), 200)

    def test_shield_env_passes_through_bridge_env(self):
        import connect
        with mock.patch.dict(os.environ, {"MLAI_RPM_LIMIT": "5", "MLAI_TOKEN": "x"}):
            env = connect.bridge_env("k" * 64, 1, ["127.0.0.1"], "/a", "/p", "n", "http://127.0.0.1:1")
        self.assertEqual(env["MLAI_RPM_LIMIT"], "5")
        self.assertNotIn("MLAI_TOKEN", env)


if __name__ == "__main__":
    unittest.main()
