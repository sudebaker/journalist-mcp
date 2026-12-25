import io
import json
from contextlib import redirect_stdout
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
    def setUp(self):
        db = psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"])
        self.addCleanup(db.close)
        self.assertTrue(db.info.dbname.endswith("_test"))
        with db, db.cursor() as cur:
            cur.execute("SELECT to_regnamespace('borme')")
            self.assertIsNone(cur.fetchone()[0])
            cur.execute(Path(a.__file__).with_suffix(".sql").read_text())
        self.addCleanup(self.cleanup_schema, db)
        self.db = db

    def test_resume_offline_after_index_failure(self):
        db = self.db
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

    def cli(self, *argv, expected=0):
        dsn = os.environ["PROCUREMENT_TEST_DATABASE_URL"]
        output = io.StringIO()
        with patch.dict(os.environ, BORME_WRITE_DSN=dsn, BORME_READ_DSN=dsn), \
                patch.object(sys, "argv", ["archive", *argv]), redirect_stdout(output):
            try:
                a.main()
                code = 0
            except SystemExit as exc:
                code = exc.code
        self.assertEqual(code, expected)
        return json.loads(output.getvalue())

    def test_plan_and_update_across_year_boundary(self):
        scope = ["09", "2024-12-31", "2025-01-01"]
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, BORME_ARCHIVE=folder):
            plan = self.cli("plan", *scope, "--max-days", "1")
            self.assertEqual(plan["deferred"], 1)
            self.assertEqual(plan["selected"][0]["day"], "2024-12-31")
            failed = self.cli("update", *scope, "--max-days", "1", "--offline", expected=2)
            self.assertEqual(failed["remaining"]["days"], {"failed": 1, "pending": 1})
            calendar = b'<a href="/borme/dias/2024/12/30/">30</a><td class="diaFES" title="Sin diario">31</td>'
            with patch.object(a.Archive, "download", return_value=calendar):
                first = self.cli("update", *scope, "--max-days", "1", expected=3)
            self.assertEqual(first["processed"][0]["previous"], "failed")
            self.assertEqual(first["remaining"]["days"], {"no_issue": 1, "pending": 1})
            with patch.object(a.Archive, "download", return_value=CALENDAR.replace(b">4<", b">1<")):
                last = self.cli("update", *scope)
            self.assertEqual(last["remaining"]["coverage"], "requested_days_accounted")
            with patch.object(a.Archive, "download", side_effect=AssertionError):
                again = self.cli("update", *scope, "--offline")
            self.assertEqual(again["processed"], [])
            self.assertEqual((again["requests"], again["parsed"]), (0, 0))

    def test_calendar_freshness_and_explicit_revision(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, BORME_ARCHIVE=folder):
            archive = a.Archive(self.db, Path(folder), False)
            with patch.object(archive, "download", side_effect=[CALENDAR, summary(issue(999)), XML]):
                self.assertEqual(archive.process(DAY, "09"), "indexed")
            with self.db, self.db.cursor() as cur:
                cur.execute("UPDATE borme.files SET retrieved='2025-01-03 11:00+01' WHERE url LIKE '%index.php%'")
            other = a.Archive(self.db, Path(folder), True)
            self.assertEqual(other.process(date(2025, 1, 4), "09"), "failed")
            changed = XML.replace(b"Cambio de domicilio.", b"Datos registrales. H BU 99999, I/A 5 (30.12.24).")
            revised = a.Archive(self.db, Path(folder), False, True)
            with patch.object(revised, "download", side_effect=ValueError("fixture unavailable")):
                self.assertEqual(revised.process(DAY, "09"), "failed")
            self.assertEqual(other.process(DAY, "09"), "failed")
            with patch.object(revised, "download", side_effect=[CALENDAR, summary(issue(999)), changed]):
                self.assertEqual(revised.process(DAY, "09"), "indexed")
            scope = ["09", "2025-01-03", "2025-01-03"]
            plan = self.cli("plan", *scope)
            self.assertEqual((plan["documents"], plan["notices"]), (1, 2))
            with patch.object(a, "headings", side_effect=AssertionError):
                self.assertEqual(self.cli("update", *scope, "--offline")["processed"], [])
            for raw, stamp in [(XML, None), (changed, "2024-12-30")]:
                item = self.cli("notice", "BORME-A-2025-999-09", "901", a.hashlib.sha256(raw).hexdigest())
                self.assertEqual(item["publication"], "2025-01-03")
                self.assertEqual(item["registrations"][0]["registration_date"], stamp)

    @staticmethod
    def cleanup_schema(db):
        with db, db.cursor() as cur:
            cur.execute("DROP SCHEMA borme CASCADE")
