import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from test_acquisition import entry, feed
from procurement import execution_index as idx, query, execution


class IndexTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dest = self.root / "index"
        self.path = self.root / "data.zip"
        mod = """<cac:ContractModification><cbc:ID>1</cbc:ID>
        <cac:ContractModificationLegalMonetaryTotal>
        <cbc:TaxExclusiveAmount currencyID="EUR">-12.40</cbc:TaxExclusiveAmount>
        </cac:ContractModificationLegalMonetaryTotal></cac:ContractModification>"""
        row = entry()
        i = row.rindex("</", 0, row.rindex("ContractFolderStatus>"))
        row = row[:i] + mod*2 + row[i:]
        with ZipFile(self.path, "w", ZIP_DEFLATED) as z:
            z.writestr("a.atom", feed(entry("plain") + row))
            z.writestr("b.atom", feed(row))
        self.pin = idx.digest(self.path.read_bytes())
        self.ds = "placsp_profiles"
        self.q = dict(dataset=self.ds, period="2025-01", periods=["2025-01"], source_id="fixture:1")
        self.args = dict(dataset=self.ds, period="2025-01", modifications_only=True)

    def scan(self, period="2025-01", expected=3):
        return idx.scan(self.path, self.ds, period, self.pin, expected, self.dest)

    def configure(self, item):
        pin = idx.manifest(self.dest, [item])
        env = patch.dict(os.environ, EXECUTION_INDEX_FILE=str(self.dest / pin), EXECUTION_INDEX_SHA256=pin)
        env.start()
        self.addCleanup(env.stop)

    def test_duplicates_and_official_scope(self):
        item = self.scan()
        self.configure(item)
        self.assertEqual(item["counts"], dict(observations=3, withdrawals=0, hits=2, nodes=4))
        rows, scope = idx.lookup(self.q)
        self.assertEqual([x["ordinal"] for x in rows], [2, 1])
        self.assertEqual(rows[1]["events"][0]["amounts"][0]["value"], "-12.40")
        self.assertEqual(len(idx.candidates(self.q)[1]), 1)
        self.assertEqual(scope["missing_periods"], [])
        sql, params = query.build("search", query.shape("search", self.args), idx.candidates(self.q))
        self.assertIn("b.acquisition_mode='official'", sql)
        self.assertIn(self.pin, params)
        self.assertIn("b.archive_sha256=%s", sql)

    def test_integrity(self):
        item = self.scan()
        self.configure(item)
        shard = self.dest / next(iter(item["shards"].values()))
        shard.write_bytes(b"[]")
        with self.assertRaises(ValueError):
            idx.lookup(self.q)
        row = dict(version_sha256="v", folder_id="E")
        with patch.object(execution.ute, "load_events", return_value=([], "not_configured")):
            execution.attach(None, self.q, [row])
        self.assertEqual(row["execution"]["status"], "index_unavailable")
        self.assertIsNone(row["execution"]["events"])

    def test_bounds_and_conflicting_archives(self):
        with self.assertRaises(ValueError):
            self.scan(expected=4)
        item = self.scan("2024")
        with self.assertRaises(ValueError):
            idx.manifest(self.dest, [item, item])
        self.configure(item)
        self.assertEqual(idx.lookup(self.q)[1]["missing_periods"], ["2025-01"])
        with self.assertRaises(ValueError):
            idx.candidates(self.q)
        self.path.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.scan()

    def test_cursor_pin_and_filters(self):
        for args in (dict(self.args, include_local_unverified=True),
                     dict(dataset=self.ds, periods=["2024", "2025"], modifications_only=True),
                     dict(self.args, modifications_only=1)):
            with self.assertRaises(ValueError):
                query.shape("search", args)
        self.configure(self.scan())
        shape = query.shape("search", dict(self.args, execution_nuts="ES412"))
        token = query.encode_cursor("search", shape, dict(source_updated_at=None, source_id="fixture:1",
                                                        version_sha256="0"*64))
        with patch.dict(os.environ, EXECUTION_INDEX_SHA256="f"*64), self.assertRaises(ValueError):
            query.decode_cursor("search", shape, token)

    def test_cli_resume(self):
        selection = self.root / "selection.json"
        package = dict(dataset_id=self.ds, period="2025-01", acquisition_mode="official", status="processed",
                       parser_version=idx.PARSER_VERSION, archive_sha256=self.pin, rows_seen=3)
        selection.write_text(json.dumps([package]))
        self.path.rename(self.root / self.pin)
        args = ["index", str(self.root), str(self.dest), str(selection)]
        with patch("sys.argv", args), patch("sys.stdout", new_callable=io.StringIO) as out:
            idx.main()
            with patch.object(idx, "scan", side_effect=AssertionError):
                idx.main()
            log = [json.loads(x) for x in out.getvalue().splitlines()]
            self.assertTrue(log[2]["reused"])
            self.assertEqual(log[1], log[3])
            selection.write_text(json.dumps([dict(package, acquisition_mode="local_unverified")]))
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                idx.main()
