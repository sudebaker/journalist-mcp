"""Exercise R2 on an empty disposable PostgreSQL database and a loopback origin."""
from datetime import datetime, timezone
from io import BytesIO
import os
from unittest.mock import patch
from zipfile import ZipFile

from test_acquisition import DATASETS, entry, feed
from test_annual import AnnualTests
from test_refresh import RefreshTests
from procurement import annual, backfill, refresh
import maintenance


def package(*ids, amount="100.10"):
    body = BytesIO()
    with ZipFile(body, "w") as archive:
        for i, identifier in enumerate(ids):
            archive.writestr(f"{i}.atom", feed(entry(identifier, amount)))
    return body.getvalue()


def check_year(conn, dataset):
    fixture = AnnualTests()
    try:
        fixture.setUp()
        fixture.ds = dataset
        fixture.record()

        def admit():
            return annual.admit(conn, dataset, "2024", fixture.file, fixture.log,
                                fixture.pin, fixture.root / "archive")

        first = admit()
        assert first["rows_seen"] == 1 and admit()["status"] == "already_processed"
        fixture.create(feed(entry("fixture:2")))
        try:
            admit()
        except ValueError as exc:
            assert "conflicting annual history" in str(exc)
        else:
            raise AssertionError("conflicting receipt accepted")
        old = refresh.previous(conn, dataset, "2024")
        assert old.sha == first["sha256"] and old.checked_at is None
        print(dataset.key, "annual replay and conflict OK")
    finally:
        fixture.doCleanups()


def check_month(fixture, dataset):
    period = "2025-01"
    origin = fixture.origin
    job = dict(source=dataset.key, start=period, end=period, max_age_hours=24,
               archive=str(fixture.root), min_free_mib=1)

    def update(body, tag):
        origin.body, origin.tag = body, tag
        return backfill.import_month(fixture.conn, dataset, period,
                                     fixture.root, backfill.Limits())

    original = package("a", "b")
    first = update(original, '"full"')
    assert first["rows_seen"] == 2
    state, _ = maintenance.evaluate(job, {}, False, datetime.now(timezone.utc))
    bad = update(original[:-32], '"truncated"')
    assert bad["download"]["http_status"] == 200 and bad["status"] == "failed"
    assert refresh.previous(fixture.conn, dataset, period).sha == first["sha256"]
    state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert report["alerts"] == {"refresh_failed": 1}
    corrected = update(package("a", "b", amount="110.00"), '"corrected"')
    assert corrected["rows_seen"] == 2 and corrected["content_changed"]
    state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert not report["alerts"]
    assert {"code": "refresh_failed", "event": "resolved"} in report["events"]
    print(dataset.key, "truncated HTTP 200 and recovery OK")

    # Structurally valid ZIP missing a previously observed page, without a tombstone.
    subset = update(package("a", amount="110.00"), '"subset"')
    assert subset["download"]["http_status"] == 200
    _, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    kept = refresh.previous(fixture.conn, dataset, period).sha == corrected["sha256"]
    print(dataset.key, "subset", subset["status"], "kept baseline", kept, "alerts", report["alerts"])
    protected = kept and bool(report["alerts"])

    restored = update(package("a", "b", amount="110.00"), '"restored"')
    assert restored["rows_seen"] == 2
    state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert not report["alerts"]
    # The second member reintroduces the old amount for b at the same timestamp.
    mixed = BytesIO()
    with ZipFile(mixed, "w") as archive:
        archive.writestr("0.atom", feed(entry("a", "110.00")))
        archive.writestr("1.atom", feed(entry("b", "100.10")))
    result = update(mixed.getvalue(), '"mixed"')
    assert result["download"]["http_status"] == 200
    _, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    kept = refresh.previous(fixture.conn, dataset, period).sha == restored["sha256"]
    print(dataset.key, "mixed", result["status"], "kept baseline", kept, "alerts", report["alerts"])
    return protected and kept and bool(report["alerts"])


if __name__ == "__main__":
    import psycopg2
    dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
    with psycopg2.connect(dsn) as db, db.cursor() as cur:
        if not db.info.dbname.endswith("_test"):
            raise SystemExit("requires a disposable _test database")
        cur.execute("SELECT to_regnamespace('procurement')")
        if cur.fetchone()[0] is not None:
            raise SystemExit("requires a fresh database")
    failures = []
    for key in ("placsp_profiles", "placsp_minor"):
        fixture = RefreshTests()
        try:
            fixture.setUp()
            with patch("procurement.inventory.catalogue", side_effect=AssertionError):
                check_year(fixture.conn, DATASETS[key])
                if not check_month(fixture, DATASETS[key]):
                    failures.append(key)
        finally:
            fixture.doCleanups()
    if failures:
        raise SystemExit("Unprotected incomplete or mixed edition: " + ", ".join(failures))
