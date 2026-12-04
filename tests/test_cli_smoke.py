import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import support


class Smoke(unittest.TestCase):
    def test_help_has_no_side_effects(self):
        home = Path(tempfile.mkdtemp(prefix="mlai-test-"))
        self.addCleanup(shutil.rmtree, home, True)
        env = support.clean_env(home)
        for script in ("connect.py", "mlai-login.py", "9router-inject.py"):
            r = subprocess.run([sys.executable, "-B", str(support.SCRIPTS / script), "--help"], env=env,
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, script)
            self.assertIn("usage:", r.stdout)
        self.assertEqual(list(home.iterdir()), [])

    def test_connect_flag_contract(self):
        env = support.clean_env(tempfile.gettempdir())
        out = subprocess.run([sys.executable, "-B", str(support.SCRIPTS / "connect.py"), "--help"], env=env,
                             capture_output=True, text=True).stdout
        for flag in ("--router-url", "--prefix", "--port", "--bind-host", "--bridge-url", "--state-dir",
                     "--callback-port", "--no-open", "--login", "--reuse-auth", "--import-token"):
            self.assertIn(flag, out)

    def test_invalid_arguments_rejected(self):
        env = support.clean_env(tempfile.gettempdir())
        for args in (["--bind-host", "0.0.0.0"], ["--bind-host", "8.8.8.8"], ["--prefix", "a b"],
                     ["--port", "0"], ["--callback-port", "70000"]):
            r = subprocess.run([sys.executable, "-B", str(support.SCRIPTS / "connect.py")] + args, env=env,
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 2, args)

    def test_bridge_url_rules(self):
        import connect
        self.assertEqual(connect.validate_bridge_url("http://172.17.0.1:18021/v1/"), "http://172.17.0.1:18021/v1")
        self.assertEqual(connect.validate_bridge_url("https://bridge.invalid/v1"), "https://bridge.invalid/v1")
        for bad in ("http://8.8.8.8/v1", "http://bridge.invalid/v1", "http://127.0.0.1:1/v2",
                    "http://u:p@127.0.0.1/v1", "http://127.0.0.1/v1?x=1", "http://127.0.0.1/v1#f"):
            with self.assertRaises(connect.ConnectError, msg=bad):
                connect.validate_bridge_url(bad)

    def test_node_scripts_parse(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        for f in sorted(support.SCRIPTS.glob("*.mjs")):
            self.assertEqual(subprocess.run([node, "--check", str(f)]).returncode, 0, f.name)


if __name__ == "__main__":
    unittest.main()
