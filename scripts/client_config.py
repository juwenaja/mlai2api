#!/usr/bin/env python3
"""Install the ML AI provider in a user's global OpenCode JSONC config."""

import getpass
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import raw_oauth


PROVIDER_ID = "mlai2api"
PROVIDER_NAME = "ML AI Code (managed by mlai2api)"
V1_PACKAGE = "@ai-sdk/openai-compatible"
V2_PACKAGE = "@opencode/ai/providers/openai-compatible"
MAX_CONFIG_SIZE = 2_000_000
VERSION_RE = re.compile(r"(?<!\d)(\d+)\.(\d+)\.(\d+)(?!\d)")


class ConfigError(Exception):
    pass


class _Node:
    def __init__(self, kind, value, start, end, *, entries=None, items=None, close=None):
        self.kind = kind
        self.value = value
        self.start = start
        self.end = end
        self.entries = entries or []
        self.items = items or []
        self.close = close


class _JsoncParser:
    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.decoder = json.JSONDecoder()

    def skip_trivia(self):
        text = self.text
        if self.pos == 0 and text.startswith("\ufeff"):
            self.pos = 1
        while self.pos < len(text):
            if text[self.pos].isspace():
                self.pos += 1
            elif text.startswith("//", self.pos):
                end = text.find("\n", self.pos + 2)
                self.pos = len(text) if end < 0 else end + 1
            elif text.startswith("/*", self.pos):
                end = text.find("*/", self.pos + 2)
                if end < 0:
                    raise ConfigError("OpenCode config contains an unfinished block comment")
                self.pos = end + 2
            else:
                return

    def parse(self):
        self.skip_trivia()
        node = self.parse_value()
        self.skip_trivia()
        if self.pos != len(self.text):
            raise ConfigError("OpenCode config has unexpected text after its JSONC value")
        return node

    def parse_value(self):
        self.skip_trivia()
        start = self.pos
        if start >= len(self.text):
            raise ConfigError("OpenCode config ended before a value was complete")
        char = self.text[start]
        if char == "{":
            return self.parse_object()
        if char == "[":
            return self.parse_array()
        try:
            value, end = self.decoder.raw_decode(self.text, start)
        except ValueError:
            raise ConfigError("OpenCode config is not valid JSONC")
        if isinstance(value, (dict, list)):
            raise ConfigError("OpenCode config contains an unsupported value")
        self.pos = end
        return _Node("scalar", value, start, end)

    def parse_object(self):
        start = self.pos
        self.pos += 1
        entries = []
        value = {}
        names = set()
        self.skip_trivia()
        if self.pos < len(self.text) and self.text[self.pos] == "}":
            close = self.pos
            self.pos += 1
            return _Node("object", value, start, self.pos, entries=entries, close=close)
        while self.pos < len(self.text):
            self.skip_trivia()
            key_start = self.pos
            if key_start >= len(self.text) or self.text[key_start] != '"':
                raise ConfigError("OpenCode config object has an unquoted property name")
            try:
                key, key_end = self.decoder.raw_decode(self.text, key_start)
            except ValueError:
                raise ConfigError("OpenCode config has an invalid property name")
            if not isinstance(key, str) or key in names:
                raise ConfigError("OpenCode config has a duplicate or invalid property name")
            names.add(key)
            self.pos = key_end
            self.skip_trivia()
            if self.pos >= len(self.text) or self.text[self.pos] != ":":
                raise ConfigError("OpenCode config property is missing a colon")
            self.pos += 1
            child = self.parse_value()
            entries.append({"key": key, "key_start": key_start, "key_end": key_end, "node": child})
            value[key] = child.value
            self.skip_trivia()
            if self.pos >= len(self.text):
                break
            if self.text[self.pos] == "}":
                close = self.pos
                self.pos += 1
                return _Node("object", value, start, self.pos, entries=entries, close=close)
            if self.text[self.pos] == ",":
                self.pos += 1
                self.skip_trivia()
                if self.pos < len(self.text) and self.text[self.pos] == "}":
                    close = self.pos
                    self.pos += 1
                    return _Node("object", value, start, self.pos, entries=entries, close=close)
                continue
            raise ConfigError("OpenCode config object properties need commas")
        raise ConfigError("OpenCode config object was not closed")

    def parse_array(self):
        start = self.pos
        self.pos += 1
        items = []
        value = []
        self.skip_trivia()
        if self.pos < len(self.text) and self.text[self.pos] == "]":
            close = self.pos
            self.pos += 1
            return _Node("array", value, start, self.pos, items=items, close=close)
        while self.pos < len(self.text):
            child = self.parse_value()
            items.append(child)
            value.append(child.value)
            self.skip_trivia()
            if self.pos >= len(self.text):
                break
            if self.text[self.pos] == "]":
                close = self.pos
                self.pos += 1
                return _Node("array", value, start, self.pos, items=items, close=close)
            if self.text[self.pos] == ",":
                self.pos += 1
                self.skip_trivia()
                if self.pos < len(self.text) and self.text[self.pos] == "]":
                    close = self.pos
                    self.pos += 1
                    return _Node("array", value, start, self.pos, items=items, close=close)
                continue
            raise ConfigError("OpenCode config array items need commas")
        raise ConfigError("OpenCode config array was not closed")


