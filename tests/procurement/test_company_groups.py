import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from procurement import company_groups as groups
from procurement_company_dossier import main as adapter
from test_corporate_events import SAMPLE

CVE = "BORME-C-2025-123"
PARENT = "Ejemplo Norte, S.A."
FIRST = "Ejemplo Sur, S.L.U."
SECOND = "Ejemplo Este, S.L.U."


def xml(common=False):
    if common:
        title = f"{FIRST} (SOCIEDAD ABSORBENTE) {SECOND} (SOCIEDAD ABSORBIDA)"
        lines = [f"Con fecha 3 de enero de 2025, el socio único de {FIRST}, con NIF B12345674, "
                 f"y accionista único de {SECOND}, con NIF B23456783, acordó la fusión por absorción de "
                 f"{SECOND} por {FIRST}, al tratarse de una fusión de {groups.COMMON}."]
    else:
        title = f"{PARENT} (SOCIEDAD ABSORBENTE) {FIRST} {SECOND} (SOCIEDADES ABSORBIDAS)"
        lines = ["La fusión se efectuará, toda vez que " + groups.DIRECT + ", según el proyecto.",
                 "Sociedad Absorbente",
                 f"La Sociedad Absorbente se denomina {PARENT}, es una sociedad anónima (NIF) A-12345674.",
                 "Sociedades Absorbidas", "Los datos de las Sociedades Absorbidas son:",
                 f"{FIRST}, es una sociedad limitada (NIF) B-12345674.",
                 f"{SECOND}, es una sociedad limitada (NIF) B-23456783.",
                 "Procedimiento de fusión y calendario indicativo"]
    return f"""<documento><metadatos><identificador>{CVE}</identificador>
    <seccion codigo="C"/><departamento>FUSIONES Y ABSORCIONES DE EMPRESAS</departamento>
    <titulo>{title}</titulo><fecha_publicacion>20250107</fecha_publicacion>
    <url_pdf>https://www.boe.es/borme/dias/2025/01/07/pdfs/{CVE}.pdf</url_pdf>
    </metadatos><texto>{''.join('<p>'+line+'</p>' for line in lines)}</texto></documento>""".encode()


class Groups(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        env = patch.dict(os.environ, {"PROCUREMENT_READ_DATABASE_URL": "fixture"}, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def store(self, raw):
        pin = groups.digest(raw)
        (self.directory/(pin+".xml")).write_bytes(raw)
        return dict(cve=CVE, sha256=pin)

    def configure(self, common=False):
        review = self.store(xml(common))
        data = groups.build(self.directory, [review, review])
        self.assertEqual(len(data["notices"]), 1)
        path = self.directory/"groups.json"
        path.write_text(json.dumps(data))
        os.environ.update(GROUP_REVIEW_FILE=str(path), GROUP_REVIEW_SHA256=groups.digest(path.read_bytes()))

    def call(self, **kw):
        args = dict(SAMPLE, **kw)
        with patch.object(adapter.company, "call_tool", return_value=(None, "deadline_exceeded")):
            reply = adapter.respond(dict(arguments=args))
        self.assertEqual(json.loads(reply["content"][0]["text"]), reply["structured_content"])
        return reply["structured_content"]

    def test_scoped_roles_and_no_name_fallback(self):
        self.configure()
        result = self.call(include_group=True, identifier="A12345674")
        self.assertEqual(result["status"], "partial")
        group = result["corporate_group"]
        self.assertEqual(group["current_status"], "unverified")
        edge, = group["notices"]
        self.assertEqual(edge["query_role"], "direct_holder")
        self.assertEqual(edge["paragraphs"], [1])
        self.assertEqual([x["paragraph"] for x in edge["companies"]], [6, 7])
        self.assertEqual(groups.lookup("B23456783")["notices"][0]["query_role"], "subsidiary")
        other = self.call(include_group=True, identifier="B34567891", name=PARENT)
        self.assertEqual(other["corporate_group"]["status"], "not_found_in_reviewed_notices")
        self.assertEqual(self.call(include_group=True, identifier="A12345674", scheme="CIF")
                         ["corporate_group"]["status"], "requires_nif_scheme")
        self.assertNotIn("corporate_group", self.call())
        with self.assertRaises(ValueError):
            adapter.arguments(dict(SAMPLE, include_group=1))

    def test_common_owner_not_assigned(self):
        self.configure(True)
        notice, = groups.lookup("B12345674")["notices"]
        self.assertIsNone(notice["owner"])
        self.assertEqual(notice["kind"], "same_sole_holder_unidentified")
        self.assertEqual(groups.lookup("A12345674")["matched"], 0)

    def test_fail_closed(self):
        self.assertEqual(groups.lookup("B12345674")["status"], "not_configured")
        self.configure()
        os.environ["GROUP_REVIEW_SHA256"] = "0"*64
        self.assertEqual(groups.lookup("B12345674")["status"], "unavailable")
        self.assertEqual(groups.lookup("B12345678")["status"], "unsupported_identifier")
        with self.assertRaises(ValueError):
            groups.build(self.directory, [self.store(xml()), self.store(xml(True))])
        for before, after in [("toda vez que", "no es cierto que"), ("B-23456783", "B-12345674"),
                              ("B-23456783", "B-23456780"), ("indicativo", "Rectificación"),
                              ("codigo=\"C\"", "codigo=\"A\""), ("20250107", "20250106")]:
            raw = xml().replace(before.encode(), after.encode())
            with self.subTest(before=before), self.assertRaises(ValueError):
                groups.compile_notice(raw, CVE, groups.digest(raw))

    def test_limit_is_by_notice_without_transitive_merging(self):
        reviews = [self.store(xml().replace(CVE.encode(), f"BORME-C-2025-{n}".encode())) for n in range(101,107)]
        for n, review in enumerate(reviews, 101):
            review["cve"] = f"BORME-C-2025-{n}"
        path = self.directory/"groups.json"
        path.write_text(json.dumps(groups.build(self.directory, list(reversed(reviews)))))
        os.environ.update(GROUP_REVIEW_FILE=str(path), GROUP_REVIEW_SHA256=groups.digest(path.read_bytes()))
        result = self.call(include_group=True, identifier="A12345674")["corporate_group"]
        self.assertTrue(result["truncated"])
        self.assertFalse(result["continuous_coverage"])
        self.assertEqual(result["matched"], 6)
        self.assertEqual([x["cve"] for x in result["notices"]], [x["cve"] for x in reviews[1:]])
