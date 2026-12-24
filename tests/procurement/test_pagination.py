import datetime
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from procurement import query, __main__ as cli

class PaginationTests(unittest.TestCase):
    def setUp(self):
        self.args={"dataset":"placsp_minor","periods":["2025-01","2025-02"],
                   "execution_nuts":"ES412","limit":1}
        self.row={"source_id":"fixture:1","version_sha256":"a"*64,
                  "source_updated_at":datetime.datetime(2025,1,1,tzinfo=datetime.timezone.utc)}

    def test_keyset_continuation_and_filters(self):
        q=query.shape("search",self.args)
        token=query.encode_cursor("search",q,self.row)
        page=query.shape("search",{**self.args,"cursor":token})
        sql,params=query.build("search",page)
        self.assertIn("r.source_updated_at < %s",sql)
        self.assertIn("(r.source_id,r.content_sha256) > (%s,%s)",sql)
        self.assertIn("fixture:1",params)
        self.assertNotIn("fixture:1",sql)
        for args in ({**self.args,"cursor":token,"execution_nuts":"ES411"},
                     {**self.args,"cursor":token,"offset":1},
                     {**self.args,"cursor":"invalid!"}):
            with self.assertRaises(query.RecoverableQueryError):
                query.shape("search",args)

    def test_null_timestamp_cursor(self):
        q=query.shape("search",self.args)
        token=query.encode_cursor("search",q,{**self.row,"source_updated_at":None})
        sql,params=query.build("search",query.shape("search",{**self.args,"cursor":token}))
        self.assertIn("r.source_updated_at IS NULL AND (r.source_id,r.content_sha256)",sql)
        self.assertIn("fixture:1",params)

    def test_next_arguments_beyond_legacy_offset_bound(self):
        q=query.shape("search",{**self.args,"offset":10000})
        conn=MagicMock()
        cur=conn.cursor.return_value.__enter__.return_value
        cur.description=[(k,) for k in self.row]
        cur.fetchall.return_value=[tuple(self.row.values()),tuple(self.row.values())]
        result=query.query(conn,"search",q)
        self.assertTrue(result["has_more"])
        self.assertIsNone(result["next_offset"])
        self.assertEqual(result["count"],1)
        page=query.shape("search",result["next_arguments"])
        self.assertEqual(page["after"][1],"fixture:1")
        self.assertEqual(page["periods"],self.args["periods"])
        self.assertNotIn("offset",result["next_arguments"])

    def test_period_alias_for_all_read_tools(self):
        for tool,extras in (("coverage",{}),("search",{"title":"test"}),
                            ("party",{"scheme":"NIF","identifier":"fixture"}),
                            ("contract",{"source_id":"fixture"}),
                            ("evidence",{"source_id":"fixture","version_sha256":"a"*64})):
            args={"dataset":"placsp_minor",**extras}
            self.assertEqual(query.shape(tool,{**args,"period":"2025-01"}),
                             query.shape(tool,{**args,"periods":["2025-01"]}))

    def test_single_ingest_already_processed_success(self):
        # The single-package CLI was already correct; lock down the contract.
        import contextlib
        output=io.StringIO()
        with patch.object(cli,"stage",return_value=contextlib.nullcontext((Path("fixture"),"a"*64,1,"https://example.invalid"))), \
             patch.object(cli,"connect",return_value=MagicMock()), \
             patch.object(cli,"archive_local",return_value="fixture"), \
             patch.object(cli,"ingest",return_value={"status":"already_processed"}), \
             contextlib.redirect_stdout(output):
            rc=cli.main(["ingest","placsp_minor","2025-01","--download","--archive-dir","/tmp/not-used"])
        self.assertEqual(rc,0)
        self.assertEqual(json.loads(output.getvalue())["status"],"already_processed")

    @unittest.skipUnless(__import__("os").getenv("PROCUREMENT_TEST_DATABASE_URL"),"requires disposable PostgreSQL test DB")
    def test_postgres_pages_are_ordered_without_duplicates(self):
        import os
        import uuid
        import psycopg2
        from procurement.storage import ingest,migrate
        from procurement.catalog import DATASETS
        marker="cursor-"+uuid.uuid4().hex
        ds=DATASETS["placsp_minor"]
        conn=psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        try:
            migrate(conn)
            records=[]
            for pos,updated in enumerate(("2025-01-03T00:00:00Z","2025-01-03T00:00:00Z","2025-01-02T00:00:00Z",None),1):
                rec={"record_kind":"contract","source_id":f"{marker}:{pos}",
                     "version_sha256":uuid.uuid4().hex*2,"updated":updated,"title":marker,"warnings":[]}
                records.append(("fixture.atom",pos,rec))
            ingest(conn,ds,"2025-01",uuid.uuid4().hex*2,100,"local:fixture",
                   ds.package("2025-01"),"local_unverified",records)
            args={"dataset":ds.key,"period":"2025-01","title":marker,
                  "include_local_unverified":True,"limit":1}
            found=[]
            for _ in range(5):
                result=query.query(conn,"search",query.shape("search",args))
                found.extend(r["source_id"] for r in result["rows"])
                if not result["has_more"]:
                    break
                args=result["next_arguments"]
            self.assertEqual(found,[f"{marker}:{i}" for i in range(1,5)])
            self.assertFalse(result["has_more"])
        finally:
            conn.close()
