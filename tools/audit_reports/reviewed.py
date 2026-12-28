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


def read(path, name, version, selected, header_key=None):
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
                header = bibliography.read(db, header_key)
                if header:
                    rows.append(header)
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
