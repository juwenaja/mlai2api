#!/usr/bin/env python3
"""Minimal 9Router dashboard API client and registration planner (stdlib only)."""

import getpass
import http.cookiejar
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

import raw_oauth
from raw_oauth import is_loopback_literal

MARKER_PREFIX = "mlai2api:"
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
MAX_RESPONSE = 5_000_000


class RouterError(Exception):
    pass


def normalize_router_url(url):
    try:
        p = urllib.parse.urlsplit(str(url).strip())
        port = p.port
    except ValueError:
        raise RouterError("invalid router URL")
    host = p.hostname
    if p.scheme not in ("http", "https") or not host:
        raise RouterError("router URL must be http(s) with a host")
    if p.username is not None or p.password is not None or p.query or p.fragment or p.path not in ("", "/"):
        raise RouterError("router URL must be an origin only")
    if p.scheme == "http" and not (host == "localhost" or is_loopback_literal(host)):
        raise RouterError("plain HTTP is only allowed for loopback; use HTTPS")
    shown = "[%s]" % host if ":" in host else host
    default = 443 if p.scheme == "https" else 80
    return "%s://%s%s" % (p.scheme, shown, "" if port in (None, default) else ":%d" % port)


def normalize_base_url(url):
    return str(url).strip().rstrip("/")


def check_id(value, what="id"):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise RouterError("unexpected %s from router" % what)
    return value


class RouterClient:
    def __init__(self, base_url, password=None, allow_prompt=False):
        self.origin = normalize_router_url(base_url)
        self.password = password
        self.allow_prompt = allow_prompt
        self.jar = http.cookiejar.CookieJar()
        self.opener = raw_oauth.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self._login_attempted = False

    def _raw(self, method, path, body=None):
        if not path.startswith("/api/") or "//" in path or "?" in path or "#" in path or ".." in path:
            raise RouterError("refusing unexpected router path")
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if method != "GET":
            headers["Origin"] = self.origin
        req = urllib.request.Request(self.origin + path, data=data, headers=headers, method=method)
        redirect = None
        try:
            with self.opener.open(req, timeout=20) as r:
                status, raw, ctype = r.status, r.read(MAX_RESPONSE), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            status, ctype = e.code, e.headers.get("Content-Type", "")
            if 300 <= status < 400:
                redirect = e.headers.get("Location", "")
            try:
                raw = e.read(MAX_RESPONSE)
            except OSError:
                raw = b""
        except (urllib.error.URLError, OSError, ValueError):
            raise RouterError("could not reach the 9Router dashboard API")
        return status, raw, ctype, redirect

    def _login_redirect(self, location):
        try:
            target = urllib.parse.urlsplit(urllib.parse.urljoin(self.origin + "/", location))
        except ValueError:
            return False
        return (target.scheme + "://" + target.netloc) == self.origin and "login" in target.path.lower()

    def login(self):
        if self._login_attempted:
            raise RouterError("dashboard denied access")
        self._login_attempted = True
        password = self.password or os.environ.get("NINEROUTER_PASSWORD")
        if not password and self.allow_prompt and sys.stdin.isatty():
            password = getpass.getpass("9Router dashboard password: ")
        if not password:
            raise RouterError("dashboard requires login; set NINEROUTER_PASSWORD or run interactively")
        status, raw, ctype, redirect = self._raw("POST", "/api/auth/login", {"password": password})
        if redirect is not None or not 200 <= status < 300:
            raise RouterError("dashboard login was rejected")
        j = self._parse(status, raw, ctype, None)
        if j.get("success") is not True or not len(self.jar):
            raise RouterError("dashboard login was rejected")

    def _parse(self, status, raw, ctype, redirect):
        if redirect is not None:
            raise RouterError("unexpected redirect from router")
        if "json" not in ctype.lower():
            raise RouterError("unexpected non-JSON response from router (HTTP %d)" % status)
        try:
            j = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise RouterError("unreadable JSON from router")
        if not isinstance(j, dict):
            raise RouterError("unsupported response shape from router")
        return j

    def api(self, method, path, body=None):
        status, raw, ctype, redirect = self._raw(method, path, body)
        if status == 401 or (redirect is not None and self._login_redirect(redirect)):
            self.login()
            status, raw, ctype, redirect = self._raw(method, path, body)
        if status in (401, 403):
            raise RouterError("dashboard denied access")
        if not 200 <= status < 300 and redirect is None:
            raise RouterError("router returned HTTP %d for %s %s" % (status, method, path))
        return self._parse(status, raw, ctype, redirect)

    def _list(self, path, key):
        items = self.api("GET", path).get(key)
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise RouterError("unsupported %s list shape" % key)
        return items

    def snapshot(self):
        return {
            "nodes": self._list("/api/provider-nodes", "nodes"),
            "connections": self._list("/api/providers", "connections"),
            "models": self._list("/api/models/custom", "models"),
        }


