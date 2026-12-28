"""Review staged originals offline. Explicit publication into an operator-selected index."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from time import monotonic

import requests

from common.release_archive import digest, initialize
from procurement_appeals import bibliography as bib, opaque, orders
from . import covers, cyl, ingest, reviewed
from .listings import LISTINGS, admissible, attachment, delivery
from .regional import log
from .source import check, VERSION as TCU_VERSION
from .sync import cached, fetcher


def candidates(queue, source, after, limit):
    return queue.execute("""SELECT s.rowid,s.url,s.listing_sha,c.status,r.url,r.sha,d.sha
        FROM sightings s LEFT JOIN scans c ON c.source=s.source AND c.checked=s.first_seen
          AND c.listing_sha=s.listing_sha
        LEFT JOIN resolved r ON r.card=s.url
        JOIN staged d ON d.url=coalesce(r.url,s.url)
        WHERE s.source=? AND s.rowid>? ORDER BY s.rowid LIMIT ?""", (source, after, limit)).fetchall()


def original(source, row, root):
    _, link, listing_sha, origin, resolved, card_sha, sha = row
    # Local discovery is only a pointer. Require an independent remote acquisition and PDF checks.
    direct = source in {"balears", "tacrc"} and origin in {"local_snapshot", "operator_reference"}
    check((origin == "partial" or direct) and listing_sha and re.fullmatch("[0-9a-f]{64}", listing_sha), "portal_required")
    check(admissible(source, link), "invalid_reference")
    if source == "balears":
        from . import balears
        check(resolved == link and card_sha, "invalid_card")
        balears.receipt(root, link, sha, card_sha)
    elif source in {"oarc", "asturias", "cyl"}:
        check(resolved and re.fullmatch(attachment(source, link), resolved)
              and card_sha and re.fullmatch("[0-9a-f]{64}", card_sha), "invalid_attachment")
    else:
        check(resolved is None, "unexpected_attachment")
    check(isinstance(sha, str), "invalid_hash")
    path = cached(root, sha)
    check(path, "missing_original")
    with path.open("rb") as stream:
        check(stream.read(5) == b"%PDF-", "invalid_pdf")
        stream.seek(max(0, path.stat().st_size - 2048))
        check(b"%%EOF" in stream.read(2048), "invalid_pdf")
    return path, resolved or link


def existing_header(db, key, version):
    kind = "cover_only" if version == covers.VERSION else "header_only"
    if version == orders.VERSION:
        kind = "operative_point"
    records = list(reviewed.verified_headers(db, version, key, kind))
    return records[0] if records else None


def admit_header(db, record):
    version = record["parser"]
    key, sha = record["key"], record["sha256"]
    if not db.in_transaction:
        initialize(db)
        with db:
            db.execute("BEGIN IMMEDIATE")
            return admit_header(db, record)
    prior = existing_header(db, key, version)
    if prior:
        check(prior["sha256"] == sha and prior["url"] == record["url"], "edition_conflict")
        return "reused"
    check(not db.execute("SELECT 1 FROM editions WHERE scope=? OR (sha=? AND parser=?)",
                         (key, sha, version)).fetchone(), "edition_conflict")
    check(not db.execute("SELECT 1 FROM editions WHERE parser=? AND json_extract(payload,'$.url')=?",
                         (version, record["url"])).fetchone(), "edition_conflict")
    payload = json.dumps(record, sort_keys=True, ensure_ascii=False)
    db.execute("INSERT INTO editions VALUES(?,?,?,?,?)", (key, sha, version, payload,
                                                        digest(payload.encode())))
    log(db, key, sha, "accepted", version)
    return "accepted"


def tcu(db, path, url, sha, get):
    number = re.search(r"/I([1-9][0-9]*)\.pdf$", url)
    check(number, "invalid_report")
    key = number[1]
    if db is None:
        return dict(status="needs_official_card", key=key)
    if get is None:
        check(db.execute("SELECT 1 FROM sqlite_master WHERE name='checks'").fetchone()
              and db.execute("SELECT 1 FROM checks WHERE scope=? AND parser=? AND status='accepted'",
                             (key, TCU_VERSION)).fetchone(), "official_card_required")

    def fetch(part, target, form=None):
        if part == "report":
            check(target == url, "report_url_mismatch")
            body = path.read_bytes()
            check(digest(body) == sha, "modified_original")
            return body
        check(get is not None, "official_card_required")
        return get(target, None, ingest.LIMITS[part], form=form)[0]

    return dict(status=ingest.admit(db, key, fetch, expected_report=(url, sha)), key=key, parser=TCU_VERSION)


def process(source, row, root, db=None, get=None, review_orders=False):
    report = source in covers.SOURCES or source in {"balears", "cyl"}
    version = covers.VERSION if report else bib.VERSION
    if not report and source not in opaque.SOURCES and source not in bib.FILES and source != "estado":
        return dict(status="review_required", reason="unsupported_layout")
    if db is not None:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables:
            check({"originals", "editions", "checks"} <= tables and "sightings" not in tables, "wrong_index")
            prefixes = ("tcu-",) if source == "estado" else ("appeals-",)
            if report:
                prefixes = ("ocex-", "ccyl-")
            check(all(v.startswith(prefixes) for v, in db.execute("SELECT DISTINCT parser FROM checks")),
                  "wrong_index")
    path, url = original(source, row, root)
    sha = row[-1]
    if source == "estado":
        return tcu(db, path, url, sha, get)
    manifest = reviewed.catalog("ocex" if report else "appeals")
    check(all(v.get("sha256") != sha and v.get("url") != url for v in manifest.values()),
          "reserved_for_reviewed_catalog")
    record = None
    if db is not None:
        initialize(db)
        existing = db.execute("SELECT scope FROM editions WHERE sha=? AND parser=?", (sha, version)).fetchone()
        if existing:
            record = existing_header(db, existing[0], version)
            check(record and record["url"] == url and existing[0] not in manifest, "edition_conflict")
            if not review_orders or report:
                return dict(status="reused", key=existing[0])
        if review_orders and not report:
            found = db.execute("SELECT scope FROM editions WHERE sha=? AND parser=?", (sha, orders.VERSION)).fetchone()
            if found:
                prior = existing_header(db, found[0], orders.VERSION)
                check(prior and prior["url"] == url, "edition_conflict")
                return dict(status="reused", key=found[0], finding=prior["finding"])
    limit = {"clm": 12, "madrid": 10}.get(source, 8) if report else 81
    pages = cyl.pdf(path, sha, limit)
    check(1 <= len(pages) <= 80 and pages[0].strip(), "unreadable_pdf")
    if review_orders and source == "tarc_an" and "rectific" in url.lower():
        data = orders.correction(url, pages)
        note = orders.note(source, data, url, sha, row[2])
        status = admit_header(db, note) if db is not None else "eligible"
        return dict(status=status, key=note["key"], finding=data["finding"], page=data["page"])
    if record is None:
        if source == "cyl":
            from .historical import castile
            check(all(url != v["report"]["url"] and sha != v["report"]["sha256"]
                      for v in cyl.catalog().values()), "reserved_for_reviewed_catalog")
            record = castile(url, pages)
        elif source == "balears":
            from . import balears
            record = balears.identify(root, url, sha, row[5], pages[0], lambda: cyl.pdf(path, sha, 64))
            check("balears:"+record["report_reference"] not in manifest, "reserved_for_reviewed_catalog")
        elif source == "andalucia" and "/sites/default/files/" in url and not url.endswith("-DEF.pdf"):
            from . import andalucia
            record = andalucia.identify(root, row[2], url, pages)
        elif report:
            record = covers.identify(source, url, pages)
        elif source in opaque.SOURCES:
            witness = opaque.witness(source, url, root, row[2])
            record = opaque.identify(source, pages[0], witness)
            record.update(verification="header_only", parser=version, page=1, url=url, citation=url+"#page=1",
                          outcome=None, buyer=None, folder=None, lot=None,
                          limits="Ficha y cabecera. El sentido del listado no sustituye al fallo.")
        else:
            listed = None
            if source == "tacp_md" and "/expte_" in url:
                listed = bib.madrid_listing(root, row[2], url)
            record = bib.identify(source, url, pages[0], pages, listed=listed)
            if source == "tccsp":
                record["canonical_url"] = delivery(source, url)
        check(record["key"] not in manifest, "reserved_for_reviewed_catalog")
        record.update(sha256=sha, listing_reference=row[1], card_sha256=row[5])
        if source in {"tacrc", "balears"}:
            record.update(discovery_origin=row[3], discovery_sha256=row[2],
                          acquisition="official_card_download" if report else "official_pdf")
        else:
            record["listing_sha256"] = row[2]
    result = dict(status="eligible", key=record["key"], verification=record["verification"])
    note = None
    if review_orders and not report:
        data = orders.review(source, record, pages)
        note = orders.note(source, data, url, sha, row[2])
        result.update(finding=data["finding"], page=data["page"])
    if db is not None:
        with db:
            db.execute("BEGIN IMMEDIATE")
            result["status"] = admit_header(db, record)
            if note:
                result["order_status"] = admit_header(db, note)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=LISTINGS)
    parser.add_argument("queue", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--admit", type=Path, help="Índice privado de destino. Por defecto solo revisar")
    cursor = parser.add_mutually_exclusive_group()
    cursor.add_argument("--after", type=int, default=0)
    cursor.add_argument("--candidate", type=int, help="Admitir únicamente este identificador local")
    parser.add_argument("--limit", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--official-card", action="store_true", help="Permite consultar ficha TCu y XML BOE")
    parser.add_argument("--review-orders", action="store_true", help="Contrastar también el primer punto dispositivo")
    args = parser.parse_args()
    if args.candidate is not None:
        if not 1 <= args.candidate < 2**63 or args.limit != 1:
            parser.error("--candidate requiere un identificador positivo y límite uno")
        args.after = args.candidate - 1
    if args.review_orders and args.source not in orders.MARKERS:
        parser.error("Órgano sin contraste de fallo")
    if args.after < 0 or (args.official_card and (args.source != "estado" or not args.admit)):
        parser.error("Revisa el cursor y el permiso de consulta")
    if not args.root.is_dir() or args.root.is_symlink() or args.root.stat().st_mode & 0o077:
        parser.error("Directorio privado requerido")
    if args.admit and (args.admit.is_symlink() or args.admit.exists() and
                       (args.admit.samefile(args.queue) or args.admit.stat().st_mode & 0o077)):
        parser.error("Índice privado independiente requerido")
    os.umask(0o077)
    try:
        with closing(sqlite3.connect(args.queue.resolve().as_uri() + "?mode=ro", uri=True)) as queue:
            rows = candidates(queue, args.source, args.after, args.limit + 1)
            if args.candidate is not None:
                rows = [r for r in rows if r[0] == args.candidate]
    except sqlite3.Error:
        parser.error("Cola no disponible o incompatible. Ejecuta primero discover y --stage")
    if not rows:
        print(json.dumps(dict(status="no_staged_candidate", results=[], next_after=None)))
        return int(args.candidate is not None)
    results = []
    start = monotonic()
    with requests.Session() as session, closing(sqlite3.connect(args.admit or ":memory:")) as db:
        get = fetcher(session) if args.official_card else None
        for row in rows[:args.limit]:
            if monotonic() - start > 60:
                break
            try:
                result = process(args.source, row, args.root, db if args.admit else None, get, args.review_orders)
            except requests.RequestException:
                result = dict(status="failed", reason="official_source_error")
            except ValueError as exc:
                reason = str(exc)
                result = dict(status="review_required", reason=reason if re.fullmatch(
                    r"[a-z_]{1,60}", reason) else "verification_failed")
            except (OSError, sqlite3.Error, subprocess.SubprocessError, KeyError):
                result = dict(status="failed", reason="source_or_index_error")
            results.append(dict(result, candidate=row[0], sha256=row[-1]))
    print(json.dumps(dict(results=results, next_after=results[-1]["candidate"]
                          if results and len(rows) > len(results) else None)))
    return int(any(r["status"] in ("failed", "review_required") for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
