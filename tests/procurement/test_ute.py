import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_acquisition import entry, feed
from procurement import ute, query
from procurement.parser import parse_entry, read_atom, NS

TEXT = "Unión ficticia formada por Alfa SL (30%) y Beta SL (70%)"


def member(name, pct):
    return dict(name=name, quote=name + (f" ({pct})" if pct else ""),
                percentage=pct, role=None, nif=None)


def fixture():
    xml = feed(entry()).replace("<cbc:ReceivedTenderQuantity>2", f"<cbc:Description>{TEXT}</cbc:Description><cbc:ReceivedTenderQuantity>2")
    xml = xml.replace("Winner 1", "Unión ficticia")
    start = xml.index("<cac:WinningParty>", xml.index("Unión ficticia</cbc:Name>"))
    xml = xml[:start] + xml[xml.index("</cac:WinningParty>", start)+len("</cac:WinningParty>"):]
    node = read_atom(io.BytesIO(xml.encode())).find("a:entry", NS)
    record = parse_entry(node)
    review = dict(member="one.atom", ordinal=1, source_id="fixture:1",
                  version_sha256=record["version_sha256"], folder_id="EXP-1",
                  result_index=1, lot_id="1", union_name="Unión ficticia", phase="award",
                  composition_quote=TEXT, members=[member("Alfa SL", "30%"), member("Beta SL", "70%")])
    return xml, node, record, review


class UnionEvidence(unittest.TestCase):
    def test_no_inferred_ownership_or_amount(self):
        xml, node, record, review = fixture()
        event = ute.compile_event(node, review, {})
        self.assertEqual(event["percentage_status"], "arithmetic_match")
        self.assertEqual(event["members"][0]["identity"], "name_only")
        self.assertNotIn("amount", event["members"][0])
        original = json.dumps(record["results"])
        ute.annotate(record, [event], "loaded")
        self.assertEqual(record["ute"]["items"][0]["lot_id"], "1")
        self.assertEqual(original, json.dumps(record["results"]))
        record["version_sha256"] = "f"*64
        ute.annotate(record, [event], "loaded")
        self.assertFalse(record["ute"]["items"])

    def test_reject_ambiguous_anchor_or_unquoted_fields(self):
        _, node, _, review = fixture()
        for change in (dict(phase="current"), dict(result_index=2), dict(folder_id="other"),
                       dict(lot_id="2"), dict(source_id="other"), dict(union_name="Alfa SL"),
                       dict(members=[dict(review["members"][0], nif="B12345674")]),
                       dict(members=[dict(review["members"][0], percentage="0%")]),
                       dict(members=review["members"]*2)):
            with self.assertRaises(ValueError):
                ute.compile_event(node, dict(review, **change), {})
        with self.assertRaises(ValueError):
            ute.lot(dict(lot_id="1", awarded_projects=[dict(lot_id="2")]))

    def test_incomplete_conflict_and_unknown(self):
        for a, b, status in [(None, None, "unknown"), ("20%", None, "incomplete"),
                             ("35,5%", "60%", "incomplete"), ("60%", "55%", "conflict")]:
            members = [member("Alfa SL", a), member("Beta SL", b)]
            result = ute.participants(" y ".join(m["quote"] for m in members), members)
            self.assertEqual(result["percentage_status"], status)
        _, node, record, review = fixture()
        event = ute.compile_event(node, review, {})
        ute.annotate(record, [event, dict(event, phase="modification")], "loaded")
        self.assertEqual(record["ute"]["items"][0]["composition"], "conflicting_reviews")

    def test_fiscal_marker_only(self):
        _, _, record, _ = fixture()
        winner = record["results"][0]["winners"][0]
        winner["name"] = "UTE ALFA-BETA 20%"
        for scheme, number in [("OTROS", "U12345674"), ("NIF", "U12345678"), ("NIF", "B12345674")]:
            winner["identifiers"] = [dict(scheme=scheme, value=number)]
            ute.annotate(record, [], "not_configured")
            self.assertFalse(record["ute"]["items"])
        winner["identifiers"] = [dict(scheme="NIF", value="U12345674")]
        ute.annotate(record, [], "not_configured")
        self.assertEqual(record["ute"]["items"][0]["composition"], "unknown")
        with self.assertRaises(ValueError):
            query.shape("contract", dict(dataset="placsp_profiles", source_id="x", include_ute="yes"))

    def test_archive_and_config_integrity(self):
        xml, _, _, review = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"a.zip"
            with ZipFile(path, "w") as z:
                z.writestr("one.atom", xml)
            batch = dict(dataset="placsp_profiles", period="2025-01", reviews=[review],
                         archive_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            events = ute.compile_package(path, batch)
            with self.assertRaises(ValueError):
                ute.compile_package(path, dict(batch, archive_sha256="a"*64))
            f = Path(tmp)/"review"
            f.write_text(json.dumps(events))
            f.chmod(0o600)
            with patch.dict(os.environ, UTE_REVIEW_FILE=str(f),
                            UTE_REVIEW_SHA256=hashlib.sha256(f.read_bytes()).hexdigest()):
                self.assertEqual(ute.load_events(), (events, "loaded"))
                f.write_text("[]")
                self.assertEqual(ute.load_events(), ([], "unavailable"))

    def test_require_official_occurrence_even_with_local_opt_in(self):
        from unittest.mock import Mock
        _, node, record, review = fixture()
        sha = "9"*64
        event = ute.compile_event(node, review, dict(dataset="placsp_profiles", period="2025-01",
                                  archive_sha256=sha, member="one.atom", ordinal=1))
        args = dict(dataset="placsp_profiles", period="2025-01", source_id=record["source_id"],
                    include_local_unverified=True, include_ute=True)
        q = query.shape("contract", args)
        cur = Mock()
        with patch.object(ute, "load_events", return_value=([event], "loaded")):
            cur.fetchall.return_value = []
            self.assertEqual(ute.verified_events(cur, q, [record]), ([], "unverified_occurrence"))
            self.assertIn("b.acquisition_mode='official'", cur.execute.call_args.args[0])
            cur.fetchall.return_value = [(review["version_sha256"], sha, "2025-01", "one.atom", 1)]
            self.assertEqual(ute.verified_events(cur, q, [record]), ([event], "loaded"))
