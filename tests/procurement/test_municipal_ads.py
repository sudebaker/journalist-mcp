import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

import test_acquisition
from openpyxl import Workbook
from institutional_ads import main, municipal


def sheets():
    amounts = ["IMPORTE SIN IVA", "IMPORTE CON IVA", "TRIMESTRE"]
    return [
        ("Resumen", [["UNIDAD", "IMPORTE EJECUTADO AÑO 2025 (IVA NO INCLUIDO)",
                      "IMPORTE EJECUTADO AÑO 2025 (IVA INCLUIDO)"], ["Área", 30, 36]]),
        ("Acciones", [["UNIDAD", "Campañas   nacionales", *amounts],
                      ["Área", "Prueba", 20, 24, 1], ["Área", "Prueba", 10, 12, 2]]),
        ("Difusión", [["UNIDAD", "MEDIO", "SOPORTE", *amounts],
                      ["Área", "Radio", "A", 5, 6, 1], ["Área", "Radio", "A", 5, 6, 1],
                      ["Área", "Radio", "B", 10, 12, 1], ["Área", "Radio", "A", 10, 12, 2]]),
    ]


class Municipal(unittest.TestCase):
    def test_order_physical_references_and_separate_views(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.xlsx"
            book = Workbook()
            book.remove(book.active)
            for title, rows in reversed(sheets()):
                sheet = book.create_sheet(title)
                for row in rows:
                    sheet.append(row)
            book.save(path)
            stats, rows = municipal.read(path, 2025)
            with self.assertRaises(ValueError):
                municipal.read(path, 2024)
        self.assertEqual(stats["reconciled"], 7)
        self.assertEqual(stats["annual_execution_cents"]["excluding_vat"], 3000)
        self.assertEqual([r["id"] for r in rows[:2]], ["1:2", "1:3"])
        self.assertIsNone(rows[0]["name"])
        self.assertNotIn("support", rows[4])
        self.assertEqual(rows[0]["distribution"]["denominator_cents"], 2000)
        self.assertEqual(float(rows[0]["distribution"]["hhi_10000"]), 5000)
        self.assertEqual(float(rows[3]["distribution"]["share_pct"]), 100)

    def test_scope_is_not_a_filtered_total(self):
        stats, rows = municipal.extract(sheets(), 2025)
        key = "madrid-national-2025"
        source = main.CATALOG[key]
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = (dict(source=source, sha256="a"*64), stats, source["layout"])
        cur.fetchall.return_value = [(rows[0],)]
        page = main.query(db, dict(catalog=key, kind="support", quarter=1))
        self.assertEqual(page["scope"], stats)
        self.assertNotIn("filter_totals", page)
        self.assertEqual(page["filter_totals_scope"]["status"], "not_supported")
        self.assertEqual(page["applied_filters"], dict(kind="support", quarter=1))
        cur.fetchall.return_value = []
        default = main.query(db, dict(catalog=key, support="Ficticio"))
        self.assertEqual(default["applied_filters"], dict(kind="support", support="Ficticio"))
        card = main.query(db, dict(catalog=key, card_id="1:2"))
        self.assertEqual(card["applied_filters"], {"card_id": "1:2"})
        cur.fetchone.return_value = None
        missing = main.query(db, dict(catalog=key))
        self.assertEqual(missing["filter_totals_scope"]["status"], "unavailable")
        self.assertNotIn("filter_totals", missing)

    def test_quarter_mismatch_even_if_year_matches(self):
        data = sheets()
        data[1][1][1][3] += 1
        data[1][1][2][3] -= 1
        stats, rows = municipal.extract(data, 2025)
        self.assertEqual(stats["unreconciled"], 6)
        self.assertTrue(rows[3]["annual_match"])
        self.assertFalse(rows[3]["quarter_match"])
        self.assertFalse(any("distribution" in row for row in rows))

    def test_rounding_and_zero(self):
        data = sheets()
        for _, table in data:
            for row in table[1:]:
                row[-3 if len(row) > 3 else 1] = 0
        data[0][1][1][2] = 36.005000000001
        data[1][1][1][3] = 24.004999999999
        data[2][1][1][4] = 6.005
        stats, rows = municipal.extract(data, 2025)
        self.assertEqual(stats["rounding_sensitive_groups"], 2)
        self.assertEqual(stats["reconciled"], 7)
        self.assertFalse(any("distribution" in row for row in rows))

    def test_reject_ambiguous_layouts_and_cross_view_filters(self):
        for index, col, val in [(1, 1, "Subtotal"), (1, 2, "=SUM(B4:B5)"),
                                (2, 5, 5), (0, 1, -1), (2, 0, "Otra")]:
            data = sheets()
            data[index][1][1][col] = val
            with self.assertRaises(ValueError):
                municipal.extract(data, 2025)
        for opts in [dict(campaign="x", medium="y"), dict(kind="unit", quarter=1),
                     dict(card_id="1:2", unit="x"), dict(kind="support", campaign="x"),
                     dict(quarter=True), dict(catalog="euskadi-2024", support="x")]:
            with self.assertRaises(ValueError):
                main.query(None, {"catalog": "madrid-national-2025", **opts})
