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

    def test_explicit_decision_requires_pinned_matching_sources(self):
        from annual_fixtures import approval, edition, write_decision
        from procurement.annual_review import load

        original = edition(self, self.ds, 1, "100.10")
        revision = edition(self, self.ds, 2, "110.00")
        _, log, pin, sha, _ = revision
        proof = a.receipt(self.ds, "2024", log, pin)
        evidence, decision = self.root / "notice", self.root / "decision"
        evidence.write_bytes(b"Synthetic publisher correction")
        doc = approval(self.ds, original, revision, evidence)

        def validate(data, trusted=None):
            digest = write_decision(decision, data)
            return load(self.ds, "2024", sha, proof, log, pin, decision, trusted or digest, evidence)

        self.assertEqual(validate(doc).previous, original[3])
        with self.assertRaises(ValueError):
            validate(doc, "0" * 64)
        for change in (dict(action="isolated_review_only"), dict(period="2023"),
                       dict(dataset="placsp_minor"), dict(previous_sha256=sha),
                       dict(candidate_sha256="0" * 64), dict(receipt_sha256=original[2]),
                       dict(parser_version="unknown"), dict(reviewer=" "), dict(reason=""),
                       dict(evidence_url="https://example.org/notice"),
                       dict(reviewed_at="2024-01-01T00:00:00Z"),
                       dict(reviewed_at="2999-01-01T00:00:00Z")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(dict(doc, **change))
        evidence.write_bytes(b"Changed after approval")
        with self.assertRaises(ValueError):
            validate(doc)
