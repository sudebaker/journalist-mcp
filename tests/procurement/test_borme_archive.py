import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from borme_search import archive as a

DAY = date(2025, 1, 3)
CALENDAR = b'<a href="/borme/dias/2025/01/03/">3</a><td class="diaNOP" title="Sin diario">4</td>'
XML = b"""<documento><metadatos><identificador>BORME-A-2025-999-09</identificador>
<fecha_publicacion>20250103</fecha_publicacion></metadatos>
<p class="articulo">901 - EJEMPLO FICTICIO SL.</p><p class="parrafo">Cambio de domicilio.</p>
<p class="articulo">902 - EJEMPLO FICTICIO SA.</p><p class="parrafo">Otro acto.</p></documento>"""


def issue(number):
    cve = f"BORME-A-2025-{number}-09"
    item = {
        "identificador": cve,
        "url_xml": a.BOE + "/diario_borme/xml.php?id=" + cve,
        "url_pdf": {"texto": a.BOE + f"/borme/dias/2025/01/03/pdfs/{cve}.pdf"},
    }
    return {
        "numero": str(number),
        "sumario_diario": {"identificador": f"BORME-S-2025-{number}"},
        "seccion": [
            {
                "codigo": "A",
                "item": [item, {"identificador": f"BORME-A-2025-{number}-99"}],
            }
        ],
    }


def summary(*issues):
    meta = {"publicacion": "BORME", "fecha_publicacion": "20250103"}
    return json.dumps(
        {
            "status": {"code": "200"},
            "data": {"sumario": {"metadatos": meta, "diario": issues}},
        }
    ).encode()


class ManifestTests(unittest.TestCase):
    def test_scope_and_identity(self):
        raw = summary(issue(998), issue(999))
        self.assertEqual(len(a.documents(raw, DAY, "09")), 2)
        self.assertEqual(a.documents(raw, DAY, "08"), [])
        saturday = b'<td headers="head601" class="diaNOP" title="">4</td>'
        self.assertFalse(
            a.edition(CALENDAR.split(b"</a>")[0] + saturday, date(2025, 1, 4))
        )
        self.assertFalse(a.edition(CALENDAR, date(2025, 1, 4)))
        with self.assertRaises(ValueError):
            a.edition(CALENDAR, date(2025, 1, 5))
        with self.assertRaises(ValueError):
            a.documents(raw.replace(b"www.boe.es", b"example.invalid"), DAY, "09")
        with self.assertRaises(ValueError):
            a.headings(XML, "BORME-A-2025-998-09", DAY, "09")
        with self.assertRaises(ValueError):
            a.headings(b"<!DOCTYPE x>" + XML, "BORME-A-2025-999-09", DAY, "09")


@unittest.skipUnless(
    os.getenv("PROCUREMENT_TEST_DATABASE_URL"), "requires isolated PostgreSQL"
)
class ResumeTests(unittest.TestCase):
    def test_resume_offline_after_index_failure(self):
        db = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(db.close)
        self.assertTrue(db.info.dbname.endswith("_test"))
        with db, db.cursor() as cur:
            cur.execute("SELECT to_regnamespace('borme')")
            self.assertIsNone(cur.fetchone()[0])
            cur.execute(Path(a.__file__).with_suffix(".sql").read_text())
        self.addCleanup(self.cleanup_schema, db)
        with tempfile.TemporaryDirectory() as folder:
            archive = a.Archive(db, Path(folder), False)
            with (
                patch.object(
                    archive,
                    "download",
                    side_effect=[CALENDAR, summary(issue(999)), XML],
                ),
                patch.object(
                    a, "execute_values", side_effect=ValueError("fixture interruption")
                ),
            ):
                self.assertEqual(archive.process(DAY, "09"), "failed")
            with db, db.cursor() as cur:
                cur.execute("SELECT count(*) FROM borme.documents")
                self.assertEqual(cur.fetchone()[0], 0)
            archive = a.Archive(db, Path(folder), True)
            self.assertEqual(archive.process(DAY, "09"), "indexed")
            self.assertEqual(archive.process(DAY, "09"), "indexed")
            self.assertEqual((archive.requests, archive.parsed), (0, 1))
            with db, db.cursor() as cur:
                cur.execute(
                    "SELECT count(*),count(distinct normalized) FROM borme.headings"
                )
                self.assertEqual(cur.fetchone(), (2, 1))
                cur.execute("SELECT sha FROM borme.documents")
                (Path(folder) / cur.fetchone()[0]).write_bytes(b"changed")
            self.assertEqual(archive.process(DAY, "09"), "failed")

    @staticmethod
    def cleanup_schema(db):
        with db, db.cursor() as cur:
            cur.execute("DROP SCHEMA borme CASCADE")
