"""Offline boundary tests for the MCP-specific budgets and source isolation."""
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

    def test_borme_xml_requires_official_document_without_redirects(self):
        with patch.object(borme, "request_with_retry") as get:
            self.assertIsNone(borme.fetch_province_xml("https://example.invalid/diario_borme/xml.php?id=BORME-A-2025-1-02"))
            get.assert_not_called()
            get.return_value.status_code = 302
            self.assertIsNone(borme.fetch_province_xml("https://www.boe.es/diario_borme/xml.php?id=BORME-A-2025-1-02"))
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
