import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from procurement import rpc_cat as rpc
from procurement.query import RecoverableQueryError

KEY = "0000000001:DEMO/01"
ARGS = dict(dataset="rpc_cat", source_id=KEY)


def row(rid="1", phase="adjudicació", **fields):
    return {":id": "row-"+rid, "id_organisme_contractant": "0000000001",
            "organisme_contractant": "Entitat de prova", "subjecte_ambit": "Local",
            "codi_expedient": "DEMO/01", "situaci_contractual": phase,
            "exercici": "2022", "numero_lot": "1", "data_adjudicacio": "2021-12-29T00:00:00.000",
            "import_adjudicacio": "230.00", **fields}


class Register(unittest.TestCase):
    def test_separate_fields_scope_and_lots(self):
        settlement = row("2", "liquidació", tipus_liquidacio="RESOLUCIÓ",
                         data_liquidacio="2025-03-01T00:00:00.000", import_liquidacio="0")
        events = rpc.project(KEY, [row(), settlement, settlement, row("3", "liquidació", numero_lot="2"),
                                   row("4", "pròrroga", numero_prorroga="2"),
                                   row("5", "modificació", import_modificacio="-2.10")])
        self.assertEqual([e["amount"] for e in events], ["230.00", "0", None, "230.00", "-2.10"])
        self.assertEqual(events[1]["date"], "2025-03-01")
        self.assertEqual(events[1]["execution_start_year"], "2022")
        self.assertEqual(events[2]["lot_id"], "2")
        self.assertIsNone(events[2]["date"])
        self.assertEqual(events[3]["kind"], "extension")
        self.assertIsNone(events[3]["date"])
        self.assertEqual(events[4]["ordinal"], 6)
        self.assertIsNone(events[4]["tax_basis"])

    def test_reject_ambiguous_or_unrequested_fields(self):
        for rows in ([row(), row(numero_lot="2")], [row(id_organisme_contractant="0000000002")],
                     [row(adjudicatari="Fictici")], [row("2", "liquidació", tipus_liquidacio="100")],
                     [row("3", "modificació", import_modificacio="bad")], [row()]*41, []):
            with self.assertRaises(ValueError):
                rpc.project(KEY, rows)
        for args in (dict(ARGS, source_id="0000000001:O'R"), dict(ARGS, offset=0), dict(ARGS, period="2025")):
            with self.assertRaises(RecoverableQueryError):
                rpc.lookup(args)

    def test_archive_replay_versions_and_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            records = []
            with patch.object(rpc, "download", side_effect=[json.dumps([r]).encode()
                             for r in [row(), row(import_adjudicacio="250")]]) as get:
                self.assertEqual(rpc.capture(root, KEY, records), "new_snapshot")
                self.assertEqual(rpc.capture(root, KEY, records), "reused_offline")
                self.assertEqual(get.call_count, 1)
                rpc.capture(root, KEY, records, refresh=True)
            pin = records[0]["sha256"]
            path = root / "manifest"
            path.write_text(json.dumps(records))
            with patch.dict(os.environ, RPC_CAT_REVIEW_FILE=str(path),
                            RPC_CAT_REVIEW_SHA256=rpc.sha256(path.read_bytes()).hexdigest()):
                self.assertEqual(rpc.lookup(ARGS)["status"], "select_version")
                result = rpc.lookup(dict(ARGS, execution_sha256=pin))
                self.assertEqual(result["register_scope"], "loaded")
                self.assertEqual(result["events"][0]["amount"], "230.00")
                self.assertEqual(rpc.lookup(dict(ARGS, source_id="0000000002:DEMO/01"))["status"],
                                 "not_in_snapshot")
                path.write_bytes(b"[]")
                self.assertEqual(rpc.lookup(ARGS)["status"], "unavailable")
            (root/pin).write_bytes(b"[]")
            with self.assertRaises(ValueError):
                rpc.capture(root, KEY, records)
