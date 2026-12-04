import unittest

import support
import router_api
from router_api import RouterClient, RouterError

ADV = "http://127.0.0.1:18021/v1"
MODELS = ["pixis", "pixis-high"]


class Base(unittest.TestCase):
    def setUp(self):
        self.events = support.Events()
        self.router = support.FakeRouter(self.events, password="fixture-password").start()
        self.addCleanup(self.router.stop)

    def client(self, password="fixture-password", **kw):
        return RouterClient(self.router.url, password=password, **kw)


class Client(Base):
    def test_origin_rules(self):
        for bad in ("http://router.invalid", "https://u:p@router.invalid", "http://127.0.0.1/x", "http://127.0.0.1?q=1"):
            with self.assertRaises(RouterError, msg=bad):
                router_api.normalize_router_url(bad)
        self.assertEqual(router_api.normalize_router_url("https://router.invalid"), "https://router.invalid")

    def test_login_once_then_snapshot(self):
        snap = self.client().snapshot()
        self.assertEqual(snap, {"nodes": [], "connections": [], "models": []})
        self.assertEqual(self.router.logins, 1)

    def test_denied_login_fails_without_writes(self):
        with self.assertRaises(RouterError):
            self.client(password="wrong").snapshot()
        self.assertEqual(self.router.logins, 1)
        self.assertEqual(self.router.writes, [])

    def test_no_password_available(self):
        import os
        os.environ.pop("NINEROUTER_PASSWORD", None)
        with self.assertRaises(RouterError):
            self.client(password=None).snapshot()
        self.assertEqual(self.router.logins, 0)

    def test_unsupported_list_shape(self):
        self.router.bad_shape = True
        with self.assertRaises(RouterError):
            self.client().snapshot()

    def test_login_rejects_redirect_and_non_2xx(self):
        client = self.client()
        for status, redirect in ((500, None), (302, "/elsewhere")):
            client._raw = lambda *a, **k: (status, b"{}", "application/json", redirect)
            client._login_attempted = False
            with self.assertRaises(RouterError):
                client.login()

    def test_path_guard(self):
        with self.assertRaises(RouterError):
            self.client()._raw("GET", "/api/../x")
        with self.assertRaises(RouterError):
            self.client()._raw("GET", "/other")


class Planning(Base):
    def node(self, **kw):
        n = {"id": "n1", "prefix": "ml", "type": "openai-compatible", "apiType": "chat", "baseUrl": ADV}
        n.update(kw)
        return n

    def snap(self, nodes=(), conns=(), models=()):
        return {"nodes": list(nodes), "connections": list(conns), "models": list(models)}

    def test_fresh(self):
        self.assertEqual(router_api.plan(self.snap(), "ml", ADV), {"node": None, "connection": None})

    def test_conflicts_fail_closed(self):
        mine = {"id": "c1", "provider": "n1", "name": "mlai2api:ml", "authType": "apikey", "isActive": True}
        cases = [
            self.snap([self.node(), self.node(id="n2")]),
            self.snap([self.node(type="anthropic-compatible")]),
            self.snap([self.node(baseUrl="http://127.0.0.1:9/v1")]),
            self.snap([self.node()], [dict(mine, name="other")]),
            self.snap([self.node()], [mine, dict(mine, id="c2")]),
            self.snap([self.node()], [dict(mine, isActive=False)]),
            self.snap([self.node()], [dict(mine, authType="oauth")]),
            self.snap([], [mine]),
            self.snap([self.node()], [dict(mine, provider="elsewhere")]),
        ]
        for i, s in enumerate(cases):
            with self.assertRaises(RouterError, msg=str(i)):
                router_api.plan(s, "ml", ADV)

    def test_apply_creates_then_resyncs_key_once_and_resumes(self):
        c = self.client()
        node = router_api.apply(c, "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        writes = len(self.router.writes)
        self.assertEqual(writes, 4)
        conn_id = self.router.connections[0]["id"]
        router_api.apply(c, "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        extra = self.router.writes[writes:]
        self.assertEqual(extra, [("PUT", "/api/providers/" + conn_id, {"apiKey": "k" * 64})])
        self.router.models.pop()
        router_api.apply(c, "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        kinds = [(w[0], w[1]) for w in self.router.writes[writes + 1:]]
        self.assertEqual(kinds, [("PUT", "/api/providers/" + conn_id), ("POST", "/api/models/custom")])
        self.assertEqual((len(self.router.nodes), len(self.router.connections), len(self.router.models)), (1, 1, len(MODELS)))
        self.assertEqual({m["providerAlias"] for m in self.router.models}, {node["id"]})

    def test_embedding_with_same_alias_does_not_hide_llm(self):
        self.router.nodes.append(self.node())
        self.router.models.append({"providerAlias": "n1", "id": "pixis", "kind": "embedding"})
        router_api.apply(self.client(), "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        posted = [w[2]["id"] for w in self.router.writes if w[1] == "/api/models/custom"]
        self.assertEqual(posted, MODELS)

    def test_malformed_acknowledgements_stop_later_writes(self):
        for mode, expected in (("node", 1), ("connection", 2)):
            self.router.nodes.clear()
            self.router.connections.clear()
            self.router.models.clear()
            self.router.writes.clear()
            self.router.bad_ack = mode
            with self.assertRaises(RouterError, msg=mode):
                router_api.apply(self.client(), "ml", "ML AI Code", ADV, "k" * 64, MODELS)
            self.assertEqual(len(self.router.writes), expected)
        self.router.bad_ack = None
        router_api.apply(self.client(), "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        before = len(self.router.writes)
        self.router.bad_ack = "put"
        self.router.models.clear()
        with self.assertRaises(RouterError):
            router_api.apply(self.client(), "ml", "ML AI Code", ADV, "k" * 64, MODELS)
        self.assertEqual(len(self.router.writes), before + 1)

    def test_apply_resumes_node_without_connection_and_updates_key_only(self):
        c = self.client()
        self.router.nodes.append(self.node())
        router_api.apply(c, "ml", "ML AI Code", ADV, "a" * 64, MODELS)
        self.assertEqual(len(self.router.nodes), 1)
        self.assertEqual(len(self.router.connections), 1)
        before = dict(self.router.connections[0])
        router_api.apply(c, "ml", "ML AI Code", ADV, "b" * 64, MODELS)
        puts = [w for w in self.router.writes if w[0] == "PUT"]
        self.assertEqual(len(puts), 1)
        self.assertEqual(puts[0][2], {"apiKey": "b" * 64})
        after = self.router.connections[0]
        self.assertEqual(after["apiKey"], "b" * 64)
        self.assertEqual({k: v for k, v in after.items() if k != "apiKey"}, {k: v for k, v in before.items() if k != "apiKey"})


if __name__ == "__main__":
    unittest.main()
