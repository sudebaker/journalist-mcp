"""Offline regression tests; never contact public services."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from boe_search import main as boe
from borme_search import main as borme
from contratacion_search import main as contracts
from transparency_search import main as transparency


class StabilityTests(unittest.TestCase):
    def test_bulletins_distinguish_http_errors(self):
        for module, fetch in ((boe, boe.fetch_boe_day), (borme, borme.fetch_borme_day)):
            with self.subTest(module=module.__name__):
                with patch.object(module, "request_with_retry", return_value=Mock(status_code=500)):
                    with self.assertRaisesRegex(RuntimeError, "HTTP 500"):
                        fetch("20260101")
                with patch.object(module, "request_with_retry", return_value=Mock(status_code=404)):
                    self.assertEqual(fetch("20260101"), [])
                with patch.object(module, "request_with_retry", return_value=Mock(status_code=200, **{"json.return_value": {}})):
                    with self.assertRaisesRegex(RuntimeError, "invalid source response"):
                        fetch("20260101")

    def test_nested_multiple_winners(self):
        ns = contracts.NS
        xml = f"""<entry xmlns="{ns['atom']}" xmlns:cac="{ns['cac']}" xmlns:cbc="{ns['cbc']}" xmlns:x="{ns['cac-place-ext']}">
        <title>Fixture</title><updated>2026-01-01</updated><x:ContractFolderStatus>
        <x:LocatedContractingParty><cac:Party><cac:PartyIdentification><cbc:ID schemeName="NIF">Q1234567L</cbc:ID></cac:PartyIdentification></cac:Party></x:LocatedContractingParty><cac:TenderResult><cac:WinningParty><cac:PartyName><cbc:Name>First</cbc:Name></cac:PartyName></cac:WinningParty></cac:TenderResult>
        <cac:TenderResult><cac:WinningParty><cac:PartyName><cbc:Name>Second</cbc:Name></cac:PartyName><cac:PartyIdentification><cbc:ID schemeName="NIF">B12345678</cbc:ID></cac:PartyIdentification></cac:WinningParty></cac:TenderResult>
        </x:ContractFolderStatus></entry>"""
        result = contracts._parse_entry(ET.fromstring(xml), "name:Second")
        self.assertEqual(result["metadata"]["adjudicatario_nif"], "")
        self.assertEqual(result["metadata"]["organo_nif"], "Q1234567L")
        self.assertEqual(len(result["metadata"]["adjudicatarios"]), 2)
        self.assertTrue(contracts._entry_matches(result, "B12345678", "cif"))

    def test_contract_page_limit_is_partial(self):
        day = contracts.date(2026, 1, 1)
        payload = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>1</id><updated>2026-01-01</updated></entry><link rel="next" href="https://example.invalid/next"/></feed>'
        coverage = {}
        with patch.object(contracts, "REQUESTS_AVAILABLE", True), patch.object(contracts, "MAX_LIVE_PAGES", 1), patch.object(contracts, "read", return_value=payload):
            results, error = contracts._search_live_atom("fixture", "name", day, day, 10, coverage)
        self.assertIsNone(error)
        self.assertEqual(results, [])
        self.assertEqual(coverage["coverage_status"], "partial")

    def test_transparency_failure_not_empty_success(self):
        with patch.object(transparency, "REQUESTS_AVAILABLE", True):
            with patch.object(transparency, "request_with_retry", return_value=Mock(status_code=503)):
                results, error = transparency.search_transparency("test", "name", "all", "", "", 10)
                self.assertIsNone(results)
                self.assertIn("503", error)
            results, error = transparency.search_transparency("test", "name", "altos_cargos", "", "", 10)
            self.assertIsNone(results)
            self.assertIn("Unsupported", error)

    def test_cache_representation_keys(self):
        from common.http_cache import HTTPCache
        key = HTTPCache._generate_key
        self.assertNotEqual(key("GET", "https://example.invalid", {}, True, "application/json"),
                            key("GET", "https://example.invalid", {}, True, "text/html"))

    def test_province_unavailable(self):
        with patch.object(borme, "fetch_province_xml", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "province XML"):
                borme._search_primary_day([{"url_xml": "fixture"}], "test", 10, "2026-01-01")


if __name__ == "__main__":
    unittest.main()
