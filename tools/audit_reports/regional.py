"""Private offline admission. Only reviewed bibliographical facts enter the MCP index."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3

from common.release_archive import digest, initialize
from official_sources.main import norm
from . import cyl
from .source import check, validate


def revision(meta):
    return digest(json.dumps(meta, sort_keys=True).encode())


def log(db, key, sha, status, version):
    db.execute("INSERT INTO checks(scope,checked,status,sha,parser) VALUES(?,?,?,?,?)",
               (key, datetime.now(timezone.utc).isoformat(), status, sha, version))


def admit_review(db, key, meta, version, extract, refresh):
    sha = revision(meta)
    initialize(db)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload,checksum FROM editions WHERE scope=? AND sha=? AND parser=?",
                             (key, sha, version)).fetchone()
            if row:
                check(digest(row[0].encode()) == row[1], "Índice inconsistente")
                if not refresh:
                    return "reused"
            payload = json.dumps(extract(), sort_keys=True, ensure_ascii=False)
            check(not row or row[0] == payload, "La reproducción no coincide")
            db.execute("INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?)",
                       (key, sha, version, payload, digest(payload.encode())))
            log(db, key, sha, "accepted", version)
            return "accepted"
    except Exception:
        with db:
            log(db, key, sha, "failed", version)
        raise


def admit(db, key, files, refresh=False):
    validate(key)
    meta = cyl.catalog().get(key)
    check(meta, "Ficha fuera de la selección revisada")
    return admit_review(db, key, meta, cyl.VERSION, lambda: cyl.extract(key, meta, files), refresh)


def query(path, args):
    fields = {"title", "number", "cve"}
    check(len(fields & args.keys()) == 1 and not set(args) - fields - {"authority", "offset"},
          "Para cyl indica solo number de ficha, title temático o cve BOCYL")
    if "number" in args:
        validate(args["number"])
    if "cve" in args:
        check(isinstance(args["cve"], str) and re.fullmatch(cyl.CVE, args["cve"]), "CV regional inválido")
    if "title" in args:
        value = args["title"]
        check(isinstance(value, str) and 3 <= len(norm(value)) <= 120 and len(value) <= 120, "Tema inválido")
    offset = args.get("offset", 0)
    check(type(offset) is int and 0 <= offset <= 10000, "Desplazamiento no válido")
    result = dict(source="cyl.fiscalizacion", publisher="Consejo de Cuentas de Castilla y León y BOCYL",
                  filters=args, parser=cyl.VERSION, results=[], next_offset=None,
                  scope="Muestra parcial. number identifica la ficha web, no el acuerdo. Páginas físicas del PDF. "
                        "Si date_conflict no usar la sesión como aprobación. Revisar rectificaciones antes de citar. "
                        "Puntos de la Comisión de Economía y Hacienda, sin verificación de cumplimiento ni sanciones. "
                        "No se determina firmeza judicial.")
    if not path:
        return dict(result, status="unavailable")
    matches = []
    failed = missing = 0
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            for key, meta in sorted(cyl.catalog().items()):
                if args.get("number", key) != key or norm(args.get("title", "")) not in norm(meta["subject"]):
                    continue
                params = (key, revision(meta), cyl.VERSION)
                last = db.execute("SELECT checked,status FROM checks WHERE scope=? AND sha=? AND parser=? "
                                  "ORDER BY seq DESC LIMIT 1", params).fetchone()
                row = db.execute("""SELECT payload,checksum,checked FROM editions JOIN checks USING(scope,sha,parser)
                    WHERE scope=? AND sha=? AND parser=? AND status='accepted' ORDER BY seq DESC LIMIT 1""",
                                 params).fetchone()
                failed += bool(last and last[1] == "failed")
                if not row:
                    missing += 1
                    continue
                check(last and digest(row[0].encode()) == row[1], "Integridad")
                record = json.loads(row[0])
                check(record["number"] == key, "Identidad")
                if "cve" not in args or record["cve"] == args["cve"]:
                    matches.append(dict(record, accepted_at=row[2], checked_at=last[0], check_status=last[1],
                                        **source_status(db, key, params[1])))
            if "title" in args:
                from . import reviewed, covers
                reserved = {v["report"]["sha256"] for v in cyl.catalog().values()}
                for cover in reviewed.verified_headers(db, covers.VERSION, "cyl:cover-*", "cover_only"):
                    if cover["sha256"] not in reserved and norm(value) in norm(cover["subject"]):
                        matches.append(cover)
                        result["scope"] += " plan_year identifica el plan, no el ejercicio fiscalizado."
    except (OSError, sqlite3.Error):
        return dict(result, status="unavailable")
    except (ValueError, KeyError, TypeError):
        return dict(result, status="integrity_error")
    if offset + 2 < len(matches):
        result["next_offset"] = offset + 2
    page = matches[offset:offset+2]
    status = "partial" if page else ("empty_page" if matches else "not_in_sample")
    if not matches and (failed or missing):
        status = "acquisition_failed" if failed else "not_loaded"
    return dict(result, results=page, local_matches=len(matches), status=status,
                failed_checks=failed, missing_editions=missing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("number")
    parser.add_argument("--refresh", action="store_true")
    for field in ("report", "bulletin", "erratum"):
        parser.add_argument("--" + field, type=Path)
    args = parser.parse_args()
    files = {k: v for k, v in vars(args).items() if isinstance(v, Path)}
    os.umask(0o077)
    with closing(sqlite3.connect(args.archive)) as db:
        print(admit(db, args.number, files, args.refresh))


def source_status(db, key, rev):
    """Remote checks never replace local acceptance dates, including for older indexes."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_checks'").fetchone():
        return {}
    last = db.execute("SELECT checked,status FROM source_checks WHERE scope=? AND revision=? "
                      "ORDER BY seq DESC LIMIT 1", (key, rev)).fetchone()
    if not last:
        return {}
    return dict(source_checked_at=last[0], source_status=last[1])
