"""One TCu report per command. Refreshes are explicit and atomic."""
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
from .source import BOE, CATALOG, LIMITS, VERSION, card, check, inspect_pdf, resolution, validate


def downloader(session):
    session.trust_env = False
    session.headers.update({"User-Agent": new_user_agent()})

    def fetch(part, url, form=None):
        start = monotonic()
        with session.request("POST" if form else "GET", url, data=form, allow_redirects=False,
                             timeout=(4, 15), stream=True) as response:
            check(response.status_code == 200, f"HTTP {response.status_code}")
            body = bytearray()
            for chunk in response.iter_content(16384):
                body.extend(chunk)
                check(len(body) <= LIMITS[part] and monotonic() - start <= 60, "Límite de adquisición")
            return bytes(body)
    return fetch


def audit(db, number, status, sha):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (number, datetime.now(timezone.utc).isoformat(), status, sha, VERSION))


def admit(db, number, fetch, refresh=False, reader=inspect_pdf, *, expected_report=None, reviewed_publication=None):
    validate(number)
    initialize(db)
    sha = ""
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("""SELECT payload,checksum,sha,parser FROM checks LEFT JOIN editions
                USING(scope,sha,parser) WHERE scope=? AND status='accepted' ORDER BY seq DESC LIMIT 1""",
                               (number,)).fetchone()
            if prior:
                check(prior[0] and digest(prior[0].encode()) == prior[1], "Extracción dañada")
                old = json.loads(prior[0])
                if expected_report:
                    check((old["report_url"], old["hashes"]["report"]) == expected_report, "edition_conflict")
                archived = {}
                for part, key in old["hashes"].items():
                    row = db.execute("SELECT body FROM originals WHERE sha=?", (key,)).fetchone()
                    check(row and digest(row[0]) == key, "Original dañado")
                    archived[part] = row[0]
                if not refresh and prior[3] == "tcu-1":
                    def fetch(part, *_):
                        return archived[part]
                if not refresh and prior[3] == VERSION:
                    return "reused"
            bodies = {"card": fetch("card", CATALOG, {"numeroElemento": number})}
            record = card(bodies["card"], number)
            if prior:
                check(old["title"] == record["title"] and (not old["cve"] or old["cve"] == record["cve"])
                      and all(not v or record["dates"][k] == v for k, v in old["dates"].items()),
                      "Cambio de identidad, fechas o retirada. Revisar")
            if record["cve"]:
                bodies["resolution"] = fetch("resolution", BOE + "xml.php?id=" + record["cve"])
                record["resolution"] = resolution(bodies["resolution"], record, reviewed_publication)
                if prior and old["cve"]:
                    previous = old["resolution"]
                    new = record["resolution"]
                    check(len(new["paragraphs"]) >= len(previous["paragraphs"]),
                          "Reducción de párrafos. Revisar la resolución")
                    check(new == previous or (new["updated"] and previous["updated"]
                          and new["updated"] > previous["updated"]), "Revisión BOE incoherente")
            bodies["report"] = fetch("report", record["report_url"])
            record["hashes"] = {k: digest(v) for k, v in bodies.items()}
            if prior:
                check(record["hashes"]["report"] == old["hashes"]["report"],
                      "PDF modificado. Revisar antes de sustituir")
            record["navigation"] = reader(bodies["report"], record)
            payload = json.dumps(record, sort_keys=True, ensure_ascii=False)
            sha = digest(json.dumps(record["hashes"], sort_keys=True).encode())
            for key, body in bodies.items():
                db.execute("INSERT OR IGNORE INTO originals VALUES(?,?)", (record["hashes"][key], body))
            db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?)",
                       (number, sha, VERSION, payload, digest(payload.encode())))
            audit(db, number, "accepted", sha)
            return "accepted"
    except Exception:
        with db:
            audit(db, number, "failed", sha)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("number")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--reviewed-publication", help="Fecha ISO comprobada en BOE si difiere de la ficha")
    args = parser.parse_args()
    os.umask(0o077)
    with closing(sqlite3.connect(args.archive)) as db, requests.Session() as session:
        print(admit(db, args.number, downloader(session), args.refresh, reviewed_publication=args.reviewed_publication))


if __name__ == "__main__":
    main()
