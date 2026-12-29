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
                                "metadata":{"title_source":"beneficiario"},
                                "source":"BDNS","id":"fixture-grant","url":"https://example.invalid/grant"},
                               {"title":"EMPRESA DE PRUEBA SL","date":"2025-02-02","id":"unconfirmed"}]},None
        self.assertEqual(args["target"],self.args.name)
        return {"results":[{"title":"EMPRESA DE PRUEBA SL","date":"2025-01-01",
                            "metadata":{"actos":["Nombramiento: FICTICIO"]},"id":"borme-fixture"}]},None

    def test_interrupted_grants_keep_citations(self):
        def read(tool, args):
            data, error = self.fake_call(tool, args)
            if tool == "bdns_search":
                data.update(coverage_status="partial", interruption="deadline", pages_verified=1)
            return data, error

        result = company.collect(self.args, read)
        section = next(x for x in result["sources"] if x["tool"] == "bdns_search")
        self.assertEqual(section["status"], "partial")
        self.assertEqual(section["outcome"], "found")
        self.assertTrue(any(x["reference"].get("id") == "fixture-grant" for x in result["timeline_sample"]))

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

    def test_grant_references_and_missing_beneficiary(self):
        from bdns_search.main import _item_to_evidence
        def call(tool, args):
            if tool != "bdns_search":
                return self.fake_call(tool, args)
            item = {"fechaConcesion": "2025-03-07", "convocatoria": "Programa para B12345678", "id": 123,
                    "codConcesion": "grant-1", "urlBR": "https://example.invalid/bases"}
            return {"results": [_item_to_evidence(item, "fixture", "", "nif")]}, None

        events = company.collect(self.args, call)["timeline_sample"]
        grant = next(e for e in events if e["type"] == "grant")
        self.assertEqual(grant["identity_match"], "fiscal_id_query_only")
        self.assertEqual(grant["reference"]["bdns_id"], 123)
        self.assertEqual(grant["reference"]["codConcesion"], "grant-1")
        self.assertEqual(grant["reference"]["url_kind"], "regulatory_basis")

        self.assertEqual(grant["reference"]["record_lookup_url"],
                         "https://www.pap.hacienda.gob.es/bdnstrans/api/concesiones/busqueda?"
                         "codConcesion=grant-1&fechaDesde=07%2F03%2F2025&fechaHasta=07%2F03%2F2025&page=0&pageSize=5")

    def test_no_invented_grant_url_for_incomplete_record(self):
        from bdns_search.main import _item_to_evidence
        for item in ({"id": 123}, {"codConcesion": "fixture", "fechaConcesion": "invalid"}):
            ev = _item_to_evidence(item, "fixture", "", "nif")
            self.assertEqual(ev["url"], "")
            self.assertEqual(ev["metadata"]["url_kind"], "unavailable")

    def test_document_scoped_authorities_and_unconfirmed_grant(self):
        def call(tool, args):
            data, error = self.fake_call(tool, args)
            if tool == "procurement_supplier_profile" and data["metric"]:
                data["metric"]["observations"][0]["buyer"] = {
                    "name": "ORGANISMO FICTICIO", "identifiers": [{"scheme": "DIR3", "value": "fixture"}]}
            if tool == "bdns_search":
                for pos, record in enumerate(data["results"]):
                    record.setdefault("metadata", {}).update(nivel3="ORGANISMO FICTICIO", bdns_id=pos+1,
                                                            idPersona="not-an-authority-id")
            return data, error
        result = company.collect(self.args, call)
        award, grant, candidate = result["documented_relations"]["items"]
        self.assertEqual(award["subject"]["identifiers"][0]["value"], "fixture")
        self.assertEqual(award["object"]["identifier"], self.args.identifier)
        self.assertEqual(grant["object"]["identifier"], self.args.identifier)
        self.assertEqual(grant["subject"], {"identity": "unresolved",
                                             "published_authority_levels": {"nivel3": "ORGANISMO FICTICIO"}})
        self.assertEqual(candidate["object"], {"identity": "unresolved"})
        self.assertEqual(candidate["evidence"], "/timeline_sample/3")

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
