import contextlib
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from test_acquisition import DATASETS
from procurement import __main__ as cli, inventory


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ds = DATASETS["placsp_minor"]
        self.period = "2025-01"
        self.url = self.ds.package(self.period)
        self.sha = hashlib.sha256(b"zip").hexdigest()
        self.file = self.root/self.sha
        self.file.write_bytes(b"zip")
        self.checked = datetime(2025, 2, 1, tzinfo=timezone.utc)

    def classify(self, old=None, batches=(), check=None, links=None):
        cur = MagicMock()
        cur.fetchone.side_effect = [old, check]
        cur.fetchall.return_value = batches
        row = inventory.metadata(cur, self.ds, self.period)
        return inventory.classify(row, self.root, links)

    def test_failed_attempt_preserves_validation_and_parser_replay(self):
        versions = [("official", "processed", "old", self.sha, True, 3, True),
                    ("local_unverified", "processed", inventory.PARSER_VERSION, self.sha, True, 3, True)]
        old = (self.sha, 3, '"etag"', self.checked, 1)
        row = self.classify(old, versions, ("failed", self.checked))
        self.assertEqual(row["last_verified_at"], self.checked.isoformat())
        self.assertEqual(row["remote_validation"], "unknown")
        self.assertEqual(row["local_unverified"], {"processed": 1})
        self.assertEqual((row["replay"], row["refresh"]), ("parse", "conditional_get"))
        self.assertEqual(row["estimated_full_download_bytes"], 3)
        self.file.write_bytes(b"bad")
        row = self.classify(old, versions, ("downloaded", self.checked))
        self.assertEqual(row["remote_validation"], "known_at_date")
        self.assertEqual((row["archive"], row["refresh"], row["replay"]), ("corrupt", "repair_archive", "blocked"))
        self.file.unlink()
        row = self.classify(old, versions)
        self.assertEqual((row["archive"], row["refresh"]), ("missing", "download"))

    def test_unavailable_not_listed_or_unverified(self):
        for status, mode, expected in [
            ("failed", "official", "failed"), ("processing", "official", "pending"),
            ("processed", "local_unverified", "local_unverified_only")]:
            row = self.classify(batches=[(mode, status, "3", self.sha, True, 3, True)])
            self.assertEqual(row["state"], expected)
            self.assertIsNone(row["url"])
            self.assertEqual(row["replay"], "blocked")
        self.assertEqual(self.classify(check=("failed", self.checked))["state"], "failed")
        self.assertEqual(self.classify(links=set())["refresh"], "confirm_listing")
        self.assertIsNone(self.classify(links={self.url})["estimated_full_download_bytes"])

    def test_only_distinct_accepted_local_history_for_exact_url(self):
        old = ("a"*64, 3, None, self.checked, 1)
        batches = [
            ("official", "processed", "3", old[0], True, 3, True),
            ("official", "processed", "2", self.sha, True, 3, True),
            ("official", "processed", "3", self.sha, True, 3, True),
            ("official", "failed", "3", "b"*64, True, 3, True),
            ("local_unverified", "processed", "3", "c"*64, True, 3, True),
            ("official", "processed", "3", "d"*64, False, 3, True),
            ("official", "processed", "3", "e"*64, True, 3, False),
        ]
        row = self.classify(old, batches)
        self.assertEqual(row["archive"], "missing")
        self.assertEqual(row["historical_archives"], [dict(sha256=self.sha, archive="verified")])
        self.file.unlink()
        self.file.symlink_to(self.root / "absent")
        self.assertEqual(self.classify(old, batches)["historical_archives"][0]["archive"], "unsafe")
        batches.append(("official", "processed", "1", self.sha, True, 4, True))
        self.assertEqual(self.classify(old, batches)["historical_archives"][0]["archive"], "inconsistent")
        self.assertEqual(inventory.integrity(self.root, "../invalid", 3), "unsafe")

    def test_exact_html_links_only(self):
        with patch.object(inventory, "build_opener") as build:
            request = build.return_value.open
            response = request.return_value.__enter__.return_value
            response.status = 200
            response.headers.get_content_type.return_value = "text/html"
            response.read.return_value = f'<a href=" {self.url} ">link</a>'.encode()
            self.assertEqual(inventory.catalogue(self.ds), {self.url})
            self.assertEqual(request.call_count, 1)
            self.assertEqual(request.call_args.args[0].full_url, self.ds.documentation)
            request.side_effect = TimeoutError
            self.assertIsNone(inventory.catalogue(self.ds))

    def test_cli_read_only_cross_year_and_legacy(self):
        with patch.object(inventory, "connect") as connect, patch.object(inventory, "catalogue") as html:
            conn = connect.return_value
            cur = conn.cursor.return_value.__enter__.return_value
            cur.fetchone.return_value = None
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["plan", self.ds.key, self.period]), 0)
            connect.assert_not_called()
            self.assertEqual(json.loads(out.getvalue())["url"], self.url)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(["plan", self.ds.key, "2024-12", "--through", self.period,
                                           "--also", "placsp_profiles", "--archive-dir", str(self.root)]), 0)
            plan = json.loads(out.getvalue())
            self.assertEqual([g["states"] for g in plan["datasets"]], [{"absent": 2}]*2)
            self.assertIn("2024-12", inventory.human(plan))
            conn.set_session.assert_called_once_with(readonly=True, isolation_level="REPEATABLE READ")
            conn.close.assert_called_once()
            html.assert_not_called()
        for start, end in [("2025-02", self.period), ("2022-01", self.period), ("2025", self.period)]:
            with self.assertRaises(ValueError):
                inventory.months(self.ds, start, end)
