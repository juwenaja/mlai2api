#!/usr/bin/env python3
"""
first_run.py - first-run helper: make sure a suitable Node exists, then call connect.py.

  bash setup.sh                       # normal entry point on macOS/Ubuntu
  setup-windows.bat                   # normal entry point on native Windows
  python3 scripts/first_run.py --check             # read-only inspection

Modes (never switched silently):
  --mode direct   (default) serve the local OpenAI-compatible API; makes no 9Router request
  --mode router   register with a 9Router that is already running; never installs it

Connector flags (--no-open, --callback-port, --router-url, ...) pass through unchanged.
"""

import hashlib
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import connect  # noqa: E402
import console_ui  # noqa: E402
import raw_oauth  # noqa: E402
import router_api  # noqa: E402
import client_config  # noqa: E402
from raw_oauth import OAuthError  # noqa: E402
from router_api import RouterError  # noqa: E402
from client_config import ConfigError  # noqa: E402

NODE_VERSION = '24.23.0'
NODE_SHA256 = {
    'darwin-arm64': 'fceeebf57c1f4f18aa6aa92114e60e3a55fa8a31210fffac52a2886b24a957c6',
    'darwin-x64': 'fea7684ed898b204119a840a8283e7062eb61c5a185c1965996d2ebfc36ef666',
    'linux-arm64': 'bf65da170e4379961830989f2ae8e56cc537797ff836568da955ea66a267a7fd',
    'linux-x64': '87245483164e626bcc267117435d5642609c53df37a26cc51d9545cc9956b49a',
}
SETUP_DIRNAME = '.mlai-setup'
DOWNLOAD_LIMIT = 128 * 1024 * 1024
MIN_NODE_MAJOR = 18
IS_WINDOWS = sys.platform == 'win32'
# Node and the Python launcher need the core Windows variables (SystemRoot for
# winsock/SxS, TEMP/APPDATA for normal operation). Names are matched
# case-insensitively because Windows preserves whatever case it was given.
ENV_KEEP = {
    'HOME', 'PATH', 'TMPDIR', 'LANG', 'TERM', 'SSL_CERT_FILE', 'SSL_CERT_DIR', 'NODE_EXTRA_CA_CERTS',
    'SystemRoot', 'SystemDrive', 'WINDIR', 'COMSPEC', 'PATHEXT', 'APPDATA', 'LOCALAPPDATA',
    'USERPROFILE', 'HOMEDRIVE', 'HOMEPATH', 'TEMP', 'TMP', 'PROGRAMDATA', 'PROGRAMFILES',
    'PROGRAMFILES(X86)', 'PROGRAMW6432', 'ALLUSERSPROFILE', 'USERNAME', 'USERDOMAIN',
    'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE',
}


class FirstRunError(Exception):
    pass


def say(text=''):
    print(text, flush=True)


def platform_key(system=None, machine=None):
    system = system or platform.system()
    machine = machine or platform.machine()
    osname = {'Darwin': 'darwin', 'Linux': 'linux'}.get(system)
    if osname is None:
        raise FirstRunError('Sistem %s (%s) tidak didukung untuk Node bawaan; pasang Node 18+ sendiri.' % (system, machine))
    arch = {'arm64': 'arm64', 'aarch64': 'arm64', 'x86_64': 'x64', 'amd64': 'x64'}.get(machine.lower())
    key = '%s-%s' % (osname, arch)
    if arch is None or key not in NODE_SHA256:
        raise FirstRunError('Arsitektur %s tidak didukung untuk Node bawaan; pasang Node 18+ sendiri atau pakai mesin x64/arm64.' % machine)
    return key


def parse_version(text):
    m = re.match(r'^v?(\d+)\.(\d+)\.(\d+)', str(text).strip())
    return tuple(int(x) for x in m.groups()) if m else None


