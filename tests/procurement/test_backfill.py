import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from procurement import backfill
from procurement.catalog import DATASETS


class BackfillTests(unittest.TestCase):
    def test_calendar_and_subset(self):
        ds = DATASETS["placsp_minor"]
        self.assertEqual(len(backfill.periods_for(ds, 2025)), 12)
        self.assertEqual(backfill.periods_for(ds, 2025, [3, 1, 3]), ["2025-01", "2025-03"])
        with self.assertRaises(ValueError):
            backfill.periods_for(DATASETS["placsp_buyers"], 2025)
        with self.assertRaises(ValueError):
            backfill.periods_for(ds, 2025, [13])

    def test_open_publication_year(self):
        from datetime import date
        ds = DATASETS["placsp_minor"]
        with patch.object(backfill, "date") as calendar:
            calendar.today.return_value = date(2025, 2, 10)
            self.assertEqual(backfill.periods_for(ds, 2025), ["2025-01", "2025-02"])
            with patch.object(backfill.analytics, "fetch", return_value=([], [])):
                report = backfill.yearly_summary(object(), ds, 2025, "ES412")
        self.assertTrue(report["publication_year_in_progress"])
        self.assertEqual(report["award_to"], "2025-12-31")

    def test_annual_report_requests_all_months_and_marks_missing(self):
        ds = DATASETS["placsp_minor"]
        with patch.object(backfill.analytics, "fetch", return_value=([], ["2025-01", "2025-03"])) as fetch:
            result = backfill.yearly_summary(object(), ds, 2025, "ES412")
        self.assertEqual(len(fetch.call_args.args[1]["periods"]), 12)
        self.assertEqual(result["eligible_award_observations"], 0)
        self.assertEqual(len(result["missing_periods"]), 10)
        self.assertEqual(result["coverage_status"], "unknown")
        self.assertNotIn("top_suppliers", result)

    def test_failure_does_not_stop_next_month(self):
        conn = MagicMock()
        output = io.StringIO()
        with patch.object(backfill, "connect", return_value=conn), \
             patch.object(backfill, "import_month", side_effect=[
                 dict(period="2025-01", status="failed"),
                 dict(period="2025-02", status="processed")]) as imp, \
             patch.object(backfill, "yearly_summary", return_value={"missing_periods": ["2025-01"]}), \
             contextlib.redirect_stdout(output):
            rc = backfill.main(["placsp_minor", "2025", "--month", "1", "--month", "2",
                                "--archive-dir", "/tmp/not-used"])
        self.assertEqual(rc, 1)
        self.assertEqual(imp.call_count, 2)
        report = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(report["failed_attempt_periods"], ["2025-01"])
        self.assertEqual(report["status"], "partial")
        conn.close.assert_called_once()

    def test_download_failure_has_explicit_month_and_no_ingest(self):
        with patch.object(backfill, "package_lock"), patch.object(backfill, "previous", return_value=None), \
             patch.object(backfill, "stage", side_effect=TimeoutError), \
             patch.object(backfill, "ingest") as ing:
            result = backfill.import_month(MagicMock(), DATASETS["placsp_minor"], "2025-01",
                                           Path("/tmp/not-used"), backfill.Limits())
        self.assertEqual(result["period"], "2025-01")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_kind"], "TimeoutError")
        ing.assert_not_called()

    def test_selected_already_processed_is_success_but_year_remains_partial(self):
        conn = MagicMock()
        output = io.StringIO()
        with patch.object(backfill, "connect", return_value=conn), \
             patch.object(backfill, "import_month", return_value={"period":"2025-01","status":"already_processed"}), \
             patch.object(backfill, "yearly_summary", return_value={"missing_periods":["2025-02"]}), \
             contextlib.redirect_stdout(output):
            rc = backfill.main(["placsp_minor","2025","--month","1","--archive-dir","/tmp/not-used"])
        report=json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(rc,0)
        self.assertEqual(report["status"],"partial")
        self.assertEqual(report["attempted_status"],"complete")
        self.assertEqual(report["missing_attempted_periods"],[])
