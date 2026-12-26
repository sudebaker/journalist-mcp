from copy import deepcopy
import json
import subprocess
import unittest
from unittest.mock import patch

import test_bidder_pdf as fixtures
from procurement import minutes as m


class Minutes(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.BidderPDF()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.directory = self.fx.directory
        self.url = self.fx.spec["pdf"]["url"]

    def row(self):
        fx = self.fx
        return m.discover(fx.node, fx.spec, fx.anchor)

    def test_pinned_pdf_is_a_hint_only(self):
        row = self.row()
        out = m.process([row], self.directory, pins={self.url: self.fx.spec["pdf"]["sha256"]})
        self.assertEqual(out["download_attempts"], 0)
        doc, = row["documents"]
        self.assertEqual(doc["status"], "review_required")
        self.assertEqual(doc["origin"], "operator_pin")
        self.assertTrue(doc["count_matches_xml"])
        self.assertEqual(doc["hints"][0]["corporate_ids"], [fixtures.A, fixtures.U])
        self.assertNotIn("Empresa", json.dumps(out))
        self.assertNotIn("bidders", row)
        self.assertNotIn("complete", row)
        self.fx.spec["version_sha256"] = "0"*64
        with self.assertRaises(ValueError):
            self.row()

    def test_multiple_lots_single_request_replay_and_corruption(self):
        fx = self.fx
        specs = fx.with_lots()
        raw = (self.directory / (specs[0]["pdf"]["sha256"] + ".pdf")).read_bytes()
        def rows():
            return [m.discover(fx.node, spec, fx.anchor) for spec in specs]
        with patch.object(m, "download", return_value=raw) as get:
            result = m.process(rows(), self.directory, 2)
            self.assertEqual(result["download_attempts"], 1)
            self.assertEqual([r["lot_id"] for r in result["results"]], ["1", "10"])
            second = m.process(rows(), self.directory, 2)
            doc = second["results"][0]["documents"][0]
            self.assertEqual(doc["origin"], "cached")
            self.assertEqual(doc["hints"][-1]["lot_headings"], ["10"])
            (self.directory / (doc["sha256"] + ".pdf")).write_bytes(b"changed")
            self.assertEqual(m.process(rows(), self.directory, 2)["status_by_reference"],
                             {"integrity_failed": 2})
            get.assert_called_once_with(self.url)

    def test_refusal_stops_batch(self):
        row = self.row()
        row["documents"].append(dict(row["documents"][0], url=self.url+"2"))
        with patch.object(m, "download", side_effect=subprocess.CalledProcessError(2, "fetch")) as get:
            self.assertEqual(m.process([row], self.directory, 2)["status_by_reference"],
                             {"source_refused": 1, "stopped_after_refusal": 1})
            self.assertEqual(get.call_count, 1)

    def test_closed_routes_and_duplicate_reference(self):
        for url in (self.url.replace("https:", "http:"), self.url + "&DocumentIdParam=2",
                    self.url + "&redirect=x", self.url.replace(".es/", ".es.evil/")):
            self.assertFalse(m.allowed(url))
        fx = self.fx
        fx.ref.getparent().append(deepcopy(fx.ref))
        fx.spec["version_sha256"] = fixtures.parse_entry(fx.node)["version_sha256"]
        self.assertEqual(self.row()["documents"][0]["status"], "ambiguous")
        fx.ref.getparent().remove(fx.ref)
        fx.ref = fixtures.nodes(fx.node, ".//ext:AdditionalPublicationDocumentReference")[0]
        fx.ref[0].text = "OTHER"
        fx.spec["version_sha256"] = fixtures.parse_entry(fx.node)["version_sha256"]
        self.assertEqual(self.row()["discovery"], "no_supported_reference")

    def test_pagination_is_by_unique_reference(self):
        row = self.row()
        row["documents"] = [dict(row["documents"][0], url=self.url+str(n)) for n in range(13)]
        first = m.process([deepcopy(row)], self.directory)
        self.assertEqual(first["next_offset"], 12)
        self.assertEqual(first["status_by_reference"], {"limit": 1, "not_fetched": 12})
        last = m.process([row], self.directory, offset=12)
        self.assertIsNone(last["next_offset"])
        self.assertEqual(last["status_by_reference"], {"before_offset": 12, "not_fetched": 1})

    def test_personal_ids_and_unrelated_text_are_not_exported(self):
        raw = fixtures.document(["EXP-1 12345678Z " + fixtures.A + " " + fixtures.A])
        data = m.inspect_pages(raw, "EXP-1")
        self.assertNotIn("12345678", json.dumps(data))
        page, = data["hints"]
        self.assertEqual(page["corporate_ids"], [fixtures.A])
        self.assertEqual(len(page["offsets"][fixtures.A]), 2)
        self.assertTrue(page["folder_literal"])
