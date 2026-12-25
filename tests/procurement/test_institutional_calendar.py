import unittest

from test_acquisition import DATASETS
from procurement import institutional as cal


def config(channel="contract", basis="award", anchor="held_vote", days=13, process="BOE-A-2026-1260"):
    return cal.options(dict(calendar_process=process, calendar_basis=basis,
                            calendar_anchor=anchor, calendar_days=days), channel)


class CalendarTests(unittest.TestCase):
    def test_validation(self):
        self.assertIsNone(cal.options({}, "ads"))
        for kwargs in [dict(process="2027"), dict(days=True), dict(days=367),
                       dict(anchor="estimated"), dict(basis="publication")]:
            with self.assertRaises(ValueError):
                config(**kwargs)
        with self.assertRaises(ValueError):
            cal.options({"calendar_days": 2}, "ads")

    def test_same_date_different_authorities(self):
        a = config(process="BOE-A-2023-8458")["process"]
        b = config(process="BOE-A-2023-8493")["process"]
        self.assertEqual(a["dates"]["scheduled_vote"], b["dates"]["scheduled_vote"])
        for key in ("type", "territory", "issuer", "act"):
            self.assertNotEqual(a[key], b[key])
        self.assertNotEqual(a["dates"]["results_publication"], b["dates"]["results_publication"])

    def test_partial_no_poll(self):
        partial = "BOE-A-2023-20503/09050002"
        data = dict(results=[dict(period_raw="26/11/2023", id="test", reference="ref")])
        cal.attach(data, config("ads", "advertising_start", process=partial))
        result = data["calendar_comparison"]
        self.assertEqual(result["status"], "unconfirmed_milestone")
        self.assertEqual(result["items"], [])
        self.assertEqual(result["process"]["exception"], "no_candidates")
        self.assertEqual(result["process"]["dates"]["results_resolution"], "2023-12-28")
        self.assertEqual(result["process"]["dates"]["results_publication"], "2024-02-20")
        cal.attach(data, config("ads", "advertising_start", "scheduled_vote", 0, partial))
        self.assertTrue(data["calendar_comparison"]["items"][0]["within_window"])

    def test_award_boundaries_and_unknown_modification(self):
        dates = ["2026-03-02", "2026-03-15", "2026-03-29", None]
        row = dict(record_kind="contract", source_id="test", version_sha256="v", source_updated_at="2026-03-15",
                   results=[dict(award_date=d, winners=[{}]) for d in dates])
        d = dict(rows=[row])
        cal.attach(d, config())
        result = d["calendar_comparison"]
        self.assertEqual([x["signed_days"] for x in result["items"]], [-13, 0, 14])
        self.assertEqual([x["within_window"] for x in result["items"]], [True, True, False])
        self.assertEqual(result["items"][2]["margin_days"], -1)
        self.assertEqual(result["omitted"]["missing_or_imprecise_day"], 1)
        self.assertEqual(len(result["process"]["sources"]["results_corrections"]), 2)
        cal.attach(d, config(basis="modification"))
        self.assertEqual(d["calendar_comparison"]["status"], "no_comparable_dates")

    def test_periods_and_limit(self):
        data = dict(results=[dict(id="c", reference="r", period_raw=x) for x in
                             ["2026", "T1 2026", "2026-02-27 – 2026-03-13"]])
        cal.attach(data, config("ads", "advertising_end", "campaign_end", 0))
        self.assertEqual(data["calendar_comparison"]["items"][0]["signed_days"], 0)
        self.assertEqual(data["calendar_comparison"]["omitted"]["missing_or_imprecise_day"], 2)
        row = data["results"][2]
        data["results"] = [row] * 21
        cal.attach(data, config("ads", "advertising_start", "campaign_start", 0))
        self.assertEqual(data["calendar_comparison"]["omitted"]["limit"], 1)

    def test_execution_and_publication(self):
        d = dict(source=dict(published="2026-03-14T23:00:00Z"), lots=[
            dict(lot_id="2", events=[dict(type="modification", dates={"dataModificacio":"2026-03-12"})])])
        for basis, delta in [("publication", 0), ("modification", -3)]:
            cal.attach(d, config("pscp", basis))
            self.assertEqual(d["calendar_comparison"]["items"][0]["signed_days"], delta)
        cal.attach(d, config("pscp", "award"))
        self.assertFalse(d["calendar_comparison"]["items"])

    def test_dossier(self):
        grant = dict(type="grant", identity_match="explicit_fiscal_id_in_record", date="2026-03-01",
                     reference=dict(codConcesion="example", record_lookup_url="test"))
        notice = dict(type="corporate_publication", date="2026-03-02",
                      reference=dict(identificador="notice", numero_anuncio="1", provincia="09"))
        data = dict(timeline_sample=[grant, notice, dict(grant, identity_match="query_only")])
        cal.attach(data, config("dossier", "grant"))
        self.assertEqual(len(data["calendar_comparison"]["items"]), 1)
        self.assertEqual(data["calendar_comparison"]["omitted"]["beneficiary_id_unconfirmed"], 1)
        cal.attach(data, config("dossier", "registry_publication"))
        evidence = data["calendar_comparison"]["items"][0]["evidence"]
        self.assertEqual(evidence["identity"], "name_candidate")
        self.assertEqual(evidence["registry_province"], "09")
