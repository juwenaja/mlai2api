#!/usr/bin/env python3
"""
9router-inject.py - optional, explicit offline/manual SQLite registration for 9Router.

The normal flow is scripts/connect.py (dashboard API). Use this only with a database file
you name yourself and understand; stop 9Router first and back the file up. It never creates
a database, never touches other accounts, and refuses ambiguous situations without writing.

Usage:
  python3 9router-inject.py --db FILE --prefix ml --name "ML AI Code" \
    --base-url http://127.0.0.1:18021/v1 (--api-key KEY | --env-file FILE) \
    [--connection-id ID] [--email ADDR] [--default-model ID] [--strategy NAME] [--dry-run]

Rules:
  * the prefix must be unique; a matching node must already point at the same base URL and API type
  * if the node already has connections, --connection-id must name one of them exactly
  * existing JSON keys, email and active state are preserved; only the listed fields change
  * settings are only touched with --strategy
"""

import argparse
import datetime
import ipaddress
import json
import os
import re
import sqlite3
import sys
import urllib.parse
import uuid


class InjectError(Exception):
    pass


def read_api_key(env_file):
    with open(env_file, encoding="utf-8") as f:
        m = re.search(r"^API_KEY=(.+)$", f.read(), re.M)
    if not m:
        raise InjectError("API_KEY not found in the env file")
    return m.group(1).strip()


def parse_json(text, what):
    try:
        value = json.loads(text) if text else {}
    except (TypeError, ValueError):
        raise InjectError("unreadable JSON in %s" % what)
    if not isinstance(value, dict):
        raise InjectError("unexpected JSON shape in %s" % what)
    return value


def norm(url):
    return str(url or "").strip().rstrip("/")


def validate_base_url(value):
    raw = str(value or "").strip()
    if not raw or any(ch.isspace() for ch in raw):
        raise argparse.ArgumentTypeError("--base-url must be a URL without whitespace")
    try:
        parsed = urllib.parse.urlsplit(raw)
        parsed.port
    except ValueError:
        raise argparse.ArgumentTypeError("invalid --base-url")
    host = parsed.hostname
    if parsed.scheme not in ("http", "https") or not host:
        raise argparse.ArgumentTypeError("--base-url must use HTTP(S) and include a host")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise argparse.ArgumentTypeError("--base-url must not include credentials, query or fragment")
    path = parsed.path.rstrip("/")
    if path != "/v1" and not path.endswith("/v1"):
        raise argparse.ArgumentTypeError("--base-url path must end with /v1")
    if parsed.scheme == "http":
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise argparse.ArgumentTypeError("plain HTTP --base-url needs a numeric loopback/private host")
        if not (address.is_loopback or address.is_private):
            raise argparse.ArgumentTypeError("public plain HTTP --base-url is refused; use HTTPS")
    return raw.rstrip("/")


def open_db(path):
    if not os.path.isfile(path):
        raise InjectError("database file does not exist (it is never created)")
    uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=rw"
    db = sqlite3.connect(uri, uri=True, isolation_level=None, timeout=10)
    return db


