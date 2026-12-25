import hashlib
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

from test_acquisition import DATASETS, entry, feed
from procurement import annual as a, storage


class AnnualTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.file = self.root/"fixture.zip"
        self.log = self.root/"events"
        self.ds = DATASETS["placsp_profiles"]
        self.create()

    def create(self, second=None):
        with ZipFile(self.file, "w", ZIP_DEFLATED) as z:
            z.writestr("first.atom", feed(entry()))
            if second:
                z.writestr("second.atom", second)
        self.record()

    def record(self):
        common = dict(dataset=self.ds.key, time="2025-01-01T00:00:00+00:00")
        events = [dict(common, event="started", url=self.ds.package("2024")),
                  dict(common, event="received", size=self.file.stat().st_size,
                       sha256=hashlib.sha256(self.file.read_bytes()).hexdigest(),
                       validation=dict(outcome="downloaded", etag='"v1"'))]
        self.log.write_text("\n".join(map(json.dumps, events)))
        self.pin = hashlib.sha256(self.log.read_bytes()).hexdigest()

    def test_limits_and_receipt(self):
        self.assertEqual(a.Limits().expanded, 8*1024**3)
        self.assertEqual(a.ANNUAL.member, a.Limits().member)
        self.assertEqual(a.preflight(self.file)[0], 1)
        for period, pin in [("2024-01", self.pin), ("2023", self.pin), ("2024", "0"*64)]:
            with self.assertRaises(ValueError):
                a.receipt(self.ds, period, self.log, pin)
        self.create("A"*100000)
        with self.assertRaises(ValueError):
            a.preflight(self.file)

    def test_real_expansion_and_corruption(self):
        data = bytearray(self.file.read_bytes())
        pos = data.index(b"PK\x01\x02")
        for loc in [22, pos+24]:
            struct.pack_into("<I", data, loc, 10)
        self.file.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "unexpected expansion"):
            a.preflight(self.file)
        self.create()
        data = bytearray(self.file.read_bytes())
        data[50] ^= 4
        self.file.write_bytes(data)
        with self.assertRaises((ValueError, a.zlib.error)):
            a.preflight(self.file)

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "disposable PostgreSQL required")
    def test_atomic_admission(self):
        import psycopg2
        import dataclasses
        import uuid
        self.ds = dataclasses.replace(self.ds, key="test_"+uuid.uuid4().hex)
        conn = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(conn.close)
        storage.migrate(conn)
        def run():
            return a.admit(conn, self.ds, "2024", self.file, self.log, self.pin, self.root/"store")
        self.enterContext(patch("procurement.archive.download", side_effect=AssertionError))
        self.create("<!DOCTYPE foo><foo/>")
        with self.assertRaises(ValueError):
            run()
        with conn, conn.cursor() as cur:
            for table in ("batch", "record_version", "occurrence"):
                cur.execute("SELECT count(*) FROM procurement."+table+" WHERE dataset_id=%s", (self.ds.key,))
                self.assertEqual(cur.fetchone(), (0,))
        self.create()
        original = self.file.read_bytes()
        self.file.write_bytes(b"X"+original[1:])
        with self.assertRaisesRegex(ValueError, "mismatch"):
            run()
        self.file.write_bytes(original)
        first = run()
        self.assertEqual(first["rows_seen"], 1)
        self.assertEqual(run()["status"], "already_processed")
        with conn, conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM procurement.package_check WHERE dataset_id=%s", (self.ds.key,))
            self.assertEqual(cur.fetchone(), (0,))
