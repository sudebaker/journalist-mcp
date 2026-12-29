"""Offline acceptance of incremental jobs and incident lifecycle."""
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_rpc_cat import KEY, row, rpc
import maintenance as m


class Maintenance(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.now = datetime.now(timezone.utc) + timedelta(days=2)
        records = []
        self.rows = [row(i) for i in "ABCD"]
        with patch.object(rpc, "download", return_value=m.encoded(self.rows)):
            rpc.capture(self.root, KEY, records)
        body = m.encoded(records)
        pin = sha256(body).hexdigest()
        (self.root / pin).write_bytes(body)
        self.job = dict(source="rpc_cat", source_id=KEY, base_sha256=pin,
                        archive=str(self.root), min_free_mib=1, max_age_hours=24)

    def test_incomplete_success_and_recovery(self):
        state = {}
        # HTTP success with A,B from v1 and D from v2, then a same-size ID swap.
        for n, rows in enumerate(([self.rows[i] for i in (0, 1, 3)],
                                  self.rows[:3] + [row("E")], [], self.rows * 2,
                                  self.rows + [row("E")] * 40)):
            with patch.object(rpc, "download", return_value=m.encoded(rows)) as fetch:
                state, out = m.evaluate(self.job, state, True, self.now)
                self.assertEqual(fetch.call_count, 1)
            self.assertEqual(out["alerts"], {"integrity": 1})
            self.assertEqual(len(out["events"]), int(n == 0))
            self.assertEqual(state["accepted"], self.job["base_sha256"])
            self.assertNotEqual(state["verified_at"], state["checked_at"])
        state, out = m.evaluate(self.job, state, False, self.now)
        self.assertEqual(out["events"], [])
        self.assertIn("integrity", out["alerts"])
        with patch.object(rpc, "download", return_value=m.encoded(self.rows + [row("E")])) as fetch:
            state, out = m.evaluate(self.job, state, True, self.now)
            self.assertEqual(out["events"], [dict(code="integrity", event="resolved"),
                                             dict(code="rpc_cat", event="version_added",
                                                  sha256=state["accepted"])])
            self.assertEqual(len(json.loads((self.root / state["accepted"]).read_bytes())), 2)
            state, out = m.evaluate(self.job, state, True, self.now)
            self.assertFalse(out["alerts"])
            self.assertEqual(fetch.call_count, 1)
            later = self.now + timedelta(days=2)
            state, out = m.evaluate(self.job, state, True, later)
            self.assertEqual(out["details"]["outcome"], "unchanged")
            self.assertEqual(state["verified_at"], later.isoformat())
        with patch.object(rpc, "download", return_value=m.encoded(self.rows)):
            after, out = m.evaluate(self.job, state, True, later + timedelta(days=2))
            self.assertEqual(after["accepted"], state["accepted"])
            self.assertEqual(after["verified_at"], state["verified_at"])
            self.assertIn("integrity", out["alerts"])

    def test_no_false_recovery_or_secrets(self):
        with patch.object(rpc, "download", side_effect=OSError("private-dsn")):
            state, out = m.evaluate(self.job, {"alerts": {"integrity": 1}}, True, self.now)
        self.assertNotIn("private-dsn", str(out))
        self.assertEqual(state["alerts"], {"unavailable": 1, "integrity": 1})
        self.assertNotIn("last_audit", state)
        with patch.object(rpc, "download") as fetch:
            job = dict(self.job, min_free_mib=2**60)
            _, out = m.evaluate(job, state, True, self.now)
            fetch.assert_not_called()
            self.assertIn("low_space", out["alerts"])
            self.assertIn("integrity", out["alerts"])

    def test_placsp_scope_and_freshness(self):
        job = dict(source="placsp_minor", start="2025-01", end="2025-03",
                   max_age_hours=24, archive=str(self.root), min_free_mib=1)
        m.validate(job)
        with self.assertRaises(KeyError):
            m.validate(dict(job, source="placsp_aggregated"))
        base = dict(state="processed", archive="verified", replay="already_processed",
                    last_attempt="revalidated", remote_validation="known_at_date",
                    last_verified_at=self.now.isoformat(), sha256="a"*64, refresh="conditional_get")
        rows = [dict(base, period="2025-01"), dict(base, period="2025-02", archive="corrupt"),
                dict(base, period="2025-03", last_attempt="failed", replay="parse")]
        with patch("procurement.inventory.inventory", return_value={"datasets": [{"packages": rows}]}) as inv:
            state, out = m.evaluate(job, {}, False, self.now + timedelta(days=1))
            inv.assert_called_once_with(["placsp_minor"], "2025-01", "2025-03", self.root, False)
            self.assertEqual(out["alerts"], dict(archive_corrupt=1, refresh_due=1,
                                                  replay_due=1, refresh_failed=1))

            rows[0]["sha256"] = rows[1]["sha256"] = "b"*64
            _, out = m.evaluate(job, state, False, self.now + timedelta(days=1))
            self.assertEqual([e["period"] for e in out["events"]], ["2025-01"])

    def test_declared_removals_only_cover_exact_missing_historical_object(self):
        decision = dict(period="2025-01", sha256="a"*64, decision_sha256="b"*64)
        job = dict(source="placsp_profiles", start="2025-01", end="2025-02",
                   max_age_hours=24, archive=str(self.root), min_free_mib=1,
                   historical_removals=[decision])
        m.validate(job)
        for invalid in ([decision, decision], [dict(decision, period="2025-13")],
                        [dict(decision, sha256="*")], [dict(decision, decision_sha256="")]):
            with self.assertRaises(ValueError):
                m.validate(dict(job, historical_removals=invalid))
        base = dict(state="processed", archive="missing", replay="blocked",
                    last_verified_at=None, sha256="a"*64, refresh="download")
        history = [dict(sha256=sha, archive="missing") for sha in ("a"*64, "c"*64)]
        rows = [dict(base, period="2025-01", sha256="d"*64, historical_archives=history),
                dict(base, period="2025-02", sha256="d"*64, historical_archives=history)]
        with patch("procurement.inventory.inventory", return_value={"datasets": [{"packages": rows}]}):
            _, out = m.evaluate(job, {}, False, self.now)
            self.assertEqual(out["alerts"], {"archive_missing": 2, "historical_missing": 3})
            rows[0] = dict(base, period="2025-01")
            _, out = m.evaluate(job, {}, False, self.now)
            self.assertEqual(out["alerts"], {"archive_missing": 2, "historical_missing": 2})

    def test_borme_rotates_and_skips_accounted_days(self):
        job = dict(source="borme", start="2025-01-02", end="2025-01-05",
                   province="09", archive=str(self.root), min_free_mib=1, offline=True)
        m.validate(job)
        plan = dict(days=dict(no_issue=1, no_document=1, failed=1, pending=1),
                    coverage="partial", selected=[dict(day="2025-01-03"), dict(day="2025-01-05")])
        with patch.dict(m.os.environ, BORME_READ_DSN="fixture", BORME_ARCHIVE=str(self.root)), \
                patch("psycopg2.connect"), patch("borme_search.archive.lookup", return_value=plan), \
                patch.object(m.subprocess, "run") as run:
            run.return_value.returncode = 2
            run.return_value.stdout = b'{"requests":0,"processed":[]}'
            state, out = m.evaluate(job, {}, True, self.now)
            self.assertEqual(state["cursor"], "2025-01-03")
            self.assertEqual(out["alerts"], {"pending": 1, "failed": 1})
            state, out = m.evaluate(job, state, True, self.now)
            self.assertEqual(state["cursor"], "2025-01-05")
            self.assertEqual(run.call_args.args[0][-3:], ["--max-days", "1", "--offline"])
            self.assertEqual(out["events"], [])

    def test_cli_watchdog_and_scope(self):
        path = self.root / "job"
        path.write_bytes(m.encoded(self.job))

        def call(action):
            with patch.object(sys, "argv", ["maintenance", action, str(path),
                                            "--state-dir", str(self.root)]), redirect_stdout(io.StringIO()) as out:
                code = m.main()
                return code, json.loads(out.getvalue())

        self.assertEqual(call("check")[1]["alerts"], {"missed_run": 1})
        self.assertEqual(call("plan")[0], 0)
        file = self.root / "state.json"
        self.assertFalse(file.exists())
        self.assertEqual(call("run")[0], 0)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(call("check")[0], 0)
        path.write_bytes(m.encoded(dict(self.job, source_id="0000000001:OTHER")))
        with self.assertRaises(ValueError):
            call("run")
