import os
import time
import unittest
from unittest.mock import patch

from test_discovery import BASE, NIF, pair, grant
from procurement import discovery, bdns_scope
from procurement_company_dossier import main as dossier


class LocalCross(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"BDNS_READ_DSN": "fixture",
            "PROCUREMENT_READ_DATABASE_URL": "fixture"}, clear=True))

    def test_batch_and_partial(self):
        other = "A12345674"
        item = grant()
        item["metadata"].update(version_sha256="hash", snapshot=5)
        def local(numbers, *args):
            self.assertEqual(set(numbers), {NIF, other})
            return {n: dict(structured_content=dict(results=[item] if n == NIF else [], truncated=False,
                coverage="partial", days={"2024-06-10": {"state": "partial"}}, missing_days=29,
                terms="fixture", endpoint="fixture")) for n in numbers}
        with patch("bdns.local.lookup_many", side_effect=local) as query, \
                patch.object(discovery.a, "fetch", return_value=(pair()+pair(other), BASE["periods"], [])), \
                patch.object(discovery, "call_tool", side_effect=AssertionError):
            data = discovery.discover(None, discovery.parse(BASE), time.monotonic()+15)
        query.assert_called_once()
        self.assertEqual(data["bdns_scope"]["missing_days"], 29)
        by_id = {x["identifier"]: x["bdns"] for x in data["candidates"]}
        self.assertEqual(by_id[other]["status"], "inconclusive")
        self.assertEqual(by_id[NIF]["status"], "explicit_fiscal_match")
        self.assertEqual(by_id[NIF]["grants"][0]["snapshot"], 5)

    def test_dossier_states_and_isolation(self):
        args = dict(identifier=NIF, name="SOCIEDAD FICTICIA SL", periods=["2024-06"],
                    datasets=["placsp_minor"], award_from="2024-06-01", award_to="2024-06-30")
        def child(tool, params, timeout, env):
            self.assertNotIn("BDNS_READ_DSN", env)
            self.assertEqual(tool, "procurement_supplier_profile")
            return None, "timeout"
        with patch.object(dossier.company, "call_tool", side_effect=child):
            for state, outcome in (("partial","inconclusive"), ("not_queried","not_queried"),
                                   ("unavailable","unavailable"), ("pages_read","no_match_in_sample")):
                scope = dict(mode="local", coverage=state, missing_days=0, day_states={"expired": 1})
                with patch.object(bdns_scope, "batch", return_value=(scope, {})):
                    result = dossier.respond(dict(arguments=args))["structured_content"]
                summary = result["reading_guide"]["cobertura"][1]
                self.assertEqual(summary["outcome"], outcome)
                self.assertEqual(summary["day_states"], {"expired": 1})
                self.assertEqual(result["timeline_sample"], [])
        self.assertEqual(discovery.parse(dict(BASE, bdns_mode="online"))[0]["bdns_mode"], "online")
        with self.assertRaises(ValueError):
            dossier.arguments(dict(args, bdns_mode="auto"))
        with patch("bdns.local.lookup_many", side_effect=TimeoutError()):
            s, rows = bdns_scope.batch([NIF], "2024-06-01", "2024-06-30", 3, time.monotonic()+20)
        self.assertEqual(s["coverage"], "unavailable")
        self.assertFalse(rows)
