"""Append-only sightings on official listing pages. Never publish or remove an edition."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from urllib.parse import quote

import requests

from common.release_archive import digest
from . import cyl
from .history import FILTERS, PAGED
from .archives import ANNUAL, acquire
from .listings import (CAPTURES, is_card, LISTINGS, MAX_LIST, SERIES, YEARS, admissible,
                       attachment, card_url, delivery, document, listing, references)
from .reviewed import catalog
from .source import check
from .sync import cached, fetcher, preserve


def reviewed_urls(source):
    if source == "estado":
        # TCu admission lives in a separate, operator-selected index.
        return set()
    if source == "cyl":
        cards = cyl.catalog().values()
        return {v["card"] for v in cards} | {
            part["url"] for v in cards for part in v.values() if isinstance(part, dict) and "url" in part
        }
    return {link for k, v in catalog(LISTINGS[source][2]).items()
            if k.startswith(source + ":") for link in (v.get("card"), v["url"]) if link}


def discover(db, source, get, limit, snapshot=None, *, year=None, page=1, listing_root=None, reference=None):
    url, _ = listing(source, year, page)
    department = source == "andalucia" and reference is not None
    if department:
        from . import andalucia
        check(not snapshot and not year and page == 1 and listing_root
              and re.fullmatch(andalucia.CATALOG, reference), "invalid_catalog")
        url = reference
        reference = None
    if source in SERIES:
        year = year or 2026
    covered = reviewed_urls(source)
    mode = "local_snapshot" if snapshot else "partial"
    db.execute("""CREATE TABLE IF NOT EXISTS sightings (
        source TEXT, url TEXT, first_seen TEXT, listing_sha TEXT, PRIMARY KEY(source,url))""")
    db.execute("""CREATE TABLE IF NOT EXISTS scans (
        source TEXT, checked TEXT, status TEXT, listing_sha TEXT, links INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS scan_views (
        source TEXT, checked TEXT, listing TEXT, year INTEGER, page INTEGER, next_page INTEGER,
        PRIMARY KEY(source,checked))""")
    db.execute("""CREATE TABLE IF NOT EXISTS view_links (
        source TEXT, year INTEGER, url TEXT, checked TEXT, title_conflict INTEGER,
        PRIMARY KEY(source,checked,url))""")
    result = dict(source=source, listing=url, scope="partial", new=None)
    if year:
        result.update(year=year, year_basis=FILTERS.get(source, "resolution"))
    if year or source in PAGED:
        result.update(page=page)
    sha = None
    try:
        if department:
            body, _ = get(url, None, MAX_LIST)
        elif reference:
            check(source in {"tacrc", "balears"} and not snapshot and not year and page == 1, "invalid_reference")
            link = quote(reference, safe=":/%._-?=")
            check(len(link) <= 1024 and admissible(source, link), "invalid_reference")
            body = link.encode()
            mode = "operator_reference"
            result.update(listing=None, origin=mode)
        elif snapshot:
            check(snapshot.is_file() and not year and page == 1, "Captura incompatible")
            result.update(listing=None, origin="local_snapshot")
            result.pop("page", None)
            with snapshot.open("rb") as stream:
                body = stream.read(MAX_LIST + 1)
        else:
            check(source not in CAPTURES or year and source in ANNUAL, "Se requiere captura")
            body = acquire(get, source, url, year, MAX_LIST)
        sha = digest(body)
        if department:
            links = dict.fromkeys(andalucia.links(body))
        else:
            links = {link: None} if reference else references(source, body, year=year, page=page, view=result)
        if listing_root is not None:
            from procurement_appeals import opaque
            check(not snapshot and (source in opaque.SOURCES or source == "tacp_md" or department), "unsupported_listing")
            opaque.preserve(listing_root, sha, body)
        if result.get("directory_reports") == 0:
            mode = "empty_directory_view"
        if snapshot:
            result.pop("next_page", None)
        now = datetime.now(timezone.utc).isoformat()
        with db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO scan_views VALUES(?,?,?,?,?,?)",
                       (source, now, result["listing"], year, page, result.get("next_page")))
            new = 0
            for link in links:
                if year and source in FILTERS:
                    db.execute("INSERT INTO view_links VALUES(?,?,?,?,?)",
                               (source, year, link, now, links[link]))
                if link not in covered:
                    new += db.execute("INSERT OR IGNORE INTO sightings VALUES(?,?,?,?)",
                                      (source, link, now, sha)).rowcount
            db.execute("INSERT INTO scans VALUES(?,?,?,?,?)", (source, now, mode, sha, len(links)))
        if year and source == "tarc_an":
            result["title_year_conflicts"] = sum(v is not None for v in links.values())
        result.update(status=mode, links=len(links), listing_sha=sha, new=new)
        if reference:
            row = db.execute("SELECT rowid FROM sightings WHERE source=? AND url=?", (source, link)).fetchone()
            result["reference_candidate"] = row[0] if row and link not in covered else None
    except (ValueError, OSError, requests.RequestException):
        with db:
            now = datetime.now(timezone.utc).isoformat()
            db.execute("INSERT INTO scans VALUES(?,?,?,?,NULL)", (source, now, "failed", sha))
            db.execute("INSERT INTO scan_views VALUES(?,?,?,?,?,NULL)", (source, now, result["listing"], year, page))
        result.update(status="failed")
    return dict(result, **pending(db, source, limit, year=year))


def filtered_urls(db, source, year):
    if source not in FILTERS or year is None:
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='view_links'").fetchone():
        return {}
    return dict(db.execute("""SELECT url,max(title_conflict) FROM view_links
        WHERE source=? AND year=? GROUP BY url""", (source, year)))


def pending(db, source, limit, after=0, unstaged=False, year=None):
    observed = filtered_urls(db, source, year)
    conflicts = {}
    if source == "tarc_an" and year is None and db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='view_links'").fetchone():
        conflicts = dict(db.execute("""SELECT url,max(title_conflict) FROM view_links
            WHERE source=? AND title_conflict IS NOT NULL GROUP BY url""", (source,)))
    covered = reviewed_urls(source)
    db.execute("CREATE TABLE IF NOT EXISTS staged(url TEXT PRIMARY KEY, sha TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS resolved(card TEXT PRIMARY KEY, sha TEXT, url TEXT)")
    rows = db.execute("""SELECT s.rowid,s.url,s.first_seen,s.listing_sha,c.status,d.sha FROM sightings s
        LEFT JOIN resolved r ON r.card=s.url
        LEFT JOIN staged d ON d.url=coalesce(r.url,s.url)
        LEFT JOIN scans c ON c.source=s.source AND c.checked=s.first_seen
        WHERE s.source=? ORDER BY s.rowid""", (source,))
    sample = []
    count = 0
    for candidate, link, seen, first_sha, origin, staged in rows:
        if observed is not None and link not in observed:
            continue
        if link not in covered and (year is None or admissible(source, link, year)):
            count += 1
            if candidate > after and len(sample) < limit and not (unstaged and staged):
                conflict = observed.get(link) if observed is not None else conflicts.get(link)
                sample.append(dict(candidate=candidate, url=link, first_seen=seen, first_listing_sha=first_sha,
                                   origin=origin if origin in {"local_snapshot", "operator_reference"} else "portal",
                                   staged_sha256=staged, title_year_conflict=conflict,
                                   manual=bool(conflict) or (is_card(source, link) and source not in {"oarc", "cyl", "asturias"})))
    return dict(pending=count, sample=sample)


def stage(db, source, candidate, root, get, year=None, browser=False):
    """Fetch one previously sighted PDF for inspection, never into an MCP index."""

    check(root.is_dir() and not root.is_symlink() and root.stat().st_mode & 0o077 == 0,
          "Directorio privado requerido")
    db.execute("CREATE TABLE IF NOT EXISTS staged(url TEXT PRIMARY KEY, sha TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS resolved(card TEXT PRIMARY KEY, sha TEXT, url TEXT)")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT url FROM sightings WHERE source=? AND rowid=?", (source, candidate)).fetchone()
        check(row and admissible(source, row[0], year), "Referencia no admitida")
        url = row[0]
        observed = filtered_urls(db, source, year)
        check(observed is None or url in observed, "Referencia fuera de la vista")
        covered = reviewed_urls(source)
        check(url not in covered, "Usa sync para una edición revisada")
        extra = {}
        if source == "balears":
            from . import balears
            check(browser, "browser_required")
            prior = db.execute("SELECT d.sha,r.sha FROM staged d JOIN resolved r ON r.card=d.url "
                               "WHERE d.url=? AND r.url=r.card", (url,)).fetchone()
            if prior:
                check(cached(root, prior[0]), "missing_original")
                balears.receipt(root, url, *prior)
                return dict(status="review_required", sha256=prior[0], card_sha256=prior[1], url=url, bytes=0)
            meta, body = balears.download(url)
            sha = preserve(root, body)
            key = balears.bind(root, url, sha, meta)
            db.execute("INSERT INTO resolved VALUES(?,?,?)", (url, key, url))
            db.execute("INSERT INTO staged VALUES(?,?)", (url, sha))
            return dict(status="review_required", sha256=sha, card_sha256=key, url=url, bytes=len(body))
        if is_card(source, url):
            card = url
            pattern = attachment(source, card)
            found = db.execute("SELECT sha,url FROM resolved WHERE card=?", (card,)).fetchone()
            if found:
                card_sha, url = found
            else:
                page, _ = get(card_url(source, card), None, MAX_LIST)
                urls = references(source, page, card)
                check(len(urls) == 1, "Adjuntos ambiguos, revisar manualmente")
                card_sha, url = digest(page), next(iter(urls))
                db.execute("INSERT INTO resolved VALUES(?,?,?)", (card, card_sha, url))
            check(re.fullmatch(pattern, url) and url not in covered, "Adjunto incompatible")
            extra.update(card=card, retrieved_card=card_url(source, card), card_sha256=card_sha)
        prior = db.execute("SELECT sha FROM staged WHERE url=?", (url,)).fetchone()
        if prior:
            check(cached(root, prior[0]), "Original ausente")
            return dict(status="review_required", sha256=prior[0], url=url, bytes=0, **extra)
        target = delivery(source, url)
        if target != url:
            extra["download_url"] = target
        body, _ = get(target, None)
        pdf = document(source, body)
        sha = preserve(root, pdf)
        if pdf is not body:
            wire_sha = digest(body)
            target = root / (wire_sha + ".multipart")
            if not target.exists():
                with target.open("xb") as out:
                    out.write(body)
            check(not target.is_symlink() and target.read_bytes() == body, "Original alterado")
            db.execute("CREATE TABLE IF NOT EXISTS envelopes(url TEXT PRIMARY KEY, wire_sha TEXT)")
            db.execute("INSERT INTO envelopes VALUES(?,?)", (url, wire_sha))
            extra.update(wire_sha256=wire_sha)
        db.execute("INSERT INTO staged VALUES(?,?)", (url, sha))
        return dict(status="review_required", sha256=sha, url=url, bytes=len(body), **extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=LISTINGS)
    parser.add_argument("queue", type=Path)
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 21))
    parser.add_argument("--after", type=int, default=0, help="Continuar tras el candidato local indicado")
    parser.add_argument("--year", type=int, choices=YEARS, help="Ejercicio de la vista, consultar year_basis")
    parser.add_argument("--page", type=int, default=1, help="Página del listado, desde 1")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--reference", help="Enlace oficial de ficha balear, PDF TACRC o catálogo departamental andaluz")
    parser.add_argument("--browser", action="store_true", help="Permite Chromium temporal para una ficha balear")
    action.add_argument("--snapshot", type=Path, help="HTML público histórico sin atribución automática de año")
    action.add_argument("--pending", action="store_true", help="Consultar cola sin red")
    action.add_argument("--stage-next", action="store_true", help="Preparar solo el siguiente original pendiente")
    action.add_argument("--stage", type=int, help="Identificador local de un candidato PDF")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--listing-root", type=Path, help="Conservar vista TACPA/TACGal/TACP Madrid o departamento andaluz en el archivo privado")
    args = parser.parse_args()
    if args.browser and (args.source != "balears" or not args.root):
        parser.error("--browser solo al preparar una ficha balear")
    if args.reference is not None and (not args.reference or args.source not in {"tacrc", "balears", "andalucia"}
                                       or args.year or args.page != 1):
        parser.error("--reference requiere enlace de Baleares, Andalucía o TACRC")
    if args.source == "andalucia" and args.reference:
        from .andalucia import CATALOG
        if not args.listing_root or not re.fullmatch(CATALOG, args.reference):
            parser.error("Se requiere listado departamental y --listing-root")
    if args.listing_root and ((args.source == "andalucia" and not args.reference) or
                              args.source not in {"tacpa", "tacgal", "tacp_md", "andalucia"} or args.root or args.pending or args.snapshot):
        parser.error("--listing-root solo en descubrimiento remoto TACPA/TACGal/TACP Madrid o departamento andaluz")
    if args.snapshot and (args.source in SERIES or args.year):
        parser.error("Captura de HTML sin año y fuera de las series OARC y TARCCYL")
    if args.year and args.source not in SERIES | FILTERS.keys():
        parser.error("Año no disponible para este organismo")
    if args.page != 1 and (args.source not in PAGED or args.snapshot or args.pending or args.stage_next
                           or args.stage is not None or not 2 <= args.page <= 200):
        parser.error("Página válida solo para listados paginados (1–200)")
    if (args.stage is None and not args.stage_next) != (args.root is None):
        parser.error("--stage o --stage-next requieren --root")
    if args.after and (not (args.pending or args.stage_next) or args.after < 0):
        parser.error("--after requiere --pending o --stage-next y un identificador positivo")
    if args.source == "estado" and args.page > 1 and not args.year:
        parser.error("Para paginar el Tribunal de Cuentas indica --year")
    if args.source in CAPTURES and not (args.pending or args.snapshot or args.reference or args.stage or args.stage_next
                                       or (args.year and args.source in ANNUAL)):
        parser.error("Este portal requiere --snapshot con el HTML público renderizado")
    os.umask(0o077)
    with closing(sqlite3.connect(args.queue)) as db, requests.Session() as session:
        get = fetcher(session)
        if args.stage_next:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='sightings'").fetchone():
                parser.error("Ejecuta primero el descubrimiento")
            sample = pending(db, args.source, 1, args.after, unstaged=True, year=args.year)["sample"]
            if not sample or (sample[0]["manual"] and not args.browser):
                print(json.dumps(dict(status="manual" if sample else "no_unstaged_candidate", sample=sample)))
                return 0
            args.stage = sample[0]["candidate"]
        if args.pending and not db.execute("SELECT 1 FROM sqlite_master WHERE name='sightings'").fetchone():
            result = dict(status="local_queue", pending=0, sample=[])
        elif args.pending:
            result = dict(status="local_queue", **pending(db, args.source, args.limit, args.after, year=args.year))
        elif args.stage is not None:
            try:
                result = stage(db, args.source, args.stage, args.root, get, year=args.year, browser=args.browser)
                result.update(candidate=args.stage)
            except (ValueError, OSError, requests.RequestException, subprocess.SubprocessError) as exc:
                reason = type(exc).__name__
                if isinstance(exc, ValueError) and re.fullmatch(r"[a-z_]{1,60}", str(exc)):
                    reason = str(exc)
                result = dict(status="failed", candidate=args.stage, reason=reason)
        else:
            result = discover(db, args.source, get, args.limit, args.snapshot, year=args.year, page=args.page,
                              listing_root=args.listing_root, reference=args.reference)
        print(json.dumps(result, ensure_ascii=False))
        return int(result["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
