"""Offline evidence checks for the company's public-funding research profile."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[2] / "tools"


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name + "_fixture", TOOLS / name / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CrossSourceEvidenceTests(unittest.TestCase):
    def test_borme_returns_candidate_and_document_reference(self):
        tool = load_tool("borme_search")
        item = {"titulo": "EJEMPLO SA", "identificador": "BORME-C-fixture", "seccion": "C",
                "url_html": "https://www.boe.es/diario_borme/txt.php?id=BORME-C-fixture"}
        evidence = tool._evidence_from_secondary_item(item, "EJEMPLO", "2025-01-03")[0]
        self.assertEqual(evidence["metadata"]["identity_match"], "name_candidate")
        text = tool._render_results("EJEMPLO", [evidence])
        self.assertIn("no identidad fiscal confirmada", text)
        self.assertIn(item["url_html"], text)
        self.assertIn(item["identificador"], text)

    def test_bdns_reports_exact_id_query_separately_from_name_candidates(self):
        tool = load_tool("bdns_search")
        item = {"id": 123, "codConcesion": "fixture-grant", "beneficiario": "EJEMPLO SA",
                "fechaConcesion": "2025-01-03", "importe": 1000}
        for target_type, match in (("cif", "fiscal_id_query"), ("name", "text_query_candidate")):
            with self.subTest(target_type=target_type):
                ev = tool._item_to_evidence(item, "fixture", "ejemplo", target_type)
                self.assertEqual(ev["metadata"]["identity_match"], match)
                self.assertEqual(ev["metadata"]["bdns_id"], 123)
                output = io.StringIO()
                args = {"target": "fixture", "target_type": target_type, "count": 3,
                        "date_from": "2025-01-01", "date_to": "2025-01-31"}
                with patch.object(tool, "search_bdns", return_value=([ev], None)), \
                     patch("sys.stdin", io.StringIO(json.dumps({"arguments": args}))), \
                     contextlib.redirect_stdout(output):
                    tool.main()
                result = json.loads(output.getvalue())
                self.assertTrue(result["success"])
                self.assertEqual(result["structured_content"]["results"][0]["metadata"]["identity_match"], match)
                text = result["content"][0]["text"]
                self.assertIn("ID registro BDNS: 123", text)
                self.assertIn("fixture-grant", text)
                self.assertIn("no es un censo ni un total de ayudas", text)
                self.assertIn(ev["url"], text)
