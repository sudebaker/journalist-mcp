from datetime import date
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from borme_search.section_a_index import add, find
from procurement_company_dossier import main as adapter

DAY = date(2025, 1, 3)
XML = """<documento><metadatos><identificador>BORME-A-2025-999-09</identificador>
<fecha_publicacion>20250103</fecha_publicacion></metadatos><texto>
<p class="articulo">987001 - FÁBRICA FICTICIA SL.</p>
<p class="parrafo">Ceses/Dimisiones. Adm. Único: NOMBRE INVENTADO.</p>
<p class="articulo">987002 - FABRICA FICTICIA SA.</p>
<p class="parrafo">Cambio de domicilio social.</p></texto></documento>"""


class IndexTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.xml = self.folder / "test.xml"
        self.xml.write_text(XML)
        add(self.folder, self.xml)

    def test_coverage_and_conflicts(self):
        self.assertEqual(add(self.folder, self.xml)["notices"], 2)
        self.xml.write_text(XML.replace("987001", "987003"))
        with self.assertRaises(ValueError):
            add(self.folder, self.xml)
        self.xml.write_text(XML.replace("BORME-A", "BORME-C"))
        with self.assertRaises(ValueError):
            add(self.folder, self.xml)
        (self.folder / "2025-01-02-09.json").write_text("{")
        result = find(self.folder, "Fábrica", "09", date(2025, 1, 1), DAY)
        self.assertEqual(result["outcome"], "not_found_in_index")
        self.assertEqual(result["missing"], ["2025-01-01"])
        self.assertEqual(result["failed"], ["2025-01-02"])
        self.assertNotIn("INVENTADO", (self.folder / "2025-01-03-09.json").read_text())
        self.assertEqual(find(self.folder, "Fábrica", "08", DAY, DAY)["outcome"], "unavailable")
        with self.assertRaises(ValueError):
            find(self.folder, "Fábrica", "09", DAY, date(2025, 2, 3))

    def test_manual_date_handoff_to_dossier_text(self):
        name = "Fabrica Ficticia S.L."
        result = find(self.folder, name, "09", DAY, DAY)
        first, second = result["results"]
        self.assertNotEqual(first["numero_anuncio"], second["numero_anuncio"])
        self.assertEqual(result["provenance"], "local_unverified")
        self.assertEqual(result["outcome"], "name_candidate")
        stamp = first["publication"]
        args = dict(identifier="B12345678", name=name, periods=["2025-01"], datasets=["placsp_minor"],
                    award_from="2025-01-01", award_to="2025-01-31", borme_from=stamp, borme_to=stamp)
        replies = [(None, "timeout"), ({"results": []}, None), ({"results": []}, None)]
        with patch.dict(os.environ, PROCUREMENT_READ_DATABASE_URL="fixture"), \
             patch.object(adapter.company, "call_tool", side_effect=replies) as calls:
            response = adapter.respond({"arguments": args})
        self.assertEqual(calls.call_args.args[0], "borme_search")
        self.assertEqual(calls.call_args.args[1]["date_from"], stamp)
        text = json.loads(response["content"][0]["text"])
        self.assertEqual(text, response["structured_content"])
        self.assertEqual(text["timeline_sample"], [])
        self.assertNotIn(first["cve"], response["content"][0]["text"])
