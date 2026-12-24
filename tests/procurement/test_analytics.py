import os
import unittest
from unittest.mock import patch
from copy import deepcopy
from datetime import date
from decimal import Decimal
import uuid
from test_acquisition import DATASETS
from procurement.analytics import shape, observations, calculate, run, canonical_sha256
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
    def test_profile_carries_only_published_buyer_codes(self):
        q = shape("supplier_profile", dict(BASE, supplier_scheme="NIF", supplier_identifier="B001"))
        contract = record()
        buyer = contract["buyer"]
        buyer["name"] = "ORGANISMO DE PRUEBA"
        buyer["identifiers"].append({"scheme": "OTHER", "value": "omitted"})
        awards, _, _ = observations([row(contract)], q)
        ref = calculate("supplier_profile", awards, q)["observations"][0]
        self.assertEqual(ref["buyer"], {"name": buyer["name"], "identifiers": buyer["identifiers"][:1]})
        buyer["identifiers"] = []
        awards, _, _ = observations([row(contract)], q)
        self.assertNotIn("buyer", calculate("supplier_profile", awards, q)["observations"][0])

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
    def test_single_period_alias_is_exact(self):
        args={k:v for k,v in BASE.items() if k!="periods"}
        self.assertEqual(shape("concentration",BASE),shape("concentration",{**args,"period":"2024-06"}))
        with self.assertRaises(ValueError):
            shape("concentration",{**BASE,"period":"2024-06"})

    def test_scope_and_threshold_validation(self):
        for args in ({**BASE,"periods":["2024","2024-06"]},{**BASE,"award_from":"2024-02-31"},{**BASE,"execution_nuts":"ES412;"}):
            with self.assertRaises(ValueError): shape("concentration",args)
        with self.assertRaises(ValueError): shape("split_detection",{**BASE,"buyer_scheme":"NIF","buyer_identifier":"Q1","threshold_eur":"60"})

