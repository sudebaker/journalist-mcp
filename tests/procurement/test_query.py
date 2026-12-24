import os
import unittest
import uuid
import io
from datetime import date
from test_acquisition import DATASETS, entry, feed
from procurement.parser import read_atom, parse_entry, parse_tombstone, NS
from procurement.storage import ingest, migrate, record_failure
from procurement.query import shape, build, query, coverage_scope, coverage_summary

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
    def test_period_alias_multi_and_invalid(self):
        base={"dataset":"placsp_minor","title":"fixture"}
        one=shape("search",{**base,"period":"2025-01"})
        self.assertEqual(one,shape("search",{**base,"periods":["2025-01"]}))
        many=shape("search",{**base,"periods":["2025-02","2025-01","2025-01"]})
        sql,params=build("search",many)
        self.assertIn("b.period=ANY(%s)",sql)
        self.assertIn(["2025-01","2025-02"],params)
        for args in ({}, {"period":"2025-01","periods":["2025-01"]},
                     {"periods":[]},{"periods":"2025"},{"periods":["2025","2025-01"]},
                     {"periods":["2025-01",True]},{"periods":["2025-13"]}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                shape("search",{**base,**args})
        self.assertIsNone(shape("contract",{"dataset":"placsp_minor","source_id":"x"})["periods"])
        self.assertEqual(shape("contract",{"dataset":"placsp_minor","source_id":"x","periods":["2025-01","2025-02"]})["periods"],["2025-01","2025-02"])
    def test_year_summary_distinguishes_annual_and_monthly(self):
        q=shape("coverage",{"dataset":"placsp_minor","periods":["2025"]})
        self.assertEqual(q["inspected_periods"],["2025"]+[f"2025-{m:02d}" for m in range(1,13)])
        self.assertEqual(coverage_scope(["2025"],date(2025,3,7)),["2025","2025-01","2025-02","2025-03"])
        self.assertIn(q["inspected_periods"],build("coverage",q)[1])
        monthly=[(p,1,0,0,0,0) for p in q["inspected_periods"][1:]]
        complete=coverage_summary(q,monthly)
        self.assertEqual(complete["archive_import_status"],"all_requested_packages_processed")
        self.assertEqual(complete["recommended_analysis_periods"],q["inspected_periods"][1:])
        partial=coverage_summary(q,monthly[:1]+[("2025-02",0,1,0,1,1)])
        self.assertEqual(partial["archive_import_status"],"partial")
        self.assertEqual(partial["recommended_imported_periods"],["2025-01"])
        self.assertIn("2025-02",partial["recommended_missing_periods"])
        self.assertEqual(partial["period_status"][2]["local_processed_batches"],1)
        annual=coverage_summary(q,monthly[:1]+[("2025",1,0,0,0,0)])
        self.assertEqual(annual["recommended_analysis_periods"],["2025"])
        both=coverage_summary(q,monthly+[("2025",1,0,0,0,0)])
        self.assertEqual(both["recommended_analysis_periods"],q["inspected_periods"][1:])
        self.assertEqual(coverage_summary(q,[])["archive_import_status"],"none")
    def test_snapshot_and_explicit_months(self):
        q=shape("coverage",{"dataset":"placsp_buyers","periods":["snapshot"]})
        self.assertEqual(q["inspected_periods"],["snapshot"])
        self.assertIsNone(coverage_summary(q,[])["recommended_analysis_periods"])
        q=shape("coverage",{"dataset":"placsp_minor","periods":["2025-01","2025-03"]})
        self.assertEqual(q["inspected_periods"],["2025-01","2025-03"])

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

    def test_annual_summary_is_complete_despite_pagination(self):
        import psycopg2
        conn=psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        ds=DATASETS["placsp_minor"]
        year="2019"
        def seed(period,mode):
            return ingest(conn,ds,period,uuid.uuid4().hex*2,100,"local:fixture",ds.package(period),mode,[])
        try:
            migrate(conn)
            for month in range(1,13):
                seed(f"{year}-{month:02d}","official")
            seed(f"{year}-01","local_unverified")
            record_failure(conn,ds,f"{year}-02",uuid.uuid4().hex*2,100,"local:fixture",
                           ds.package(f"{year}-02"),"official","fixture")
            q=shape("coverage",{"dataset":ds.key,"period":year,"limit":1})
            result=query(conn,"coverage",q)
            self.assertEqual(result["count"],1)
            self.assertTrue(result["has_more"])
            self.assertEqual(result["coverage_status"],"unknown")
            summary=result["coverage_summary"]
            self.assertEqual(summary["recommended_analysis_periods"],[f"{year}-{m:02d}" for m in range(1,13)])
            self.assertEqual(summary["recommended_missing_periods"],[])
            self.assertEqual(summary["archive_import_status"],"all_requested_packages_processed")
            self.assertEqual(summary["period_status"][1]["local_processed_batches"],1)
            self.assertEqual(summary["period_status"][2]["official_failed_batches"],1)
            q2=shape("coverage",{"dataset":ds.key,"periods":[year],"limit":1,"offset":1000})
            empty=query(conn,"coverage",q2)
            self.assertEqual(empty["count"],0)
            self.assertEqual(empty["coverage_summary"],summary)
        finally: conn.close()
