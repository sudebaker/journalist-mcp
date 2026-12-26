"""Concordancia con fuentes sintéticas, sin motor externo."""
import json
import unittest
from zipfile import ZipFile, ZIP_DEFLATED

from lxml import etree

import test_bidder_pdf as fixtures
from test_bidders import A, B
from procurement import minutes, ocr_admission as op, bidders, bidder_pdf as pdf

TEXT = (f"Expediente EXP-1. Se han presentado dos ofertas: "
        f"NIF: {A} FICTICIA SL - admitida NIF: {B} EJEMPLO SA - excluida")


class TestAdmission(unittest.TestCase):
    def setUp(self):
        fx = fixtures.BidderPDF()
        fx.setUp()
        self.addCleanup(fx.doCleanups)
        self.root = fx.directory
        self.archive = self.root / "source.zip"
        with ZipFile(self.archive, "w", compression=ZIP_DEFLATED) as z:
            z.writestr("a.atom", etree.tostring(fx.node.getparent()))
        self.row = minutes.discover(fx.node, fx.spec, dict(
            fx.anchor, archive_sha256=pdf.digest(self.archive.read_bytes())))
        self.doc, = self.row["documents"]
        raw = fixtures.document([TEXT])
        self.doc.update(sha256=pdf.digest(raw), origin="cached")
        (self.root / (self.doc["sha256"] + ".pdf")).write_bytes(raw)
        self.path = self.root / (minutes.slot(self.row, self.doc["url"]) + ".json")
        self.path.write_text(json.dumps(dict(self.doc, version_sha256=self.row["version_sha256"])))
        self.output = self.root / "events.json"

    def run_admission(self, text=TEXT):
        return op.admit(self.archive, self.output, self.root, self.row, self.doc, [text],
                        dict(certified=True, package_sha256="b"*64, sha256_md=pdf.digest(text.encode())))

    def test_roundtrip(self):
        result = self.run_admission()
        self.assertEqual(result["sha256"], pdf.digest(self.output.read_bytes()))
        event, = json.loads(self.output.read_bytes())
        bidders.check(event)
        self.assertEqual([x["state"] for x in event["bidders"]], ["admitted", "excluded"])
        self.assertNotIn("FICTICIA", self.output.read_text())
        with self.assertRaises(FileExistsError):
            self.run_admission()

    def test_disagreements_never_published(self):
        for text in (TEXT.replace("dos", "tres"), TEXT.replace("FICTICIA", "OTRA"),
                     TEXT.replace("excluida", "admitida"), TEXT.replace("EXP-1", "EXP-10"),
                     TEXT.replace(A, B), TEXT + " Lote 2:", TEXT + " NIF: *****"):
            with self.subTest(text=text), self.assertRaises(op.ReviewRequired):
                self.run_admission(text)
            self.assertFalse(self.output.exists())

    def test_unverified_origin(self):
        self.doc["origin"] = "operator_unverified"
        with self.assertRaisesRegex(op.ReviewRequired, "no_acquisition"):
            self.run_admission()
        self.doc["origin"] = "cached"
        self.row["version_sha256"] = "0"*64
        with self.assertRaises(OSError):
            self.run_admission()
        self.assertFalse(self.output.exists())

    def test_name_is_not_a_decision(self):
        text = TEXT.split(" - excluida")[0] + ". Se acuerda excluir a EJEMPLO SA"
        _, items, _ = op.read_roster([text], "EXP-1", "", 2, False)
        self.assertEqual(items[1], dict(nif=B, state="submitted"))

    def test_batch_cached_and_partial(self):
        from argparse import Namespace
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import patch
        from procurement import minutes_ocr

        self.doc["status"] = "review_required"
        args = Namespace(archive=self.archive, documents=self.root, cache=self.root,
                         prior_review=None, submit=False, wait=0, admit_to=self.output)
        receipt = dict(certified=True, status="review_required", package_sha256="b"*64,
                       reused=True, sha256_md=pdf.digest(TEXT.encode()))
        report = dict(results=[self.row, dict(self.row, documents=[], folder_id="EXP-2")])
        output = StringIO()
        with patch.object(minutes_ocr, "fetch", return_value=(receipt, [TEXT])) as fetch, redirect_stdout(output):
            self.assertEqual(minutes_ocr.batch(args, report), 3)
        fetch.assert_called_once()
        data = json.loads(output.getvalue())
        self.assertEqual((data["compiled"], data["pending"]), (1, 1))
        self.assertTrue(data["results"][0]["reused"])
        self.assertEqual(data["results"][1]["reason"], "missing_or_ambiguous_award")
        bidders.check(json.loads(self.output.read_text())[0])

    def test_no_inferred_opening_or_conflicting_decision(self):
        self.doc["phase"] = "opening"
        with self.assertRaisesRegex(op.ReviewRequired, "phase_needs_review"):
            self.run_admission()
        self.doc["phase"] = "award"
        with self.assertRaisesRegex(op.ReviewRequired, "ocr_disagreement"):
            self.run_admission(TEXT.replace("excluida", "admitida"))
        self.assertFalse(self.output.exists())

    def test_wrong_prior_review_and_stale_report(self):
        prior = dict(self.row, reviews=[dict(self.row, pdf=dict(self.doc, sha256="0"*64))])
        path = self.root / "prior.json"
        path.write_text(json.dumps(prior))
        with self.assertRaisesRegex(op.ReviewRequired, "not_previously_pinned"):
            op.provenance(self.root, self.row, self.doc, path)
        self.row["parser_version"] = "stale"
        with self.assertRaisesRegex(op.ReviewRequired, "stale_report"):
            self.run_admission()
