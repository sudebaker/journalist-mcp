from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
import unittest

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from test_acquisition import entry, feed
from test_bidders import A, U, analyze, example
from procurement import PARSER_VERSION, bidder_pdf as pdf
from procurement.parser import NS, nodes, parse_entry, read_atom


def document(lines):
    writer = PdfWriter()
    for line in lines:
        page = writer.add_blank_page(width=600, height=800)
        font = DictionaryObject({NameObject("/" + k): NameObject("/" + v)
                                 for k, v in dict(Type="Font", Subtype="Type1", BaseFont="Helvetica").items()})
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F"): font})})
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F 10 Tf 20 760 Td ({line}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class BidderPDF(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.anchor = dict(dataset="placsp_profiles", period="2025-01", member="a.atom",
                           ordinal=1, parser_version=PARSER_VERSION, archive_sha256="b"*64)
        self.node = read_atom(io.BytesIO(feed(entry()).encode())).find("a:entry", NS)
        folder = nodes(self.node, "ext:ContractFolderStatus")[0]
        def remove(n):
            n.getparent().remove(n)
        remove(nodes(folder, "cac:TenderResult")[1])
        remove(nodes(folder, "cac:ProcurementProjectLot")[0])
        remove(nodes(folder, ".//cbc:ProcurementProjectLotID")[0])
        remove(nodes(folder, ".//cac:WinningParty")[0])
        nodes(folder, ".//cac:WinningParty//cbc:ID")[0].text = A
        url = "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam=test"
        self.ref = folder.makeelement("{" + NS["ext"] + "}AdditionalPublicationDocumentReference")
        folder.append(self.ref)
        for tag, text in [("DocumentTypeCode", "ACTA_ADJ"), ("URI", url)]:
            child = folder.makeelement("{" + NS["cbc"] + "}" + tag)
            child.text = text
            self.ref.append(child)
        self.lines = [f"Obra ficticia EXP-1. Dos ofertas. Empresa {A} y Union {U}.", "Excluir a la Union por desistimiento."]
        self.file = document(self.lines)
        pin = pdf.digest(self.file)
        self.path = self.directory / (pin + ".pdf")
        self.path.write_bytes(self.file)
        source = dict(phase="award", url=url, sha256=pin, submitted_count=2,
                      scope_reference=dict(page=1, quote="Obra ficticia EXP-1"),
                      count_reference=dict(page=1, quote="Dos ofertas"),
                      sections=[dict(page=1, quote=self.lines[0])])
        self.spec = dict(folder_id="EXP-1", source_id="fixture:1", result_index=1,
                         version_sha256=parse_entry(self.node)["version_sha256"],
                         lot_id=None, complete=True, pdf=source, bidders=[
                             dict(nif=A, state="submitted"),
                             dict(nif=U, state="excluded", state_reference=dict(page=2, quote=self.lines[1]))])

    def compile(self, spec):
        return pdf.compile_pdf(self.node, spec, self.anchor, self.directory)

    def with_lots(self):
        folder = nodes(self.node, "ext:ContractFolderStatus")[0]
        party = nodes(folder, "ext:LocatedContractingParty/cac:Party")[0]
        identifier = deepcopy(nodes(party, "cac:PartyIdentification")[0])
        identifier[0].set("schemeName", "ID_PLATAFORMA")
        identifier[0].text = "fixture-authority"
        party.append(identifier)
        first = nodes(folder, "cac:TenderResult")[0]
        second = deepcopy(first)
        folder.append(second)
        for lot, result in (("1", first), ("10", second)):
            project = folder.makeelement("{" + NS["cac"] + "}ProcurementProjectLot")
            folder.append(project)
            for parent, key, text in ((project, "ID", lot), (result, "ProcurementProjectLotID", lot),
                                      (result, "AwardDate", "2025-01-03")):
                child = parent.makeelement("{" + NS["cbc"] + "}" + key)
                child.text = text
                parent.append(child)
        self.spec.update(version_sha256=parse_entry(self.node)["version_sha256"])
        self.lines = ["Obra ficticia EXP-1"] + [
            f"Lote {lot}: Dos ofertas. Empresa {A} y Union {U} excluida." for lot in ("1", "10")]
        raw = document(self.lines)
        pin = pdf.digest(raw)
        (self.directory / (pin + ".pdf")).write_bytes(raw)
        specs = []
        for i, lot in enumerate(("1", "10"), 1):
            spec = deepcopy(self.spec)
            spec.update(result_index=i, lot_id=lot)
            spec["pdf"].update(sha256=pin, sections=[dict(page=i+1, quote=self.lines[i])],
                               count_reference=dict(page=i+1, quote="Dos ofertas"))
            spec["bidders"][1]["state_reference"] = dict(page=i+1, quote=f"Union {U} excluida")
            specs.append(spec)
        return specs

    def single_result(self, scope="Obra ficticia EXP-1", extra=None):
        self.anchor.update(catalog_url=pdf.ute.DATASETS["placsp_profiles"].package("2025-01"))
        spec = deepcopy(self.spec)
        del spec["bidders"]
        quote = "Presentada Ejemplo SL"
        raw = document([scope + ". " + quote] + ([extra] if extra else []))
        pin = pdf.digest(raw)
        (self.directory / (pin + ".pdf")).write_bytes(raw)
        spec.update(kind="documented_participation", complete=False,
                    mentions=[dict(label="Ejemplo SL", entity_kind="company", state="listed",
                                   reference=dict(page=1, quote=quote))],
                    pdf=dict(phase="award", url=spec["pdf"]["url"], sha256=pin,
                             scope_reference=dict(page=1, quote=scope)))
        return spec

    def test_single_result_is_not_a_lot_or_fiscal_identity(self):
        from procurement.bidders import check
        event = self.compile(self.single_result())
        check(event)
        self.assertIsNone(event["lot_id"])
        self.assertEqual(event["pdf"]["scope"], "single_result")
        self.assertFalse(event["complete"])
        self.assertNotIn("bidders", event)
        for override in (dict(result_index=2), dict(lot_id="1"), dict(complete=True)):
            with self.assertRaises(ValueError):
                check(dict(event, **override))
        other_page = self.single_result(extra="Presentada Ejemplo SL")
        other_page["mentions"][0]["reference"]["page"] = 2
        for spec in (self.single_result("Obra ficticia EXP-10"),
                     self.single_result(extra="Lote 2: otra oferta"), other_page):
            with self.assertRaises(ValueError):
                self.compile(spec)

    def test_single_result_project_must_match_both_sources(self):
        title = "Reforma del patio del colegio municipal"
        project = nodes(self.node, "ext:ContractFolderStatus/cac:ProcurementProject")[0]
        etree.SubElement(project, "{" + NS["cbc"] + "}Name").text = title.upper()
        spec = self.single_result("Objeto publicado: " + title)
        spec["version_sha256"] = parse_entry(self.node)["version_sha256"]
        ref = spec["pdf"]["scope_reference"]
        for wrong in (None, "Reforma", "Reforma del patio de otra escuela"):
            ref["project_excerpt"] = wrong
            with self.assertRaises(ValueError):
                self.compile(spec)
        ref["project_excerpt"] = title
        event = self.compile(spec)
        self.assertNotIn(title, json.dumps(event))
        project.find("cbc:Name", NS).text = "Otro objeto"
        spec["version_sha256"] = parse_entry(self.node)["version_sha256"]
        with self.assertRaises(ValueError):
            self.compile(spec)

    def test_single_result_rejects_ambiguous_xml(self):
        spec = self.single_result()
        folder = nodes(self.node, "ext:ContractFolderStatus")[0]
        result = nodes(folder, "cac:TenderResult")[0]
        for parent, child in ((folder, deepcopy(result)),
                              (folder, folder.makeelement("{" + NS["cac"] + "}ProcurementProjectLot")),
                              (result, result.makeelement("{" + NS["cbc"] + "}ProcurementProjectLotID"))):
            parent.append(child)
            spec["version_sha256"] = parse_entry(self.node)["version_sha256"]
            with self.assertRaises(ValueError):
                self.compile(spec)
            parent.remove(child)

    def documentary(self, text="Lote 1: U.T.E. Uno SL / Dos SA excluida."):
        if not hasattr(self, "_first_lot"):
            self._first_lot = self.with_lots()[0]
        spec = deepcopy(self._first_lot)
        self.anchor.update(catalog_url=pdf.ute.DATASETS["placsp_profiles"].package("2025-01"))
        del spec["bidders"]
        raw = document(["Obra ficticia EXP-1", text])
        pin = pdf.digest(raw)
        (self.directory / (pin + ".pdf")).write_bytes(raw)
        spec.update(kind="documented_participation", complete=False,
                    mentions=[dict(label="U.T.E. Uno SL / Dos SA", entity_kind="ute",
                                   state="excluded", reference=dict(page=2, quote=text))],
                    pdf=dict(phase="award", url=spec["pdf"]["url"], sha256=pin,
                             scope_reference=dict(page=1, quote="Obra ficticia EXP-1")))
        return spec

    def test_documentary_not_a_roster(self):
        from procurement.bidders import check
        spec = self.documentary()
        event = self.compile(spec)
        check(event)
        self.assertNotIn("bidders", event)
        self.assertNotIn("excluida", json.dumps(event))
        self.assertEqual(event["mentions"][0]["reference"]["page"], 2)
        for override in (dict(complete=True), dict(bidders=[]), dict(mentions=spec["mentions"]*2),
                         dict(mentions=[dict(spec["mentions"][0], label="Uno SL", entity_kind="company")])):
            with self.assertRaises(ValueError):
                self.compile(dict(spec, **override))
        for override in (dict(complete=True), dict(bidders=[]), dict(kind="other")):
            with self.assertRaises(ValueError):
                check(dict(event, **override))

    def test_documentary_cross_lot_and_identifiers(self):
        from procurement.bidder_mentions import check_label
        for label in ("Persona", "Titular ***1234** SL", "Nombre 12345678X SL", "Grupo B12345678 SL"):
            with self.assertRaises(ValueError):
                check_label(label, "company")
        for heading in ("Lote 10", "Lotes 1 y 2", "Lote 1 y 10", "Lote 1.2", "Lote 1 / Lote 2"):
            with self.subTest(heading=heading):
                with self.assertRaises(ValueError):
                    self.compile(self.documentary(heading + ": U.T.E. Uno SL / Dos SA excluida."))

        clipped = self.documentary("U.T.E. Uno SL / Dos SA excluida del lote 10")
        clipped["mentions"][0]["reference"]["quote"] = clipped["mentions"][0]["reference"]["quote"][:-1]
        with self.assertRaises(ValueError):
            self.compile(clipped)

    def test_mentions_independent_of_fiscal_metrics(self):
        r, full = example("first", A, "2024-06-01")
        partial = dict(full, kind="documented_participation", complete=False,
                       mentions=[dict(label="Grupo SL")], pdf=dict(phase="opening"))
        del partial["bidders"]
        only = analyze([r], [partial, partial])
        self.assertIsNone(only["metric"])
        self.assertEqual(only["exclusions"]["documented_only"], 1)
        doc = only["documented_participation"]
        self.assertFalse(doc["included_in_metrics"])
        self.assertEqual((doc["lots"], doc["single_results"]), (0, 1))
        self.assertEqual(doc["sample"][0]["evidence"], [partial])
        mixed = analyze([r], [partial, full])
        self.assertEqual(mixed["metric"], analyze([r], [full])["metric"])
        self.assertEqual(mixed["documented_participation"], doc)
        other, event = example("other", U, "2024-06-02")
        same_label = dict(event, kind=partial["kind"], complete=False,
                          mentions=partial["mentions"], pdf=dict(phase="award"))
        del same_label["bidders"]
        separate = analyze([r, other], [partial, same_label])
        self.assertIsNone(separate["metric"])
        self.assertEqual([s["evidence"] for s in separate["documented_participation"]["sample"]],
                         [[partial], [same_label]])
        stale = analyze([r], [dict(partial, version_sha256="0"*64)])
        self.assertNotIn("documented_participation", stale)

    def test_annual_preflight_is_explicit(self):
        archive, sha, _, _ = self.package()
        batch = json.loads((self.directory / "review.json").read_bytes())
        with self.assertRaisesRegex(ValueError, "annual profiles only"):
            pdf.ute.compile_package(archive, batch, annual_preflight=True)
        result = pdf.ute.compile_package(archive, dict(batch, period="2024"),
                                         lambda entry, spec, anchor: anchor, annual_preflight=True)
        self.assertEqual([a["archive_sha256"] for a in result], [sha, sha])

    def package(self):
        specs = self.with_lots()
        archive = self.directory / "fixture.zip"
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as package:
            package.writestr("a.atom", etree.tostring(self.node.getparent()))
        review = self.directory / "review.json"
        output = self.directory / "output.json"
        sha = pdf.digest(archive.read_bytes())
        review.write_text(json.dumps(dict(dataset="placsp_profiles", period="2025-01",
            archive_sha256=sha, reviews=[dict(item, member="a.atom", ordinal=1) for item in specs])))
        root = Path(__file__).resolve().parents[2]
        pin = subprocess.check_output(
            [sys.executable, "-m", "procurement.bidder_pdf", archive, review, self.directory, output],
            env={"PYTHONPATH": str(root / "tools"), "PYTHONDONTWRITEBYTECODE": "1"}, text=True,
            timeout=35).strip()
        self.assertEqual(pdf.digest(output.read_bytes()), pin)
        return archive, sha, output, pin

    def test_offline_package_to_competition(self):
        from unittest.mock import patch
        import os
        from procurement import analytics
        from test_analytics import row
        _, sha, output, pin = self.package()
        packages = [dict(period="2025-01", archive_sha256=sha)]
        scope = dict(dataset="placsp_profiles", periods=["2025-01"], award_from="2025-01-01",
                     award_to="2025-01-31", buyer_scheme="NIF", buyer_identifier="Q123",
                     include_bidders=True)
        record = parse_entry(self.node)
        with patch.dict(os.environ, BIDDER_REVIEW_FILE=str(output), BIDDER_REVIEW_SHA256=pin), \
                patch.object(analytics, "fetch", return_value=([row(record)], ["2025-01"], packages)):
            result = analytics.run(None, "concentration", analytics.shape("concentration", scope))
        competition = result["bidder_competition"]
        self.assertEqual([r["lot_id"] for r in competition["sample"]], ["1", "10"])
        self.assertEqual(competition["metric"]["lots"], 2)
        pair = competition["metric"]["pairs"][0]
        self.assertEqual(pair["joint_lots"], 2)
        self.assertEqual(pair["distinct_buyer_folders"], 1)
        self.assertEqual(competition["metric"]["distinct_buyer_folders"], 1)
        self.assertEqual(pair["comparable_transitions"], 0)
        self.assertIsNone(pair["winner_changes"])

    def test_isolated_lots_do_not_share_counts_or_decisions(self):
        first, second = self.with_lots()
        reviewed = self.compile(second)
        self.assertEqual((reviewed["result_index"], reviewed["lot_id"]), (2, "10"))
        self.assertEqual(reviewed["pdf"]["lot_reference"]["page"], 3)
        self.assertNotIn("excluida", json.dumps(reviewed))
        with self.assertRaises(ValueError):
            pdf.check_pdf(dict(reviewed, lot_id="1"))
        with self.assertRaises(ValueError):
            self.compile(dict(first, pdf=second["pdf"]))
        with self.assertRaises(ValueError):
            self.compile(dict(first, bidders=second["bidders"]))
        with self.assertRaises(ValueError):
            self.compile(dict(first, pdf=dict(first["pdf"], count_reference=second["pdf"]["count_reference"])))
        with self.assertRaises(ValueError):
            self.compile(dict(first, pdf=dict(first["pdf"], sections=first["pdf"]["sections"]+second["pdf"]["sections"])))

    def test_reject_joint_or_unknown_lot(self):
        for text in ("Lotes 1 y 10: Dos ofertas", "Lote 10: Dos ofertas", "Lote 1: Dos ofertas Lote 2:"):
            with self.assertRaises(ValueError):
                pdf.lot_heading("1", [{"quote":text}], [], [])
        section = {"quote": "lote 1: Dos ofertas", "page": 1}
        pages = ["Sublote 1: Dos ofertas"]
        with self.assertRaisesRegex(ValueError, "inside another token"):
            pdf.lot_heading("1", [section], [pdf.citation(pages, section)], pages)
        first, _ = self.with_lots()
        nodes(self.node, "ext:ContractFolderStatus/cac:TenderResult/cbc:ProcurementProjectLotID")[1].text = "1"
        with self.assertRaises(ValueError):
            self.compile(dict(first, version_sha256=parse_entry(self.node)["version_sha256"]))

    def test_duplicate_xml_count(self):
        first, _ = self.with_lots()
        count = nodes(self.node, "ext:ContractFolderStatus/cac:TenderResult/cbc:ReceivedTenderQuantity")[0]
        count.getparent().append(deepcopy(count))
        with self.assertRaisesRegex(ValueError, "offer count"):
            self.compile(dict(first, version_sha256=parse_entry(self.node)["version_sha256"]))

    def test_scoped_pdf_and_minimization(self):
        result = self.compile(self.spec)
        self.assertEqual(result["pdf"]["document_type"], "ACTA_ADJ")
        self.assertEqual(result["bidders"][1]["state_reference"]["page"], 2)
        self.assertEqual(result["bidders"][0]["offset"], self.lines[0].index(A))
        self.assertNotIn("Obra ficticia", json.dumps(result))
        self.assertNotIn("desistimiento", json.dumps(result))

    def test_opening_is_separate(self):
        self.ref.tag = "{" + NS["ext"] + "}GeneralDocumentDocumentReference"
        self.ref[0].text = "1"
        self.spec.update(version_sha256=parse_entry(self.node)["version_sha256"])
        self.spec["pdf"]["phase"] = "opening"
        self.assertEqual(self.compile(self.spec)["pdf"]["phase"], "opening")

    def test_wrong_document_version_scope_and_count(self):
        for changes in (dict(phase="opening"), dict(url="https://invalid.example/doc"),
                        dict(url=self.spec["pdf"]["url"]+"2"), dict(submitted_count=3),
                        dict(sections=[dict(page=2, quote=self.lines[0])])):
            with self.assertRaises(ValueError):
                self.compile(dict(self.spec, pdf=dict(self.spec["pdf"], **changes)))
        for changes in (dict(complete=False), dict(lot_id="wrong"), dict(result_index=2),
                        dict(version_sha256="0"*64)):
            with self.assertRaises(ValueError):
                self.compile(dict(self.spec, **changes))

    def test_missing_state_and_inconsistent_winner(self):
        spec = deepcopy(self.spec)
        spec["bidders"][1]["state_reference"]["page"] = 1
        with self.assertRaises(ValueError):
            self.compile(spec)
        spec = deepcopy(self.spec)
        spec["bidders"][0].update(state="excluded", state_reference=spec["bidders"][1]["state_reference"])
        with self.assertRaises(ValueError):
            self.compile(spec)

    def test_mixed_list_and_duplicate(self):
        for extra in (" 00000000T", " "+U):
            text = self.lines[0]+extra
            raw = document([text, self.lines[1]])
            pin = pdf.digest(raw)
            (self.directory / (pin+".pdf")).write_bytes(raw)
            spec = deepcopy(self.spec)
            spec["pdf"].update(sha256=pin, sections=[dict(page=1, quote=text)])
            with self.assertRaisesRegex(ValueError, "duplicate or unsupported"):
                self.compile(spec)

    def test_tampering_and_links(self):
        self.path.write_bytes(self.file+b"x")
        with self.assertRaises(ValueError):
            self.compile(self.spec)
        other = self.path.rename(self.directory/"other.pdf")
        self.path.symlink_to(other)
        with self.assertRaises(OSError):
            self.compile(self.spec)
        with self.assertRaises(ValueError):
            pdf.extract(b"%PDF-1.4 invalid")

    def test_cross_document_dedup_and_conflict(self):
        r, xml = example("first", A, "2024-06-01")
        review = dict(xml, pdf={"phase": "award"})
        result = analyze([r], [xml, review])
        self.assertEqual(result["metric"]["lots"], 1)
        self.assertEqual(len(result["sample"][0]["review"]["corroborating_reviews"]), 1)
        bad = deepcopy(review)
        bad["bidders"][1]["state"] = "excluded"
        self.assertIsNone(analyze([r], [xml, bad])["metric"])
