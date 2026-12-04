import contextlib
import importlib.util
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import support

spec = importlib.util.spec_from_file_location("inject", support.SCRIPTS / "9router-inject.py")
inject = importlib.util.module_from_spec(spec)
spec.loader.exec_module(inject)

URL = "http://127.0.0.1:18021/v1"
SETTINGS = {"providerStrategies": {"other": {"x": 1}, "node": {"custom": 1, "stickyRoundRobinLimit": 3}}}


class LegacySqlite(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.db = self.tmp / "fixture.sqlite"
        c = sqlite3.connect(self.db)
        c.executescript(
            "CREATE TABLE providerNodes(id TEXT PRIMARY KEY,type TEXT,name TEXT,data TEXT,createdAt TEXT,updatedAt TEXT);"
            "CREATE TABLE providerConnections(id TEXT PRIMARY KEY,provider TEXT,authType TEXT,name TEXT,email TEXT,priority INTEGER,isActive INTEGER,data TEXT,createdAt TEXT,updatedAt TEXT);"
            "CREATE TABLE settings(id INTEGER PRIMARY KEY,data TEXT);"
        )
        c.execute("INSERT INTO providerNodes(id,type,name,data) VALUES(?,?,?,?)",
                  ("node", "openai-compatible", "Fixture", json.dumps({"prefix": "review", "apiType": "chat", "baseUrl": URL, "extra": 1})))
        for n in ("A", "B"):
            c.execute("INSERT INTO providerConnections(id,provider,authType,name,email,isActive,data) VALUES(?,?,?,?,?,?,?)",
                      (n, "node", "apikey", "conn-" + n, n + "@example.invalid", 0, json.dumps({"customSetting": True, "providerSpecificData": {"keep": n}})))
        c.execute("INSERT INTO settings VALUES(1,?)", (json.dumps(SETTINGS),))
        c.commit()
        c.close()

    def dump(self):
        c = sqlite3.connect(self.db)
        try:
            return [list(c.execute("SELECT * FROM %s ORDER BY 1" % t)) for t in ("providerNodes", "providerConnections", "settings")]
        finally:
            c.close()

    def run_tool(self, *extra, prefix="review", base=URL):
        argv = ["--db", str(self.db), "--prefix", prefix, "--name", "Fixture", "--base-url", base, "--api-key", "fixture-only"] + list(extra)
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = inject.main(argv)
        return rc, err.getvalue()

    def test_ambiguous_update_is_rejected_without_writes(self):
        before = self.dump()
        rc, _ = self.run_tool()
        self.assertEqual(rc, 1)
        self.assertEqual(self.dump(), before)

    def test_exact_connection_update_preserves_everything_else(self):
        rc, _ = self.run_tool("--connection-id", "B")
        self.assertEqual(rc, 0)
        _, conns, settings = self.dump()
        a, b = conns
        data = json.loads(b[7])
        self.assertEqual((b[0], b[4], b[6]), ("B", "B@example.invalid", 0))
        self.assertTrue(data["customSetting"])
        self.assertEqual(data["apiKey"], "fixture-only")
        self.assertEqual(data["providerSpecificData"]["keep"], "B")
        self.assertNotIn("apiKey", json.loads(a[7]))
        self.assertEqual(a[4:7], ("A@example.invalid", None, 0))
        self.assertEqual(json.loads(settings[0][1]), SETTINGS)
        node = json.loads(self.dump()[0][0][3])
        self.assertEqual(node["extra"], 1)

    def test_unknown_connection_id_rejected(self):
        before = self.dump()
        self.assertEqual(self.run_tool("--connection-id", "Z")[0], 1)
        self.assertEqual(self.dump(), before)

    def test_dry_run_and_strategy(self):
        before = self.dump()
        self.assertEqual(self.run_tool("--connection-id", "A", "--dry-run", "--strategy", "fill-first")[0], 0)
        self.assertEqual(self.dump(), before)
        self.assertEqual(self.run_tool("--connection-id", "A", "--strategy", "fill-first")[0], 0)
        strategies = json.loads(self.dump()[2][0][1])["providerStrategies"]
        self.assertEqual(strategies["other"], {"x": 1})
        self.assertEqual(strategies["node"], {"custom": 1, "stickyRoundRobinLimit": 3, "fallbackStrategy": "fill-first"})

    def test_malformed_strategy_shapes_fail_without_writes(self):
        for bad in ({"providerStrategies": []}, {"providerStrategies": {"node": "x"}}):
            c = sqlite3.connect(self.db)
            c.execute("UPDATE settings SET data=?", (json.dumps(bad),))
            c.commit()
            c.close()
            before = self.dump()
            self.assertEqual(self.run_tool("--connection-id", "A", "--strategy", "fill-first")[0], 1)
            self.assertEqual(self.dump(), before)

    def test_mismatched_base_or_duplicate_prefix_rejected(self):
        before = self.dump()
        self.assertEqual(self.run_tool("--connection-id", "A", base="http://127.0.0.1:9/v1")[0], 1)
        c = sqlite3.connect(self.db)
        c.execute("INSERT INTO providerNodes(id,type,name,data) VALUES('dup','openai-compatible','D',?)", (json.dumps({"prefix": "review"}),))
        c.commit()
        c.close()
        mid = self.dump()
        self.assertEqual(self.run_tool("--connection-id", "A")[0], 1)
        self.assertEqual(self.dump(), mid)

    def test_new_prefix_inserts_and_missing_db_is_not_created(self):
        self.assertEqual(self.run_tool(prefix="fresh", base="http://127.0.0.1:9/v1")[0], 0)
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM providerNodes").fetchone()[0], 2)
        self.assertEqual(c.execute("SELECT COUNT(*) FROM providerConnections").fetchone()[0], 3)
        c.close()
        missing = self.tmp / "absent.sqlite"
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = inject.main(["--db", str(missing), "--prefix", "x", "--name", "n", "--base-url", URL, "--api-key", "k", "--dry-run"])
        self.assertEqual(rc, 1)
        self.assertFalse(missing.exists())

    def test_device_token_refused(self):
        rc = inject.main(["--db", str(self.db), "--prefix", "x", "--name", "n", "--base-url", URL, "--api-key", "mlaid_unknown"])
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
