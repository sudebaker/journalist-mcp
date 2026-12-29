"""One reviewed institutional registration per invocation. Never fetch linked files."""
import argparse
from datetime import datetime, timezone
import json
import os
import sqlite3

from common.release_archive import digest, initialize
from .source import MAX_BYTES, VERSION, parse, replay, reconcile


def download(number):
    from common.source_read import deadline, read
    return read(replay(number), deadline(20), MAX_BYTES, timeout=8)


def admit(db, number, refresh=False, fetch=download):
    replay(number)
    initialize(db)
    db.execute("""CREATE TABLE IF NOT EXISTS agreements(
        number TEXT PRIMARY KEY, signed TEXT, section TEXT, sha TEXT, parser TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS signed_agreements ON agreements(signed,number)")
    db.execute("BEGIN IMMEDIATE")
    sha = ""
    try:
        prior = db.execute("""SELECT a.sha,a.parser,o.body,e.payload,e.checksum FROM agreements a
            LEFT JOIN originals o ON o.sha=a.sha LEFT JOIN editions e ON e.scope=a.number AND e.sha=a.sha
            AND e.parser=a.parser WHERE number=?""", (number,)).fetchone()
        if prior and (not prior[2] or not prior[3] or digest(prior[2]) != prior[0]
                      or digest(prior[3].encode()) != prior[4]):
            raise ValueError("Archivo previo inconsistente")
        if prior and prior[1] == VERSION and not refresh:
            db.commit()
            return "reused"
        body = prior[2] if prior and not refresh else fetch(number)
        if len(body) > MAX_BYTES:
            raise ValueError("Respuesta demasiado grande")
        sha = digest(body)
        record = parse(body, number)
        payload = json.dumps(record, sort_keys=True, ensure_ascii=False)
        rekeyed = False
        if prior and refresh:
            previous = json.loads(prior[3])
            new_time = datetime.fromisoformat(record["source_updated"])
            old_time = datetime.fromisoformat(previous["source_updated"])
            if new_time < old_time:
                raise ValueError("Revisión anterior o cambio de identidad")
            rekeyed = reconcile(previous, record, prior[2], body)
            if prior[1] == VERSION and record != previous:
                if new_time == old_time or record["version"] == previous["version"]:
                    raise ValueError("Revisión contradictoria")
                if any(v is not None and record.get(k) is None for k, v in previous.items()):
                    raise ValueError("Pérdida de campos, revisar la corrección")
                if previous["documents"].keys() - record["documents"].keys():
                    raise ValueError("Documento retirado, requiere revisión")
                for k, v in previous["planned_eur"]["components"].items():
                    if v is not None and record["planned_eur"]["components"][k] is None:
                        raise ValueError("Desglose incompleto")
        db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (sha, body))
        db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?)",
                   (number, sha, VERSION, payload, digest(payload.encode())))
        db.execute("INSERT OR REPLACE INTO agreements VALUES(?,?,?,?,?)",
                   (number, record["signed"], record["section"], sha, VERSION))
        status = "refreshed" if refresh else ("replayed" if prior else "accepted")
        if rekeyed:
            status = "reconciled"
        audit(db, number, status, sha)
        db.commit()
    except Exception:
        db.rollback()
        with db:
            audit(db, number, "failed", sha)
        raise
    return status


def audit(db, number, status, sha):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (number, datetime.now(timezone.utc).isoformat(), status, sha, VERSION))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("number")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    db = sqlite3.connect(args.archive, timeout=20)
    try:
        print(admit(db, args.number, args.refresh))
    finally:
        db.close()


if __name__ == "__main__":
    main()