def safe_env(extra_path=()):
    keep = {name.upper() for name in ENV_KEEP}
    env = {k: v for k, v in os.environ.items()
           if k.upper() in keep or k.upper().startswith('LC_')}
    path_key = next((k for k in env if k.upper() == 'PATH'), 'PATH')
    path = os.pathsep.join([str(p) for p in extra_path] + ([env[path_key]] if path_key in env else []))
    if path:
        env[path_key] = path
    return env


def probe_node(path):
    try:
        r = subprocess.run([str(path), '--version'], env=safe_env(), stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_version(r.stdout) if r.returncode == 0 else None


def default_transport(url):
    if not url.startswith('https://'):
        raise FirstRunError('Hanya HTTPS yang diizinkan untuk unduhan.')
    req = urllib.request.Request(url, headers={'User-Agent': 'mlai2api-setup'})
    return raw_oauth.build_opener().open(req, timeout=60)


def download_verified(url, dest, sha256, transport=None, limit=DOWNLOAD_LIMIT):
    dest = Path(dest)
    try:
        out = open(str(dest), 'xb')
    except OSError:
        raise FirstRunError('Berkas tujuan unduhan sudah ada atau tidak dapat dibuat.')
    digest = hashlib.sha256()
    size = 0
    ok = False
    try:
        with out:
            with (transport or default_transport)(url) as src:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > limit:
                        raise FirstRunError('Unduhan melebihi batas ukuran.')
                    digest.update(chunk)
                    out.write(chunk)
        if digest.hexdigest() != sha256:
            raise FirstRunError('SHA-256 unduhan tidak cocok; dibatalkan tanpa mengekstrak.')
        ok = True
    except FirstRunError:
        raise
    except (OSError, ValueError):
        raise FirstRunError('Unduhan gagal (jaringan atau berkas).')
    finally:
        if not ok:
            try:
                dest.unlink()
            except OSError:
                pass


def check_cache_path(root, path):
    """Refuse symlinked, relocated or non-directory cache paths; absent is fine."""
    root, path = Path(root), Path(path)
    if not path.exists() and not path.is_symlink():
        return
    expected = root.resolve() / path.relative_to(root)
    if path.is_symlink() or path.resolve() != expected or not path.is_dir():
        raise FirstRunError('Jalur cache setup tidak aman atau rusak; periksa sendiri: %s' % path)


def node_target(root, plat):
    return Path(root) / 'node' / ('v%s-%s' % (NODE_VERSION, plat))


def verify_node(target):
    node = Path(target) / 'bin' / 'node'
    return node.is_file() and os.access(str(node), os.X_OK) and probe_node(node) == parse_version(NODE_VERSION)


def _tmp_stage(root, prefix):
    base = Path(root) / 'tmp'
    check_cache_path(root, base)
    base.mkdir(mode=0o700, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=str(base), prefix=prefix))


def ensure_private_node(root, plat, transport=None, sha256=None):
    target = node_target(root, plat)
    check_cache_path(root, Path(root) / 'node')
    check_cache_path(root, target)
    if target.exists():
        if verify_node(target):
            return target / 'bin' / 'node'
        raise FirstRunError('Direktori Node privat sudah ada tetapi tidak valid; periksa atau hapus sendiri: %s' % target)
    stage = _tmp_stage(root, 'node-')
    try:
        archive = stage / 'node.tar.gz'
        top = 'node-v%s-%s' % (NODE_VERSION, plat)
        progress = console_ui.Spinner('Mengunduh dan memverifikasi Node.js %s' % NODE_VERSION).start()
        try:
            download_verified('https://nodejs.org/dist/v%s/%s.tar.gz' % (NODE_VERSION, top), archive,
                              sha256 or NODE_SHA256[plat], transport)
        except BaseException:
            progress.stop('Unduhan atau verifikasi Node.js gagal', success=False)
            raise
        progress.stop('Arsip Node.js terverifikasi', success=True)

        progress = console_ui.Spinner('Mengekstrak dan memeriksa Node.js').start()
        try:
            out = stage / 'x'
            out.mkdir()
            r = subprocess.run(['tar', '-xzf', str(archive), '-C', str(out)], env=safe_env(), stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=600)
            if r.returncode != 0:
                raise FirstRunError('Ekstraksi Node gagal (tar kode %d).' % r.returncode)
            staged = out / top
            if not verify_node(staged):
                raise FirstRunError('Isi arsip Node tidak sesuai harapan.')
            (Path(root) / 'node').mkdir(mode=0o700, exist_ok=True)
            os.rename(str(staged), str(target))
        except BaseException:
            progress.stop('Pemasangan Node.js gagal', success=False)
            raise
        progress.stop('Node.js siap dipakai', success=True)
    finally:
        shutil.rmtree(str(stage), ignore_errors=True)
    return target / 'bin' / 'node'


