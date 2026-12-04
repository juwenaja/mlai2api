import contextlib
import hashlib
import http.server
import io
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import support

SETUP = support.ROOT / "setup.sh"
V_NODE = "24.23.0"


def tmpdir(case):
    d = Path(tempfile.mkdtemp(prefix="mlai-test-"))
    case.addCleanup(shutil.rmtree, d, True)
    return d


def fakebin(tmp, tools=(), scripts=None):
    b = tmp / "bin"
    b.mkdir(exist_ok=True)
    for t in tools:
        src = shutil.which(t)
        if src and not (b / t).exists():
            (b / t).symlink_to(src)
    for name, body in (scripts or {}).items():
        f = b / name
        f.write_text("#!/bin/sh\n" + body + "\n")
        f.chmod(0o755)
    return b


def run_sh(tmp, args, path, stdin_text=None, **env):
    e = {"HOME": str(tmp / "home"), "PATH": str(path)}
    e.update(env)
    (tmp / "home").mkdir(exist_ok=True)
    return subprocess.run(["/bin/bash", str(SETUP)] + list(args), cwd=str(tmp), env=e, input=stdin_text,
                          stdin=None if stdin_text is not None else subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=60)


class SetupShell(unittest.TestCase):
    def test_help_works_without_python_and_writes_nothing(self):
        tmp = tmpdir(self)
        r = run_sh(tmp, ["--help"], tmp / "nowhere")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("setup.sh", r.stdout)
        self.assertEqual(list((tmp / "home").iterdir()), [])

    def test_check_without_python_reports_plan(self):
        tmp = tmpdir(self)
        b = fakebin(tmp, ("uname", "id", "grep", "tr", "cat"), {"xcode-select": "exit 1"})
        osr = tmp / "os-release"
        osr.write_text("ID=ubuntu\n")
        r = run_sh(tmp, ["--check"], b, MLAI_SETUP_PYTHON_FALLBACKS="", MLAI_SETUP_OS_RELEASE=str(osr))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Python 3.8+", r.stdout)
        self.assertEqual(list((tmp / "home").iterdir()), [])

    def blank_env(self, tmp, uname="Linux", id_out="1000"):
        log = tmp / "calls.log"
        scripts = {
            "uname": 'echo %s' % uname,
            "id": 'echo %s' % id_out,
            "sudo": 'echo "sudo $*" >> %s; if [ "$1" = apt-get ] && [ "$2" = install ] || [ "$2" = "--no-remove" ]; then : > %s/python3.made; fi' % (log, tmp),
            "curl": 'echo "curl $*" >> %s; exit 1' % log,
            "xcode-select": "exit 1",
        }
        b = fakebin(tmp, ("grep", "tr", "cat", "mktemp", "rm", "dirname"), scripts)
        osr = tmp / "os-release"
        osr.write_text("ID=ubuntu\n")
        return b, log, osr

    def test_declined_or_noninteractive_never_provisions(self):
        tmp = tmpdir(self)
        b, log, osr = self.blank_env(tmp)
        r = run_sh(tmp, [], b, MLAI_SETUP_PYTHON_FALLBACKS="", MLAI_SETUP_OS_RELEASE=str(osr))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(log.exists())
        r = run_sh(tmp, [], b, stdin_text="n\n", MLAI_SETUP_PYTHON_FALLBACKS="", MLAI_SETUP_OS_RELEASE=str(osr))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(log.exists())

    def test_root_is_refused(self):
        tmp = tmpdir(self)
        b, log, osr = self.blank_env(tmp, id_out="0")
        r = run_sh(tmp, ["--yes"], b, MLAI_SETUP_PYTHON_FALLBACKS="", MLAI_SETUP_OS_RELEASE=str(osr))
        self.assertNotEqual(r.returncode, 0)
        self.assertFalse(log.exists())

    def test_yes_uses_only_the_listed_apt_commands(self):
        tmp = tmpdir(self)
        b, log, osr = self.blank_env(tmp)
        for extra in ("chmod",):
            (b / extra).symlink_to(shutil.which(extra))
        (b / "tar").write_text("#!/bin/sh\nexit 0\n")
        (b / "tar").chmod(0o755)
        launched = tmp / "launched.txt"
        ca = tmp / "ca.pem"
        ca.write_text("x")
        (b / "sudo").write_text(
            "#!/bin/sh\necho \"sudo $*\" >> %s\nif [ \"$1\" = apt-get ] && [ \"$2\" = --no-remove ]; then\n"
            "printf '#!/bin/sh\\ncase \"$*\" in *\" -c \"*) exit 0;; esac\\necho \"$*\" > %s\\n' > %s/python3; chmod +x %s/python3\nfi\n"
            % (log, launched, b, b))
        env = dict(MLAI_SETUP_PYTHON_FALLBACKS="", MLAI_SETUP_OS_RELEASE=str(osr), MLAI_SETUP_CA_BUNDLE=str(ca))
        run_sh(tmp, ["--yes", "--check"], b, **env)
        self.assertFalse(log.exists(), "--check must never provision")
        r = run_sh(tmp, ["--yes"], b, **env)
        calls = log.read_text().splitlines()
        self.assertEqual(calls[0], "sudo apt-get update")
        self.assertEqual(calls[1], "sudo apt-get --no-remove install -y --no-install-recommends python3 ca-certificates")
        self.assertEqual(len(calls), 2, r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first_run.py", launched.read_text())

    def test_passes_arguments_to_python(self):
        tmp = tmpdir(self)
        rec = tmp / "argv.txt"
        b = fakebin(tmp, ("id", "uname"), {
            "python3": 'case "$*" in *" -c "*) exit 0;; esac\nprintf "%%s\\n" "$@" > %s' % rec,
        })
        r = run_sh(tmp, ["--check", "--no-open", "--callback-port", "8765"], b, MLAI_SETUP_PYTHON_FALLBACKS="")
        self.assertEqual(r.returncode, 0, r.stderr)
        argv = rec.read_text().split("\n")
        self.assertEqual(argv[0], "-B")
        self.assertTrue(argv[1].endswith("scripts/first_run.py"))
        self.assertEqual(argv[2:6], ["--check", "--no-open", "--callback-port", "8765"])


import first_run  # noqa: E402
import connect  # noqa: E402
from first_run import FirstRunError  # noqa: E402


class Pure(unittest.TestCase):
    def test_platform_mapping_and_unsupported(self):
        self.assertEqual(first_run.platform_key("Darwin", "arm64"), "darwin-arm64")
        self.assertEqual(first_run.platform_key("Darwin", "x86_64"), "darwin-x64")
        self.assertEqual(first_run.platform_key("Linux", "aarch64"), "linux-arm64")
        self.assertEqual(first_run.platform_key("Linux", "amd64"), "linux-x64")
        for system, machine in (("Linux", "riscv64"), ("Windows", "AMD64"), ("Linux", "i686")):
            with self.assertRaises(FirstRunError) as cm:
                first_run.platform_key(system, machine)
            self.assertIn(machine, str(cm.exception))

    def test_version_parsing(self):
        self.assertEqual(first_run.parse_version("v24.23.0\n"), (24, 23, 0))
        self.assertIsNone(first_run.parse_version("not a version"))

    def test_pins_are_shaped_correctly(self):
        self.assertEqual(sorted(first_run.NODE_SHA256), ["darwin-arm64", "darwin-x64", "linux-arm64", "linux-x64"])


def make_node_tarball(tmp, plat="linux-x64"):
    top = "node-v%s-%s" % (V_NODE, plat)
    stage = tmp / "src" / top / "bin"
    stage.mkdir(parents=True)
    (stage / "node").write_text("#!/bin/sh\necho v%s\n" % V_NODE)
    (stage / "npm").write_text("#!/bin/sh\nexit 0\n")
    for f in ("node", "npm"):
        (stage / f).chmod(0o755)
    archive = tmp / "node.tar.gz"
    with tarfile.open(archive, "w:gz") as t:
        t.add(str(tmp / "src" / top), arcname=top)
    return archive.read_bytes()


class NodeInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tmpdir(self)
        self.root = self.tmp / "setup"
        self.root.mkdir(mode=0o700)
        self.data = make_node_tarball(self.tmp)
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.urls = []

    def transport(self, url):
        self.urls.append(url)
        return io.BytesIO(self.data)

    def test_good_digest_extracts_publishes_and_second_run_is_offline(self):
        node = first_run.ensure_private_node(self.root, "linux-x64", self.transport, self.sha)
        self.assertEqual(self.urls, ["https://nodejs.org/dist/v%s/node-v%s-linux-x64.tar.gz" % (V_NODE, V_NODE)])
        self.assertTrue(os.access(node, os.X_OK))
        again = first_run.ensure_private_node(self.root, "linux-x64", self.transport, self.sha)
        self.assertEqual(again, node)
        self.assertEqual(len(self.urls), 1)
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_wrong_digest_never_reaches_tar(self):
        with mock.patch.object(first_run.subprocess, "run") as run:
            with self.assertRaises(FirstRunError):
                first_run.ensure_private_node(self.root, "linux-x64", self.transport, "0" * 64)
            run.assert_not_called()
        self.assertFalse((self.root / "node").exists())
        self.assertEqual(list((self.root / "tmp").iterdir()), [])

    def test_existing_broken_directory_is_not_overwritten(self):
        target = self.root / "node" / ("v%s-linux-x64" % V_NODE)
        target.mkdir(parents=True)
        (target / "keep.txt").write_text("user data")
        with self.assertRaises(FirstRunError):
            first_run.ensure_private_node(self.root, "linux-x64", self.transport, self.sha)
        self.assertEqual((target / "keep.txt").read_text(), "user data")
        self.assertEqual(self.urls, [])

    def test_existing_destination_is_preserved(self):
        dest = self.tmp / "keep.bin"
        dest.write_bytes(b"mine")
        with self.assertRaises(FirstRunError):
            first_run.download_verified("https://nodejs.org/x", dest, self.sha, self.transport)
        self.assertEqual(dest.read_bytes(), b"mine")

    def test_download_limit(self):
        with self.assertRaises(FirstRunError):
            first_run.download_verified("https://nodejs.org/x", self.tmp / "o", self.sha, self.transport, limit=10)
        self.assertFalse((self.tmp / "o").exists())



class QuietHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        routes = self.server.routes
        if self.path in routes:
            body, ctype = routes[self.path]
        else:
            body, ctype = b"<html>hi</html>", "text/html"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def fake_dashboard(case, routes=None):
    good = {
        "/api/health": (b'{"ok":true}', "application/json"),
        "/api/auth/status": (b'{"requireLogin":true,"authenticated":false,"authMode":"password"}', "application/json"),
    }
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    srv.routes = good if routes is None else routes
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    case.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
    return srv.server_address[1]


def make_args(*extra):
    return first_run.build_parser().parse_args(list(extra))


def listening(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


class Dashboard(unittest.TestCase):
    def test_inspect_states(self):
        good = fake_dashboard(self)
        html = fake_dashboard(self, {})
        wrong_types = fake_dashboard(self, {
            "/api/health": (b'{"ok":"yes"}', "application/json"),
            "/api/auth/status": (b'{"requireLogin":1,"authenticated":false,"authMode":"x"}', "application/json"),
        })
        url = "http://127.0.0.1:%d"
        self.assertEqual(first_run.inspect_dashboard(url % good), "dashboard")
        self.assertEqual(first_run.inspect_dashboard(url % html), "busy")
        self.assertEqual(first_run.inspect_dashboard(url % wrong_types), "busy")
        self.assertEqual(first_run.inspect_dashboard(url % support.free_port()), "absent")

    def test_json_content_type_required_and_second_get_skipped(self):
        wrong_ctype = fake_dashboard(self, {"/api/health": (b'{"ok":true}', "text/html")})
        self.assertEqual(first_run.inspect_dashboard("http://127.0.0.1:%d" % wrong_ctype), "busy")
        calls = []
        with mock.patch.object(first_run, "_get_json", side_effect=lambda u: calls.append(u)):
            self.assertEqual(first_run.inspect_dashboard("http://127.0.0.1:%d" % wrong_ctype), "busy")
        self.assertEqual(len(calls), 1)

    def test_https_implicit_port_is_443(self):
        seen = []

        class Sock:
            def close(self):
                pass

        with mock.patch.object(first_run.socket, "create_connection", side_effect=lambda a, **k: seen.append(a) or Sock()), \
                mock.patch.object(first_run, "_get_json", return_value=None):
            self.assertEqual(first_run.inspect_dashboard("https://router.invalid"), "busy")
        self.assertEqual(seen, [("router.invalid", 443)])




class OrchBase:
    def setUp(self):
        self.tmp = tmpdir(self)
        self.root = self.tmp / "setup"
        self.calls = []
        self.out = io.StringIO()
        self.fake_tools = {}
        first_run.NODE_FOR_TEST = (24, 23, 0)

    def which(self, name):
        return self.fake_tools.get(name)

    def go(self, *argv, **kw):
        args = make_args(*argv)
        with contextlib.ExitStack() as st:
            st.enter_context(mock.patch.object(connect, "run", side_effect=lambda a, **k: self.calls.append(k) or 0))
            st.enter_context(mock.patch.object(first_run, "probe_node", side_effect=lambda p: first_run.NODE_FOR_TEST))
            st.enter_context(mock.patch.object(first_run.shutil, "which", side_effect=self.which))
            st.enter_context(contextlib.redirect_stdout(self.out))
            st.enter_context(contextlib.redirect_stderr(self.out))
            return first_run.orchestrate(args, root=self.root, **kw)


class Tripwire:
    """Loopback listener that counts every connection attempt."""

    def __init__(self, case):
        self.hits = 0
        outer = self

        class H(QuietHandler):
            def do_GET(self):
                outer.hits += 1
                super().do_GET()

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        srv.routes = {
            "/api/health": (b'{"ok":true}', "application/json"),
            "/api/auth/status": (b'{"requireLogin":true,"authenticated":false,"authMode":"password"}', "application/json"),
        }
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        case.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        self.port = srv.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port


class RouterMode(OrchBase, unittest.TestCase):
    def test_check_is_read_only_and_reports_absent_router_with_direct_hint(self):
        port = support.free_port()
        first_run.NODE_FOR_TEST = None
        rc = self.go("--mode", "router", "--check", "--router-url", "http://127.0.0.1:%d" % port, transport=lambda u: 1 / 0)
        self.assertEqual(rc, 0, self.out.getvalue())
        self.assertFalse(self.root.exists())
        self.assertEqual(self.calls, [])
        self.assertIn("--mode direct", self.out.getvalue())

    def test_absent_router_fails_before_node_download_or_oauth(self):
        port = support.free_port()
        first_run.NODE_FOR_TEST = None
        rc = self.go("--mode", "router", "--yes", "--router-url", "http://127.0.0.1:%d" % port, transport=lambda u: 1 / 0)
        self.assertEqual(rc, 1)
        self.assertIn("--mode direct", self.out.getvalue())
        self.assertEqual(self.calls, [])
        self.assertFalse(self.root.exists())

    def test_unrecognized_listener_fails_and_stays_alive(self):
        port = fake_dashboard(self, {})
        self.fake_tools = {"node": "/fake/node"}
        rc = self.go("--mode", "router", "--yes", "--router-url", "http://127.0.0.1:%d" % port)
        self.assertEqual(rc, 1)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.root.exists())
        self.assertTrue(listening(port))

    def test_running_router_is_attached_with_system_node_only(self):
        port = fake_dashboard(self)
        first_run.NODE_FOR_TEST = (18, 20, 0)
        self.fake_tools = {"node": "/fake/node"}
        rc = self.go("--mode", "router", "--yes", "--router-url", "http://127.0.0.1:%d" % port, transport=lambda u: 1 / 0)
        self.assertEqual(rc, 0, self.out.getvalue())
        self.assertEqual(self.calls, [{"node_bin": "/fake/node"}])
        self.assertFalse(self.root.exists())

    def test_noninteractive_without_yes_does_not_call_connector(self):
        port = fake_dashboard(self)
        self.fake_tools = {"node": "/fake/node"}
        with mock.patch.object(first_run.sys, "stdin", io.StringIO("")):
            rc = self.go("--mode", "router", "--router-url", "http://127.0.0.1:%d" % port)
        self.assertEqual(rc, 1)
        self.assertEqual(self.calls, [])

    def test_eof_on_prompt_is_a_refusal(self):
        class Tty(io.StringIO):
            def isatty(self):
                return True

        with mock.patch.object(first_run.sys, "stdin", Tty("")), mock.patch("builtins.input", side_effect=EOFError):
            self.assertFalse(first_run.confirm(False))


class DirectMode(OrchBase, unittest.TestCase):
    def test_direct_makes_no_router_request_even_with_router_url(self):
        trip = Tripwire(self)
        first_run.NODE_FOR_TEST = (18, 20, 0)
        self.fake_tools = {"node": "/fake/node"}
        rc = self.go("--mode", "direct", "--yes", "--router-url", trip.url)
        self.assertEqual(rc, 0, self.out.getvalue())
        self.assertEqual(self.go("--mode", "direct", "--check", "--router-url", trip.url), 0)
        self.assertEqual(trip.hits, 0)
        self.assertEqual(self.calls[0]["node_bin"], "/fake/node")
        self.assertNotIn("9Router: dashboard", self.out.getvalue())

    def test_direct_check_on_blank_machine_writes_nothing(self):
        first_run.NODE_FOR_TEST = None
        self.assertEqual(self.go("--mode", "direct", "--check", transport=lambda u: 1 / 0), 0)
        self.assertFalse(self.root.exists())
        self.assertIn("Node", self.out.getvalue())

    def test_missing_node_is_provisioned_privately_after_consent(self):
        plat = first_run.platform_key()
        tar = make_node_tarball(self.tmp, plat)
        sha = hashlib.sha256(tar).hexdigest()
        seen = []
        first_run.NODE_FOR_TEST = (24, 23, 0)
        rc = self.go("--mode", "direct", "--yes", transport=lambda u: seen.append(u) or io.BytesIO(tar), node_sha256=sha)
        self.assertEqual(rc, 0, self.out.getvalue())
        node = str(self.root / "node" / ("v%s-%s" % (V_NODE, plat)) / "bin" / "node")
        self.assertEqual(self.calls, [{"node_bin": node}])
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o700)
        self.assertEqual(len(seen), 1)

    def test_declined_or_noninteractive_provisioning_does_nothing(self):
        first_run.NODE_FOR_TEST = None
        with mock.patch.object(first_run.sys, "stdin", io.StringIO("")):
            rc = self.go("--mode", "direct", transport=lambda u: 1 / 0)
        self.assertEqual(rc, 1)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.calls, [])

    def test_unsupported_architecture_fails_before_any_download(self):
        first_run.NODE_FOR_TEST = None
        with mock.patch.object(first_run.platform, "machine", return_value="riscv64"), \
                mock.patch.object(first_run.platform, "system", return_value="Linux"):
            rc = self.go("--mode", "direct", "--yes", transport=lambda u: 1 / 0)
        self.assertEqual(rc, 1)
        self.assertIn("riscv64", self.out.getvalue())
        self.assertFalse(self.root.exists())

    def test_windows_uses_system_node_only_and_never_downloads(self):
        first_run.NODE_FOR_TEST = None
        with mock.patch.object(first_run, "IS_WINDOWS", True):
            rc = self.go("--mode", "direct", "--yes", transport=lambda u: 1 / 0)
        self.assertEqual(rc, 1)
        self.assertIn("Node", self.out.getvalue())
        self.assertFalse(self.root.exists())

    def test_old_node_is_not_good_enough(self):
        first_run.NODE_FOR_TEST = (16, 20, 0)
        self.fake_tools = {"node": "/fake/node"}
        with mock.patch.object(first_run, "IS_WINDOWS", True):
            self.assertEqual(self.go("--mode", "direct", "--yes"), 1)

    def test_state_dir_must_differ_from_setup_root(self):
        self.fake_tools = {"node": "/fake/node"}
        self.assertEqual(self.go("--mode", "direct", "--yes", "--state-dir", str(self.root)), 1)
        self.assertEqual(self.calls, [])

    def test_loose_existing_setup_root_is_refused(self):
        self.root.mkdir()
        os.chmod(self.root, 0o755)
        self.assertEqual(self.go("--mode", "direct", "--check"), 1)
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o755)

    def test_symlinked_cache_directory_is_refused_without_writes(self):
        first_run.NODE_FOR_TEST = None
        outside = self.tmp / "outside"
        outside.mkdir()
        self.root.mkdir(mode=0o700)
        (self.root / "node").symlink_to(outside)
        self.assertEqual(self.go("--mode", "direct", "--yes", transport=lambda u: 1 / 0), 1)
        self.assertEqual(list(outside.iterdir()), [])

    def test_root_user_is_refused_by_main(self):
        with mock.patch.object(first_run.os, "geteuid", return_value=0), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(first_run.main(["--yes", "--mode", "direct"]), 1)

    def test_no_router_installer_code_remains(self):
        src = (support.SCRIPTS / "first_run.py").read_text()
        for word in ("npm", "ROUTER_SRI", "custom-server", "INITIAL_PASSWORD", "ManagedRouter", "dashboard-password"):
            self.assertNotIn(word, src)
        self.assertFalse(hasattr(connect, "check_router_alive"))


