"""Exercise R2 on an empty disposable PostgreSQL database and a loopback origin."""
from datetime import datetime, timezone
from io import BytesIO
import os
from unittest.mock import patch
from zipfile import ZipFile

from test_acquisition import DATASETS, NS, entry, feed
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

    empty = BytesIO()
    with ZipFile(empty, "w") as archive:
        archive.writestr("0.atom", feed())
    assert update(empty.getvalue(), '"empty"')["error_code"] == "PACKAGE_INCOMPLETE"
    assert refresh.previous(fixture.conn, dataset, period) is None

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

    # Keep the entire reference (including the validator and check time) until
    # a coherent response arrives. Repeated failures must not reopen an alert.
    baseline = refresh.previous(fixture.conn, dataset, period)
    assert baseline.sha == corrected["sha256"]
    assert baseline.etag == '"corrected"'

    def reject(body, tag, code, *, opening=False):
        nonlocal state
        result = update(body, tag)
        assert result["download"]["http_status"] == 200
        assert result["status"] == "failed" and result["error_code"] == code
        assert result["freshness"] == "unknown"
        assert result["previous_sha256"] == baseline.sha
        assert refresh.previous(fixture.conn, dataset, period) == baseline
        state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
        assert report["alerts"] == {"refresh_failed": 1}
        assert report["events"] == ([{"code": "refresh_failed", "event": "opened"}] if opening else [])
        assert state["versions"][period] == baseline.sha
        assert origin.requests[-1][1] == baseline.etag

    reject(package("a", amount="110.00"), '"subset"', "PACKAGE_INCOMPLETE", opening=True)
    # A new ID cannot compensate for a missing ID, even at equal row count.
    reject(package("a", "c", amount="110.00"), '"replacement"', "PACKAGE_INCOMPLETE")
    earlier = BytesIO()
    with ZipFile(earlier, "w") as archive:
        archive.writestr("0.atom", feed(entry("a", "110.00"),
                                       entry("b", "90.00").replace("2025-01-02", "2025-01-01")))
    reject(earlier.getvalue(), '"earlier"', "PACKAGE_INCOMPLETE")
    reject(original, '"recycled"', "PACKAGE_REVERTED")
    # Same timestamp, but b is from the superseded edition.
    mixed = BytesIO()
    with ZipFile(mixed, "w") as archive:
        archive.writestr("0.atom", feed(entry("a", "110.00")))
        archive.writestr("1.atom", feed(entry("b", "100.10")))
    reject(mixed.getvalue(), '"mixed"', "PACKAGE_REVERTED")
    with fixture.conn, fixture.conn.cursor() as cur:
        cur.execute("""SELECT count(*) FROM procurement.occurrence o
                       JOIN procurement.batch b USING (batch_id)
                       WHERE b.source_url = %s AND b.status = 'failed'""",
                    (dataset.package(period),))
        assert cur.fetchone() == (0,)
    print(dataset.key, "incomplete, replaced, recycled and mixed editions rejected")

    requests = len(origin.requests)
    replay = backfill.import_month(fixture.conn, dataset, period, fixture.root,
                                   backfill.Limits(), mode="replay")
    assert len(origin.requests) == requests and replay["sha256"] == baseline.sha
    assert replay["status"] == "already_processed"
    state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert report["alerts"] == {"refresh_failed": 1} and not report["events"]

    # Pagination can change and a previously rejected new ID can now be admitted.
    recovered = update(package("b", "a", "c", amount="110.00"), '"recovered"')
    assert recovered["status"] == "processed" and recovered["rows_seen"] == 3
    assert recovered["previous_sha256"] == baseline.sha
    accepted = refresh.previous(fixture.conn, dataset, period)
    assert accepted.sha == recovered["sha256"] and accepted.etag == '"recovered"'
    state, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert not report["alerts"] and state["versions"][period] == accepted.sha
    assert {"code": "refresh_failed", "event": "resolved"} in report["events"]
    assert update(origin.body, origin.tag)["outcome"] == "revalidated"
    _, report = maintenance.evaluate(job, state, False, datetime.now(timezone.utc))
    assert not report["alerts"] and not report["events"]
    withdrawal = BytesIO()
    tombstone = f'<at:deleted-entry xmlns:at="{NS["at"]}" ref="b" when="2025-01-03T00:00:00Z"/>'
    with ZipFile(withdrawal, "w") as archive:
        archive.writestr("single.atom", feed(entry("a", "110.00"), tombstone, entry("c", "110.00")))
    final = update(withdrawal.getvalue(), '"withdrawal"')
    assert final["status"] == "processed" and final["rows_seen"] == 3
    assert refresh.previous(fixture.conn, dataset, period).sha == final["sha256"]
    print(dataset.key, "offline replay, coherent recovery, revalidation and explicit withdrawal OK")


if __name__ == "__main__":
    import psycopg2
    dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
    with psycopg2.connect(dsn) as db, db.cursor() as cur:
        if not db.info.dbname.endswith("_test"):
            raise SystemExit("requires a disposable _test database")
        cur.execute("SELECT to_regnamespace('procurement')")
        if cur.fetchone()[0] is not None:
            raise SystemExit("requires a fresh database")
    for key in ("placsp_profiles", "placsp_minor"):
        fixture = RefreshTests()
        try:
            fixture.setUp()
            with patch("procurement.inventory.catalogue", side_effect=AssertionError):
                check_year(fixture.conn, DATASETS[key])
                check_month(fixture, DATASETS[key])
        finally:
            fixture.doCleanups()
