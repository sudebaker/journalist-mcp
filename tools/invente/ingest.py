"""Localiza candidatas o admite una ficha oficial de INVENTE por código."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
import sqlite3
from time import monotonic

import requests

from common.release_archive import digest, initialize
from common.user_agent import new_user_agent
from .source import MAX_BYTES, VERSION, candidates, lookup, pack, parse, validate


def downloader(session):
    session.trust_env = False
    session.headers.update({"User-Agent": new_user_agent(), "Accept": "application/json"})

    def fetch(url):
        start = monotonic()
        with session.get(url, stream=True, timeout=(4, 8), allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}. Sin captura válida.")
            data = bytearray()
            for chunk in response.iter_content(8192):
                data.extend(chunk)
                if len(data) > MAX_BYTES or monotonic() - start > 20:
                    raise ValueError("Respuesta excesiva")
            return bytes(data)
    return fetch


def audit(db, code, status, sha):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (code, datetime.now(timezone.utc).isoformat(), status, sha, VERSION))


def admit(db, code, fetch, refresh=False):
    validate("code", code)
    initialize(db)
    db.execute("BEGIN IMMEDIATE")
    sha = ""
    try:
        prior = db.execute("""SELECT sha,parser,body,payload,checksum FROM checks
            LEFT JOIN originals USING(sha) LEFT JOIN editions USING(scope,sha,parser)
            WHERE scope=? AND status='accepted' ORDER BY seq DESC LIMIT 1""", (code,)).fetchone()
        if prior:
            if not prior[2] or digest(prior[2]) != prior[0] or not prior[3] or digest(prior[3].encode()) != prior[4]:
                raise ValueError("Archivo previo inconsistente")
            if not refresh and prior[1] == VERSION:
                db.commit()
                return "reused"
            if not refresh:
                raise ValueError("Versión anterior. Usar --refresh")
        body = pack(code, fetch)
        sha = digest(body)
        record = parse(code, body)
        if prior and any(json.loads(prior[3])[k] and not record[k] for k in ("nif", "dir3")):
            raise ValueError("Pérdida de identificador. Revisar la fuente")
        payload = json.dumps(record, sort_keys=True, ensure_ascii=False)
        db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (sha, body))
        db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?)",
                   (code, sha, VERSION, payload, digest(payload.encode())))
        audit(db, code, "accepted", sha)
        db.commit()
        return "accepted"
    except Exception:
        db.rollback()
        with db:
            audit(db, code, "failed", sha)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    find = sub.add_parser("find")
    find.add_argument("field", choices=("name", "nif", "dir3"))
    find.add_argument("value")
    add = sub.add_parser("admit")
    add.add_argument("archive")
    add.add_argument("code")
    add.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    with requests.Session() as session:
        fetch = downloader(session)
        if args.action == "find":
            url = lookup(args.field, args.value)
            print(json.dumps(dict(url=url, **candidates(fetch(url))), ensure_ascii=False))
        else:
            with closing(sqlite3.connect(args.archive, timeout=20)) as db:
                print(admit(db, args.code, fetch, args.refresh))


if __name__ == "__main__":
    main()
