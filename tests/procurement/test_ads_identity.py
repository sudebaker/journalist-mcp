import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_acquisition
from institutional_ads import identity
from procurement_company_dossier import main

BASE = dict(catalog="catalunya-2025", adapter="socrata-net-v1", sha256="a"*64,
            card_id="row-fixture", field="awardee", label="Ficticia", role="contractor",
            nif="B12345674", legal_name="FICTICIA SL", valid_from="2025-01-01",
            valid_to="2025-12-31", reviewed_on="2025-12-31",
            url="https://www.boe.es/ejemplo-ficticio", locator="anexo de ejemplo",
            scope="Campaña ficticia de prueba")
ROW = dict(id=BASE["card_id"], awardee="Ficticia", support="Ficticia", net_cents=150)


def resolve(entries, row=ROW, ref=BASE):
    source = dict(source=dict(layout=ref["adapter"], year=2025), sha256=ref["sha256"])
    return identity.resolve(ref["catalog"], source, row, entries)


class Reviews(unittest.TestCase):
    def test_exact_field_and_ambiguous_or_partial(self):
        for change, status in [({}, "documented"), (dict(valid_from="2025-01-02"), "needs_review"),
                               (dict(valid_from="2026-01-01", valid_to="2026-03-31"), "outside_period"),
                               (dict(label="Ficticia SL"), "unknown"), (dict(sha256="b"*64), "unknown"),
                               (dict(card_id="row-other"), "unknown"), (dict(adapter="other"), "unknown")]:
            links = resolve([dict(BASE, **change)])["links"]
            self.assertEqual([i["status"] for i in links], [status, "unknown"])
        ambiguous = resolve([BASE, dict(BASE, nif="A12345674")])["links"][0]
        self.assertEqual(ambiguous["status"], "needs_review")
        self.assertNotIn("evidence", ambiguous)

    def test_granularity(self):
        madrid = dict(BASE, catalog="madrid-national-2025", adapter="unit-quarter-v1",
                      field="support", role="publisher", valid_from="2025-04-01", valid_to="2025-06-30")
        support = dict(id=ROW["id"], support="Ficticia", quarter=2)
        self.assertEqual(resolve([madrid], support, madrid)["links"][0]["status"], "documented")
        campaign = dict(id=ROW["id"], name="Ficticia", quarter=2)
        self.assertFalse(resolve([madrid], campaign, madrid)["links"])
        cyl = dict(BASE, catalog="castilla-y-leon", adapter="annual-label-v1",
                   field="published_label", role="agency")
        row = dict(id=ROW["id"], published_label="Ficticia", medium="Prensa", year=2025)
        self.assertEqual(resolve([cyl], row, cyl)["links"][0]["status"], "needs_review")
        self.assertEqual(resolve([cyl], dict(row, medium="Agencia"), cyl)["links"][0]["status"], "documented")
        self.assertFalse(resolve([BASE], ROW, dict(BASE, adapter="campaign-card-v1"))["links"])

    def test_only_operator_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"reviews.json"
            path.write_text(json.dumps([BASE]))
            path.chmod(0o600)
            with patch.dict(os.environ, {"ADS_REVIEW_FILE": str(path)}):
                self.assertEqual(identity.reviews(), ([BASE], "loaded"))
                path.chmod(0o666)
                self.assertEqual(identity.reviews(), ([], "unavailable"))
        for change in [dict(nif="B12345678"), dict(nif="12345678Z"), dict(role="publisher"),
                       dict(url="https://www.boe.es.invalid/test"), dict(locator="")]:
            with self.assertRaises(ValueError):
                identity.validate(dict(BASE, **change))

    def test_dossier_preserves_source_boundaries(self):
        opts = dict(name=BASE["legal_name"], identifier=BASE["nif"], periods=["2025-01"],
                    datasets=["placsp_minor"], award_from="2025-01-01", award_to="2025-12-31",
                    borme_from="2025-01-01", borme_to="2025-01-01", ads_card_id=ROW["id"],
                    ads_catalog=BASE["catalog"], ads_sha256=BASE["sha256"])
        env = dict(ADS_REVIEW_FILE="/fixture", ADS_READ_DSN="reader", PROCUREMENT_READ_DATABASE_URL="test")
        def source(tool, params, *, timeout, env):
            if tool == "institutional_ads":
                self.assertNotIn("PROCUREMENT_READ_DATABASE_URL", env)
                self.assertLessEqual(timeout, 3)
                return dict(source=dict(sha256=BASE["sha256"]), review_status="loaded",
                            results=[dict(ROW, corporate_review=resolve([BASE]))]), None
            self.assertNotIn("ADS_READ_DSN", env)
            if tool == "procurement_supplier_profile":
                return dict(analysis_available=True, eligible_award_observations=1, missing_periods=[],
                            metric=dict(observations=[dict(source_id="demo", version_sha256="f"*64,
                                        net_eur="12", award_date="2025-02-10")])), None
            if tool == "bdns_search":
                return dict(results=[dict(date="2025-02-01", title="B12345674 FICTICIA SL",
                            metadata=dict(title_source="beneficiario", codConcesion="demo", importe=10))]), None
            return dict(results=[dict(date="2025-01-01", title="FICTICIA SL", metadata={})]), None

        with patch.dict(os.environ, env, clear=True), patch.object(main.company, "call_tool", side_effect=source):
            def call(**changes):
                reply = main.respond(dict(arguments=dict(opts, **changes)))
                return json.loads(reply["content"][0]["text"])
            data = call()
            self.assertTrue(data["advertising"]["linked"])
            self.assertEqual({r["identity_match"] for r in data["timeline_sample"]},
                             {"exact_published_identifier", "explicit_fiscal_id_in_record", "name_candidate"})
            for change, reason in [(dict(identifier="A12345674"), "no_verified_link"),
                                   (dict(name="OTRA"), "name_conflict"), (dict(ads_sha256="b"*64), "snapshot_changed"),
                                   (dict(award_from="2025-01-02"), "outside_or_partial_period")]:
                result = call(**change)
                self.assertEqual(result["advertising"]["status"], reason)
                self.assertNotIn("published_row", result["advertising"])
                self.assertEqual(result["status"], "partial")
