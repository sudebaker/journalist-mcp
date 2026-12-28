"""Private, hash-pinned PDF verification for OCEX and procurement review bodies."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3

import yaml

from common.release_archive import digest
from .regional import admit_review, revision, source_status
from .source import check


def catalog(name):
    path = Path(__file__).with_name("ocex.yaml") if name == "ocex" else (
        Path(__file__).resolve().parents[1] / "procurement_appeals" / "references.yaml")
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def verified_headers(db, version, pattern, kind):
    records = db.execute("""SELECT e.scope,e.payload,e.checksum,e.sha,max(c.checked)
        FROM editions e JOIN checks c USING(scope,sha,parser)
        WHERE e.scope GLOB ? AND e.parser=? AND c.status='accepted'
        GROUP BY e.scope,e.sha ORDER BY e.scope""", (pattern, version))
    previous = None
    for key, payload, checksum, sha, checked in records:
        check(previous != key and digest(payload.encode()) == checksum, "Integridad de cabecera")
        data = json.loads(payload)
        check(data["key"] == key and data["sha256"] == sha and data["parser"] == version
              and data["verification"] == kind, "Identidad de cabecera")
        previous = key
        yield dict(data, accepted_at=checked)


def read(path, name, version, selected, header_key=None, cover_authority=None, orders_out=None):
    if not path:
        return [], "unavailable", 0
    rows = []
    missing = 0
    failed = False
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            manifest = catalog(name)
            if name == "appeals" and header_key and header_key not in manifest:
                from procurement_appeals import bibliography
                rows.extend(verified_headers(db, bibliography.VERSION, header_key, "header_only"))
            if name == "ocex" and cover_authority:
                from . import covers
                reserved = {v["sha256"] for v in manifest.values()}
                reserved_urls = {v["url"] for v in manifest.values()}
                for cover in verified_headers(db, covers.VERSION, cover_authority+":cover-*", "cover_only"):
                    if (cover["sha256"] not in reserved and cover["url"] not in reserved_urls
                            and selected(cover["key"], cover)):
                        rows.append(cover)
            for key, meta in sorted(manifest.items()):
                if not selected(key, meta):
                    continue
                args = (key, revision(meta), version)
                last = db.execute("SELECT checked,status FROM checks WHERE scope=? AND sha=? AND parser=? "
                                  "ORDER BY seq DESC LIMIT 1", args).fetchone()
                row = db.execute("""SELECT payload,checksum,checked FROM editions JOIN checks USING(scope,sha,parser)
                    WHERE scope=? AND sha=? AND parser=? AND status='accepted' ORDER BY seq DESC LIMIT 1""",
                                 args).fetchone()
                if not row:
                    missing += 1
                    failed |= bool(last and last[1] == "failed")
                    continue
                check(last and digest(row[0].encode()) == row[1], "Integridad")
                r = json.loads(row[0])
                check(r["key"] == key and r["sha256"] == meta["sha256"], "Identidad")
                rows.append(dict(r, accepted_at=row[2], checked_at=last[0], check_status=last[1],
                                 **source_status(db, key, args[1])))
            if header_key and orders_out is not None:
                from procurement_appeals import orders
                source, number = header_key.split(":")
                notes = []
                for item in verified_headers(db, orders.VERSION, source+":order-"+number+"-*", "operative_point"):
                    check(item["target"] == number, "Identidad de resolución")
                    parent = rows[0] if rows else None
                    if item["kind"] == "first_point":
                        if not parent or parent["sha256"] != item["sha256"]:
                            continue
                        item["target_check"] = "same_pdf"
                    else:
                        item["target_check"] = "original_not_loaded"
                        if parent:
                            match = (parent.get("appeal") == item["appeal"] and
                                     (parent.get("decided") or "9999") <= item["decided"])
                            item["target_check"] = "reference_matched" if match else "conflict"
                    notes.append(item)
                    if len(notes) > 10:
                        break
                orders_out.extend(notes)
    except (OSError, sqlite3.Error):
        return [], "unavailable", 0
    except (ValueError, KeyError, TypeError):
        return [], "integrity_error", 0
    if rows:
        return rows, "partial", missing
    if failed:
        return [], "acquisition_failed", missing
    return [], "not_loaded" if missing else "not_in_sample", missing


def page(result, rows, status, missing, offset):
    check(type(offset) is int and 0 <= offset <= 10000, "Desplazamiento no válido")
    if rows and offset >= len(rows):
        status = "empty_page"
    return dict(result, status=status, missing_editions=missing, results=rows[offset:offset+2],
                local_matches=len(rows) if rows or status == "not_in_sample" else None,
                next_offset=offset + 2 if offset + 2 < len(rows) else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["ocex", "appeals"])
    parser.add_argument("archive")
    parser.add_argument("key")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    if args.kind == "ocex":
        from . import ocex as adapter
    else:
        from procurement_appeals import source as adapter
    meta = catalog(args.kind).get(args.key)
    check(meta, "Referencia no revisada")
    os.umask(0o077)
    with closing(sqlite3.connect(args.archive)) as db:
        print(admit_review(db, args.key, meta, adapter.VERSION,
                           lambda: adapter.extract(args.key, meta, args.pdf), args.refresh))


if __name__ == "__main__":
    main()