def plan(snapshot, prefix, advertise):
    """Validate topology without writing; returns {'node': dict|None, 'connection': dict|None}."""
    marker = MARKER_PREFIX + prefix
    matches = [n for n in snapshot["nodes"] if n.get("prefix") == prefix]
    marker_conns = [c for c in snapshot["connections"] if c.get("name") == marker]
    if len(matches) > 1:
        raise RouterError("prefix is used by more than one provider node; choose another --prefix")
    if not matches:
        if marker_conns:
            raise RouterError("connector connection exists without its node; resolve in the dashboard")
        return {"node": None, "connection": None}
    node = matches[0]
    check_id(node.get("id"), "node id")
    if (
        node.get("type") != "openai-compatible"
        or node.get("apiType") != "chat"
        or normalize_base_url(node.get("baseUrl") or "") != normalize_base_url(advertise)
    ):
        raise RouterError("prefix belongs to a different provider node; choose another --prefix or bridge URL")
    owned = [c for c in snapshot["connections"] if c.get("provider") == node["id"]]
    mine = [c for c in owned if c.get("name") == marker]
    if len(marker_conns) != len(mine):
        raise RouterError("connector connection is attached to a different node")
    if len(mine) > 1:
        raise RouterError("duplicate connector connections found")
    if owned and not mine:
        raise RouterError("node has other connections; refusing ambiguous topology")
    if mine:
        conn = mine[0]
        check_id(conn.get("id"), "connection id")
        if conn.get("authType") != "apikey" or conn.get("isActive") not in (True, 1):
            raise RouterError("connector connection is disabled or not an API-key connection")
        return {"node": node, "connection": conn}
    return {"node": node, "connection": None}


def _active(conn):
    return conn.get("isActive") in (True, 1)


def _check_connection(conn, provider, marker, expected_id=None):
    if (
        not isinstance(conn, dict)
        or conn.get("provider") != provider
        or conn.get("name") != marker
        or conn.get("authType") != "apikey"
        or not _active(conn)
    ):
        raise RouterError("unexpected connection acknowledgement from router")
    check_id(conn.get("id"), "connection id")
    if expected_id is not None and conn["id"] != expected_id:
        raise RouterError("unexpected connection acknowledgement from router")


def apply(client, prefix, name, advertise, key, model_ids):
    if not model_ids:
        raise RouterError("bridge advertised no models")
    snap = client.snapshot()
    chosen = plan(snap, prefix, advertise)
    marker = MARKER_PREFIX + prefix
    node = chosen["node"]
    if node is None:
        node = client.api("POST", "/api/provider-nodes", {
            "name": name, "prefix": prefix, "apiType": "chat", "type": "openai-compatible", "baseUrl": advertise,
        }).get("node")
        if (
            not isinstance(node, dict)
            or node.get("prefix") != prefix
            or node.get("type") != "openai-compatible"
            or node.get("apiType") != "chat"
            or str(node.get("baseUrl") or "").strip() != advertise
        ):
            raise RouterError("unexpected node acknowledgement from router")
        check_id(node.get("id"), "node id")
    conn = chosen["connection"]
    if conn is None:
        created = client.api("POST", "/api/providers", {
            "provider": node["id"], "apiKey": key, "name": marker, "defaultModel": model_ids[0],
        }).get("connection")
        _check_connection(created, node["id"], marker)
    elif conn.get("apiKey") != key:
        conn_id = check_id(conn["id"], "connection id")
        updated = client.api("PUT", "/api/providers/" + urllib.parse.quote(conn_id, safe=""), {"apiKey": key}).get("connection")
        _check_connection(updated, node["id"], marker, conn_id)
    existing = {
        (m.get("providerAlias"), m.get("id"))
        for m in snap["models"]
        if (m.get("kind") or m.get("type") or "llm") == "llm"
    }
    for model_id in model_ids:
        if (node["id"], model_id) in existing:
            continue
        resp = client.api("POST", "/api/models/custom", {
            "providerAlias": node["id"], "id": model_id, "type": "llm", "name": model_id,
        })
        if resp.get("success") is not True:
            raise RouterError("model registration was not acknowledged")
    return node
