import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_acquisition
from institutional_ads import cyl, main

HEADER = "Año;Consejería;Medio;Tipo;Importe\r\n"
ROW = '2025;Unidad;"Ejemplo; local";Prensa;1.0012\r\n'


class AnnualLabels(unittest.TestCase):
    def test_exact_precision_distinct_rows_and_groups(self):
        text = HEADER + ROW * 2 + (
            "2025;Unidad;Segundo;Prensa;2.0024\n"
            "2024;Unidad;Segundo;Prensa;555\n"
            "2025;Unidad;Segundo;Agencia;888\n"
            "2025;Otra;Segundo;Prensa;44\n")
        rows, counts, totals = cyl.extract(io.StringIO(text))
        self.assertEqual(len(counts), 3)
        self.assertEqual(str(totals["2025", "Prensa"]), "48.0048")
        self.assertEqual(rows[1]["id"], "csv-3")
        self.assertEqual(rows[0]["published_label"], "Ejemplo; local")
        self.assertEqual(rows[0]["distribution"]["denominator_eur"], "4.0048")
        self.assertEqual(float(rows[0]["distribution"]["hhi_10000"]), 5000)
        self.assertNotIn("awardee", rows[-2])

    def test_no_silent_fallback(self):
        for body in ["", ROW.replace("1.0012", "1,23"), ROW.replace("Unidad", "TOTAL"),
                     ROW.replace("2025", "25"), ROW.replace("local", "lo\ncal")]:
            with self.assertRaises(ValueError):
                cyl.extract(io.StringIO(HEADER + body))
        for args in [dict(year=True), dict(awardee="x"), dict(campaign="x"), dict(card_id="1:2"),
                     dict(published_label="x", label_contains="x"), dict(card_id="csv-3", year=2025)]:
            with self.assertRaises(ValueError):
                main.query(None, dict(catalog="castilla-y-leon", **args))

    def test_incomplete_or_inconsistent_control(self):
        _, counts, totals = cyl.extract(io.StringIO(HEADER + ROW))
        base = dict(ano="2025-01-01", tipo="Prensa", n=1, amount=1.001200000001)
        cyl.reconcile(counts, totals, dict(total_count=1, results=[base]))
        for change in (dict(n=2), dict(amount=1.0013), dict(tipo="Radio")):
            with self.assertRaises(ValueError):
                cyl.reconcile(counts, totals, dict(total_count=1, results=[dict(base, **change)]))
        with self.assertRaises(ValueError):
            cyl.reconcile(counts, totals, dict(total_count=2, results=[base]))

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "disposable database only")
    def test_snapshot_and_full_filter_totals(self):
        import psycopg2
        from institutional_ads import ingest
        db = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(db.close)
        with db, db.cursor() as cur:
            cur.execute(Path(ingest.__file__).with_suffix(".sql").read_text())
        key = "castilla-y-leon"
        control = dict(total_count=1, results=[dict(ano="2025-01-01", tipo="Prensa", n=11, amount=11.0132)])
        with tempfile.TemporaryDirectory() as root, patch("requests.get") as get:
            r = get.return_value.__enter__.return_value
            r.status_code = 200
            r.headers = {"Content-Type": "text/csv; charset=utf-8"}
            body = (HEADER + ROW * 11).encode("utf-8-sig")
            r.iter_content.side_effect = [[body], [json.dumps(control).encode()], [body + ROW.encode()],
                                          [json.dumps(control).encode()]]
            first = ingest.ingest(db, key, root)
            self.assertTrue(ingest.ingest(db, key, root)["reused"])
            self.assertEqual(get.call_count, 2)
            with self.assertRaises(ValueError):
                ingest.ingest(db, key, root, refresh=True)
        page = main.query(db, dict(catalog=key, year=2025, label_contains="local", offset=10))
        self.assertEqual(page["applied_filters"], dict(year=2025, label_contains="local"))
        self.assertEqual(page["filter_totals_scope"]["group_by"], ["year", "medium"])
        self.assertEqual(page["filter_totals_scope"]["amount_field"], "amount_eur")
        self.assertEqual(page["source"]["sha256"], first["sha256"])
        self.assertEqual(page["filter_totals"][0]["amount_eur"], "11.0132")
        self.assertEqual(len(page["results"]), 1)
        self.assertTrue(page["results"][0]["reference"].endswith("#row=12"))
        self.assertEqual(main.query(db, dict(catalog=key, year=2024))["status"], "year_not_published")
