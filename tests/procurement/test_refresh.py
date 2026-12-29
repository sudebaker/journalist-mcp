"""End-to-end operator checks. Only synthetic monthly ZIPs on loopback."""
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
import uuid
from unittest.mock import patch
from zipfile import ZipFile

from test_acquisition import DATASETS, entry, feed
from procurement import backfill, storage
from procurement.refresh import package_lock


def package(amount):
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.comment = uuid.uuid4().hex.encode()
        z.writestr("fixture.atom", feed(entry(amount=amount)))
    return data.getvalue()


class Origin(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        s = self.server
        tag = self.headers.get("If-None-Match")
        s.requests.append((self.path, tag))
        status = s.error or (304 if tag and tag == s.tag else 200)
        body = s.body if status == 200 else b""
        self.send_response(status)
        if s.tag:
            self.send_header("ETag", s.reply_tag if status == 304 and s.reply_tag else s.tag)
        self.send_header("Last-Modified", "Sat, 01 Feb 2025 05:00:35 GMT")
        if status == 200:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        s.sent += len(body)


@unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "requires disposable PostgreSQL")
class RefreshTests(unittest.TestCase):
    def setUp(self):
        import psycopg2
        self.dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
        self.conn = psycopg2.connect(self.dsn)
        self.addCleanup(self.conn.close)
        storage.migrate(self.conn)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        s = self.origin = HTTPServer(("127.0.0.1", 0), Origin)
        self.addCleanup(s.server_close)
        s.body, s.tag, s.reply_tag = package("100.10"), '"v1"', None
        s.error, s.requests, s.sent = None, [], 0
        threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(s.shutdown)
        self.enterContext(patch("procurement.catalog.HOST", f"http://127.0.0.1:{s.server_port}"))
        self.enterContext(patch.dict(os.environ, PROCUREMENT_DATABASE_URL=self.dsn, no_proxy="127.0.0.1"))
        self.dataset = DATASETS["placsp_minor"]

    def run_cli(self, mode="refresh", expected=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = backfill.main(["placsp_minor", "2025", "--month", "1", "--mode", mode,
                                "--archive-dir", str(self.root)])
        self.assertEqual(rc, expected, out.getvalue())
        events = list(map(json.loads, out.getvalue().splitlines()))
        self.assertEqual(events[-1]["coverage_status"], "unknown")
        return events[1]

    def test_refresh_versions_and_offline_replay(self):
        s = self.origin
        first = self.run_cli()
        self.assertEqual(first["status"], "processed")
        with patch("procurement.archive.read_atom", side_effect=AssertionError):
            same = self.run_cli()
        self.assertEqual((same["status"], same["download"]["http_status"], same["download"]["bytes_received"]),
                         ("already_processed", 304, 0))
        self.assertEqual(s.sent, len(s.body))
        s.body, s.tag = package("110.00"), '"v2"'
        self.assertEqual(len(s.body), first["archive_bytes"])
        second = self.run_cli()
        self.assertTrue(second["content_changed"])
        self.assertNotEqual(first["batch_id"], second["batch_id"])
        self.assertEqual(s.requests[1:], [(s.requests[0][0], '"v1"')]*2)
        s.error = 404
        failed = self.run_cli(expected=1)
        self.assertEqual((failed["freshness"], failed["previous_sha256"]), ("unknown", second["sha256"]))
        for item in (first, second):
            self.assertEqual(hashlib.sha256((self.root/item["sha256"]).read_bytes()).hexdigest(), item["sha256"])
        with patch.object(storage, "PARSER_VERSION", "future"), patch("procurement.analytics.PARSER_VERSION", "future"):
            replay = self.run_cli("replay")
            self.assertEqual((replay["freshness"], replay["status"]), ("not_checked", "processed"))
            self.assertEqual(replay["sha256"], second["sha256"])
        with package_lock(self.conn, self.dataset, "2025-01"):
            self.assertEqual(self.run_cli(expected=1)["error_code"], "PACKAGE_BUSY")
        self.assertEqual(len(s.requests), 4)
        with self.conn, self.conn.cursor() as cur:
            cur.execute("SELECT outcome FROM procurement.package_check WHERE source_url=%s ORDER BY check_id",
                        (self.dataset.package("2025-01"),))
            self.assertEqual([r[0] for r in cur], ["downloaded", "revalidated", "downloaded", "failed"])

    def test_monthly_continuity_both_channels(self):
        from placsp_continuity_smoke import check_month
        for key in ("placsp_profiles", "placsp_minor"):
            with self.subTest(dataset=key):
                check_month(self, DATASETS[key])

    def test_renewal_retains_alert_until_coherent_response(self):
        from datetime import datetime, timezone, timedelta
        from placsp_continuity_smoke import package as pages
        import maintenance

        for key in ("placsp_profiles", "placsp_minor"):
            period = "2025-02"
            dataset = DATASETS[key]
            job = dict(source=key, start=period, end=period, max_age_hours=24,
                       renewal="existing", archive=str(self.root), min_free_mib=1)
            with self.subTest(dataset=key), patch("procurement.inventory.catalogue",
                                                   return_value={dataset.package(period)}):
                self.origin.body, self.origin.tag = pages("a", "b"), '"full"'
                first = backfill.import_month(self.conn, dataset, period, self.root, backfill.Limits())
                now = datetime.now(timezone.utc)
                state, _ = maintenance.evaluate(job, {}, False, now)
                self.origin.body, self.origin.tag = pages("a"), '"partial"'
                for attempt in range(2):
                    state, report = maintenance.evaluate(job, state, True, now + timedelta(days=2))
                    self.assertEqual(report["alerts"], {"refresh_failed": 1, "update_failed": 1})
                    self.assertEqual(state["versions"][period], first["sha256"])
                    self.assertEqual(len(report["events"]), 0 if attempt else 2)
                self.origin.body, self.origin.tag = pages("a", "b", "c"), '"complete"'
                state, report = maintenance.evaluate(job, state, True, datetime.now(timezone.utc))
                self.assertEqual(report["alerts"], {})
                self.assertNotEqual(state["versions"][period], first["sha256"])
                self.assertEqual({e["code"] for e in report["events"] if e["event"] == "resolved"},
                                 {"refresh_failed", "update_failed"})

    def test_scheduled_refresh_one_validated_month(self):
        import maintenance
        from datetime import datetime, timezone, timedelta
        self.run_cli()
        job = dict(source="placsp_minor", start="2025-01", end="2025-01", max_age_hours=24,
                   renewal="existing", archive=str(self.root), min_free_mib=1)
        now = datetime.now(timezone.utc)
        with patch("procurement.inventory.catalogue", return_value={self.dataset.package("2025-01")}):
            state, report = maintenance.evaluate(job, {}, True, now)
            self.assertEqual(report["alerts"], {})
            self.assertEqual(len(self.origin.requests), 1)
            _, report = maintenance.evaluate(job, state, True, now + timedelta(days=2))
        self.assertEqual(report["details"]["attempted"], "2025-01")
        self.assertEqual(self.origin.requests[-1][1], '"v1"')
        self.assertEqual(len(self.origin.requests), 2)
        self.assertEqual(self.origin.sent, len(self.origin.body))

    def test_ambiguous_tag_and_no_strong_validator(self):
        s = self.origin
        self.run_cli()
        s.reply_tag = 'W/"v1"'
        self.assertFalse(self.run_cli()["content_changed"])
        self.assertEqual([tag for _, tag in s.requests], [None, '"v1"', None])
        s.tag = None
        self.run_cli()
        s.body = package("200.10")
        self.assertTrue(self.run_cli()["content_changed"])
        self.assertIsNone(s.requests[-1][1])
        self.assertEqual(s.sent, len(s.body)*4)

    def test_unverified_and_corruption_fail_closed(self):
        body = self.origin.body
        sha = hashlib.sha256(body).hexdigest()
        (self.root/sha).write_bytes(body)
        storage.ingest(self.conn, self.dataset, "2025-01", sha, len(body), "local:sha256:"+sha,
                       self.dataset.package("2025-01"), "local_unverified", [])
        self.assertEqual(self.run_cli("replay", 1)["error_code"], "NO_OFFICIAL_ARCHIVE")
        self.assertEqual(self.run_cli()["status"], "processed")
        (self.root/sha).write_bytes(b"X"*len(body))
        for mode in ("refresh", "replay"):
            self.assertEqual(self.run_cli(mode, 1)["error_code"], "ARCHIVE_INTEGRITY")

    def test_annual_direct_first_and_legacy_conflict(self):
        from procurement import __main__ as cli, annual, refresh
        from procurement.archive import AcquisitionError
        from test_annual import AnnualTests

        for key in ("placsp_profiles", "placsp_minor"):
            with self.subTest(dataset=key):
                fixture = AnnualTests()
                self.addCleanup(fixture.doCleanups)
                fixture.setUp()
                ds = fixture.ds = DATASETS[key]
                fixture.record()
                original, pin = fixture.file.read_bytes(), fixture.pin
                log = fixture.root / "original.log"
                log.write_bytes(fixture.log.read_bytes())
                archive = fixture.root / "archive"

                def direct(body):
                    self.origin.body = body
                    out = io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        rc = cli.main(["ingest", key, "2024", "--download", "--archive-dir", str(archive)])
                    return rc, json.loads(out.getvalue())

                rc, first = direct(original)
                self.assertEqual((rc, first["status"]), (0, "processed"))
                stored = archive / first["sha256"]
                fixture.create(feed(entry("fixture:2")))
                revised = fixture.file.read_bytes()
                with package_lock(self.conn, ds, "2024"):
                    self.assertEqual(direct(revised)[1]["error_code"], "PACKAGE_BUSY")
                self.assertEqual(direct(revised)[1]["error_code"], "ANNUAL_CONFLICT")
                with self.assertRaises(AcquisitionError) as conflict:
                    annual.admit(self.conn, ds, "2024", fixture.file, fixture.log, fixture.pin, archive)
                self.assertEqual(conflict.exception.code, "ANNUAL_CONFLICT")
                self.assertEqual(stored.read_bytes(), original)
                self.assertEqual(direct(original)[1]["status"], "already_processed")

                def replay():
                    result = annual.admit(self.conn, ds, "2024", stored, log, pin, archive)
                    self.assertEqual((result["status"], result["batch_id"]),
                                     ("already_processed", first["batch_id"]))

                replay()
                # Simulate a conflicting official batch left by the former direct importer.
                with self.conn, self.conn.cursor() as cur:
                    cur.execute("""INSERT INTO procurement.batch
                        (dataset_id,period,source_url,archive_sha256,archive_size,archive_locator,
                         parser_version,acquisition_mode,status)
                        SELECT dataset_id,period,source_url,%s,%s,'fixture',parser_version,
                               acquisition_mode,status FROM procurement.batch WHERE batch_id=%s""",
                                (hashlib.sha256(revised).hexdigest(), len(revised), first["batch_id"]))
                before = refresh.previous(self.conn, ds, "2024")
                replay()
                self.assertEqual(refresh.previous(self.conn, ds, "2024"), before)
                self.assertEqual(direct(package("120.00"))[1]["error_code"], "ANNUAL_CONFLICT")