class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.rows=[row(record(str(i),money=str(i*10))) for i in range(1,6)]
        self.packages=[{"period":"2024-06","source_url":DATASETS["placsp_minor"].package("2024-06"),
                        "archive_sha256":"a"*64,"archive_size":100}]
    def execute(self,tool,**args):
        with patch("procurement.analytics.fetch",return_value=(self.rows,["2024-06"],self.packages)) as fetch:
            result=run(None,tool,shape(tool,{**BASE,**args}))
            self.assertTrue(fetch.call_args.kwargs["with_manifest"])
        return result
    def test_all_analytics_echo_filters_and_reference(self):
        cases={"concentration":{},"anomalies":{},
               "supplier_profile":{"supplier_scheme":"NIF","supplier_identifier":"B001"},
               "price_comparison":{"cpv":"12345678","contract_type":"2"},
               "split_detection":{"buyer_scheme":"ID_PLATAFORMA","buyer_identifier":"buyer1","threshold_eur":15000}}
        for tool,args in cases.items():
            with self.subTest(tool=tool):
                result=self.execute(tool,**args)
                reference=result["analysis_reference"]
                self.assertEqual(result["applied_filters"]["execution_nuts"],"ES412")
                self.assertEqual(result["applied_filters"]["limit"],20)
                self.assertEqual(result["currency"],"EUR")
                self.assertEqual(reference["official_archives"],self.packages)
                self.assertEqual(reference["eligible_observations_count"],5)
                self.assertEqual(reference["replay"]["tool"],"procurement_"+tool)
                self.assertEqual(reference["replay"]["arguments"]["execution_nuts"],"ES412")
                self.assertIn("/metric",reference["covers"])
                self.assertEqual(reference["result_sha256"],canonical_sha256({k:v for k,v in result.items() if k!="analysis_reference"}))
                self.assertEqual(reference["reference_id"],"sha256:"+canonical_sha256({k:v for k,v in reference.items() if k!="reference_id"}))
                self.assertEqual(reference,self.execute(tool,**args)["analysis_reference"])
    def test_sample_limit_does_not_change_population_digest(self):
        a=self.execute("concentration",limit=1)["analysis_reference"]
        b=self.execute("concentration",limit=5)["analysis_reference"]
        self.assertEqual(a["eligible_observations_sha256"],b["eligible_observations_sha256"])
        self.assertNotEqual(a["reference_id"],b["reference_id"])
        self.packages[0]["archive_sha256"]="b"*64
        c=self.execute("concentration",limit=5)["analysis_reference"]
        self.assertNotEqual(b["reference_id"],c["reference_id"])
    def test_empty_and_insufficient_sample_have_references(self):
        self.rows=self.rows[:4]
        result=self.execute("price_comparison",cpv="12345678",contract_type="2")
        self.assertEqual(result["metric"]["status"],"insufficient_sample")
        self.assertEqual(result["analysis_reference"]["eligible_observations_count"],4)
        self.rows=[]
        result=self.execute("anomalies")
        self.assertEqual(result["analysis_status"],"no_eligible_awards")
        self.assertEqual(result["analysis_reference"]["eligible_observations_sha256"],canonical_sha256([]))
    def test_no_imported_archive_is_unavailable_for_all_tools(self):
        cases={"concentration":{},"anomalies":{},
               "supplier_profile":{"supplier_scheme":"NIF","supplier_identifier":"B001"},
               "price_comparison":{"cpv":"12345678","contract_type":"2"},
               "split_detection":{"buyer_scheme":"ID_PLATAFORMA","buyer_identifier":"buyer1","threshold_eur":15000}}
        for tool,args in cases.items():
            with self.subTest(tool=tool):
                q=shape(tool,{**BASE,**args})
                with patch("procurement.analytics.fetch",return_value=([],[],[])), patch("procurement.analytics.calculate") as calc:
                    result=run(None,tool,q)
                    calc.assert_not_called()
                self.assertEqual(result["analysis_status"],"no_imported_period")
                self.assertFalse(result["analysis_available"])
                self.assertEqual(result["archive_import_status"],"none")
                self.assertEqual(result["missing_periods"],BASE["periods"])
                self.assertEqual(result["next_step"],{"tool":"procurement_coverage","arguments":{"dataset":BASE["dataset"],"periods":BASE["periods"]}})
                for key in ("metric","latest_source_ids","eligible_award_observations","distinct_eligible_source_ids","exclusions"):
                    self.assertIsNone(result[key])
                reference=result["analysis_reference"]
                self.assertEqual(reference["schema_version"],"procurement-analysis-reference-v2")
                self.assertEqual(reference["official_archives"],[])
                for key in ("candidate_versions_count","eligible_observations_count","candidate_versions_sha256","eligible_observations_sha256"):
                    self.assertIsNone(reference[key])
                self.assertEqual(reference["result_sha256"],canonical_sha256({k:v for k,v in result.items() if k!="analysis_reference"}))
    def test_imported_empty_vs_partial_are_observations(self):
        self.rows=[]
        empty=self.execute("concentration")
        self.assertTrue(empty["analysis_available"])
        self.assertEqual(empty["archive_import_status"],"all_requested_packages_processed")
        self.assertEqual(empty["analysis_status"],"no_eligible_awards")
        self.assertEqual(empty["eligible_award_observations"],0)
        self.assertEqual(empty["metric"]["eligible_net_eur"],"0")
        partial=self.execute("concentration",periods=["2024-06","2024-07"])
        self.assertTrue(partial["analysis_available"])
        self.assertEqual(partial["archive_import_status"],"partial")
        self.assertEqual(partial["missing_periods"],["2024-07"])
        self.assertEqual(partial["eligible_award_observations"],0)
        self.assertIn("missing periods",partial["interpretation"])

    def test_excluded_candidate_changes_candidate_digest_only(self):
        a=self.execute("concentration")["analysis_reference"]
        excluded=record("excluded",date_="2024-05-01")
        self.rows.append(row(excluded))
        b=self.execute("concentration")["analysis_reference"]
        self.assertNotEqual(a["candidate_versions_sha256"],b["candidate_versions_sha256"])
        self.assertEqual(a["eligible_observations_sha256"],b["eligible_observations_sha256"])
    def test_threshold_forms_and_rejections(self):
        args={"buyer_scheme":"ID_PLATAFORMA","buyer_identifier":"buyer1"}
        for value in (15000,15000.0,"15000.00","15000,00"):
            result=self.execute("split_detection",threshold_eur=value,**args)
            self.assertEqual(result["applied_filters"]["threshold_eur"],"15000")
        self.assertEqual(self.execute("split_detection",threshold_eur=15000.25,**args)["applied_filters"]["threshold_eur"],"15000.25")
        for value in (True,None,0,-1,float("nan"),float("inf"),"1e5","bad","15,000","15.000,00","15000,","1,2,3",[],{}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                shape("split_detection",{**BASE,**args,"threshold_eur":value})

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
            reference=result["analysis_reference"]
            self.assertEqual([p["period"] for p in reference["official_archives"]],["2024-06","2024-07"])
            self.assertEqual(reference["eligible_observations_count"],2)
            self.assertEqual(reference["candidate_versions_count"],6)
            self.assertEqual(reference["replay"]["arguments"]["execution_nuts"],"ES412")
            self.assertEqual(result["exclusions"]["withdrawn_latest_source"],1)
            self.assertEqual(result["exclusions"]["ambiguous_or_undated_latest_source"],1)
            self.assertEqual(result["exclusions"]["latest_project_outside_scope"],1)
            profile=run(conn,"supplier_profile",shape("supplier_profile",{**scope,"supplier_scheme":"NIF","supplier_identifier":"B001"}))
            self.assertEqual(profile["eligible_award_observations"],1)
            self.assertEqual(profile["metric"]["net_eur"],"75")
        finally: conn.close()
