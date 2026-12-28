"""Read-only inventory of observed public listing pages. No network or PDF processing."""
import argparse
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3

from .history import FILTERS, PAGED
from .listings import LISTINGS, SERIES, YEARS, listing
from .source import check


def collect(paths):
    latest, last_valid = {}, {}
    for path in paths:
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN")
            links = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='view_links'").fetchone()
            for row in db.execute("""SELECT source,year,page,next_page,checked,listing,status,links,listing_sha
                    FROM scan_views JOIN scans USING(source,checked) WHERE listing IS NOT NULL"""):
                source, year, page, nxt, checked, url, status, count, sha = row
                if source not in LISTINGS or status not in {"partial", "empty_directory_view", "failed"}:
                    continue
                if (source in FILTERS or source in SERIES) != (year is not None):
                    continue
                if url != listing(source, year, page)[0]:
                    continue
                key = source, year, page
                stamp = datetime.fromisoformat(checked)
                check(stamp.tzinfo is not None, "invalid_timestamp")
                if status != "failed" and (key not in last_valid or stamp > last_valid[key][0]):
                    last_valid[key] = stamp, sha
                prior = latest.get(key)
                if prior and stamp < prior["stamp"]:
                    continue
                check(not prior or stamp != prior["stamp"] or (sha, status, count, nxt) == (
                    prior["sha"], prior["status"], prior["count"], prior["next"]), "conflicting_scan")
                ids = None
                conflicts = None
                if status != "failed":
                    check(re.fullmatch("[a-f0-9]{64}", sha or "") and type(count) is int
                          and (count == 0 if status == "empty_directory_view" else count > 0)
                          and nxt in (None, page+1), "invalid_scan")
                    if links and year is not None:
                        refs = dict(db.execute("""SELECT url,title_conflict FROM view_links
                            WHERE source=? AND year=? AND checked=?""", (source, year, checked)))
                        if len(refs) == count:
                            ids = set(refs)
                            conflicts = sum(v is not None for v in refs.values())
                latest[key] = dict(stamp=stamp, status=status, count=count, next=nxt,
                                   sha=sha, ids=ids, conflicts=conflicts)
    for key, row in latest.items():
        row["last_valid_at"], row["last_valid_sha"] = last_valid.get(key, (None, None))
    return latest


def summarize(source, year, pages):
    """Only follow explicit, contiguous next pointers. Never infer a census from a final page."""
    seen, fingerprints = set(), set()
    observed = conflicts = accepted = 0
    exact = True
    page = 1
    while True:
        row = pages.get(page)
        if not row or row["status"] == "failed":
            reason = "failed" if row else "missing_page"
            break
        if row["sha"] in fingerprints:
            reason = "repeated_page"
            break
        fingerprints.add(row["sha"])
        accepted += 1
        observed += row["count"]
        if row["ids"] is None:
            exact = False
        else:
            seen.update(row["ids"])
            conflicts += row["conflicts"]
        if row["status"] == "empty_directory_view":
            reason = "empty_directory_view"
            break
        if page == 200:
            reason = "page_limit"
            break
        if row["next"] is None:
            reason = "no_next_observed" if source in PAGED else "single_view"
            break
        page += 1
    exact = exact and accepted > 0
    evidence = [dict(page=n, checked_at=r["stamp"], status=r["status"], listing_sha=r["sha"],
                     last_valid_at=r["last_valid_at"], last_valid_sha=r["last_valid_sha"],
                     next_page=r["next"], links=r["count"]) for n, r in sorted(pages.items())]
    return dict(source=source, evidence=evidence, year=year, basis=FILTERS.get(source, "resolution" if year else "page"),
                pages=accepted, stop=reason, stop_page=page, other_pages=len(pages)-accepted,
                occurrences=observed if accepted else None, distinct_links=len(seen) if exact else None,
                repeated_links=observed-len(seen) if exact else None,
                title_conflicts=conflicts if exact else None,
                last_check=max((r["stamp"] for r in pages.values()), default=None),
                coverage="partial" if accepted else "unknown")


def inventory(paths, start, end):
    check(start in YEARS and end in YEARS and start <= end, "invalid_range")
    scans = collect(paths)
    rows = []
    for source in sorted(LISTINGS):
        annual = source in FILTERS or source in SERIES
        for year in range(start, end+1) if annual else [None]:
            pages = {p: v for (s, y, p), v in scans.items() if s == source and y == year}
            row = summarize(source, year, pages)
            if source == "tacrc" and not pages:
                row["stop"] = "manual_search"
            rows.append(row)
    return dict(rows=rows, limits="Listados parciales de distintas consultas. Los enlaces no son documentos "
                "admitidos. Sin filtro anual, las páginas no acreditan años. No acredita bajas ni exhaustividad.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("queues", nargs="+", type=Path)
    parser.add_argument("--start", required=True, choices=YEARS, type=int)
    parser.add_argument("--end", required=True, choices=YEARS, type=int)
    args = parser.parse_args()
    try:
        print(json.dumps(inventory(args.queues, args.start, args.end), default=str, ensure_ascii=False))
    except (sqlite3.Error, ValueError, OSError):
        parser.error("Rango inválido o cola de descubrimiento incompatible")
