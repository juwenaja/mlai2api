#!/usr/bin/env python3
"""
connect.py - start the local ML AI OpenAI-compatible bridge.

Direct mode is the default and does not contact 9Router. Use --mode router to register
the bridge with a 9Router instance that is already running. First run uses PKCE in the
default browser, verifies the account, starts the bridge, and stays in the foreground
until Ctrl+C or SIGTERM. Later runs reuse stored auth.

  python3 scripts/connect.py                       # direct mode, first run or reuse
  python3 scripts/connect.py --mode router         # register with a running 9Router
  python3 scripts/connect.py --no-open --callback-port 8765   # headless over SSH
  python3 scripts/connect.py --reuse-auth          # unattended (systemd --user)
"""

import argparse
import ipaddress
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import raw_oauth  # noqa: E402
import router_api  # noqa: E402
import console_ui  # noqa: E402
import client_config  # noqa: E402
from console_ui import Spinner  # noqa: E402
from raw_oauth import OAuthError  # noqa: E402
from router_api import RouterError  # noqa: E402
from client_config import ConfigError  # noqa: E402

IS_WINDOWS = sys.platform == "win32"
msvcrt = None
if IS_WINDOWS:
    import msvcrt  # noqa: E402

BRIDGE_SCRIPT = Path(__file__).resolve().parent / "mlai-bridge.mjs"
PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$")
KEY_RE = re.compile(r"^[0-9a-f]{64}$")
READY_TIMEOUT = 40.0
STRIPPED_ENV = {
    "MLAI_BRIDGE_API_KEY",
    "API_KEY", "NODE_OPTIONS", "BIND_HOSTS", "HOST", "PORT", "REQUEST_TIMEOUT_MS",
    "NINEROUTER_PASSWORD", "NINEROUTER_API_KEY", "NODE_TLS_REJECT_UNAUTHORIZED",
}
# Shield overrides the operator may tune; other MLAI_* names stay stripped.
SHIELD_ENV = (
    "MLAI_RPM_LIMIT", "MLAI_MAX_INFLIGHT",
    "MLAI_BREAKER_THRESHOLD", "MLAI_BREAKER_COOLDOWN_MS",
)


class ConnectError(Exception):
    pass


class Terminate(BaseException):
    pass


def install_termination_handler():
    """Turn SIGTERM and Windows Ctrl+Break into Terminate so finally blocks run."""
    def stop(*_):
        raise Terminate()
    for name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, stop)
        except (OSError, ValueError):
            pass


def port_arg(lo):
    def parse(value):
        try:
            n = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("port must be a number")
        if not lo <= n <= 65535:
            raise argparse.ArgumentTypeError("port must be %d..65535" % lo)
        return n
    return parse


def prefix_arg(value):
    if not PREFIX_RE.match(value):
        raise argparse.ArgumentTypeError("prefix must be alphanumeric/hyphen, up to 32 characters")
    return value


def bind_host_arg(value):
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        raise argparse.ArgumentTypeError("bind host must be a numeric address")
    if ip.is_unspecified or ip.is_multicast or not (ip.is_loopback or ip.is_private):
        raise argparse.ArgumentTypeError("bind host must be a numeric private or loopback address")
    return str(ip)


def validate_bridge_url(value):
    try:
        p = urllib.parse.urlsplit(value.strip())
        p.port
    except ValueError:
        raise ConnectError("invalid --bridge-url")
    host = p.hostname
    if p.scheme not in ("http", "https") or not host:
        raise ConnectError("--bridge-url must be http(s) with a host")
    if p.username is not None or p.password is not None or p.query or p.fragment:
        raise ConnectError("--bridge-url must not carry credentials, query or fragment")
    if p.path.rstrip("/") != "/v1" and not p.path.rstrip("/").endswith("/v1"):
        raise ConnectError("--bridge-url must end with /v1")
    if p.scheme == "http":
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            raise ConnectError("plain HTTP --bridge-url needs a numeric loopback/private host")
        if not (ip.is_loopback or ip.is_private):
            raise ConnectError("public plain HTTP --bridge-url is refused; use HTTPS")
    return value.strip().rstrip("/")


