"""Small immutable releases. Only the operator can create or change the archive."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3

import yaml

from .extract import VERSION, require

MAX_BYTES = 2_000_000


def releases():
    return yaml.safe_load(Path(__file__).with_name("releases.yaml").read_text(encoding="utf-8"))


def key(row):
    return json.dumps([row["source"], row["territory"], row["period"]], ensure_ascii=False)


def digest(blob):
    return sha256(blob).hexdigest()


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS originals (sha TEXT PRIMARY KEY, body BLOB NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS editions (
        scope TEXT, sha TEXT, parser TEXT, payload TEXT NOT NULL, checksum TEXT NOT NULL,
        PRIMARY KEY(scope,sha,parser))""")
    db.execute("""CREATE TABLE IF NOT EXISTS checks (
        seq INTEGER PRIMARY KEY, scope TEXT, checked TEXT, status TEXT, sha TEXT, parser TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS last_check ON checks(scope,seq)")


def log(db, row, status):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (key(row), datetime.now(timezone.utc).isoformat(), status, row["sha256"], VERSION))


def load(db, row):
    record = db.execute("""SELECT payload,checksum,body FROM editions JOIN originals USING(sha)
        WHERE scope=? AND sha=? AND parser=?""", (key(row), row["sha256"], VERSION)).fetchone()
    if not record:
        return None
    payload, checksum, body = record
    require(digest(body) == row["sha256"] and digest(payload.encode()) == checksum, "Archivo inconsistente")
    return json.loads(payload)


def admit(db, row, acquire, refresh=False):
    from .extract import extract
    initialize(db)
    try:
        db.execute("BEGIN IMMEDIATE")
        current = load(db, row)
        if current and not refresh:
            db.commit()
            return "reused"
        cached = db.execute("SELECT body FROM originals WHERE sha=?", (row["sha256"],)).fetchone()
        data = cached[0] if cached and not refresh else acquire()
        require(len(data) <= MAX_BYTES and digest(data) == row["sha256"], "Original pendiente de revisión")
        if not current:
            payload = json.dumps({**extract(data, row), "release": row,
                                  "accepted_at": datetime.now(timezone.utc).isoformat()}, sort_keys=True)
            db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (row["sha256"], data))
            db.execute("INSERT INTO editions VALUES(?,?,?,?,?)",
                       (key(row), row["sha256"], VERSION, payload, digest(payload.encode())))
        status = "refreshed" if refresh else ("replayed" if cached else "accepted")
        log(db, row, status)
        db.commit()
        return status
    except Exception:
        db.rollback()
        log(db, row, "failed")
        db.commit()
        raise