def _get_json(url):
    try:
        with raw_oauth.build_opener().open(urllib.request.Request(url, headers={'Accept': 'application/json'}), timeout=5) as r:
            ctype = r.headers.get('Content-Type', '')
            raw = r.read(65537)
    except Exception:
        return None
    if len(raw) > 65536 or 'json' not in ctype.lower():
        return None
    try:
        value = json.loads(raw.decode('utf-8'))
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def inspect_dashboard(url):
    """'absent' (connection refused), 'dashboard' (recognised 9Router), or 'busy'."""
    p = urllib.parse.urlsplit(url)
    try:
        socket.create_connection((p.hostname, p.port or (443 if p.scheme == 'https' else 80)), timeout=3).close()
    except ConnectionRefusedError:
        return 'absent'
    except OSError:
        return 'busy'
    health = _get_json(url + '/api/health')
    if health is None or health.get('ok') is not True:
        return 'busy'
    status = _get_json(url + '/api/auth/status')
    if (
        status is not None
        and isinstance(status.get('requireLogin'), bool) and isinstance(status.get('authenticated'), bool)
        and isinstance(status.get('authMode'), str)
    ):
        return 'dashboard'
    return 'busy'


def resolve_node(root, need_major=MIN_NODE_MAJOR):
    sys_node = shutil.which('node')
    version = probe_node(sys_node) if sys_node else None
    if version and version[0] >= need_major:
        return {'path': sys_node, 'source': 'sistem', 'install': False, 'plat': None}
    if IS_WINDOWS:
        raise FirstRunError('Node.js %d+ tidak ditemukan. Pasang Node (setup-windows.bat menawarkan winget), buka terminal baru, lalu jalankan ulang.' % need_major)
    plat = platform_key()
    target = node_target(root, plat)
    install = not target.exists()
    if not install and not verify_node(target):
        raise FirstRunError('Direktori Node privat sudah ada tetapi tidak valid; periksa atau hapus sendiri: %s' % target)
    return {'path': str(target / 'bin' / 'node'), 'source': 'privat', 'install': install, 'plat': plat}


def confirm(assume_yes):
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        say('Mode noninteraktif: tambahkan --yes untuk menyetujui rencana di atas.')
        return False
    try:
        return input('Lanjutkan? [y/N] ').strip().lower() in ('y', 'ya', 'yes')
    except EOFError:
        return False


def build_parser():
    ap = connect.build_parser()
    ap.add_argument('--check', action='store_true', help='periksa saja; tanpa unduhan, tulisan, atau jaringan jarak jauh')
    ap.add_argument('--yes', action='store_true', help='setuju memasang runtime yang tercantum (bukan persetujuan akun)')
    return ap


def _router_report(args):
    url = router_api.normalize_router_url(args.router_url)
    host = urllib.parse.urlsplit(url).hostname
    local = host == 'localhost' or raw_oauth.is_loopback_literal(host)
    state = inspect_dashboard(url) if (local or not args.check) else None
    return url, state


