"""Fixtures de entrega de Transcriptor v2 sin motores ni documentos reales."""
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_bidder_pdf import document, A
from procurement import minutes_ocr as op, transcriptor as tr

RAW = document(["", ""])
SHA = tr.digest(RAW)
JID = "012345abcdef"


def package(second="sin_texto", extra=None, **change):
    text = ("NIF: " + A + " EMPRESA FICTICIA SL\n\n---\n\n").encode()
    failed = [2] if second != "sin_texto" else []
    certificate = dict(job=JID, doc=SHA, paginas=2, paginas_ok=1, paginas_vacias=failed,
                       paginas_blancas_justificadas=[] if failed else [2],
                       paginas_truncadas=[2] if second == "truncada" else [],
                       certificado=not failed, completo=True, sha256_md=tr.digest(text),
                       caracteres=len(text))
    certificate.update(change)
    manifest = dict(doc=SHA, identidad=dict(pipeline="fixture"),
                    paginas=[dict(pagina=1, estado="ok"), dict(pagina=2, estado=second)])
    entries = [(SHA + ".md", text + b"\n"), ("certificado.json", json.dumps(certificate).encode()),
               (SHA + ".manifiesto.json", json.dumps(manifest).encode())]
    if extra:
        entries.append((extra, b"extra"))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in entries:
            member = tarfile.TarInfo(name)
            member.size = len(data)
            tar.addfile(member, io.BytesIO(data))
    return buf.getvalue()


class TranscriptorTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.client = Mock()
        self.client.submit.return_value = JID
        self.client.status.return_value = "terminado"
        self.client.result.return_value = package()

    def fetch(self, submit=True):
        return op.fetch(self.root, RAW, 2, self.client, submit, 0)

    def test_submit_once_and_reuse_offline(self):
        self.assertEqual(self.fetch(False)[0]["status"], "not_submitted")
        self.client.status.side_effect = ["procesando", "terminado"]
        self.assertEqual(self.fetch()[0]["status"], "procesando")
        info, pages = self.fetch(False)
        self.assertFalse(info["reused"])
        self.assertEqual(info["status"], "review_required")
        self.assertEqual(op.pdf.extract(RAW, count_only=True), 2)
        self.assertEqual(pages[1], "")
        comparison = op.compare(RAW, dict(folder_id="EXAMPLE"), pages)
        self.assertEqual(comparison["only_ocr"], 1)
        self.assertEqual(comparison["ocr_candidates"], 0)
        self.assertTrue(op.fetch(self.root, RAW, 2, None, False, 0)[0]["reused"])
        self.client.submit.assert_called_once()
        self.client.result.assert_called_once()

    def test_no_service_preserves_pending_and_avoids_new_receipts(self):
        def offline():
            return op.fetch(self.root, RAW, 2, None, True, 0)
        self.assertEqual(offline(), ({"status": "ocr_not_configured"}, []))
        self.assertFalse(list(self.root.iterdir()))
        self.client.status.return_value = "procesando"
        self.fetch()
        self.assertEqual(offline(), ({"status": "ocr_not_configured"}, []))
        self.client.status.return_value = "terminado"
        self.fetch()
        self.assertTrue(offline()[0]["reused"])
        self.client.submit.assert_called_once()

    def test_unverified_pages_never_become_roster(self):
        self.client.result.return_value = package("truncada")
        info, pages = self.fetch()
        self.assertEqual((info["status"], info["failed_pages"], pages), ("uncertified", [2], []))

    def test_bad_evidence(self):
        for raw in (package(job="invalid"), package(sha256_md="x"), package(paginas=1),
                    package("fallida", certificado=True), package(extra="../escape"),
                    package(extra="certificado.json"), package(completo=False)):
            with self.assertRaises(ValueError):
                tr.unpack(raw, SHA, JID, 2)
        with patch.object(tr, "MAX_EXPANDED", 1024), self.assertRaises(ValueError):
            tr.unpack(package(), SHA, JID, 2)

    def test_lost_receipt_no_automatic_resubmission(self):
        self.client.submit.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.fetch()
        self.assertEqual(self.fetch()[0]["status"], "check_submission")
        self.client.submit.assert_called_once()

    def test_expired_result(self):
        self.client.result.side_effect = FileNotFoundError()
        self.assertEqual(self.fetch()[0]["status"], "caducado")
        self.assertFalse(list(self.root.glob("*.gz")))

    def test_remote_binding(self):
        for url in ("http://example.org", "https://a:b@example.org", "file:///tmp"):
            with self.assertRaises(ValueError):
                tr.Transcriptor(url)
        api = tr.Transcriptor("http://127.0.0.1:8080")
        with patch.object(api, "request", return_value=b'{"id":"012345abcdef","sha256":"bad"}'):
            with self.assertRaises(ValueError):
                api.submit(RAW)
            with self.assertRaises(ValueError):
                api.status(JID, SHA)

    def test_table_only_after_explicit_classification(self):
        roster = f"Licitadores presentados: NIF: {A} EMPRESA FICTICIA SL. "
        table = ("Clasificación de las ofertas admitidas: | N° DE ORDEN | EMPRESAS | TOTAL | "
                 "| :--- | :--- | :--- | | 1 | EMPRESA FICTICIA SL | 20 Puntos |")
        def read(text, markdown=True):
            result = op.minutes.inspect_text([text], "DEMO", markdown=markdown)
            return result["participation_candidates"]["entries"][0]["decisions"]
        self.assertEqual(read(roster + table)[0]["basis"], "ranked_local_name_only")
        self.assertEqual(read(roster + table, False), [])
        for text in (table.replace("admitidas", "recibidas"), table.replace("| 1 |", "| 2 |"),
                     table.replace("20 Puntos", "sin datos"), table.replace("EMPRESAS", "MEDIOS"),
                     table + " Lote 2", table + " " + table):
            self.assertEqual(read(roster + text), [])

    def test_scope_and_ambiguity(self):
        url = "https://contrataciondelestado.es/FileSystem/servlet/GetDocumentByIdServlet?DocumentIdParam=test"
        doc = dict(status="review_required", phase="award", code="ACTA_ADJ", url=url, sha256=SHA)
        row = dict(folder_id="DEMO", documents=[doc])
        self.assertEqual(op.select(dict(results=[row]), "DEMO", SHA), (row, doc))
        for bad in ([row, row], [dict(row, documents=[dict(doc, status="not_fetched")])],
                    [dict(row, documents=[dict(doc, url="https://example.org")])]):
            with self.assertRaises(ValueError):
                op.select(dict(results=bad), "DEMO", SHA)
