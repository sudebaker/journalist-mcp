import os
import unittest
from copy import deepcopy
from datetime import date
from decimal import Decimal
import uuid
from test_acquisition import DATASETS
from procurement.analytics import shape, observations, calculate, run
from procurement.storage import ingest, migrate

def record(sid="fixture",supplier="B001",money="100.00",date_="2024-06-01",updated="2024-06-02T00:00:00Z"):
    return {"record_kind":"contract","source_id":sid,"version_sha256":uuid.uuid4().hex*2,
            "updated":updated,"warnings":[],"buyer":{"identifiers":[{"scheme":"ID_PLATAFORMA","value":"buyer1"}]},
            "project":{"cpv":["12345678"],"contract_type":"2","execution_locations":[{"country_subentity_code":"ES412"}],
                       "amounts":[{"kind":"budget","tax":"excluded","currency":"EUR","value":"90"}]},
            "lots":[],"results":[{"award_date":date_,"received_tenders":1,"lot_id":None,
                                   "winners":[{"identifiers":[{"scheme":"NIF","value":supplier}]}],
                                   "awarded_projects":[{"lot_id":None,"amounts":[{"kind":"award","tax":"excluded","currency":"EUR","value":money}]}]}]}

def row(r):
    return r["source_id"],r["version_sha256"],r["updated"],r

BASE={"dataset":"placsp_minor","periods":["2024-06"],"award_from":"2024-06-01","award_to":"2024-06-30","execution_nuts":"ES412"}

class AnalyticsTests(unittest.TestCase):
    def test_exact_concentration_and_flags(self):
        q=shape("concentration",BASE)
        awards,omitted,n=observations([row(record("a",money="75")),row(record("b",supplier="B002",money="25"))],q)
        result=calculate("concentration",awards,q)
        self.assertEqual(result["eligible_net_eur"],"100")
        self.assertEqual(result["hhi_0_10000"],"6250.00")
        self.assertEqual(result["top_suppliers"][0]["share_pct"],"75.00")
        self.assertEqual(calculate("anomalies",awards,q)["indicators"]["single_offer_count"],2)
    def test_ambiguous_awards_and_withdrawals_never_added(self):
        q=shape("concentration",BASE)
        a=record("a"); a2=deepcopy(a); a2["version_sha256"]="b"*64
        b=record("b"); b["results"][0]["winners"]*=2
        c=record("c"); c["results"][0]["awarded_projects"][0]["amounts"][0]["tax"]="included"
        d=record("d"); d["results"][0]["award_date"]=None
        e=record("e"); e["results"]*=2
        withdrawn={"record_kind":"withdrawal","source_id":"f","version_sha256":"a"*64,"updated":"2024-06-03T00:00:00Z","warnings":[]}
        awards,omitted,n=observations([row(a),row(a2),row(b),row(c),row(d),row(e),row(withdrawn)],q)
        self.assertEqual(awards,[])
        for key in ("ambiguous_or_undated_latest_source","multiple_winners_result","missing_or_ambiguous_net_eur_amount","missing_or_invalid_award_date","ambiguous_award_or_lot","withdrawn_latest_source"):
            self.assertEqual(omitted[key],2 if key=="ambiguous_award_or_lot" else 1)
    def test_price_sample_and_split_threshold(self):
        q=shape("price_comparison",{**BASE,"cpv":"12345678","contract_type":"2"})
        data=[row(record(str(i),money=str(i*10))) for i in range(1,6)]
        awards,*_=observations(data,q)
        self.assertEqual(calculate("price_comparison",awards,q)["median_eur"],"30")
        self.assertEqual(calculate("price_comparison",awards[:4],q)["status"],"insufficient_sample")
        split=shape("split_detection",{**BASE,"buyer_scheme":"ID_PLATAFORMA","buyer_identifier":"buyer1","threshold_eur":"60"})
        result=calculate("split_detection",awards,split)
        self.assertGreater(result["candidate_windows"],0)
        self.assertEqual(result["signals"][0]["net_eur"],"150")
    def test_scope_and_threshold_validation(self):
        for args in ({**BASE,"periods":["2024","2024-06"]},{**BASE,"award_from":"2024-02-31"},{**BASE,"execution_nuts":"ES412;"}):
            with self.assertRaises(ValueError): shape("concentration",args)
        with self.assertRaises(ValueError): shape("split_detection",{**BASE,"buyer_scheme":"NIF","buyer_identifier":"Q1","threshold_eur":"60"})

@unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"),"requires disposable PostgreSQL test DB")
class AnalyticsPostgresTests(unittest.TestCase):
    def test_real_sql_latest_before_filter_and_official_scope(self):
        import psycopg2
        conn=psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        ds=DATASETS["placsp_minor"]
        prefix=uuid.uuid4().hex
        a=record(prefix+"a",money="75")
        b=record(prefix+"b",supplier="B002",money="25")
        old=record(prefix+"c")
        new=record(prefix+"c",updated="2024-06-03T00:00:00Z")
        new["project"]["execution_locations"][0]["country_subentity_code"]="ES300"
        dead=record(prefix+"d")
        withdrawal={"record_kind":"withdrawal","source_id":dead["source_id"],"version_sha256":uuid.uuid4().hex*2,"updated":"2024-06-03T00:00:00Z","warnings":[]}
        tie=record(prefix+"e")
        tie2=record(prefix+"e",money="12")
        local=record(prefix+"local")
        def batch(records,mode,period="2024-06"):
            return ingest(conn,ds,period,uuid.uuid4().hex*2,100,"local:fixture",ds.package(period),mode,[("a.atom",i+1,r) for i,r in enumerate(records)])
        try:
            migrate(conn)
            batch([a,b,old,dead,tie],"official")
            batch([a,new,withdrawal,tie2],"official","2024-07")
            batch([local],"local_unverified")
            scope={**BASE,"periods":["2024-06","2024-07"]}
            result=run(conn,"concentration",shape("concentration",scope))
            self.assertEqual(result["imported_periods"],["2024-06","2024-07"])
            self.assertEqual(result["eligible_award_observations"],2)
            self.assertEqual(result["metric"]["eligible_net_eur"],"100")
            self.assertEqual(result["exclusions"]["withdrawn_latest_source"],1)
            self.assertEqual(result["exclusions"]["ambiguous_or_undated_latest_source"],1)
            self.assertEqual(result["exclusions"]["latest_project_outside_scope"],1)
            profile=run(conn,"supplier_profile",shape("supplier_profile",{**scope,"supplier_scheme":"NIF","supplier_identifier":"B001"}))
            self.assertEqual(profile["eligible_award_observations"],1)
            self.assertEqual(profile["metric"]["net_eur"],"75")
        finally: conn.close()