def _entry(node, key):
    if node.kind != "object":
        return None
    for entry in node.entries:
        if entry["key"] == key:
            return entry
    return None


def _line_indent(text, pos):
    line_start = text.rfind("\n", 0, pos) + 1
    prefix = text[line_start:pos]
    return len(prefix) if not prefix.strip() else None


def _object_indent(text, node):
    if node.entries:
        found = _line_indent(text, node.entries[0]["key_start"])
        if found is not None:
            return found
    line_start = text.rfind("\n", 0, node.start) + 1
    leading = text[line_start:node.start]
    indent = len(leading) - len(leading.lstrip())
    parent_indent = _line_indent(text, node.start)
    return (parent_indent if parent_indent is not None else indent) + 2


def _render_value(value, key_indent):
    raw = json.dumps(value, ensure_ascii=False, indent=2)
    return raw.replace("\n", "\n" + " " * key_indent)


def _render_member(key, value, indent):
    return " " * indent + json.dumps(key, ensure_ascii=False) + ": " + _render_value(value, indent)


def _insert_member(text, parent, key, value):
    if parent.kind != "object":
        raise ConfigError("OpenCode config section is not an object")
    if _entry(parent, key):
        raise ConfigError("refusing to insert a duplicate OpenCode config property")
    edits = []
    if parent.entries:
        last = parent.entries[-1]["node"]
        probe = _JsoncParser(text)
        probe.pos = last.end
        probe.skip_trivia()
        if probe.pos >= len(text) or text[probe.pos] != ",":
            edits.append((last.end, ","))

    member_indent = _object_indent(text, parent)
    rendered = _render_member(key, value, member_indent)
    line_start = text.rfind("\n", 0, parent.close) + 1
    closing_prefix = text[line_start:parent.close]
    if not closing_prefix.strip():
        edits.append((line_start, rendered + "\n"))
    else:
        separator = " " if parent.entries else ""
        edits.append((parent.close, separator + rendered + " "))
    for pos, content in sorted(edits, reverse=True):
        text = text[:pos] + content + text[pos:]
    return text


def _replace_node(text, node, value, key_start):
    indent = _line_indent(text, key_start)
    indent = 0 if indent is None else indent
    replacement = _render_value(value, indent)
    return text[:node.start] + replacement + text[node.end:]


def _parse_config(text):
    node = _JsoncParser(text).parse()
    if node.kind != "object":
        raise ConfigError("OpenCode config root must be a JSON object")
    return node


def _is_managed_provider(value, field):
    package_field = "npm" if field == "provider" else "package"
    package_value = V1_PACKAGE if field == "provider" else V2_PACKAGE
    return (
        isinstance(value, dict)
        and value.get("name") == PROVIDER_NAME
        and value.get(package_field) == package_value
    )


def _preflight_text(text, field):
    root = _parse_config(text)
    section = _entry(root, field)
    if not section:
        return
    if section["node"].kind != "object":
        raise ConfigError("OpenCode config field %s is not an object" % field)
    provider = _entry(section["node"], PROVIDER_ID)
    if provider and not _is_managed_provider(provider["node"].value, field):
        raise ConfigError(
            "OpenCode already uses provider ID %s; refusing to overwrite it. Rename that provider or choose a different ID."
            % PROVIDER_ID
        )


def _version_tuple(executable):
    env = os.environ.copy()
    for name in tuple(env):
        upper = name.upper()
        if upper in {"API_KEY", "NODE_TLS_REJECT_UNAUTHORIZED"} or upper.endswith(("_API_KEY", "_TOKEN", "_PASSWORD")):
            env.pop(name, None)
    try:
        command = [executable, "--version"]
        shell = os.name == "nt" and Path(executable).suffix.lower() in (".bat", ".cmd")
        result = subprocess.run(
            command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
            timeout=8, env=env, shell=shell,
        )
    except (OSError, subprocess.SubprocessError):
        raise ConfigError("could not read the installed OpenCode version")
    match = VERSION_RE.search((result.stdout or "") + " " + (result.stderr or ""))
    if result.returncode != 0 or not match:
        raise ConfigError("OpenCode did not return a supported version from --version")
    return tuple(int(part) for part in match.groups())


