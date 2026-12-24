"""No credentials or external sources required."""

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from borme_search import local, main
from procurement.borme_scope import route
from procurement_company_dossier import main as adapter


class LocalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ,
            {
                "BORME_DEFAULT_PROVINCE": "09",
                "BORME_ARCHIVE": folder.name,
                "BORME_READ_DSN": "reader",
                "BORME_WRITE_DSN": "forbidden",
                "PROCUREMENT_READ_DATABASE_URL": "fixture",
            },
            clear=True,
        )
        env.start()
        self.addCleanup(env.stop)

    def test_no_implicit_network(self):
        self.assertEqual(route({}, None, None)["borme_mode"], "archive")
        for a, b in [(None, None), ("2025-01-01", "2025-01-04")]:
            with self.assertRaises(ValueError):
                route({"borme_mode": "online"}, a, b)
        self.assertEqual(
            route({"borme_mode": "online"}, "2025-01-01", "2025-01-02"),
            {"borme_mode": "online"},
        )
        with self.assertRaises(ValueError):
            route({"borme_province": "99"}, None, None)

    def test_empty_scope_requires_all_days_accounted(self):
        day = date(2025, 1, 2)
        for ledger, end, expected, count in (
            ([(day, "no_document")], day, "not_found_in_scope", 0),
            ([(day, "no_issue")], day, "not_found_in_scope", 0),
            ([(day, "indexed")], date(2025, 1, 3), "inconclusive", None),
            ([(day, "failed")], day, "inconclusive", None),
            ([], day, "inconclusive", None),
        ):
            with (
                self.subTest(ledger=ledger),
                patch.object(local.psycopg2, "connect") as connect,
            ):
                cursor = connect.return_value.cursor.return_value.__enter__.return_value
                cursor.fetchone.side_effect = [
                    (False,),
                    (int((day, "indexed") in ledger), 0),
                ]
                cursor.fetchall.side_effect = [ledger, []]
                result = local.search(
                    "EJEMPLO SL", "09", day.isoformat(), end.isoformat(), 3
                )
                self.assertEqual(result["outcome"], expected)
                self.assertEqual(result["count"], count)

    def test_integrity_error_is_not_an_empty_result(self):
        request = {"arguments": {"target": "EJEMPLO SL"}}
        scope = {
            "results": [
                {"cve": "BORME-A-2025-999-09", "notice": "901", "sha256": "a" * 64}
            ],
            "truncated": False,
        }
        with (
            patch.object(local.psycopg2, "connect") as connect,
            patch.object(local, "lookup", return_value=scope),
            patch.object(local, "read_notice", side_effect=ValueError("hash_mismatch")),
            patch.object(sys, "stdin", io.StringIO(json.dumps(request))),
            patch.object(main, "write_response") as output,
            patch.object(main, "search_borme") as online,
        ):
            cursor = connect.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.side_effect = [(False,), (date(2025, 12, 31),)]
            main.main()
            reply = output.call_args.args[0]
            self.assertFalse(reply["success"])
            self.assertEqual(reply["error"]["code"], "SEARCH_FAILED")
            self.assertNotIn("structured_content", reply)
            online.assert_not_called()

    def test_homonyms_and_partial_text(self):
        cve = "BORME-A-2025-999-09"
        name = "EJEMPLO FICTICIO SL"
        rows = [{"cve": cve, "notice": n, "sha256": "a" * 64} for n in ("901", "902")]
        scope = {
            "coverage": "partial",
            "province": "09",
            "section": "A",
            "days": {"pending": 1},
            "outcome": "name_candidate",
            "failed": [],
            "truncated": False,
            "results": rows,
        }

        def notice(db, cur, args):
            return {
                "name": name,
                "publication": date(2025, 1, 3),
                "numero_anuncio": args.number,
                "cve": cve,
                "sha256": args.sha,
                "xml": "https://example.invalid/xml",
                "pdf": "https://example.invalid/pdf",
                "acts": ["Cambio de domicilio."],
            }

        with (
            patch.object(local.psycopg2, "connect") as connect,
            patch.object(local, "lookup", return_value=scope),
            patch.object(local, "read_notice", side_effect=notice),
        ):
            cursor = connect.return_value.cursor.return_value.__enter__.return_value
            cursor.fetchone.side_effect = [(False,), (date(2025, 12, 31),)]
            data = local.search(name, "09", None, None, 3)
        self.assertEqual(len({r["id"] for r in data["results"]}), 2)

        def fake(tool, params, *, timeout, env):
            self.assertNotIn("BORME_WRITE_DSN", env)
            if tool == "borme_search":
                self.assertEqual(env["BORME_READ_DSN"], "reader")
                self.assertNotIn("date_from", params)
                self.assertEqual(params["borme_province"], "09")
                return data, None
            self.assertNotIn("BORME_READ_DSN", env)
            return None, "timeout"

        args = {
            "name": name,
            "identifier": "B12345678",
            "periods": ["2025-01"],
            "award_from": "2025-01-01",
            "award_to": "2025-01-31",
            "execution_nuts": "ES999",
        }
        with patch.object(adapter.company, "call_tool", side_effect=fake):
            reply = adapter.respond({"arguments": args})
        result = json.loads(reply["content"][0]["text"])
        self.assertEqual(result, reply["structured_content"])
        self.assertEqual(result["sources"][-1]["status"], "partial")
        events = result["timeline_sample"]
        self.assertEqual(
            [e["reference"]["numero_anuncio"] for e in events], ["901", "902"]
        )
        self.assertTrue(all(e["identity_match"] == "name_candidate" for e in events))
        self.assertIsNone(
            result["reading_guide"]["BORME_publicacion_nacional_solo_nombre"]
        )
