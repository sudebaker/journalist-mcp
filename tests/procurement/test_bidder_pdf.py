from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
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
