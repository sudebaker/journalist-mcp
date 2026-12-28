"""Append-only sightings on official listing pages. Never publish or remove an edition."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import urljoin

import requests

from common.release_archive import digest
from .reviewed import catalog
from .source import check
from .sync import cached, fetcher, preserve


LISTINGS = {
    "asturias": (
        "https://sindicastur.es/",
        r"https://sindicastur\.es/informe/[0-9]{4}-[0-9]{1,6}/",
        "ocex",
    ),
    "tacpc": (
        "https://www.gobiernodecanarias.org/hacienda/contratacion/tacp/visor_resoluciones/index.jsp",
        r"https://www\.gobiernodecanarias\.org/cmsgob1/export/sites/hacienda/contratacion/tacp/"
        r"TACP_[0-9]{4}/[a-zA-Z0-9_.-]+\.pdf",
        "appeals",
    ),
}


class Links(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.base, self.pattern, _ = LISTINGS[source]
        self.urls = {}

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href and len(href) <= 512:
                dest = urljoin(self.base, href)
                if re.fullmatch(self.pattern, dest):
                    self.urls[dest] = None
                    check(len(self.urls) <= 500, "Listado excesivo")


def discover(db, source, get, limit):
    url, _, kind = LISTINGS[source]
    covered = {v.get("card", v["url"]) for k, v in catalog(kind).items() if k.startswith(source + ":")}
    db.execute("""CREATE TABLE IF NOT EXISTS sightings (
        source TEXT, url TEXT, first_seen TEXT, listing_sha TEXT, PRIMARY KEY(source,url))""")
    db.execute("""CREATE TABLE IF NOT EXISTS scans (
        source TEXT, checked TEXT, status TEXT, listing_sha TEXT, links INTEGER)""")
    result = dict(source=source, listing=url, scope="partial", new=None)
    sha = None
    try:
        body, _ = get(url, None, 2 * 1024**2)
        sha = digest(body)
        check(b"</html>" in body.lower(), "Página incompleta")
        links = Links(source)
        links.feed(body.decode("utf-8", errors="replace"))
        links.close()
        check(links.urls, "Sin referencias reconocibles")
        now = datetime.now(timezone.utc).isoformat()
        with db:
            db.execute("BEGIN IMMEDIATE")
            new = 0
            for link in links.urls:
                if link not in covered:
                    new += db.execute("INSERT OR IGNORE INTO sightings VALUES(?,?,?,?)",
                                      (source, link, now, sha)).rowcount
            db.execute("INSERT INTO scans VALUES(?,?,?,?,?)", (source, now, "partial", sha, len(links.urls)))
        result.update(status="partial", links=len(links.urls), listing_sha=sha, new=new)
    except (ValueError, OSError, requests.RequestException):
        with db:
            db.execute("INSERT INTO scans VALUES(?,?,?,?,NULL)",
                       (source, datetime.now(timezone.utc).isoformat(), "failed", sha))
        result.update(status="failed")
    rows = db.execute("SELECT rowid,url,first_seen,listing_sha FROM sightings WHERE source=? ORDER BY rowid", (source,))
    sample = []
    count = 0
    for candidate, link, seen, first_sha in rows:
        if link not in covered:
            count += 1
            if len(sample) < limit:
                sample.append(dict(candidate=candidate, url=link, first_seen=seen, first_listing_sha=first_sha))
    return dict(result, pending=count, sample=sample)


def stage(db, source, candidate, root, get):
    """Fetch one previously sighted PDF for inspection, never into an MCP index."""
    check(source == "tacpc", "La ficha HTML requiere revisión manual")
    check(root.is_dir() and not root.is_symlink() and root.stat().st_mode & 0o077 == 0,
          "Directorio privado requerido")
    db.execute("CREATE TABLE IF NOT EXISTS staged(url TEXT PRIMARY KEY, sha TEXT)")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT url FROM sightings WHERE source=? AND rowid=?", (source, candidate)).fetchone()
        check(row and re.fullmatch(LISTINGS[source][1], row[0]), "Referencia no admitida")
        url = row[0]
        check(all(m["url"] != url for m in catalog("appeals").values()), "Usa sync para una edición revisada")
        prior = db.execute("SELECT sha FROM staged WHERE url=?", (url,)).fetchone()
        if prior:
            check(cached(root, prior[0]), "Original ausente")
            return dict(status="review_required", sha256=prior[0], url=url, bytes=0)
        body, _ = get(url, None)
        sha = preserve(root, body)
        db.execute("INSERT INTO staged VALUES(?,?)", (url, sha))
        return dict(status="review_required", sha256=sha, url=url, bytes=len(body))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=LISTINGS)
    parser.add_argument("queue", type=Path)
    parser.add_argument("--limit", type=int, default=5, choices=range(1, 21))
    parser.add_argument("--stage", type=int, help="Identificador local de un candidato PDF")
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    if (args.stage is None) != (args.root is None):
        parser.error("--stage y --root se usan juntos")
    os.umask(0o077)
    with closing(sqlite3.connect(args.queue)) as db, requests.Session() as session:
        get = fetcher(session)
        if args.stage is not None:
            result = stage(db, args.source, args.stage, args.root, get)
        else:
            result = discover(db, args.source, get, args.limit)
        print(json.dumps(result, ensure_ascii=False))
        return int(result["status"] == "failed")


if __name__ == "__main__":
    raise SystemExit(main())