class WindowsSafeEnv(unittest.TestCase):
    def test_core_windows_vars_survive_and_path_casing_is_not_duplicated(self):
        fake = {
            "SystemRoot": "C:\\Windows",
            "Path": "C:\\Windows\\System32",
            "TEMP": "C:\\Temp",
            "USERPROFILE": "C:\\Profile\\tester",
            "AWS_SECRET_ACCESS_KEY": "must-not-leak",
            "HOME": "/opt/tester",
        }
        with mock.patch.dict(os.environ, fake, clear=True):
            env = first_run.safe_env([r"C:\node"])
        self.assertEqual(env["SystemRoot"], "C:\\Windows")
        self.assertEqual(env["TEMP"], "C:\\Temp")
        self.assertEqual(env["Path"], r"C:\node" + os.pathsep + r"C:\Windows\System32")
        self.assertNotIn("PATH", env)
        self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)


class WindowsLauncherStatic(unittest.TestCase):
    """Static invariants only; this does not run Windows."""

    def setUp(self):
        self.raw = (support.ROOT / "setup-windows.bat").read_bytes()
        self.text = self.raw.decode("ascii")
        self.low = self.text.lower()

    def test_no_wsl_bypass_shell_passthrough_or_powershell(self):
        for banned in ("wsl", "executionpolicy", "powershell", "invoke-", "%*", "%cmdcmdline%", "npm", "shutdown"):
            self.assertNotIn(banned, self.low, banned)
        self.assertNotIn("\n", self.raw.decode("ascii").replace("\r\n", ""))

    def executable_lines(self):
        return [l.strip() for l in self.text.split("\r\n") if l.strip().lower().startswith(("winget", "py ", "\"%pyexe%\""))]

    def test_winget_allowlist_is_exact_and_never_installs_9router(self):
        installs = [l for l in self.executable_lines() if l.startswith("winget")]
        self.assertEqual(sorted(installs), [
            "winget install --id OpenJS.NodeJS.LTS --exact --source winget",
            "winget install --id Python.Python.3.13 --exact --source winget",
        ])
        for line in self.low.split("\r\n"):
            if "install" in line and "winget" not in line:
                self.assertNotIn("9router", line)

    def test_check_and_help_precede_any_install_and_modes_map_to_fixed_args(self):
        first_install = self.text.index("\r\nwinget install")
        self.assertLess(self.text.index('if "%ACTION%"=="check" goto :do_check'), first_install)
        check_block = self.text[self.text.index("\r\n:do_check\r\n"):self.text.index("\r\n:install_python\r\n")]
        self.assertFalse([l for l in check_block.split("\r\n") if l.lower().startswith("winget")])
        self.assertIn("--mode direct", self.text)
        self.assertIn("--mode router", self.text)
        self.assertIn('set "MODE=direct"', self.text)
        self.assertNotIn("choice /C 123X", self.text)
        self.assertNotIn("\r\n:menu\r\n", self.text)
        self.assertIn('default="direct"', (support.SCRIPTS / "connect.py").read_text())
        for flag in ("--direct", "--router", "--check", "--help"):
            self.assertIn(flag, self.text)

    def test_candidate_paths_are_quoted_and_ampercent_cannot_break_find(self):
        self.assertNotIn("echo %CAND% |", self.text)
        self.assertEqual(self.text.count('echo "%CAND%" | find /i "\\WindowsApps\\" >nul'), 2)

    def test_check_without_python_is_nonzero_and_winget_rc_is_not_trusted(self):
        block = self.text[self.text.index("\r\n:check_no_python\r\n"):self.text.index("\r\n:install_python\r\n")]
        self.assertIn("exit /b 1", block)
        self.assertNotIn("if errorlevel 1 goto :fail", self.text)

    def test_runtime_detection_rules(self):
        self.assertIn("py -3", self.text)
        self.assertIn("\\WindowsApps\\", self.text)
        self.assertIn("Python313", self.text)
        self.assertIn("-I -B -c", self.text)
        self.assertIn("sys.version_info", self.text)
        self.assertIn("nodejs\\node.exe", self.text)
        self.assertIn("scripts\\first_run.py", self.text)
        self.assertIn("exit /b 2", self.text)


