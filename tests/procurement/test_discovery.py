import time
import unittest
from unittest.mock import patch

from test_analytics import record, row
from procurement import discovery as d

BASE = dict(datasets=["placsp_minor"], periods=["2024-06"], buyer_postal_province="09",
            execution_nuts="ES412", date_from="2024-06-01", date_to="2024-06-30")
NIF = "B12345674"


def municipal(sid, buyer, number=NIF, postal="09123", parents=("Ayuntamientos",)):
    r = record(sid, supplier=number)
    r["buyer"] = dict(name="Ayuntamiento de Ejemplo", parent_names=list(parents),
                      location=dict(postal_zone=postal, country_code="ES"),
                      identifiers=[dict(scheme="NIF", value=buyer)])
    r["results"][0]["winners"][0]["name"] = "SOCIEDAD FICTICIA SL"
    return row(r)


def pair(n=NIF):
    return [municipal(n+"1", "P1234567D", n), municipal(n+"2", "P2234567B", n)]


def grant(number=NIF, source="beneficiario"):
    return dict(official=True, source="BDNS", title=number+" SOCIEDAD FICTICIA SL", date="2024-06-10",
                metadata=dict(title_source=source, codConcesion="SB123", importe=42,
                              urlBR="https://example.invalid/bases",
                              record_lookup_url="https://example.invalid/individual"))


class Discovery(unittest.TestCase):
    def execute(self, rows, response=None, **options):
        with patch.object(d.a, "fetch", return_value=(rows, ["2024-06"], [])), \
                patch.object(d, "call_tool", return_value=response or ({"results": []}, None)) as fetch:
            result = d.discover(None, d.parse(dict(BASE, **options)), time.monotonic()+20)
        self.calls = fetch.call_args_list
        return result

    def test_overlapping_channels_one_grant_and_no_name_matching(self):
        rows = pair() + [municipal("another", "P1234567D")]
        data = [grant(), grant(), grant("A12345674"), grant(NIF, "convocatoria"), grant("ES"+NIF)]
        result = self.execute(rows + rows, ({"results": data}, None), datasets=["placsp_minor", "placsp_profiles"])
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn("PROCUREMENT_READ_DATABASE_URL", self.calls[0].kwargs["env"])
        item, = result["candidates"]
        self.assertEqual(item["distinct_municipalities"], 2)
        self.assertEqual(len(item["evidence"]), 2)
        self.assertEqual(len(item["evidence"][0]["datasets"]), 2)
        self.assertEqual(item["bdns"]["status"], "explicit_fiscal_match")
        self.assertTrue(item["bdns"]["limit_reached"])
        one, = item["bdns"]["grants"]
        self.assertTrue(one["record_lookup_url"].endswith("/individual"))
        self.assertNotIn("bases", str(one))

    def test_distinct_legal_buyers_and_company_only(self):
        rows = [pair()[0], municipal("repeat", "P1234567D"), municipal("other", "P2234567B", postal="28001"),
                municipal("other-org", "P2234567B", parents=["Diputaciones"]), pair("A12345674")[1]]
        local = municipal("smaller", "P2234567B")
        local[3]["buyer"]["name"] = "Alcaldía de la Entidad Local Menor de Ejemplo"
        rows.append(local)
        for number in ("12345678Z", "B12345675", "ES"+NIF, "B00000000"):
            rows.extend(pair(number))
        self.assertEqual(self.execute(rows)["outcome"], "inconclusive")
        self.assertFalse(self.calls)
        self.assertEqual(self.execute(pair(), min_authorities=3)["candidates"], [])

    def test_pagination_coverage_and_deadline(self):
        rows = pair() + pair("A12345674")
        first = self.execute(rows, (None, "timeout"), limit=1, periods=["2024-05", "2024-06"])
        self.assertEqual(first["coverage"][0]["missing"], ["2024-05"])
        self.assertEqual(first["candidates"][0]["bdns"]["status"], "unavailable")
        self.assertEqual(len(self.calls), 1)
        second = self.execute(rows, cursor=first["next_cursor"], periods=["2024-05", "2024-06"])
        self.assertIsNone(second["next_cursor"])
        self.assertNotEqual(first["candidates"][0]["identifier"], second["candidates"][0]["identifier"])
        with self.assertRaises(d.RecoverableQueryError):
            self.execute(rows, cursor=first["next_cursor"])
        self.assertEqual(d.grants(NIF, BASE, 0)["status"], "not_queried")

    def test_no_assumption_on_failure_or_nominal_hit(self):
        result = self.execute(pair(), ({"results": [grant("A12345674")]}, None))
        self.assertEqual(result["candidates"][0]["bdns"]["status"], "unconfirmed")
        with patch.object(d.a, "fetch", side_effect=TimeoutError()):
            self.assertEqual(d.discover(None, d.parse(BASE), time.monotonic()+10)["outcome"], "unavailable")
        for change in (dict(limit=6), dict(buyer_postal_province="ES412"), dict(datasets=[]),
                       dict(periods=["2024", "2024-06"]), dict(min_authorities=True), dict(url="x")):
            with self.assertRaises(d.RecoverableQueryError):
                d.parse(dict(BASE, **change))

    def test_mcp_text_preserves_unavailable_source(self):
        import json
        import os
        import sys
        from unittest.mock import MagicMock
        from procurement_company_discovery.main import respond
        db = MagicMock()
        with patch.dict(sys.modules, psycopg2=db), patch.dict(os.environ, PROCUREMENT_READ_DATABASE_URL="fixture"), \
                patch.object(d.a, "fetch", side_effect=[TimeoutError(), (pair(), ["2024-06"], [])]), \
                patch.object(d, "call_tool", return_value=(None, "timeout")):
            response = respond({"arguments": dict(BASE, datasets=["placsp_minor", "placsp_profiles"])})
        data = json.loads(response["content"][0]["text"])
        self.assertEqual(data, response["structured_content"])
        self.assertEqual(data["coverage"][0]["status"], "unavailable")
        self.assertEqual(data["candidates"][0]["bdns"]["status"], "unavailable")
        self.assertEqual(db.connect.call_args.kwargs["options"], "-c default_transaction_read_only=on")
