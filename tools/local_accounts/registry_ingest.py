"""Private archive of paired, independently hashed BDGEL reports."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

import requests

from common.release_archive import digest, initialize
from common.user_agent import new_user_agent
from .bdgel import MAX_BYTES, REPORTS, ROOT, VERSION, identity, parse, province, reference


def download(meta):
    with requests.Session() as session:
        session.trust_env = False
        session.headers.update({"User-Agent": new_user_agent()})
        with session.get(ROOT + "Home/AccesoAnonimoBDGEL", timeout=(4, 10), allow_redirects=False) as start:
            if start.status_code not in (302, 303) or start.headers.get("Location") not in (
                    "/sgcief/InventarioBDGEL/Provincia", ROOT + "Provincia"):
                raise ValueError("Revisar acceso público")
        originals = {}
        for part in REPORTS:
            ref = reference(meta, part)
            with session.post(ref["url"], data=ref["form"], stream=True,
                              timeout=(4, 15), allow_redirects=False) as r:
                if r.status_code != 200:
                    raise ValueError("Informe no disponible")
                originals[part] = r.raw.read(MAX_BYTES + 1, decode_content=True)
                if len(originals[part]) > MAX_BYTES:
                    raise ValueError("Respuesta excesiva")
        return originals


def audit(db, meta, status):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (meta["code"], datetime.now(timezone.utc).isoformat(), status, identity(meta), VERSION))


def admit(db, meta, acquire, refresh=False):
    key = (meta["code"], identity(meta), VERSION)
    initialize(db)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT payload,checksum FROM editions WHERE scope=? AND sha=? AND parser=?",
                               key).fetchone()
            if prior:
                if digest(prior[0].encode()) != prior[1]:
                    raise ValueError("Extracción dañada")
                for part in REPORTS:
                    sha = meta[part][1]
                    row = db.execute("SELECT body FROM originals WHERE sha=?", (sha,)).fetchone()
                    if not row or digest(row[0]) != sha:
                        raise ValueError("Original dañado")
                if not refresh:
                    return "reused"
            originals = acquire(meta)
            records = parse(meta, originals)
            payload = json.dumps(records, sort_keys=True, ensure_ascii=False)
            for part in REPORTS:
                db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (meta[part][1], originals[part]))
            db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?)", (*key, payload, digest(payload.encode())))
            audit(db, meta, "accepted")
            return "accepted"
    except Exception:
        with db:
            audit(db, meta, "failed")
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("province")
    parser.add_argument("--files", type=Path, nargs=2, metavar=("INVENTARIO", "EMPRESAS"))
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    meta = province(args.province)
    os.umask(0o077)

    def acquire(meta):
        if not args.files:
            return download(meta)
        originals = {}
        for part, path in zip(REPORTS, args.files):
            with path.open("rb") as f:
                originals[part] = f.read(MAX_BYTES + 1)
        return originals

    with closing(sqlite3.connect(args.archive)) as db:
        print(admit(db, meta, acquire, args.refresh))


if __name__ == "__main__":
    main()
