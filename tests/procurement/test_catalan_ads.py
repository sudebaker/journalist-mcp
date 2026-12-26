import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_acquisition
from institutional_ads import archive, catalan, main


def media(n):
    return dict(row_id=f"row-test-{n}", per_ode_d_execuci="2025", rgan_o_unitat="Unidad",
                campanya_o_acci="Ejemplo", adjudicatari="Agencia A", tipus_despesa="Mitjans de comunicació",
                tipus_mitj_de_comunicaci="Radio", nom_mitj_de_comunicaci="Soporte B",
                import_net="12,3", iva="0.0021")


class Catalan(unittest.TestCase):
    def test_signed_distinct_ids_and_controls(self):
        creative = dict(media(4), tipus_despesa="Creativitat", import_net="1")
        del creative["tipus_mitj_de_comunicaci"], creative["nom_mitj_de_comunicaci"]
        stats, rows = catalan.extract([media(1), media(2), dict(media(3), import_net="-0,01"),
                                       creative], 2025)
        self.assertEqual(stats["net_cents_by_expense"], {"media": 2459, "creative": 100})
        self.assertEqual(rows[1]["vat_raw"], "0.0021")
        self.assertIsNone(rows[-1]["support"])
        control = [dict(tipus_despesa="Mitjans de comunicació", n="3", net="24.59"),
                   dict(tipus_despesa="Creativitat", n="1", net="1")]
        catalan.reconcile(stats, control)
        for change in (dict(n="2"), dict(net="24.60")):
            with self.assertRaises(ValueError):
                catalan.reconcile(stats, [dict(control[0], **change), control[1]])

    def test_unknown_fields_recover_without_echo(self):
        with patch.dict(os.environ, ADS_READ_DSN="fixture"), patch("psycopg2.connect"):
            for field in ("limit", "invented"):
                result = main.respond({"arguments": {"catalog": "catalunya-2025", field: "private-value"}})
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")
                self.assertIn("No admite limit", result["error"]["message"])
                self.assertIn("next_offset", result["error"]["message"])
                self.assertNotIn("private-value", str(result))

    def test_invalid_input_and_limits(self):
        for other in (media(1), dict(media(2), per_ode_d_execuci="2024"),
                      dict(media(2), import_net="1.20"), dict(media(2), import_net="1,234"),
                      dict(media(2), nom_mitj_de_comunicaci=""), dict(media(2), row_id="row-'")):
            with self.assertRaises(ValueError):
                catalan.extract([media(1), other], 2025)
        with patch.object(catalan, "CAT_LIMIT", 1), self.assertRaises(ValueError):
            catalan.extract([media(1), media(2)], 2025)
        for args in [dict(card_id="1:2"), dict(quarter=1), dict(campaign="x", campaign_exact="x"),
                     dict(expense="creative", support="x"), dict(card_id="row-a", awardee="x"),
                     dict(catalog="madrid-national-2024", awardee="x")]:
            with self.assertRaises(ValueError):
                main.query(None, {"catalog": "catalunya-2025", **args})

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "disposable database only")
    def test_controlled_publication_and_pagination(self):
        import psycopg2
        from institutional_ads import ingest
        db = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(db.close)
        with db, db.cursor() as cur:
            cur.execute(Path(ingest.__file__).with_suffix(".sql").read_text())
        key = "catalunya-2025"
        rows = [media(i) for i in range(11)] + [dict(media(12), campanya_o_acci="Ejemplo largo")]
        with tempfile.TemporaryDirectory() as root, patch("requests.get") as get:
            r = get.return_value.__enter__.return_value
            r.status_code = 200
            r.headers = {"Content-Type": "application/json"}
            body = json.dumps(rows).encode()
            control = [dict(tipus_despesa="Mitjans de comunicació", n="12", net="147.60")]
            r.iter_content.side_effect = [[body], [json.dumps(control).encode()], [body+b" "], [b"[]"]]
            first = ingest.ingest(db, key, root)
            self.assertTrue(ingest.ingest(db, key, root)["reused"])
            self.assertEqual(get.call_count, 2)
            with self.assertRaises(ValueError):
                ingest.ingest(db, key, root, refresh=True)
        args = dict(catalog=key, campaign_exact="Ejemplo", support="Soporte B", awardee="Agencia A")
        initial = main.query(db, args)
        self.assertEqual(initial["applied_filters"], dict(campaign_exact="Ejemplo", support="Soporte B", awardee="Agencia A"))
        scope = initial["filter_totals_scope"]
        self.assertEqual(scope["group_by"], ["expense"])
        self.assertEqual(scope["status"], "all_matching_rows_before_pagination")
        self.assertNotIn("support", scope["unfiltered_dimensions"])
        wider = main.query(db, dict(catalog=key, campaign="Ejemplo"))
        self.assertEqual(wider["filter_totals"]["media"]["rows"], 12)
        self.assertEqual(wider["applied_filters"], {"campaign": "Ejemplo"})
        self.assertIn("support", wider["filter_totals_scope"]["unfiltered_dimensions"])
        self.assertIn("awardee", wider["filter_totals_scope"]["unfiltered_dimensions"])
        self.assertEqual(len(initial["results"]), 10)
        self.assertEqual(initial["next_offset"], 10)
        page = main.query(db, dict(args, offset=initial["next_offset"]))
        self.assertIsNone(page["next_offset"])
        self.assertEqual(initial["filter_totals"], page["filter_totals"])
        self.assertEqual(len({r["id"] for r in initial["results"] + page["results"]}), 11)
        self.assertEqual(page["source"]["sha256"], first["sha256"])
        self.assertEqual(page["filter_totals"]["media"], dict(rows=11, net_cents=13530))
        empty = main.query(db, dict(args, offset=20))
        for offset, result in enumerate((initial, page, empty)):
            self.assertEqual(result["offset"], offset * 10)
            self.assertEqual(result["applied_filters"], initial["applied_filters"])
            self.assertEqual(result["filter_totals_scope"], scope)
        self.assertEqual(empty["results"], [])
        self.assertIsNone(empty["next_offset"])
        self.assertEqual(empty["status"], "no_rows_on_page")
        self.assertEqual(empty["filter_totals"], page["filter_totals"])
        self.assertEqual(len(page["results"]), 1)
        self.assertIn("row-test-10", page["results"][0]["reference"])