def build_parser():
    ap = argparse.ArgumentParser(description="Start a local ML AI OpenAI-compatible bridge")
    ap.add_argument("--mode", choices=("router", "direct"), default="direct",
                    help="direct (default): local API only; router: register with a running 9Router")
    ap.add_argument("--router-url", default="http://127.0.0.1:20128")
    ap.add_argument("--prefix", type=prefix_arg, default="ml")
    ap.add_argument("--port", type=port_arg(1), default=18021)
    ap.add_argument("--bind-host", type=bind_host_arg, default=None)
    ap.add_argument("--bridge-url", default=None)
    ap.add_argument("--state-dir", default=os.path.join("~", ".mlai"))
    ap.add_argument("--callback-port", type=port_arg(1), default=0)
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--expected-email", help="require this exact email during account verification")
    ap.add_argument("--opencode", action="store_true",
                    help="add the bridge or 9Router provider to the global OpenCode config")
    ap.add_argument("--t3code", action="store_true",
                    help="also prepare that OpenCode config for T3 Code")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--login", action="store_true", help="force a fresh browser login")
    mode.add_argument("--reuse-auth", action="store_true", help="never prompt or open a browser")
    mode.add_argument("--import-token", metavar="FILE", help="verify and install a token file")
    return ap


def acquire_lock(state):
    path = str(Path(state) / "connector.lock")
    if raw_oauth.is_reparse(path):
        raise ConnectError("refusing a linked connector lock file")
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError:
        raise ConnectError("cannot open the connector lock")
    try:
        if IS_WINDOWS:
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            try:
                import fcntl
            except ImportError:
                raise ConnectError("file locking is unavailable on this platform")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except ConnectError:
        os.close(fd)
        raise
    except OSError:
        os.close(fd)
        raise ConnectError("another connector is running for this state directory")
    return fd


def load_or_create_key(state):
    path = state / "bridge-api-key"
    if path.is_symlink():
        raise ConnectError("refusing symlinked bridge key file")
    if path.exists():
        key = raw_oauth.read_private_text(path).strip()
        if not KEY_RE.match(key):
            raise ConnectError("bridge key file is malformed; remove it to generate a new key")
        return key
    key = secrets.token_hex(32)
    raw_oauth.write_private(path, key + "\n", private_dir=True)
    return key


def probe_free(hosts, port):
    for host in hosts:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        s = socket.socket(family, socket.SOCK_STREAM)
        try:
            if os.name == "posix":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((host, port))
        except OSError:
            raise ConnectError("bridge port %d is already in use; stop the previous process or pick --port" % port)
        finally:
            s.close()


def bridge_env(key, port, hosts, auth_path, project_path, nonce, base):
    env = {
        k: v for k, v in os.environ.items()
        if not k.startswith("MLAI_") and k not in STRIPPED_ENV
    }
    env.update({
        "API_KEY": key,
        "PORT": str(port),
        "BIND_HOSTS": ",".join(hosts),
        "MLAI_AUTH_FILE": str(auth_path),
        "MLAI_PROJECT_FILE": str(project_path),
        "MLAI_BASE": base,
        "MLAI_READY_NONCE": nonce,
        "MLAI_CLI_MANAGED": "1",
    })
    for k in SHIELD_ENV:
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), raw_oauth._NoRedirect)


