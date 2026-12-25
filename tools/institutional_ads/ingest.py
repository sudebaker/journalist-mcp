"""Run as python -m institutional_ads.ingest from the tools path."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path

import psycopg2
from psycopg2.extras import Json
from pypdf import PdfReader

from . import catalan, cyl, municipal
from .archive import acquire, CATALOG
from .cards import extract, VERSION


def ingest(conn, key, root, refresh=False):
    path, ref = acquire(root, key, refresh)
    layout = ref["source"]["layout"]
    identity = (key, ref["sha256"], layout)
    with conn, conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ads."+key,))
        cur.execute("""SELECT stats FROM ads.report WHERE catalog=%s AND digest=%s AND adapter=%s""", identity)
        existing = cur.fetchone()
        if existing:
            stats = existing[0]
        else:
            if layout == cyl.VERSION:
                stats, cards = cyl.read(path)
            elif layout == catalan.VERSION:
                stats, cards = catalan.read(path, ref["source"]["year"])
            elif layout == municipal.VERSION:
                stats, cards = municipal.read(path, ref["source"]["year"])
            else:
                pdf = PdfReader(path)
                if len(pdf.pages) > 500 or ref["source"]["layout"] != VERSION:
                    raise ValueError("unsupported layout")
                pages = [page.extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
                         for page in pdf.pages]
                heading = f"MEMORIA DE PUBLICIDAD {ref['source']['authority'].upper()} Año {ref['source']['year']}"
                if not any(heading in " ".join(page.split()) for page in pages[:5]):
                    raise ValueError("unexpected report")
                stats, cards = extract(pages)
            if not stats["reconciled"]:
                raise ValueError("no reconciled cards")
            cur.execute("INSERT INTO ads.report VALUES (%s,%s,%s,%s,%s)",
                        (*identity, Json(ref), Json(stats)))
            cur.executemany("INSERT INTO ads.card VALUES (%s,%s,%s,%s,%s)",
                            [(*identity, i, Json(card)) for i, card in enumerate(cards)])
        cur.execute("""INSERT INTO ads.current_report VALUES (%s,%s,%s)
                       ON CONFLICT(catalog) DO UPDATE SET digest=excluded.digest,adapter=excluded.adapter""",
                    identity)
    return dict(stats, reused=bool(existing), sha256=identity[1])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["init", "import"])
    p.add_argument("--catalog", choices=CATALOG)
    p.add_argument("--archive", type=Path)
    p.add_argument("--refresh", action="store_true")
    args = p.parse_args()
    with closing(psycopg2.connect(os.environ["ADS_WRITE_DSN"], connect_timeout=4)) as db:
        if args.action == "init":
            with db, db.cursor() as cur:
                cur.execute(Path(__file__).with_suffix(".sql").read_text())
        elif args.catalog and args.archive:
            print(json.dumps(ingest(db, args.catalog, args.archive, args.refresh)))
        else:
            p.error("--catalog and --archive are required")