def _plan(args, root):
    lines = ['Python: %s' % platform.python_version(), 'Mode: %s' % args.mode]
    if args.mode == 'direct':
        lines.append('Mode direct: tidak ada permintaan ke 9Router atau dashboard-nya')
    else:
        url, state = _router_report(args)
        if state == 'dashboard':
            lines.append('9Router: dashboard yang sudah berjalan di %s dipakai apa adanya (tidak dipasang, dimulai, atau dihentikan)' % url)
        elif state is None:
            lines.append('9Router: %s tidak diperiksa oleh --check (bukan loopback)' % url)
        elif state == 'absent':
            msg = ('9Router TIDAK berjalan di %s. Mulai 9Router milikmu sendiri, atau pakai --mode direct '
                   '(API mentah tanpa 9Router).' % url)
            if not args.check:
                raise FirstRunError(msg)
            lines.append(msg)
        else:
            msg = ('Alamat %s dipakai proses yang bukan dashboard 9Router. Hentikan proses itu sendiri, pilih --router-url lain, '
                   'atau pakai --mode direct.' % url)
            if not args.check:
                raise FirstRunError(msg)
            lines.append(msg)
    if args.opencode or args.t3code:
        client_plan = client_config.prepare(
            args, Path(os.path.expanduser(args.state_dir)), allow_prompt=False,
            require_router_key=args.check,
        )
        lines.append('OpenCode CLI: %s.%s.%s' % client_plan['version'])
        suffix = ' (check only; no client file changed)' if args.check else ''
        lines.append('OpenCode config: %s%s' % (client_plan['path'], suffix))
        if args.t3code:
            lines.append('T3 Code: enable OpenCode in Settings > Providers, then refresh provider status')
    if root.exists() or root.is_symlink():
        raw_oauth.ensure_private_dir(root)
    check_cache_path(root, root / 'node')
    node = resolve_node(root)
    if node['install']:
        lines.append('Node %s privat akan diunduh dari nodejs.org (SHA-256 dipin) ke %s' % (NODE_VERSION, root))
    else:
        lines.append('Node: memakai %s (%s)' % (node['source'], node['path']))
    return {'node': node, 'lines': lines, 'mutating': bool(node['install'])}


def _orchestrate(args, root, transport, node_sha256):
    root = Path(root)
    if Path(os.path.expanduser(args.state_dir)).resolve() == root.resolve():
        raise FirstRunError('--state-dir tidak boleh sama dengan direktori setup.')
    plan = _plan(args, root)
    console_ui.banner('mlai2api', 'Rencana setup', emit=say)
    for line in plan['lines']:
        console_ui.info(line, emit=say)
    if args.check:
        console_ui.success('Pemeriksaan selesai; tidak ada perubahan yang dilakukan.', emit=say)
        return 0
    if (plan['mutating'] or not sys.stdin.isatty()) and not confirm(args.yes):
        console_ui.info('Dibatalkan; tidak ada yang diubah.', emit=say)
        return 1
    node = plan['node']
    lock_fd = None
    try:
        if plan['mutating']:
            raw_oauth.ensure_private_dir(root)
            lock_fd = connect.acquire_lock(root)
            ensure_private_node(root, node['plat'], transport, node_sha256)
        return connect.run(args, node_bin=node['path'])
    finally:
        if lock_fd is not None:
            os.close(lock_fd)


def orchestrate(args, *, root=None, transport=None, node_sha256=None):
    root = Path(root) if root else Path(os.path.expanduser('~')) / SETUP_DIRNAME
    try:
        return _orchestrate(args, root, transport, node_sha256)
    except (connect.Terminate, KeyboardInterrupt):
        return 0
    except (FirstRunError, connect.ConnectError, OAuthError, RouterError, ConfigError) as exc:
        console_ui.error(exc, prefix='Galat:')
        return 1
    except OSError as exc:
        console_ui.error('kegagalan berkas atau jaringan (%s)' % (exc.strerror or type(exc).__name__), prefix='Galat:')
        return 1


def main(argv=None):
    args = build_parser().parse_args(argv)
    if hasattr(os, 'geteuid') and os.geteuid() == 0 and not args.check:
        print('Galat: jangan jalankan sebagai root; jalankan sebagai pengguna biasa.', file=sys.stderr)
        return 1
    connect.install_termination_handler()
    return orchestrate(args)


if __name__ == '__main__':
    sys.exit(main())
