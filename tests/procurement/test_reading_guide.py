import json
import os
import unittest
from unittest.mock import patch

from test_temporal import ARGS, grant, notice
from test_scheme_review import profile, published, NUMBER
from procurement_company_dossier import main as adapter
from procurement import provinces


class ReadingGuide(unittest.TestCase):
    def dossier(self, code="09", returned=None, beneficiary=None, **kwargs):
        scheme = kwargs.get("scheme", "NIF")
        other = "NIF" if scheme == "CIF" else "CIF"
        strict = profile([], [published("other", (other, NUMBER))], scheme)
        subsidy = grant("2025-07-18")
        subsidy["metadata"].update(nivel2="Palencia", nivel3="Organismo ficticio")
        if beneficiary:
            subsidy["title"] = beneficiary
        body = "Cambio de denominación social. FICTICIA SL. Datos registrales. H ZZ 99999, I/A 4 (10.01.25)."
        archive = dict(mode="archive", province=returned or code, start="2025-01-01", end="2025-12-31",
                       coverage="requested_days_accounted", results=[notice(body, published="2025-01-17")])
        replies = [(strict, None), (dict(results=[subsidy]), None), (archive, None)]
        with patch.dict(os.environ, PROCUREMENT_READ_DATABASE_URL="fixture"), \
                patch.object(adapter.company, "call_tool", side_effect=replies) as call:
            reply = adapter.respond({"arguments": dict(ARGS, borme_province=code, **kwargs)})
        self.assertEqual(call.call_count, 3)
        self.assertEqual(call.call_args_list[0].args[1]["supplier_scheme"], scheme)
        result = json.loads(reply["content"][0]["text"])
        self.assertEqual(result, reply["structured_content"])
        return result

    def test_territories_and_schemes_are_independent(self):
        self.assertEqual(len(provinces.NAMES), 52)
        for code, name, options in [("09", "Burgos", {"scheme": "CIF"}),
                                    ("34", "Palencia", {"scheme": "NIF"}), ("15", "Coruña, A", {})]:
            guide = self.dossier(code, **options)["reading_guide"]
            self.assertEqual(guide["fiscal_filter"]["requested_scheme"], options.get("scheme"))
            self.assertEqual(guide["fiscal_filter"]["defaulted"], not options)
            profile_row, _, archive = guide["cobertura"]
            self.assertEqual(archive["registry_province"]["name"], name)
            self.assertEqual(guide["registros_BDNS"][0]["grantor_area"], "Palencia")
            self.assertEqual(profile_row["strict_filter"]["scheme"], options.get("scheme", "NIF"))
            self.assertNotEqual(profile_row["scheme_review"]["searched_scheme"], profile_row["strict_filter"]["scheme"])
            self.assertTrue(profile_row["scheme_review"]["excluded_from_timeline"])
        conflict = self.dossier(returned="34")["reading_guide"]["cobertura"][-1]
        self.assertTrue(conflict["registry_province"]["conflict"])
        self.assertIsNone(conflict["registry_province"]["name"])

    def test_conflicting_beneficiary_identifiers_excluded(self):
        data = self.dossier(beneficiary=NUMBER + " FICTICIA SL A12345674", temporal_days=200)
        grant_row = data["reading_guide"]["registros_BDNS"][0]
        self.assertTrue(grant_row["beneficiary_id_conflict"])
        self.assertIsNone(grant_row["observed_beneficiary_id"])
        self.assertFalse(data["temporal_comparison"]["pairs"])

    def test_window_arithmetic(self):
        for basis, distance in [("publication", 182), ("registration", 189)]:
            for limit in (180, distance, 190):
                comparison = self.dossier(temporal_days=limit, temporal_basis=basis)["temporal_comparison"]
                included = limit >= distance
                self.assertEqual(len(comparison["pairs"]), int(included))
                self.assertEqual(comparison["excluded_by_distance"], int(not included))
                pair = comparison["pairs"][0] if included else comparison["nearest_outside_window"]
                self.assertEqual(pair["delta_days"], -distance)
                self.assertEqual(pair["absolute_days"], distance)
                self.assertEqual(pair["within_window"], included)
                self.assertEqual(pair["margin_days"], limit - distance)
                self.assertEqual(pair["relation"], "before")
