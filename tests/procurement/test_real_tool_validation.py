import json
import unittest
from unittest.mock import patch
from test_analytics import record, row
from procurement import analytics
from real_tool_validation import BASE, scope_selection, compact, verify_reference


class RealToolValidationTests(unittest.TestCase):
    def test_select_scope_by_eligible_distinct_sources(self):
        rows = [row(record(str(i), date_="2025-01-02", updated="2025-01-03T00:00:00Z"))
                for i in range(5)]
        awards, _, _ = analytics.observations(rows, analytics.shape("concentration", BASE))
        self.assertEqual(scope_selection(rows, awards), (("NIF", "B001"), ("12345678", "2"),
                                                         ("ID_PLATAFORMA", "buyer1")))

    def test_aggregate_report_never_exposes_party_or_evidence_identifiers(self):
        result = {"imported_periods": BASE["periods"], "missing_periods": [],
                  "eligible_award_observations": 1, "distinct_eligible_source_ids": 1,
                  "analysis_status": "observed_sample", "exclusions": {},
                  "metric": {"eligible_net_eur": "100", "supplier_identifier_groups": 1, "hhi_0_10000": "10000",
                             "top_suppliers": [{"identifier": "PRIVATE-ID", "share_pct": "100.00",
                                                "evidence_sample": [{"source_id": "SOURCE-ID"}]}]}}
        with patch("real_tool_validation.verified", return_value=1):
            report = compact("concentration", result, 0.1, {})
        self.assertNotIn("PRIVATE-ID", json.dumps(report))
        self.assertNotIn("SOURCE-ID", json.dumps(report))
        self.assertEqual(report["metrics"]["top_1_share_pct"], "100.00")
        self.assertEqual(report["evidence_samples_verified"], 1)

    def test_reference_verifier_rejects_tampered_result_and_archive(self):
        packages = [{"period": "2025-01", "archive_sha256": "a"*64,
                     "source_url": "https://example.invalid", "archive_size": 100}]
        with patch("procurement.analytics.fetch", return_value=([], ["2025-01"], packages)):
            result = analytics.run(None, "concentration", analytics.shape("concentration", BASE))
        verify_reference("concentration", BASE, result, {"2025-01": "a"*64})
        with self.assertRaises(RuntimeError):
            verify_reference("concentration", BASE, result, {"2025-01": "b"*64})
        result["metric"]["eligible_net_eur"] = "999"
        with self.assertRaises(RuntimeError):
            verify_reference("concentration", BASE, result, {"2025-01": "a"*64})
