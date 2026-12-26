"""Bounded operator alerts and the same local scope in research results."""
from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_acquisition
from bdns import coverage, history, local
from procurement import bdns_scope


class Coverage(unittest.TestCase):
    def test_daily_scope_and_disjoint_alerts(self):
        first = date(2024, 12, 31)
        states = ["partial", "partial", "failed", "expired", "partial", "partial", "partial"]
        days = {str(first + timedelta(days=i)): dict(state=s, impact_region_id=77)
                for i, s in enumerate(states)}
        days["2024-12-31"].update(filter_pages_read=True)
        days["2025-01-01"].update(filter_pages_read=True)
        days["2025-01-04"].update(mixed=True)
        days["2025-01-05"].update(impact_region_id=78)
        report = coverage.summarize(first, date(2025, 1, 7), days, {"2025-01-01"},
                                    check_scope=True, region=77)
        self.assertEqual(report["day_counts"]["scope_conflict"], 1)
        self.assertEqual(report["attention_days"], 7)
        self.assertEqual(set(report["alerts"]), {"missing", "failed", "partial", "expired",
                                                 "expiring", "mixed", "scope_conflict"})
        self.assertEqual(report["day_counts"]["filtered_pages_read"], 2)
        self.assertEqual(report["alerts"]["expiring"]["ranges"],
                         [dict(start="2025-01-01", end="2025-01-01")])

    def test_retention_boundary_and_missing_reader(self):
        day = date(2022, 12, 31)
        report = coverage.summarize(day, day, {str(day): dict(state="pages_read")},
                                    {str(day)}, horizon_year=2027)
        self.assertEqual(list(report["alerts"]), ["leaving_window"])
        cmd = [sys.executable, "-m", "bdns.coverage", "--start", str(history.today()),
               "--end", str(history.today()), "--unfiltered"]
        env = {"PYTHONPATH": str(test_acquisition.ROOT / "tools"), "BDNS_WRITE_DSN": "unused"}
        run = subprocess.run(cmd, env=env, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(json.loads(run.stdout)["status"], "unavailable")
        self.assertNotIn(b"unused", run.stdout + run.stderr)

    def test_gaps_beyond_sample_and_leap_day(self):
        start = date(2024, 1, 1)
        days = {str(start + timedelta(days=i)): dict(state="pages_read")
                for i in range(366) if i < 10 or i % 2 == 0}
        result = coverage.summarize(start, date(2024, 12, 31), days, set(), limit=3)
        gap = result["alerts"]["missing"]
        self.assertEqual((gap["days"], len(gap["ranges"]), gap["omitted_ranges"]), (178, 3, 175))
        self.assertEqual(coverage.ranges(["2024-03-01","2024-02-29"]),
                         [dict(start="2024-02-29", end="2024-03-01")])

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "requires disposable DB")
    def test_read_only_plan_and_text(self):
        import psycopg2
        dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
        conn = psycopg2.connect(dsn)
        self.addCleanup(conn.close)
        day = history.today() - timedelta(days=100)
        first = day - timedelta(days=12)
        with conn, conn.cursor() as cur:
            cur.execute(Path(history.__file__).with_suffix(".sql").read_text())
            cur.execute("""INSERT INTO bdns.snapshot(day,state,manifest,captured)
                SELECT %s::date - i,'partial', '{"impact_region_id":77,"filter_pages_read":true}',
                       now() - CASE i WHEN 1 THEN interval '8 days' WHEN 2 THEN interval '150 hours'
                       ELSE interval '1 hour' END FROM generate_series(0,12) i
                RETURNING id""", (day,))
            ids = [row[0] for row in cur.fetchall()]
        def clear():
            with conn, conn.cursor() as cur:
                cur.execute("DELETE FROM bdns.snapshot WHERE id=ANY(%s)", (ids,))
        self.addCleanup(clear)
        with patch.dict(os.environ, BDNS_READ_DSN=dsn):
            with patch.object(history, "fetch", side_effect=AssertionError):
                health = coverage.audit(first, day, 77, 24)
                self.assertEqual(health["attention_days"], 2)
                self.assertEqual(health["alerts"]["expired"]["days"], 1)
                self.assertEqual(health["alerts"]["expiring"]["days"], 1)
                self.assertEqual(coverage.audit(day, day, 77, 24)["status"], "ok")
                self.assertIn("scope_conflict", coverage.audit(day, day, None, 24)["alerts"])
                data = local.lookup("B12345674", str(first), str(day), 1, None)
                self.assertIn("captura caducada", data["content"][0]["text"])
                self.assertIn(str(day-timedelta(days=1)), data["content"][0]["text"])
                self.assertEqual(data["structured_content"]["coverage"], "partial")
                import time
                scope, _ = bdns_scope.batch(["B12345674"], str(first), str(day), 1, time.monotonic()+10)
                self.assertEqual(scope["capture_health"]["alerts"], health["alerts"])
            cmd = [sys.executable, "-m", "bdns.coverage", "--start", str(first), "--end", str(day),
                   "--impact-region", "77"]
            env = {"PYTHONPATH": str(test_acquisition.ROOT/"tools"),"BDNS_READ_DSN":dsn}
            run = subprocess.run(cmd, env=env, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(json.loads(run.stdout)["attention_days"], 2)
            self.assertNotIn(b"B12345674", run.stdout)
            self.assertEqual(coverage.audit(first, day, 77, 1)["attention_days"], 1)