class PublicDocsAndSamples(unittest.TestCase):
    def test_samples_parse_and_reference_env_not_literal_keys(self):
        v2 = json.loads((support.ROOT / "examples" / "opencode-v2.json").read_text())
        v1 = json.loads((support.ROOT / "examples" / "opencode-v1.json").read_text())
        self.assertEqual(v2["providers"]["mlai"]["env"], ["MLAI_BRIDGE_API_KEY"])
        self.assertNotIn("provider", v2)
        self.assertEqual(v1["provider"]["mlai"]["options"]["apiKey"], "{env:MLAI_BRIDGE_API_KEY}")
        self.assertNotIn("providers", v1)
        for cfg in (v1, v2):
            text = json.dumps(cfg)
            self.assertIn("http://127.0.0.1:18021/v1", text)
            self.assertIn('"pixis"', text)

    def test_export_zip_matches_allowlist_and_blocks_private_text(self):
        import importlib.util
        import zipfile
        spec = importlib.util.spec_from_file_location("exp", support.SCRIPTS / "export-public.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = Path(tempfile.mkdtemp(prefix="mlai-export-")) / "check.zip"
        self.addCleanup(shutil.rmtree, out.parent, True)
        mod.export(out)
        with zipfile.ZipFile(out) as archive:
            names = archive.namelist()
        self.assertEqual(sorted(names), sorted("mlai2api/" + name for name in mod.PUBLIC_FILES))
        with self.assertRaises(ValueError):
            mod.inspect_text("x", "mail: someone@" + "private-domain.org", ())
        with self.assertRaises(ValueError):
            mod.inspect_text("x", "path: " + "/" + "Users/" + "tester/x", ())

    def test_new_public_files_are_in_the_export_allowlist_and_exist(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("exp", support.SCRIPTS / "export-public.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name in ("README.id.md", "docs/clients.md", "docs/clients.id.md", "docs/windows.md", "docs/windows.id.md",
                     "docs/security.md", "docs/security.id.md", "docs/oauth-flow.id.md", "docs/protocol.id.md",
                     "docs/publishing.id.md", "docs/troubleshooting.id.md", "docs/ubuntu-service.id.md",
                     "examples/opencode-v1.json",
                     "examples/opencode-v2.json", "setup.sh", "setup-windows.bat", "scripts/first_run.py",
                     "tests/test_first_run.py"):
            self.assertIn(name, mod.PUBLIC_FILES)
            self.assertTrue((support.ROOT / name).is_file(), name)
        for name in mod.PUBLIC_FILES:
            self.assertTrue((support.ROOT / name).is_file(), name)

    def test_primary_docs_do_not_promise_router_install_chrome_or_wsl(self):
        for name in ("README.md", "docs/windows.md", "docs/clients.md", "docs/troubleshooting.md", "docs/ubuntu-service.md"):
            text = (support.ROOT / name).read_text().lower()
            cleaned = text.replace("tanpa wsl", "").replace("tidak memasang 9router", "")
            for phrase in ("memasang 9router", "google chrome", "wsl2", "setup-windows.bat wsl"):
                self.assertNotIn(phrase, cleaned, (name, phrase))


if __name__ == "__main__":
    unittest.main()
