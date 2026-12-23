import os
import unittest
import uuid
import io
from test_acquisition import DATASETS, entry, feed
from procurement.parser import read_atom, parse_entry, parse_tombstone, NS
from procurement.storage import ingest, migrate
from procurement.query import shape, build, query

class QueryTests(unittest.TestCase):
    def test_literal_filters_and_validation(self):
        q=shape("search",{"dataset":"placsp_minor","period":"2025-01","title":"%' OR 1=1 --"})
        sql,params=build("search",q)
        self.assertNotIn(q["title"],sql)
        self.assertIn(q["title"],params)
        self.assertIn("b.acquisition_mode='official'",sql)
        for args in ({"dataset":"bad","period":"2025-01","title":"x"},
                     {"dataset":"placsp_minor","period":"2025-01"},
                     {"dataset":"placsp_minor","period":"2025-01","title":"x","limit":True}):
            with self.assertRaises(ValueError):
                shape("search",args)
    def test_disabled_without_reader_dsn(self):
        import subprocess,sys,json
        from pathlib import Path
        root=Path(__file__).resolve().parents[2]
        env={k:v for k,v in os.environ.items() if k!="PROCUREMENT_READ_DATABASE_URL"}
        proc=subprocess.run([sys.executable,str(root/"tools/procurement_coverage/main.py")],
            input=json.dumps({"request_id":"test","arguments":{"dataset":"placsp_minor","period":"2025-01"}}),
            text=True,capture_output=True,env=env,check=True)
        self.assertEqual(json.loads(proc.stdout)["error"]["code"],"NOT_CONFIGURED")

@unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"),"requires disposable PostgreSQL test DB")
class QueryPostgresTests(unittest.TestCase):
    def test_read_tools_and_provenance(self):
        import psycopg2
        conn=psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        ds=DATASETS["placsp_minor"]
        identifier="test:"+uuid.uuid4().hex
        raw=entry(identifier=identifier).replace("<cac:BudgetAmount>","<cac:RealizedLocation><cbc:CountrySubentityCode>ES412</cbc:CountrySubentityCode></cac:RealizedLocation><cac:BudgetAmount>",1)
        rec=parse_entry(read_atom(io.BytesIO(feed(raw).encode())).find("a:entry",NS))
        tomb=parse_tombstone(read_atom(io.BytesIO(feed(f'<at:deleted-entry xmlns:at="{NS["at"]}" ref="{identifier}" when="2025-01-03T00:00:00Z"/>').encode())).find("at:deleted-entry",NS))
        try:
            migrate(conn)
            sha=uuid.uuid4().hex*2
            ingest(conn,ds,"2025-01",sha,100,"local:fixture",ds.package("2025-01"),"local_unverified",[("test.atom",1,rec),("test.atom",2,tomb)])
            common={"dataset":ds.key,"period":"2025-01","include_local_unverified":True}
            def call(tool,**kwargs):
                return query(conn,tool,shape(tool,{**common,**kwargs}))
            coverage=call("coverage")
            self.assertTrue(any(x["archive_sha256"]==sha for x in coverage["rows"]))
            records=call("search",execution_nuts="ES412")
            self.assertTrue(any(x["source_id"]==identifier for x in records["rows"]))
            self.assertEqual(call("search",execution_nuts="ES412",include_local_unverified=False)["count"],0)
            self.assertEqual(call("contract",source_id=identifier)["count"],2)
            self.assertTrue(any(x["source_id"]==identifier for x in call("party",scheme="NIF",identifier="B123",role="winner")["rows"]))
            self.assertEqual(call("evidence",source_id=identifier,version_sha256=rec["version_sha256"])["rows"][0]["ordinal"],1)
            self.assertEqual(call("evidence",source_id=identifier,version_sha256=tomb["version_sha256"])["rows"][0]["ordinal"],2)
        finally:
            conn.close()
