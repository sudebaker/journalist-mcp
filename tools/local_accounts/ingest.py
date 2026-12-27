"""Admit a reviewed Hacienda ZIP from disk without network requests."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3

from common.release_archive import digest, initialize
from .source import read_zip, release, VERSION


def admit(db, year, path):
    meta = release(year)
    sha = meta["sha256"]
    initialize(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("""SELECT checksum,payload,body FROM editions LEFT JOIN originals USING(sha)
            WHERE scope=? AND sha=? AND parser=?""", (year, sha, VERSION)).fetchone()
        if prior:
            if not prior[2] or digest(prior[2]) != sha or digest(prior[1].encode()) != prior[0]:
                raise ValueError("Archivo previo inconsistente")
            return "reused"
        body, records = read_zip(path, meta)
        if len(records) != meta["principals"] or sum(len(r["chapters"]) for r in records.values()) != meta["chapters"]:
            raise ValueError("Cobertura distinta de la revisión")
        payload = json.dumps(records, sort_keys=True, ensure_ascii=False)
        db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (sha, body))
        db.execute("INSERT INTO editions VALUES(?,?,?,?,?)", (year, sha, VERSION, payload, digest(payload.encode())))
        db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
                   (year, datetime.now(timezone.utc).isoformat(), "accepted", sha, VERSION))
        return f"accepted {len(records)}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("year")
    parser.add_argument("zip", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    with closing(sqlite3.connect(args.archive)) as db:
        print(admit(db, args.year, args.zip))