def apply(db, args, api_key, now):
    cur = db.cursor()
    cur.execute("BEGIN IMMEDIATE")
    log = []

    matches = []
    for rid, rtype, rdata in cur.execute("SELECT id,type,data FROM providerNodes"):
        data = parse_json(rdata, "node " + str(rid))
        if data.get("prefix") == args.prefix:
            matches.append((rid, rtype, data))
    if len(matches) > 1:
        raise InjectError("prefix is used by more than one node")

    if matches:
        node_id, node_type, node_data = matches[0]
        if (
            node_type != "openai-compatible"
            or node_data.get("apiType", "chat") != "chat"
            or norm(node_data.get("baseUrl")) != norm(args.base_url)
        ):
            raise InjectError("prefix belongs to a node with a different type or base URL")
        node_data.update({"prefix": args.prefix, "apiType": "chat", "baseUrl": norm(args.base_url)})
        cur.execute(
            "UPDATE providerNodes SET name=?,data=?,updatedAt=? WHERE id=?",
            (args.name, json.dumps(node_data), now, node_id),
        )
        log.append("node updated")
    else:
        node_id = "openai-compatible-chat-" + str(uuid.uuid4())
        node_data = {"prefix": args.prefix, "apiType": "chat", "baseUrl": norm(args.base_url)}
        cur.execute(
            "INSERT INTO providerNodes (id,type,name,data,createdAt,updatedAt) VALUES (?,?,?,?,?,?)",
            (node_id, "openai-compatible", args.name, json.dumps(node_data), now, now),
        )
        log.append("node inserted")

    rows = cur.execute(
        "SELECT id,name,email,isActive,data FROM providerConnections WHERE provider=?", (node_id,)
    ).fetchall()
    specific = {
        "prefix": args.prefix, "apiType": "chat", "baseUrl": norm(args.base_url), "nodeName": args.name,
    }
    if rows:
        if not args.connection_id:
            raise InjectError("node already has connections; pass --connection-id to choose one exactly")
        target = [r for r in rows if r[0] == args.connection_id]
        if not target:
            raise InjectError("--connection-id does not match a connection of this node")
        rid, name, email, _active, rdata = target[0]
        data = parse_json(rdata, "connection " + str(rid))
        data["apiKey"] = api_key
        if args.default_model:
            data["defaultModel"] = args.default_model
        psd = data.get("providerSpecificData")
        psd = psd if isinstance(psd, dict) else {}
        psd.update(specific)
        data["providerSpecificData"] = psd
        cur.execute(
            "UPDATE providerConnections SET name=?,email=?,data=?,updatedAt=? WHERE id=?",
            (name, args.email if args.email is not None else email, json.dumps(data), now, rid),
        )
        log.append("connection updated")
    else:
        if args.connection_id:
            raise InjectError("--connection-id given but the node has no connections")
        data = {
            "apiKey": api_key,
            "testStatus": "unknown",
            "providerSpecificData": dict(specific, connectionProxyEnabled=False, connectionProxyUrl="", connectionNoProxy=""),
        }
        if args.default_model:
            data["defaultModel"] = args.default_model
        email = args.email or ""
        cur.execute(
            "INSERT INTO providerConnections (id,provider,authType,name,email,priority,isActive,data,createdAt,updatedAt) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (str(uuid.uuid4()), node_id, "apikey", args.name, email, 1, 1, json.dumps(data), now, now),
        )
        log.append("connection inserted")

    if args.strategy:
        row = cur.execute("SELECT data FROM settings WHERE id=1").fetchone()
        if not row:
            raise InjectError("settings row not found; refusing to guess")
        settings = parse_json(row[0], "settings")
        strategies = settings.get("providerStrategies", {})
        if not isinstance(strategies, dict):
            raise InjectError("settings.providerStrategies has an unexpected shape")
        current = strategies.get(node_id, {})
        if not isinstance(current, dict):
            raise InjectError("existing strategy entry for this node has an unexpected shape")
        entry = dict(current)
        entry["fallbackStrategy"] = args.strategy
        entry.setdefault("stickyRoundRobinLimit", 1)
        strategies[node_id] = entry
        settings["providerStrategies"] = strategies
        cur.execute("UPDATE settings SET data=? WHERE id=1", (json.dumps(settings),))
        log.append("strategy set")
    return log


def main(argv=None):
    ap = argparse.ArgumentParser(description="Optional offline SQLite registration for 9Router")
    ap.add_argument("--db", required=True)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--base-url", required=True, type=validate_base_url)
    ap.add_argument("--env-file", help="read API_KEY from this env file")
    ap.add_argument("--api-key", help="bridge API key (overrides --env-file)")
    ap.add_argument("--connection-id", help="exact existing connection to update")
    ap.add_argument("--email", default=None)
    ap.add_argument("--default-model", default=None)
    ap.add_argument("--strategy", default=None)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    db = None
    try:
        api_key = args.api_key or (read_api_key(args.env_file) if args.env_file else None)
        if not api_key:
            raise InjectError("need --api-key or --env-file")
        if api_key.startswith("mlaid_"):
            raise InjectError("that is an upstream device token, not the bridge API key")
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
        db = open_db(args.db)
        try:
            log = apply(db, args, api_key, now)
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        if args.dry_run:
            db.execute("ROLLBACK")
            log.append("dry run: rolled back")
        else:
            db.execute("COMMIT")
            log.append("committed")
        print("; ".join(log))
        return 0
    except (InjectError, OSError, sqlite3.Error) as exc:
        print("Error: %s" % (exc if isinstance(exc, InjectError) else type(exc).__name__), file=sys.stderr)
        return 1
    finally:
        if db is not None:
            db.close()


if __name__ == "__main__":
    sys.exit(main())
