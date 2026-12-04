#!/usr/bin/env python3
"""Export only reviewed source files, without local Git or filesystem metadata."""
import argparse
import io
from pathlib import Path
import re
import stat
import sys
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_FILES = (
    '.gitignore', 'LICENSE', 'README.md', 'README.id.md', 'docs/oauth-flow.md', 'docs/oauth-flow.id.md',
    'docs/protocol.md', 'docs/protocol.id.md',
    'docs/publishing.md', 'docs/troubleshooting.md', 'docs/ubuntu-service.md',
    'docs/publishing.id.md', 'docs/troubleshooting.id.md', 'docs/ubuntu-service.id.md',
    'docs/clients.md', 'docs/clients.id.md', 'docs/windows.md', 'docs/windows.id.md',
    'docs/security.md', 'docs/security.id.md',
    'examples/opencode-v1.json', 'examples/opencode-v2.json',
    'references/catalog.json', 'systemd/env.example', 'systemd/mlai-gateway-bridge.service',
    'scripts/export-public.py',
    'scripts/9router-inject.py', 'scripts/client_config.py', 'scripts/connect.py', 'scripts/console_ui.py', 'scripts/mlai-bridge.mjs',
    'scripts/mlai-login.mjs', 'scripts/mlai-login.py', 'scripts/mlai-whoami.mjs',
    'scripts/raw_oauth.py', 'scripts/router_api.py', 'scripts/switch-account.sh',
    'setup.sh', 'setup-windows.bat', 'scripts/first_run.py', 'tests/test_first_run.py',
    'tests/support.py', 'tests/test_bridge.py', 'tests/test_cli_smoke.py',
    'tests/test_connect_e2e.py', 'tests/test_inject.py', 'tests/test_raw_oauth.py',
    'tests/test_router_api.py',
)
EMAIL = re.compile(r'(?<![\w.%+-])[\w.%+-]+@(?:[\w-]+\.)+[A-Za-z]{2,}\b', re.ASCII)
HOME_PATH = re.compile(r'(?:/(?:home|Users)/|[A-Za-z]:[\\/]Users[\\/])[A-Za-z0-9_.-]+', re.I)
TOKEN = re.compile(r"mlaid_[A-Za-z0-9._~+/=-]+|eyJ[A-Za-z0-9_-]{7,}\.[A-Za-z0-9_-]{7,}\.[A-Za-z0-9_-]{7,}")
TOKEN_PLACEHOLDERS = frozenset({"mlaid_unknown"})
PRIVATE_KEY = re.compile(r'-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----')


def inspect_text(name, text, deny):
    for index, line in enumerate(text.splitlines(), 1):
        domains = [m.group().rsplit('@', 1)[-1].lower() for m in EMAIL.finditer(line)]
        real_email = any(d not in {'example.com', 'example.net', 'example.org'} and not d.endswith(('.invalid', '.example', '.test')) for d in domains)
        device_token = any(match.group(0) not in TOKEN_PLACEHOLDERS for match in TOKEN.finditer(line))
        if real_email or HOME_PATH.search(line) or device_token or PRIVATE_KEY.search(line) or any(term in line.casefold() for term in deny):
            raise ValueError('Private-data check: %s:%s (value withheld)' % (name, index))


def export(out, deny=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as archive:
        for name in sorted(PUBLIC_FILES):
            path = ROOT / name
            if not path.is_file() or path.resolve() != path:
                raise ValueError('Missing, non-regular or linked source: ' + name)
            data = path.read_bytes()
            inspect_text(name, data.decode('utf-8'), deny)
            entry = zipfile.ZipInfo('mlai2api/' + name, (1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | (0o755 if data.startswith(b'#!') else 0o644)) << 16
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('xb') as dest:
        dest.write(buf.getvalue())


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--out', type=Path, default=ROOT / 'dist' / 'mlai2api-public.zip')
    ap.add_argument('--deny-file', type=Path, help='Private text outside checkout, one additional literal to block per line')
    args = ap.parse_args()
    try:
        deny = [v.strip().casefold() for v in args.deny_file.read_text(encoding='utf-8').splitlines() if v.strip()] if args.deny_file else []
        export(args.out, deny)
    except (OSError, ValueError) as exc:
        print('Export refused:', exc, file=sys.stderr)
        return 1
    print('Source-only ZIP:', args.out.name)
    return 0


if __name__ == '__main__':
    sys.exit(main())