def local_get(host, port, path, key):
    shown = "[%s]" % host if ":" in host else host
    req = urllib.request.Request(
        "http://%s:%d%s" % (shown, port, path), headers={"Authorization": "Bearer " + key}
    )
    try:
        with _LOCAL_OPENER.open(req, timeout=3) as r:
            return r.status, json.loads(r.read(1_000_000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, None
    except (urllib.error.URLError, OSError, ValueError):
        return None, None


def wait_ready(child, hosts, port, key, nonce):
    deadline = time.monotonic() + READY_TIMEOUT
    while time.monotonic() < deadline:
        if child.poll() is not None:
            raise ConnectError("bridge exited before it became ready")
        pending = []
        models = None
        for host in hosts:
            status, body = local_get(host, port, "/ready", key)
            ok = status == 200 and isinstance(body, dict) and body.get("ready") is True and body.get("instance") == nonce
            if ok:
                status, body = local_get(host, port, "/v1/models", key)
                ok = status == 200 and isinstance(body, dict) and isinstance(body.get("data"), list)
                if ok and models is None:
                    models = [m["id"] for m in body["data"] if isinstance(m, dict) and isinstance(m.get("id"), str)]
            if not ok:
                pending.append(host)
        if not pending and models is not None:
            if not models:
                raise ConnectError("bridge is ready but advertised no models")
            return models
        time.sleep(0.25)
    raise ConnectError("bridge did not become ready in time")


def bridge_popen_kwargs():
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def stop_child(child):
    if child is None or child.poll() is not None:
        return
    graceful = False
    if IS_WINDOWS and hasattr(signal, "CTRL_BREAK_EVENT"):
        try:
            child.send_signal(signal.CTRL_BREAK_EVENT)
            graceful = True
        except (OSError, ValueError):
            pass
    if not graceful:
        child.terminate()
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        child.terminate() if graceful else child.kill()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def resolve_auth(args, state, base):
    auth_path = state / "bridge-auth.json"
    if args.import_token:
        progress = Spinner("Verifying imported account").start()
        try:
            candidate = raw_oauth.import_candidate(base, args.import_token, args.expected_email)
        except BaseException:
            progress.stop("Imported account could not be verified", success=False)
            raise
        progress.stop("Imported account verified", success=True)
        raw_oauth.install_account(auth_path, candidate)
        console_ui.success_line("Imported account installed.")
    elif args.login or not auth_path.exists():
        if args.reuse_auth:
            raise ConnectError("--reuse-auth needs an existing auth file; run without it first")
        candidate = raw_oauth.login(base, "mlai-bridge", args.callback_port, args.no_open)
        progress = Spinner("Verifying ML AI account").start()
        try:
            raw_oauth.verify_expected_email(raw_oauth.whoami(base, candidate), args.expected_email)
        except BaseException:
            progress.stop("ML AI account verification failed", success=False)
            raise
        progress.stop("ML AI account verified", success=True)
        raw_oauth.install_account(auth_path, candidate)
        console_ui.success_line("Login verified and installed.")
    else:
        progress = Spinner("Checking saved ML AI account").start()
        try:
            info = raw_oauth.whoami(base, raw_oauth.load_auth(auth_path))
            raw_oauth.verify_expected_email(info, args.expected_email)
        except BaseException:
            progress.stop("Saved account verification failed", success=False)
            raise
        progress.stop("Saved ML AI account verified", success=True)
    return auth_path


def run(args, *, node_bin=None):
    managed_setup = node_bin is not None
    if not managed_setup:
        console_ui.banner("mlai2api", "Local OpenAI-compatible bridge")
    direct = getattr(args, "mode", "direct") == "direct"
    if args.reuse_auth and not (Path(args.state_dir).expanduser() / "bridge-auth.json").exists():
        raise ConnectError("--reuse-auth needs an existing auth file; run without it first")
    base = raw_oauth.trusted_base()
    hosts = ["127.0.0.1"] + ([args.bind_host] if args.bind_host and args.bind_host != "127.0.0.1" else [])
    advertise = None if direct else validate_bridge_url(args.bridge_url or "http://127.0.0.1:%d/v1" % args.port)
    node_bin = node_bin or shutil.which("node")
    if not node_bin:
        raise ConnectError("Node.js 18+ is required on PATH")
    state = raw_oauth.ensure_private_dir(args.state_dir)
    lock_fd = acquire_lock(state)
    child = None
    try:
        client = None
        if not direct:
            client = router_api.RouterClient(args.router_url, allow_prompt=not args.reuse_auth)
            router_api.plan(client.snapshot(), args.prefix, advertise)
        probe_free(hosts, args.port)
        client_plan = client_config.prepare(args, state)
        auth_path = resolve_auth(args, state, base)
        key = load_or_create_key(state)
        nonce = secrets.token_hex(16)
        env = bridge_env(key, args.port, hosts, auth_path, state / "bridge-project-id", nonce, base)
        child = subprocess.Popen([node_bin, str(BRIDGE_SCRIPT)], env=env, stdin=subprocess.DEVNULL, **bridge_popen_kwargs())
        progress = Spinner("Starting bridge and loading model catalog").start()
        try:
            model_ids = wait_ready(child, hosts, args.port, key, nonce)
        except BaseException:
            progress.stop("Bridge failed to become ready", success=False)
            raise
        progress.stop("Bridge is ready", success=True)
        if client is not None:
            progress = Spinner("Registering provider with 9Router").start()
            try:
                router_api.apply(client, args.prefix, "ML AI Code", advertise, key, model_ids)
            except BaseException:
                progress.stop("9Router registration failed", success=False)
                raise
            progress.stop("9Router registration complete", success=True)
            _configure_clients(args, client_plan, state, args.port, args.router_url, args.prefix, model_ids)
            console_ui.banner("Bridge ready", "Router mode")
            console_ui.success_line("Local bridge: http://127.0.0.1:%d/v1" % args.port)
            console_ui.success_line("9Router ready: %s/%s" % (args.prefix, model_ids[0]))
            console_ui.detail("Dashboard", router_api.normalize_router_url(args.router_url))
            console_ui.detail("Model IDs", "%d returned by the bridge" % len(model_ids))
            console_ui.detail("Stop", "Press Ctrl+C")
        else:
            endpoint = "http://127.0.0.1:%d/v1" % args.port
            _configure_clients(args, client_plan, state, args.port, args.router_url, args.prefix, model_ids)
            console_ui.banner("Bridge ready", "Direct mode")
            console_ui.success_line("API ready: " + endpoint)
            console_ui.success_line("Model: %s; API key file: %s" % (model_ids[0], state / "bridge-api-key"))
            console_ui.detail("Model IDs", "%d listed; read GET /v1/models" % len(model_ids))
            console_ui.detail("Chat", "POST /v1/chat/completions")
            console_ui.detail("Stop", "Press Ctrl+C")
            console_ui.info("A model listing does not prove inference; a chat reply does.")
        while True:
            rc = child.poll()
            if rc is not None:
                raise ConnectError("bridge exited unexpectedly (code %s)" % rc)
            time.sleep(0.5)
    except (Terminate, KeyboardInterrupt):
        return 0
    finally:
        stop_child(child)
        os.close(lock_fd)


def _configure_clients(args, plan, state, bridge_port, router_url, prefix, model_ids):
    if plan is None:
        return
    progress = Spinner("Writing the global OpenCode provider config").start()
    try:
        path, changed, model_names = client_config.install(
            plan, mode=args.mode, bridge_port=bridge_port,
            router_url=router_api.normalize_router_url(router_url) if args.mode == "router" else router_url,
            prefix=prefix, model_ids=model_ids,
        )
    except ConfigError as exc:
        progress.stop("OpenCode config was not updated", success=False)
        console_ui.error(exc)
        console_ui.info("The bridge will keep running. Fix the config issue, then rerun setup.")
        return
    progress.stop("OpenCode provider config updated" if changed else "OpenCode provider config is current", success=True)
    console_ui.detail("OpenCode config", path)
    console_ui.detail("Models added", len(model_names))
    if args.mode == "router":
        console_ui.detail("9Router client key", Path(state) / "9router-client-api-key")
    if plan["t3code"]:
        console_ui.info("T3 Code: enable OpenCode in Settings > Providers, then refresh provider status.")


def main(argv=None):
    args = build_parser().parse_args(argv)
    install_termination_handler()
    try:
        return run(args)
    except (ConnectError, OAuthError, RouterError, ConfigError) as exc:
        console_ui.error(exc)
        return 1
    except OSError as exc:
        console_ui.error("filesystem or network failure (%s)" % (exc.strerror or type(exc).__name__))
        return 1


if __name__ == "__main__":
    sys.exit(main())
