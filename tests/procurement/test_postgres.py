"""Integration with an explicitly configured disposable test database."""
import dataclasses
import os
import unittest
import uuid
from test_acquisition import DATASETS, entry, feed
from procurement.parser import read_atom, parse_entry, NS
from procurement.storage import ingest, migrate, record_failure
import io

@unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "requires disposable PostgreSQL test DB")
class PostgresTests(unittest.TestCase):
    def test_atomic_retry_and_versions(self):
        import psycopg2
        conn = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        dataset = dataclasses.replace(DATASETS["placsp_profiles"], key="test_" + uuid.uuid4().hex)
        def record(amount):
            root = read_atom(io.BytesIO(feed(entry(amount=amount)).encode()))
            return parse_entry(root.find("a:entry", NS))
        def insert(sha, records):
            return ingest(conn, dataset, "2025-01", sha, 100, "local:fixture",
                          dataset.package("2025-01"), "local_unverified", records)
        def count(table):
            with conn, conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM procurement."+table+" WHERE dataset_id=%s", (dataset.key,))
                return cur.fetchone()[0]
        try:
            migrate(conn)
            migrate(conn)
            r1 = record("100.10")
            r2 = record("110.00")
            batch = insert("a"*64, [("a.atom",1,r1),("b.atom",1,r1)])
            self.assertEqual(batch["rows_seen"], 2)
            self.assertEqual(insert("a"*64, [])["status"], "already_processed")
            self.assertEqual(count("record_version"), 1)
            self.assertEqual(count("occurrence"), 2)
            def interrupted():
                yield "a.atom", 1, r2
                raise ValueError("fixture failure")
            with self.assertRaises(ValueError):
                insert("b"*64, interrupted())
            self.assertEqual(count("record_version"), 1)
            record_failure(conn,dataset,"2025-01","b"*64,100,"local:fixture",
                           dataset.package("2025-01"),"local_unverified","ValueError")
            self.assertEqual(insert("b"*64,[("a.atom",1,r2)])["status"], "processed")
            self.assertEqual(count("record_version"), 2)
            self.assertEqual(count("occurrence"), 3)
            with conn, conn.cursor() as cur:
                cur.execute("SELECT status,error_kind FROM procurement.batch WHERE dataset_id=%s AND archive_sha256=%s",(dataset.key,"b"*64))
                self.assertEqual(cur.fetchone(), ("processed",None))
        finally:
            conn.close()
