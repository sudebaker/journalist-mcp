import argparse
import unittest
from unittest.mock import patch
import subprocess
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"tools"))
from procurement import company_research as company


class CompanyResearchTests(unittest.TestCase):
    def setUp(self):
        self.args=argparse.Namespace(identifier="B12345678",name="EMPRESA DE PRUEBA SL",
            scheme="NIF",dataset=["placsp_minor","placsp_profiles"],periods=["2025-01"],
            award_from="2025-01-01",award_to="2025-12-31",borme_from="2025-01-01",
            borme_to="2025-01-07",execution_nuts="ES412",limit=2)

    def fake_call(self,tool,args):
        if tool=="procurement_supplier_profile":
            if args["dataset"]=="placsp_profiles":
                return {"analysis_available":False,"metric":None},None
            return {"analysis_available":True,"missing_periods":[],
                    "analysis_reference":{"reference_id":"example-ref"},
                    "metric":{"net_eur":"15.00","observations":[{"source_id":"fixture",
                        "version_sha256":"a"*64,"award_date":"2025-01-05","net_eur":"15.00"}]}},None
        if tool=="bdns_search":
            self.assertEqual(args["target"],self.args.identifier)
            return {"results":[{"title":"B12345678 EMPRESA DE PRUEBA SL","date":"2025-02-01",
                                "source":"BDNS","id":"fixture-grant","url":"https://example.invalid/grant"},
                               {"title":"EMPRESA DE PRUEBA SL","date":"2025-02-02","id":"unconfirmed"}]},None
        self.assertEqual(args["target"],self.args.name)
        return {"results":[{"title":"EMPRESA DE PRUEBA SL","date":"2025-01-01",
                            "metadata":{"actos":["Nombramiento: FICTICIO"]},"id":"borme-fixture"}]},None

    def test_partial_sources_and_identity_separation(self):
        result=company.collect(self.args,self.fake_call)
        self.assertEqual(result["status"],"partial")
        self.assertEqual(result["coverage_status"],"unknown")
        self.assertEqual(result["sources"][1]["status"],"unavailable")
        self.assertIsNone(result["sources"][1]["data"]["metric"])
        self.assertTrue(result["sources"][2]["result_limit_reached"])
        timeline=result["timeline_sample"]
        self.assertEqual([x["identity_match"] for x in timeline],
                         ["name_candidate","exact_published_identifier",
                          "explicit_fiscal_id_in_record","fiscal_id_query_only"])
        self.assertEqual(timeline[1]["evidence_replay"]["arguments"]["version_sha256"],"a"*64)
        self.assertEqual(result["sources"][0]["data"]["analysis_reference"]["reference_id"],"example-ref")
        self.assertNotIn("total_eur",result)

    def test_one_failed_source_does_not_prevent_other_sources(self):
        def call(tool,args):
            if tool=="bdns_search":
                return None,"timeout"
            return self.fake_call(tool,args)
        result=company.collect(self.args,call)
        self.assertEqual(result["sources"][2]["error_code"],"timeout")
        self.assertEqual(result["sources"][3]["status"],"observed")

    def test_reject_invalid_scope_before_calls(self):
        self.args.borme_to="2025-12-31"
        with patch.object(company,"call_tool") as call, self.assertRaises(ValueError):
            company.collect(self.args,call)
        call.assert_not_called()

    def test_subprocess_timeout_is_structured(self):
        with patch.object(subprocess,"run",side_effect=subprocess.TimeoutExpired("fixture",1)):
            self.assertEqual(company.call_tool("borme_search",{}),(None,"timeout"))

    def test_command_is_fixed_and_no_raw_failure(self):
        response=subprocess.CompletedProcess([],1,"","private failure")
        with patch.object(subprocess,"run",return_value=response) as run:
            self.assertEqual(company.call_tool("bdns_search",{}),(None,"tool_exit"))
        self.assertNotIn("shell",run.call_args.kwargs)
        with self.assertRaises(ValueError):
            company.call_tool("unknown",{})
