from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import coverage as c


def scan(path, page, day, sha, urls, nxt=None, status="partial", source="navarra"):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS scans(source,checked,status,listing_sha,links)")
        db.execute("CREATE TABLE IF NOT EXISTS scan_views(source,checked,listing,year,page,next_page)")
        db.execute("CREATE TABLE IF NOT EXISTS view_links(source,year,url,checked,title_conflict)")
        checked = f"2025-02-{day:02d}T12:00:00+00:00"
        db.execute("INSERT INTO scans VALUES(?,?,?,?,?)", (source, checked, status, sha*64, len(urls)))
        db.execute("INSERT INTO scan_views VALUES(?,?,?,?,?,?)",
                   (source, checked, c.listing(source, 2024, page)[0], 2024, page, nxt))
        db.executemany("INSERT INTO view_links VALUES(?,?,?,?,?)",
                       [(source, 2024, url, checked, conflict) for url, conflict in urls])


def audit(*paths, source="navarra"):
    return next(row for row in c.inventory(paths, 2024, 2024)["rows"] if row["source"] == source)


def test_failed_check_retains_evidence_not_coverage(tmp_path):
    a, b = tmp_path/"a", tmp_path/"b"
    scan(a, 1, 1, "a", [("one", None)], 2)
    scan(b, 1, 2, "b", [], status="failed")
    old = a.read_bytes(), b.read_bytes()
    for paths in ((a, b), (b, a)):
        row = audit(*paths)
        assert row["stop"] == "failed" and row["occurrences"] is None
        assert row["evidence"][0]["last_valid_sha"] == "a"*64
        assert row["evidence"][0]["last_valid_at"] < row["last_check"]
    assert old == (a.read_bytes(), b.read_bytes())


def test_overlapping_pages_or_gaps_never_prove_completeness(tmp_path):
    db = tmp_path/"queue"
    scan(db, 1, 1, "a", [("A", None), ("B", None)], 2)
    scan(db, 3, 2, "c", [("C", None)])
    assert audit(db)["stop_page"] == 2 and audit(db)["occurrences"] == 2
    scan(db, 2, 3, "b", [("B", 2025), ("D", None)], 3)
    r = audit(db)
    assert (r["occurrences"], r["distinct_links"], r["title_conflicts"]) == (5, 4, 1)
    assert r["coverage"] == "partial" and r["stop"] == "no_next_observed"
    scan(db, 3, 4, "a", [("A", None), ("B", None)])
    assert audit(db)["stop"] == "repeated_page"


def test_empty_directory_and_legacy_counts(tmp_path):
    db = tmp_path/"queue"
    scan(db, 1, 1, "a", [], status="empty_directory_view", source="clm")
    scan(db, 1, 2, "b", [("A", None)])
    assert audit(db, source="clm")["occurrences"] == 0
    assert audit(db, source="cataluna")["occurrences"] is None
    assert audit(db, source="tacrc")["stop"] == "manual_search"
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("DROP TABLE view_links")
    assert audit(db)["distinct_links"] is None
    assert audit(db)["occurrences"] == 1
    with pytest.raises(ValueError):
        c.inventory([db], 2025, 2024)