def _config_paths():
    configured_directory = os.environ.get("OPENCODE_CONFIG_DIR")
    if configured_directory:
        directory = Path(os.path.expandvars(os.path.expanduser(configured_directory)))
        if not directory.is_absolute():
            directory = Path.cwd() / directory
    else:
        config_root = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
        config_root = Path(config_root).expanduser()
        if not config_root.is_absolute():
            raise ConfigError("XDG_CONFIG_HOME must be an absolute path")
        directory = config_root / "opencode"
    # OpenCode loads these in order; JSONC is the final and highest-precedence file.
    return [directory / name for name in ("opencode.json", "opencode.jsonc")]


def _config_path(field):
    """Select the highest-precedence global file already read by OpenCode."""
    if os.environ.get("OPENCODE_CONFIG_CONTENT"):
        raise ConfigError(
            "OPENCODE_CONFIG_CONTENT is set; refusing to guess how its virtual config merges with the provider"
        )
    explicit = os.environ.get("OPENCODE_CONFIG")
    if explicit:
        path = Path(os.path.expandvars(os.path.expanduser(explicit)))
        if not path.is_absolute():
            path = Path.cwd() / path
        text, _exists, _mode = _read_config(path)
        _preflight_text(text, field)
        return path
    paths = _config_paths()
    existing = []
    managed = []
    for path in paths:
        if not path.exists() and not path.is_symlink() and not raw_oauth.is_reparse(path):
            continue
        text, _exists, _mode = _read_config(path)
        _preflight_text(text, field)
        root = _parse_config(text)
        section = _entry(root, field)
        provider = _entry(section["node"], PROVIDER_ID) if section and section["node"].kind == "object" else None
        existing.append(path)
        if provider:
            managed.append(path)
    if managed:
        return managed[-1]
    if existing:
        return existing[-1]
    return paths[-1]


def _read_config(path):
    if raw_oauth.is_reparse(path):
        raise ConfigError("refusing to replace a linked OpenCode config file")
    if not path.exists():
        return '{\n  "$schema": "https://opencode.ai/config.json"\n}\n', False, 0o600
    try:
        info = path.stat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CONFIG_SIZE:
            raise ConfigError("OpenCode config is not a regular file or exceeds the size limit")
        text = path.read_text(encoding="utf-8")
    except ConfigError:
        raise
    except (OSError, UnicodeError):
        raise ConfigError("could not read the OpenCode config file")
    return text, True, stat.S_IMODE(info.st_mode)


def _router_key(state, allow_prompt):
    path = Path(state) / "9router-client-api-key"
    if raw_oauth.is_reparse(path):
        raise ConfigError("refusing a linked 9Router client-key file")
    env_key = os.environ.get("NINEROUTER_API_KEY")
    if env_key:
        key = env_key
        persist = True
    elif path.exists():
        try:
            key = raw_oauth.read_private_text(path).strip()
        except (OSError, UnicodeError, raw_oauth.OAuthError):
            raise ConfigError("could not read the saved 9Router client-key file")
        persist = False
    elif allow_prompt and sys.stdin.isatty():
        key = getpass.getpass("9Router client API key (not the dashboard password): ").strip()
        persist = True
    else:
        raise ConfigError("router client setup needs a 9Router API key; run interactively or set NINEROUTER_API_KEY")
    if not key or len(key) > 8192 or "\n" in key or "\r" in key:
        raise ConfigError("9Router client API key is empty or malformed")
    return path, key, persist


