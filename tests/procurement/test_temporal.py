import json
import os
import unittest
from unittest.mock import patch

from test_corporate_events import notice, TRANSITION
from procurement_company_dossier import main as adapter

ARGS = dict(identifier="B12345674", name="FICTICIA SL", periods=["2025-01"],
            award_from="2025-01-01", award_to="2025-12-31",
            datasets=["placsp_minor"], borme_mode="archive", borme_province="09")


def award(date, version="a", source="fixture"):
    return dict(award_date=date, version_sha256=version*64, source_id=source,
                lot_id=None, result_index=1, net_eur="10")


def grant(date, explicit=True):
    return dict(date=date, title="B12345674 FICTICIA SL" if explicit else "FICTICIA SL",
                metadata=dict(title_source="beneficiario", codConcesion="SB123",
                              record_lookup_url="https://example.invalid/grant"))


class Temporal(unittest.TestCase):
    def run_case(self, awards=(), grants=(), records=None, error=None, **options):
        profile = dict(analysis_available=True, eligible_award_observations=len(awards),
                       metric=dict(observations=list(awards)))
        archive = dict(results=records if records is not None else [notice(TRANSITION)],
                       mode="archive", start="2025-01-01", end="2025-12-31",
                       coverage="requested_days_accounted")
        replies = [(profile, None), (dict(results=list(grants)), None),
                   (None, error) if error else (archive, None)]
        with patch.dict(os.environ, PROCUREMENT_READ_DATABASE_URL="fixture"), \
                patch.object(adapter.company, "call_tool", side_effect=replies) as call:
            reply = adapter.respond({"arguments": dict(ARGS, **options)})
        self.assertEqual(call.call_count, 3)
        data = json.loads(reply["content"][0]["text"])
        self.assertEqual(data, reply["structured_content"])
        return data

    def test_opt_in_inclusive_days_and_pointers(self):
        self.assertNotIn("temporal_comparison", self.run_case())
        awards = [award("2025-01-02"), award("2025-01-04", source="second"),
                  award("2025-01-05", source="outside")]
        data = self.run_case(awards, [grant("2025-01-03")], temporal_days=1, limit=5)
        comp = data["temporal_comparison"]
        self.assertEqual([p["delta_days"] for p in comp["pairs"]], [0, 1, -1])
        for p in comp["pairs"]:
            notice_event = data["timeline_sample"][int(p["borme"]["evidence"].split("/")[-1])]
            self.assertEqual(notice_event["record"]["metadata"]["actos"][p["borme"]["act_index"]], TRANSITION)
            self.assertEqual(p["borme"]["identity_match"], "name_candidate")
            self.assertNotIn("PERSONA", str(p))
        self.assertEqual(comp["pairs"][0]["anchor"]["identity_match"], "explicit_fiscal_id_in_record")
        filtered = self.run_case(awards, temporal_days=1, temporal_direction="before", limit=5)
        self.assertEqual([p["delta_days"] for p in filtered["temporal_comparison"]["pairs"]], [-1])

    def test_same_day_and_direction_do_not_expand_window(self):
        result = self.run_case([award("2025-01-02")], [grant("2025-01-03")],
                               temporal_anchor="grant", temporal_days=0)
        pair, = result["temporal_comparison"]["pairs"]
        self.assertEqual(pair["relation"], "same_day")
        later = self.run_case([award("2025-01-02")], temporal_days=1, temporal_direction="after")
        pair = later["temporal_comparison"]["pairs"][0]
        self.assertEqual((pair["delta_days"], pair["absolute_days"], pair["margin_days"]), (1, 1, 0))
        self.assertEqual(pair["relation"], "after")
        self.assertTrue(pair["within_window"])
        filtered_out = self.run_case([award("2025-01-02")], temporal_days=1, temporal_direction="before")
        self.assertEqual(filtered_out["temporal_comparison"]["excluded_by_direction"], 1)
        empty = self.run_case([award("2025-01-05")], temporal_days=1)
        self.assertEqual(empty["temporal_comparison"]["outcome"], "no_pairs_in_sample")
        with self.assertRaisesRegex(ValueError, "temporal_direction"):
            adapter.arguments(dict(ARGS, temporal_days=0, temporal_direction="after"))

    def test_registration_never_falls_back(self):
        args = dict(temporal_days=10, temporal_basis="registration")
        data = self.run_case([award("2025-01-02")], **args)["temporal_comparison"]
        self.assertEqual(data["pairs"][0]["delta_days"], -6)
        self.assertTrue(data["window_edges"][0]["before_start"])
        self.assertEqual(data["status"], "partial")
        for text in ("Sin inscripción.", TRANSITION.replace("27.12.24", "31.02.25"), TRANSITION + TRANSITION):
            comp = self.run_case([award("2025-01-02")], records=[notice(text)], **args)["temporal_comparison"]
            self.assertEqual(comp["pairs"], [])
            self.assertEqual(comp["omissions"]["missing_or_ambiguous_registration_date"], 1)

    def test_conflicts_missing_dates_and_timeout(self):
        comp = self.run_case([award("2025-01-02"), award("2025-01-03", "b"), award(None, source="none")],
                             [grant("2025-01-03", False)], temporal_days=3)["temporal_comparison"]
        self.assertEqual(comp["omissions"], {"conflicting_award": 1, "invalid_award_date": 1,
                                              "beneficiary_id_unconfirmed": 1})
        comp = self.run_case([award("2025-01-03")], records=[notice("A"), notice("B")],
                             temporal_days=0)["temporal_comparison"]
        self.assertEqual(comp["omissions"]["conflicting_notice"], 1)
        self.assertFalse(comp["pairs"])
        comp = self.run_case([award("2025-01-03")], temporal_days=0, error="timeout")["temporal_comparison"]
        self.assertEqual(comp["outcome"], "inconclusive")
        self.assertEqual(comp["coverage"][-1]["status"], "unavailable")

    def test_truncation_and_validation(self):
        records = [notice(TRANSITION, str(i)) for i in range(5)]
        rows = [award("2025-01-03", source=str(i)) for i in range(5)]
        data = self.run_case(rows, records=records, temporal_days=0, limit=5)["temporal_comparison"]
        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["pairs"]), 20)
        for args in ({"temporal_days": True}, {"temporal_days": 367}, {"temporal_basis": "registration"},
                     {"temporal_days": 1, "temporal_anchor": "person"}):
            with self.assertRaisesRegex(ValueError, "temporal_"):
                adapter.arguments(dict(ARGS, **args))
