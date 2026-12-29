"""Timer, durable delivery, isolated renewal and watchdog acceptance."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import test_acquisition
import maintenance as m
import maintenance_schedule as s


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.headers["Idempotency-Key"], body))
        self.send_response(self.server.code)
        self.end_headers()


class Schedule(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = datetime(2026, 3, 5, tzinfo=timezone.utc)
        self.job = dict(source="bdns", start="2025-01-01", end="2025-01-03",
                        impact_region=77, warning_hours=24)
        self.cfg = dict(job=self.job, interval_minutes=15, deadline_minutes=30, apply=False)
        self.sig = s.sha256(s.encoded(self.cfg)).hexdigest()

    def tick(self, alerts, minutes=0):
        with patch.object(m, "inspect", return_value=({"private": "do-not-send"}, alerts)):
            return s.tick(self.cfg, self.root, self.sig, self.now + timedelta(minutes=minutes))

    def notify(self, minutes, target=None):
        return s.notify(self.cfg, self.root, self.sig, self.now + timedelta(minutes=minutes), target)

    def state(self):
        return json.loads((self.root / "schedule.json").read_bytes())

    def test_catch_up_after_both_timers_stopped(self):
        self.tick({})
        self.tick({}, 31)
        self.assertEqual([msg["events"] for msg in self.state()["queue"]], [
            [dict(code="missed_run", event="opened")],
            [dict(code="missed_run", event="resolved")],
        ])

    def test_delivery_retry_and_recovery(self):
        srv = HTTPServer(("127.0.0.1", 0), Receiver)
        srv.calls, srv.code = [], 503
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, kwargs=dict(poll_interval=.02), daemon=True).start()
        self.enterContext(patch.dict(os.environ, MAINTENANCE_WEBHOOK=f"http://127.0.0.1:{srv.server_port}/",
                                     MAINTENANCE_WEBHOOK_TOKEN="fixture-only"))
        self.assertEqual(self.tick({"expired": 2})["pending"], 1)
        self.assertEqual(self.tick({}, 1)["status"], "not_due")
        self.assertEqual(self.notify(1, "webhook")["status"], "delivery_failed")
        self.assertEqual(self.notify(1, "webhook")["sent"], 0)
        self.assertEqual(self.tick({"expired": 3}, 15)["pending"], 1)
        self.assertEqual(self.tick({}, 30)["pending"], 2)
        srv.code = 204
        self.assertEqual(self.notify(31, "webhook")["sent"], 2)
        self.assertEqual(self.notify(32, "webhook")["pending"], 0)
        self.assertEqual(srv.calls[0], srv.calls[1])
        self.assertEqual([body["events"][0]["event"] for _, body in srv.calls], ["opened", "opened", "resolved"])
        for key, body in srv.calls:
            self.assertEqual(key, body["id"])
            self.assertNotIn("do-not-send", str(body))
            self.assertNotIn("fixture-only", str(body))
        self.assertEqual((self.root / "schedule.json").stat().st_mode & 0o777, 0o600)

    def test_overdue_even_while_busy(self):
        self.tick({})
        with s.lock(self.root / "worker.lock"):
            with self.assertRaises(BlockingIOError):
                self.tick({}, 31)
            self.assertTrue(self.notify(31)["overdue"])
            self.assertEqual(self.notify(32)["pending"], 1)
        self.assertEqual(self.tick({}, 33)["pending"], 2)
        self.assertFalse(self.notify(34)["overdue"])
        self.assertEqual([x["events"][0]["event"] for x in self.state()["queue"]], ["opened", "resolved"])
        with self.assertRaises(ValueError):
            s.tick(self.cfg, self.root, "different", self.now)

    def test_queue_pressure_and_no_secret_leak(self):
        with patch.object(s, "MAX_PENDING", 4):
            self.tick({"expired": 1})
            self.tick({}, 15)
            self.assertEqual(self.tick({}, 30)["status"], "queue_full")
        with patch.dict(os.environ, MAINTENANCE_WEBHOOK="http://example.invalid/"), patch("requests.Session.post") as post:
            self.assertEqual(self.notify(16, "webhook")["pending"], 2)
            post.assert_not_called()

    def test_explicit_scope(self):
        with self.assertRaises(ValueError):
            s.validate_policy(dict(self.cfg, apply=True))
        s.validate_policy(dict(self.cfg, apply=True, job=dict(self.job, renewal="existing")))
        with self.assertRaises(ValueError):
            s.validate_policy(dict(self.cfg, interval_minutes=1))
        with self.assertRaises(ValueError):
            s.validate_policy(dict(self.cfg, apply="true"))

    def test_cli_missed_run_without_database(self):
        config = self.root / "config"
        config.write_bytes(s.encoded(self.cfg))
        cmd = [sys.executable, "-m", "maintenance_schedule"]
        env = dict(PYTHONPATH=str(Path(m.__file__).parent))
        for action in ("status", "notify", "notify"):
            p = subprocess.run(cmd + [action, config, "--state-dir", self.root], env=env,
                               capture_output=True, timeout=10)
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertEqual(json.loads(p.stdout)["pending"], int(action == "notify"))

        for args, code in [(["tick"], 2), (["tick"], 2), (["notify", "--channel", "stdout"], 2)]:
            p = subprocess.run(cmd + args + [config, "--state-dir", self.root], env=env,
                               capture_output=True, timeout=10)
            self.assertEqual(p.returncode, code, p.stderr)
            messages = [json.loads(line) for line in p.stdout.splitlines()]
            self.assertIn("unavailable", messages[-1].get("report", messages[-1])["alerts"])
        self.assertEqual(messages[-1]["pending"], 0)
        self.assertEqual(messages[-1]["sent"], 3)

    def test_placsp_no_blind_download(self):
        job = dict(source="placsp_minor", start="2025-01", end="2025-01", max_age_hours=24,
                   renewal="existing", archive=str(self.root), min_free_mib=1)
        row = dict(period="2025-01", replay="blocked", issues=["absent"])
        with patch.object(m, "packages", return_value=(dict(packages=[row]), {})), \
                patch("procurement.inventory.catalogue", return_value=None) as catalogue, \
                patch("procurement.backfill.import_month") as download:
            m.inspect(job, {}, True, self.now)
            catalogue.assert_not_called()
            _, alerts = m.inspect(dict(job, renewal="extend"), {}, True, self.now)
            self.assertIn("listing_unconfirmed", alerts)
            catalogue.reset_mock()
            row["issues"] = ["historical_missing"]
            m.inspect(job, {}, True, self.now)
            catalogue.assert_not_called()
            row["issues"].append("refresh_due")
            m.inspect(job, {}, True, self.now)
            catalogue.assert_called_once()
            row["issues"] = ["local_unverified_only"]
            m.inspect(dict(job, renewal="extend"), {}, True, self.now)
            download.assert_not_called()

    def test_renewal_fails_closed_and_rotates(self):
        scope = dict(day_counts={}, date_from=self.job["start"], date_to=self.job["end"],
                     date_basis="grant_date", impact_region_id=77, checked_at=self.now.isoformat(),
                     alerts=dict(expiring=dict(days=2, ranges=[dict(start="2025-01-01", end="2025-01-02")])))
        job = dict(self.job, renewal="existing")
        with patch("bdns.coverage.audit", return_value=scope), patch("psycopg2.connect"), \
                patch.dict(os.environ, BDNS_WRITE_DSN="fixture"), \
                patch("bdns.history.update", side_effect=[ValueError(), {}]) as update:
            state, out = m.evaluate(job, {}, True, self.now)
            self.assertIn("update_failed", out["alerts"])
            state, out = m.evaluate(job, state, True, self.now)
            self.assertIn("update_failed", out["alerts"])
            self.assertEqual(state["cursor"], "2025-01-02")
            self.assertTrue(update.call_args.kwargs["require_complete"])