def prepare(args, state, *, allow_prompt=None, require_router_key=True):
    """Validate local client prerequisites before authenticating or starting a bridge."""
    if not (getattr(args, "opencode", False) or getattr(args, "t3code", False)):
        return None
    executable = shutil.which("opencode")
    if not executable:
        raise ConfigError("OpenCode CLI was not found on PATH; install it first or add it to PATH")
    version = _version_tuple(executable)
    if version[0] not in (1, 2):
        raise ConfigError("only OpenCode 1.x and 2.x config formats are supported")
    minimum = (1, 14, 19) if version[0] == 1 else (2, 0, 18)
    if version < minimum:
        raise ConfigError("OpenCode integration needs version %d.%d.%d or newer" % minimum)
    field = "provider" if version[0] == 1 else "providers"
    path = _config_path(field)
    text, _exists, _mode = _read_config(path)
    _preflight_text(text, field)
    key_path = None
    key = None
    persist_key = False
    if args.mode == "router" and require_router_key:
        if allow_prompt is None:
            allow_prompt = not args.reuse_auth
        key_path, key, persist_key = _router_key(state, allow_prompt=allow_prompt)
    return {
        "version": version,
        "field": field,
        "path": path,
        "state": Path(state),
        "key_path": key_path,
        "key": key,
        "persist_key": persist_key,
        "t3code": bool(getattr(args, "t3code", False)),
    }


def _build_provider(plan, base_url, key_path, model_ids):
    key_ref = "{file:%s}" % Path(key_path).resolve().as_posix()
    models = {}
    for model_id in model_ids:
        if plan["field"] == "provider":
            models[model_id] = {"name": model_id}
        else:
            models[model_id] = {"name": model_id, "modelID": model_id}
    if plan["field"] == "provider":
        return {
            "name": PROVIDER_NAME,
            "npm": V1_PACKAGE,
            "options": {"baseURL": base_url, "apiKey": key_ref},
            "models": models,
        }
    return {
        "name": PROVIDER_NAME,
        "package": V2_PACKAGE,
        "settings": {"baseURL": base_url, "apiKey": key_ref},
        "models": models,
    }


def _backup(path, data, mode):
    suffix = ".mlai2api.bak"
    candidate = path.with_name(path.name + suffix)
    index = 1
    while True:
        try:
            fd = os.open(str(candidate), os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode or 0o600)
            break
        except FileExistsError:
            candidate = path.with_name(path.name + suffix + ".%d" % index)
            index += 1
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.chmod(str(candidate), mode or 0o600)
    except OSError:
        pass
    return candidate


def _atomic_write(path, text, mode):
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            out.write(text)
            out.flush()
            os.fsync(out.fileno())
        try:
            os.chmod(temporary, mode or 0o600)
        except OSError:
            pass
        os.replace(temporary, str(path))
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _merge_config(text, field, provider):
    root = _parse_config(text)
    section = _entry(root, field)
    if section is None:
        return _insert_member(text, root, field, {PROVIDER_ID: provider})
    section_node = section["node"]
    if section_node.kind != "object":
        raise ConfigError("OpenCode config field %s is not an object" % field)
    existing = _entry(section_node, PROVIDER_ID)
    if existing is None:
        return _insert_member(text, section_node, PROVIDER_ID, provider)
    if not _is_managed_provider(existing["node"].value, field):
        raise ConfigError("OpenCode provider ID %s is already owned by another configuration" % PROVIDER_ID)
    if existing["node"].value == provider:
        return text
    return _replace_node(text, existing["node"], provider, existing["key_start"])


def install(plan, *, mode, bridge_port, router_url, prefix, model_ids):
    """Write one managed provider entry; return (path, changed, model_names)."""
    path = _config_path(plan["field"])
    state = plan["state"]
    if not isinstance(model_ids, list) or not model_ids or not all(isinstance(m, str) and m for m in model_ids):
        raise ConfigError("bridge model list is empty or malformed")
    if mode == "router":
        base_url = router_url.rstrip("/") + "/v1"
        model_names = [prefix + "/" + model_id for model_id in model_ids]
        key_path = plan["key_path"]
    else:
        base_url = "http://127.0.0.1:%d/v1" % bridge_port
        model_names = list(model_ids)
        key_path = state / "bridge-api-key"
    provider = _build_provider(plan, base_url, key_path, model_names)
    text, existed, mode_bits = _read_config(path)
    _preflight_text(text, plan["field"])
    merged = _merge_config(text, plan["field"], provider)
    if mode == "router" and plan["persist_key"]:
        try:
            raw_oauth.write_private(key_path, plan["key"] + "\n", private_dir=True)
        except (OSError, raw_oauth.OAuthError):
            raise ConfigError("could not save the separate 9Router client API key")
    if merged == text:
        return path, False, model_names
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if existed:
            original = path.read_bytes()
            backup = _backup(path, original, mode_bits)
        else:
            backup = None
        _atomic_write(path, merged, mode_bits or 0o600)
    except ConfigError:
        raise
    except OSError:
        raise ConfigError("could not safely write the OpenCode config")
    return path, True, model_names
