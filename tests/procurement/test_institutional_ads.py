import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_acquisition
from institutional_ads import archive, cards, main


def fixture():
    return ["""CAMPAÑA
Nombre Campaña ficticia
Objetivo (descripción) Ejemplo
Fecha / Periodo Diciembre – enero
Personas destinatarias Público
Inversión TOTAL 110,00 €
DESGLOSE
Producción
Empresa Coste
Taller de ejemplo SL 10,00€
Contratación de espacios en medios de comunicación
Medio Coste
Soporte Norte 15,00€
1""", """MEMORIA DE PUBLICIDAD FICTICIA
Soporte Sur 75,00€
Soporte Norte 10,00€
TOTAL PRENSA 100,00€"""]


class Advertising(unittest.TestCase):
    def test_exact_labels_cross_page_separate_roles(self):
        stats, (item,) = cards.extract(fixture())
        self.assertEqual(stats["reconciled"], 1)
        self.assertEqual(item["period_raw"], "Diciembre – enero")
        company, media = item["tables"]
        self.assertNotIn("distribution", company)
        self.assertEqual(media["rows"][1]["page"], 2)
        self.assertEqual(media["distribution"]["hhi_10000"], "6250.00")
        self.assertEqual(media["distribution"]["denominator_cents"], 10000)

    def test_ambiguous_amount_and_incomplete_layout(self):
        for bad in ("99,99€", "100.00€", "100,00€€"):
            pages = fixture()
            pages[1] = pages[1].replace("100,00€", bad)
            stats, (item,) = cards.extract(pages)
            self.assertFalse(item["tables"])
            self.assertFalse(stats["reconciled"])
        self.assertFalse(cards.extract([fixture()[0].replace("CAMPAÑA", "OTRO")])[1])

    def test_archive_replay_and_corruption(self):
        with tempfile.TemporaryDirectory() as root, patch("requests.get") as get:
            r = get.return_value.__enter__.return_value
            r.status_code = 200
            r.headers = {"Content-Type":"application/pdf"}
            r.iter_content.return_value = [b"%PDF-synthetic"]
            path, ref = archive.acquire(root,"euskadi-2024")
            self.assertEqual(archive.acquire(root,"euskadi-2024")[1],ref)
            path.write_bytes(b"corrupt")
            with self.assertRaises(ValueError):
                archive.acquire(root,"euskadi-2024")
            get.assert_called_once()

    @unittest.skipUnless(os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "disposable database only")
    def test_atomic_report(self):
        import psycopg2
        from institutional_ads import ingest
        db = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(db.close)
        with db, db.cursor() as cur:
            cur.execute(Path(ingest.__file__).with_suffix(".sql").read_text())
        key = "euskadi-2024"
        ref = dict(source=archive.CATALOG[key], sha256="a"*64)
        with patch.object(ingest,"acquire",return_value=("test",ref)), patch.object(ingest,"PdfReader") as reader:
            reader.return_value.pages = [unittest.mock.Mock() for _ in fixture()]
            for page, text in zip(reader.return_value.pages, fixture()):
                page.extract_text.return_value = "MEMORIA DE PUBLICIDAD GOBIERNO VASCO Año 2024\n"+text
            ingest.ingest(db,key,"test")
            self.assertTrue(ingest.ingest(db,key,"test")["reused"])
            ref["sha256"] = "b"*64
            reader.return_value.pages = []
            with self.assertRaises(ValueError):
                ingest.ingest(db,key,"test")
        result = main.query(db,dict(catalog=key,campaign="ficticia"))
        self.assertEqual(result["source"]["sha256"], "a"*64)
        self.assertNotIn("filter_totals", result)
        self.assertEqual(result["applied_filters"], {"campaign": "ficticia"})
        self.assertEqual(result["filter_totals_scope"]["status"], "not_supported")
        self.assertEqual(result["results"][0]["investment_cents"],11000)
        with self.assertRaises(ValueError):
            main.query(db,dict(catalog=key,url="https://example.invalid"))
