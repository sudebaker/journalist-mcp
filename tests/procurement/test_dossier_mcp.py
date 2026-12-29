"""Offline boundary tests for the MCP-specific budgets and source isolation."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from procurement_company_dossier import main as adapter
from borme_search import main as borme


class DossierBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(identifier="B12345678", name="EJEMPLO SL", periods=["2025-01"],
                         award_from="2025-01-01", award_to="2025-12-31",
                         borme_from="2025-01-01", borme_to="2025-01-03",
                         datasets=["placsp_minor"], execution_nuts="ES412")
        env = patch.dict(os.environ, {"PROCUREMENT_READ_DATABASE_URL": "fixture",
                                      "DATABASE_URL": "forbidden"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_local_grant_window_does_not_claim_national_coverage(self):
        args = dict(self.args, bdns_mode="local", identifier="B12345674")
        with patch.object(adapter.company, "call_tool", return_value=(None, "deadline_exceeded")):
            result = adapter.respond({"arguments": args})["structured_content"]
        guide = result["reading_guide"]
        self.assertIsNone(guide["BDNS_concesion_nacional"])
        self.assertEqual(guide["BDNS_fecha_concesion"], [args["award_from"], args["award_to"]])

    def test_partial_online_grants_reach_reading_guide(self):
        def answer(tool, *args, **kwargs):
            if tool == "bdns_search":
                return dict(results=[], coverage_status="partial", pages_verified=1, interruption="deadline"), None
            return None, "deadline_exceeded"

        with patch.object(adapter.company, "call_tool", side_effect=answer):
            result = adapter.respond({"arguments": self.args})["structured_content"]
        item = next(x for x in result["reading_guide"]["cobertura"] if x["source"] == "bdns_search")
        self.assertEqual((item["outcome"], item["status"], item["interruption"]),
                         ("inconclusive", "partial", "deadline"))

    def test_invalid_scope_never_calls_tools(self):
        with patch.object(adapter.company, "call_tool") as call:
            for change in ({"limit": True}, {"limit": 6}, {"periods": ["2025", "2025-01"]},
                           {"periods": ["2025-01"]*2}, {"borme_to": "2025-01-04"},
                           {"datasets": []}, {"datasets": ["placsp_minor"]*2},
                           {"identifier": "12345678A"}, {"execution_nuts": None},
                           {"url": "https://example.invalid"}, {"include_local_unverified": True}):
                with self.subTest(change=change):
                    response = adapter.respond({"arguments": dict(self.args, **change)})
                    self.assertEqual(response["error"]["code"], "INVALID_ARGUMENTS")
            call.assert_not_called()

    def test_missing_reader_never_uses_writer_or_network(self):
        del os.environ["PROCUREMENT_READ_DATABASE_URL"]
        with patch.object(adapter.company, "call_tool") as call:
            self.assertEqual(adapter.respond({"arguments": self.args})["error"]["code"], "NOT_CONFIGURED")
            call.assert_not_called()

    def test_expired_deadline_and_output_budget_preserve_other_sources(self):
        def source(tool, params, *, timeout, env):
            self.assertNotIn("DATABASE_URL", env)
            if tool == "procurement_supplier_profile":
                self.assertEqual(env["PROCUREMENT_READ_DATABASE_URL"], "fixture")
                self.assertIn("default_transaction_read_only=on", env["PGOPTIONS"])
                self.assertEqual(params["execution_nuts"], "ES412")
                return {"analysis_available": True, "metric": {"observations": []},
                        "analysis_reference": {"reference_id": "preserved"}}, None
            self.assertNotIn("PROCUREMENT_READ_DATABASE_URL", env)
            self.assertNotIn("execution_nuts", params)
            self.assertEqual(timeout, 1)
            return {"results": [{"title": "a"*adapter.SOURCE_BYTES}]}, None

        with patch.object(adapter.company, "call_tool", side_effect=source), \
             patch.object(adapter, "monotonic", side_effect=[0, 0, 22, 24]):
            result = adapter.respond({"arguments": self.args})["structured_content"]
        self.assertEqual(result["status"], "partial")
        contract, grants, acts = result["sources"]
        self.assertEqual(contract["data"]["analysis_reference"]["reference_id"], "preserved")
        self.assertEqual(grants["error_code"], "source_budget_exceeded")
        self.assertEqual(acts["error_code"], "deadline_exceeded")
        self.assertIsNone(acts["data"])

        coverage = result["reading_guide"]["cobertura"]
        self.assertEqual([s["outcome"] for s in coverage], ["unavailable", "failed", "not_queried"])

    def test_text_distinguishes_grant_replay_archive_scope_and_skipped_search(self):
        args = dict(self.args, periods=["2025-01", "2025-02"], limit=2)
        del args["execution_nuts"]
        del args["borme_from"]
        with patch.object(adapter.company, "call_tool") as call:
            self.assertFalse(adapter.respond({"arguments": args})["success"])
            call.assert_not_called()
        del args["borme_to"]
        invalid = adapter.respond({"arguments": dict(args, limit=20)})
        self.assertIn("1 a 5", invalid["error"]["message"])
        lookup = "https://example.invalid/grants?code=TEST&date=2025-04-01"
        basis = "https://example.invalid/rules"
        grant = {"id": "fixture", "url": basis, "title": "B12345678 EJEMPLO SL", "date": "2025-04-01",
                 "metadata": {"title_source": "beneficiario", "record_lookup_url": lookup,
                              "url_kind": "regulatory_basis", "codConcesion": "TEST", "importe": 25}}
        profile = {"analysis_available": True, "imported_periods": ["2025-01"],
                   "missing_periods": ["2025-02"], "eligible_award_observations": 0,
                   "metric": {"observations": []}}
        fallback = {"title": "Convocatoria", "metadata": {"title_source": "convocatoria"}}
        replies = [(profile, None), ({"results": [grant, fallback]}, None)]
        with patch.object(adapter.company, "call_tool", side_effect=replies) as call:
            reply = adapter.respond({"arguments": args})
        self.assertEqual(call.call_count, 2)
        result = json.loads(reply["content"][0]["text"])
        self.assertEqual(result, reply["structured_content"])
        guide = result["reading_guide"]
        self.assertEqual(guide["PLACSP_adjudicacion"], ["2025-01-01", "2025-12-31"])
        self.assertEqual(guide["BDNS_concesion_nacional"], guide["PLACSP_adjudicacion"])
        self.assertIsNone(guide["PLACSP_ejecucion_NUTS"])
        self.assertIn("nacional", guide["PLACSP_ambito"])
        self.assertIsNone(guide["BORME_publicacion_nacional_solo_nombre"])
        contracts, grants, acts = guide["cobertura"]
        self.assertEqual(contracts["publication_packages_imported"], ["2025-01"])
        self.assertEqual(contracts["publication_packages_missing"], ["2025-02"])
        self.assertEqual((contracts["status"], contracts["outcome"]), ("partial", "inconclusive"))
        self.assertTrue(grants["limit_reached"])
        self.assertEqual(acts["outcome"], "not_queried")
        self.assertNotIn("shown", acts)
        unknown, row = guide["registros_BDNS"]
        self.assertIsNone(unknown["beneficiario"])
        self.assertEqual(row["consulta_registro_BDNS"], lookup)
        self.assertEqual(row["bases_reguladoras_solo_contexto"], basis)
        self.assertEqual(row["beneficiario"], grant["title"])
        self.assertEqual(row["fecha_concesion"], grant["date"])
        self.assertEqual(result["sources"][1]["data"]["results"][0], grant)

    def test_borme_xml_requires_official_document_without_redirects(self):
        with patch.object(borme, "request_with_retry") as get:
            self.assertIsNone(borme.fetch_province_xml("https://example.invalid/diario_borme/xml.php?id=BORME-A-2025-1-02"))
            get.assert_not_called()
            get.return_value.status_code = 302
            self.assertIsNone(borme.fetch_province_xml("https://www.boe.es/diario_borme/xml.php?id=BORME-A-2025-1-02"))
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
