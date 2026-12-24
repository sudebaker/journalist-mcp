"""Synthetic examples of the structures in BORME-A-2025-2-09 and BORME-A-2026-39-09."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from procurement import company_research, corporate_events
from procurement_company_dossier import main as adapter

SAMPLE = dict(identifier="B12345678", name="EJEMPLO SL", periods=["2025-01"],
              award_from="2025-01-01", award_to="2025-12-31",
              borme_from="2025-01-03", borme_to="2025-01-03", datasets=["placsp_minor"])
TRANSITION = ("Ceses/Dimisiones. Adm. Unico: PERSONA DE PRUEBA. "
              "Nombramientos. LiqUnico: PERSONA DE PRUEBA. Disolución. Voluntaria. "
              "Extinción. Datos registrales. S 8 , H BU 99991, I/A 4 (27.12.24).")
CORRECTION = ("Fe de erratas: Se rectifica el nombramiento de la apoderada mancomunada "
              "y solidaria siendo el correcto nombrar a PERSONA DE PRUEBA. "
              "Datos registrales. S 8 , H BU 99992, I/A 34 ( 5.02.26).")
RENAME = ("Cambio de denominación social. EJEMPLO NUEVO SL. "
          "Datos registrales. S 8 , H BU 99993, I/A 6 (19.02.26).")


def notice(body, number="90001", published="2025-01-03"):
    return {"title": "EJEMPLO SL", "date": published, "source": "borme", "id": "same-id",
            "url": "https://example.invalid/notice",
            "metadata": {"identificador": "fixture-" + published, "numero_anuncio": number,
                         "seccion": "A", "actos": [body]}}


def collect(records):
    def fetch(tool, params):
        if tool == "procurement_supplier_profile":
            return {"analysis_available": False}, None
        return {"results": records if tool == "borme_search" else []}, None
    day = records[0]["date"]
    args = adapter.arguments(dict(SAMPLE, borme_from=day, borme_to=day))
    return company_research.collect(args, fetch)["timeline_sample"]


class CorporateEvents(unittest.TestCase):
    def test_transition_does_not_resolve_identity_or_current_role(self):
        record = notice(TRANSITION)
        record["metadata"]["actos"].append(TRANSITION)
        timeline = collect([record, record])
        self.assertEqual(len(timeline), 1)
        publication = timeline[0]
        self.assertEqual(publication["reference"]["numero_anuncio"], "90001")
        self.assertEqual(publication["identity_match"], "name_candidate")
        details = publication["corporate_events"]
        self.assertEqual(details["publication_date"], "2025-01-03")
        self.assertEqual(details["current_status"], "unverified")
        self.assertEqual(details["identity"], "unlinked_mentions")
        self.assertEqual([(e["kind"], e["role"]) for e in details["events"]],
                         [("cessation", "Adm. Unico"), ("appointment", "LiqUnico")])
        for event in details["events"]:
            self.assertEqual(event["registry"], {"sheet": "BU 99991", "entry": "4",
                                                "registration_date": "2024-12-27"})
            self.assertEqual(publication["record"]["metadata"]["actos"][event["act_index"]], TRANSITION)

    def test_correction_and_name_change_are_distinct_despite_identical_titles_and_ids(self):
        rows = collect([notice(CORRECTION, "90002", "2026-02-26"), notice(RENAME, "90003", "2026-02-26")])
        events = [e for row in rows for e in row["corporate_events"]["events"]]
        self.assertEqual([e["kind"] for e in events], ["correction", "name_change"])
        self.assertTrue(events[0]["requires_review"])
        self.assertEqual(events[0]["role_mentioned"], "apoderada mancomunada y solidaria")
        self.assertNotIn("published_name", events[0])
        self.assertEqual(events[0]["registry"]["registration_date"], "2026-02-05")
        self.assertEqual(events[1]["published_name"], "EJEMPLO NUEVO SL")
        self.assertEqual(events[1]["registry"]["sheet"], "BU 99993")
        self.assertEqual(events[1]["registry"]["registration_date"], "2026-02-19")

    def test_separate_mentions_and_unsupported_prose(self):
        body = ("Declaración de unipersonalidad. Socio único: EJEMPLO HOLDING SL. "
                "Ceses/Dimisiones. Adm. Mancom.: PERSONA A;PERSONA B. "
                "Nombramientos. Adm. Unico: PERSONA A. Otros conceptos: sin verificar. "
                "Datos registrales. H BU 99991, I/A 1 (31.02.25).")
        events = corporate_events.extract(notice(body))["events"]
        self.assertEqual([e["kind"] for e in events],
                         ["sole_shareholder_declaration", "cessation", "cessation", "appointment"])
        self.assertEqual([e["published_name"] for e in events],
                         ["EJEMPLO HOLDING SL", "PERSONA A", "PERSONA B", "PERSONA A"])
        self.assertIsNone(events[0]["registry"]["registration_date"])
        self.assertEqual(corporate_events.extract(notice("Otros conceptos. Sin detalle."))["events"], [])
        self.assertEqual(corporate_events.extract(notice(TRANSITION, None))["events"], [])

    def test_correction_quoting_an_appointment_is_not_a_second_appointment(self):
        details = corporate_events.extract(notice("Fe de erratas: Texto. " + TRANSITION))
        self.assertEqual([e["kind"] for e in details["events"]], ["correction"])

    def test_bounds_preserve_original(self):
        record = notice(TRANSITION)
        with patch.object(corporate_events, "MAX_EVENTS", 1):
            details = corporate_events.extract(record)
            self.assertTrue(details["truncated"])
            self.assertEqual(len(details["events"]), 1)
        def fetch(tool, params, **kwargs):
            if tool == "procurement_supplier_profile":
                return {"analysis_available": False}, None
            return {"results": [record] if tool == "borme_search" else []}, None

        with patch.dict(os.environ, {"PROCUREMENT_READ_DATABASE_URL": "fixture-only"}, clear=True), \
             patch.object(adapter.company, "call_tool", side_effect=fetch), \
             patch.object(adapter, "RESULT_BYTES", 1):
            result = adapter.dossier(adapter.arguments(SAMPLE))
        event = result["timeline_sample"][0]
        self.assertEqual(event["corporate_events"]["reason"], "result_budget_exceeded")
        self.assertEqual(event["record"], record)
