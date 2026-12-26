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

    def configure_items(self, items):
        data = groups.build(self.directory, items)
        path = self.directory/"catalog.json"
        path.write_text(json.dumps(data))
        os.environ.update(GROUP_REVIEW_FILE=str(path), GROUP_REVIEW_SHA256=groups.digest(path.read_bytes()))
        return data

    def test_explicit_and_unspecified_channels(self):
        heading = f"{PARENT} (SOCIEDAD ABSORBENTE) {FIRST} (SOCIEDAD ABSORBIDA)"
        line = (f"El socio único de {PARENT}, con domicilio social en Ciudad y número de "
                f"identificación fiscal (NIF): A12345674 (Sociedad Absorbente) y el socio único de "
                f"{FIRST} con domicilio social en Ciudad y número de identificación fiscal (NIF): "
                f"B12345674, han acordado su fusión, mediante la absorción por {PARENT} de la sociedad {FIRST}.")
        statement = f"Sin aumento, dado que {PARENT} es titular de todas las participaciones de la sociedad absorbida."
        raw = notice(CVE, heading, [line, statement])
        self.configure_items([self.store(raw)])
        edge, = self.call(include_group=True, identifier="A12345674")["corporate_group"]["notices"]
        self.assertEqual((edge["kind"], edge["query_role"], edge["paragraphs"]), ("wholly_owned", "holder", [2]))
        self.assertEqual(edge["counterparty_nifs"], ["B12345674"])
        for bad in (line + " NIF A12345674", line.replace("A12345674", "A12345670"),
                    line.replace("su fusión", "fusión inversa"), line.replace(FIRST, SECOND)):
            with self.assertRaises(ValueError):
                groups.build(self.directory, [self.store(notice(CVE, heading, [bad, statement]))])
        for bad in ("Supuesto asimilado a la absorción de sociedad íntegramente participada.",
                    statement.replace("es titular", "no es titular"), statement.replace(PARENT, SECOND)):
            with self.assertRaises(ValueError):
                groups.build(self.directory, [self.store(notice(CVE, heading, [line, bad]))])

        lines = [f"La Sociedad Absorbida está íntegramente participada de forma directa por {PARENT}",
                 f"A. {PARENT} (Sociedad absorbente)", "Domiciliada en Ciudad y con N.I.F. número A-12345674.",
                 f"B. {FIRST} (Sociedad absorbida)", "Domiciliada en Ciudad y con N.I.F. número B-12345674."]
        self.configure_items([self.store(notice(CVE, heading, lines))])
        edge, = groups.lookup("B12345674")["notices"]
        self.assertEqual(edge["counterparty_role"], "direct_holder")
        self.assertEqual(edge["owner"]["name_paragraph"], 2)
        self.assertEqual(edge["companies"][0]["paragraph"], 5)
        lines[1] = lines[1].replace("absorbente", "absorbida")
        with self.assertRaises(ValueError):
            groups.build(self.directory, [self.store(notice(CVE, heading, lines))])

    def test_no_sibling_link_and_v1(self):
        data = self.configure_items([self.store(xml())])
        data.pop("superseded")
        data["version"] = groups.LEGACY
        path = self.directory/"catalog.json"
        path.write_text(json.dumps(data))
        os.environ["GROUP_REVIEW_SHA256"] = groups.digest(path.read_bytes())
        edge, = groups.lookup("B12345674")["notices"]
        self.assertEqual(edge["counterparty_nifs"], ["A12345674"])

    def test_replacement_is_scoped_and_never_ownership(self):
        old = self.store(xml().replace(b"<titulo>", b"<diario_numero>4</diario_numero><titulo>"))
        title = f"{PARENT} (SOCIEDAD ABSORBENTE) {SECOND}, {FIRST} (SOCIEDADES ABSORBIDAS)"
        line = ("Esta publicación deja sin efecto los anuncios de fusión por absorción de estas sociedades "
                "publicados en el BORME número 4 de fecha 7 de enero de 2025.")
        def link(header, text):
            cve = "BORME-C-2025-234"
            body = notice(cve, header, [text], "20250204", 24)
            return dict(old, superseded_by=dict(self.store(body), cve=cve))
        item = link(title, line)
        data = self.configure_items([item])
        self.assertEqual(data["notices"], [])
        self.assertEqual(data["superseded"][0]["paragraph"], 1)
        self.assertEqual(groups.lookup("A12345674")["status"], "no_eligible_notices")
        for reviews in ([old, item], [item, old], [link(title.replace(SECOND, FIRST), line)],
                        [link(title, line.replace("número 4", "número 5"))],
                        [link(title, line.replace("7 de enero", "8 de enero"))]):
            with self.assertRaises(ValueError):
                groups.build(self.directory, reviews)

    def test_recheck_does_not_accept_changed_or_missing_bytes(self):
        data = self.configure_items([self.store(xml())])
        with patch("requests.Session") as session:
            response = session.return_value.__enter__.return_value.get.return_value.__enter__.return_value
            response.status_code = 200
            for body, expected in ((xml(), "unchanged"), (xml(True), "review_required"),
                                   (b"<html>blocked</html>", "unavailable")):
                response.raw.read.return_value = body
                self.assertEqual(groups.recheck(data)[0]["status"], expected)
            response.status_code = 410
            self.assertEqual(groups.recheck(data)[0]["status"], "unavailable")
        self.assertEqual(groups.lookup("A12345674")["status"], "observed")


def notice(cve, title, lines, day="20250107", issue=4):
    prefix = xml().decode().split("<titulo>")[0].replace(CVE, cve)
    return (prefix + f"<diario_numero>{issue}</diario_numero><titulo>{title}</titulo>"
            f"<fecha_publicacion>{day}</fecha_publicacion><url_pdf>https://www.boe.es/borme/dias/"
            f"{day[:4]}/{day[4:6]}/{day[6:]}/pdfs/{cve}.pdf</url_pdf></metadatos><texto>"
            + "".join(f"<p>{line}</p>" for line in lines) + "</texto></documento>").encode()
