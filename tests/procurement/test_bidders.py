from copy import deepcopy
import unittest
from unittest.mock import patch

from test_analytics import BASE, record, row
from procurement import bidders as b, analytics as a

A, B, U = "A12345674", "B12345674", "U12345674"


def example(sid, winner, when):
    r = record(sid, winner, date_=when)
    r["folder_id"] = sid
    r["results"][0]["received_tenders"] = 2
    e = dict(source_id=sid, folder_id=sid, version_sha256=r["version_sha256"],
             dataset=BASE["dataset"], result_index=1, lot_id=None,
             period="2024-06", archive_sha256="a"*64, complete=True,
             bidders=[dict(nif=n, state="admitted", offset=1) for n in (A, U)])
    return r, e


def analyze(records, events):
    rows = [row(r) for r in records]
    packages = [dict(period="2024-06", archive_sha256="a"*64)]
    with patch.object(a, "fetch", return_value=(rows, ["2024-06"], packages)), \
            patch.object(b.ute, "load_events", return_value=(events, "loaded")):
        return a.run(None, "concentration", a.shape("concentration", dict(BASE, include_bidders=True)))["bidder_competition"]


class Competition(unittest.TestCase):
    def test_switch_and_repeated_occurrence(self):
        one, x = example("first", A, "2024-06-01")
        two, y = example("second", U, "2024-06-02")
        result = analyze([two, one, one], [x, x, y])
        m = result["metric"]
        self.assertEqual((m["lots"], m["hhi_10000"], m["wins_by_nif"]), (2, 5000, {A: 1, U: 1}))
        self.assertEqual(m["pairs"][0], dict(pair=[A, U], joint_lots=2, distinct_buyer_folders=2, sample_indices=[0, 1],
                                           winner_changes=1, comparable_transitions=1,
                                           cross_folder=dict(winner_changes=1, comparable_transitions=1)))
        two["results"][0]["award_date"] = "2024-06-01"
        self.assertIsNone(analyze([one, two], [x, y])["metric"]["pairs"][0]["winner_changes"])

    def test_same_folder_number_different_authorities_and_missing_id(self):
        one, x = example("first", A, "2024-06-01")
        two, y = example("second", U, "2024-06-02")
        two["folder_id"] = y["folder_id"] = one["folder_id"]
        two["buyer"]["identifiers"][0]["value"] = "buyer2"
        self.assertEqual(analyze([one, two], [x, y])["metric"]["distinct_buyer_folders"], 2)
        two["buyer"]["identifiers"] = []
        metric = analyze([one, two], [x, y])["metric"]
        self.assertIsNone(metric["distinct_buyer_folders"])
        self.assertIsNone(metric["pairs"][0]["distinct_buyer_folders"])
        self.assertEqual(metric["pairs"][0]["comparable_transitions"], 1)
        self.assertEqual(metric["pairs"][0]["cross_folder"], dict(comparable_transitions=0, winner_changes=None))

    def test_absent_conflict_partial_wrong_version(self):
        r, x = example("first", A, "2024-06-01")
        for events in ([], [dict(x, version_sha256="old")], [dict(x, complete=False)],
                       [dict(x, archive_sha256="other")], [x, dict(x, complete=False)]):
            self.assertIsNone(analyze([r], events)["metric"])
        x["bidders"][0]["state"] = "excluded"
        self.assertIsNone(analyze([r], [x])["metric"])
        r["results"][0]["received_tenders"] = 3
        self.assertIn("missing_or_conflicting_offer_count", analyze([r], [x])["exclusions"])

    def test_lot_boundary(self):
        r, x = example("first", A, "2024-06-01")
        r["lots"] = [dict(r["project"], lot_id=i) for i in ("1", "2")]
        r["results"].append(deepcopy(r["results"][0]))
        for i, result in enumerate(r["results"], 1):
            result["lot_id"] = str(i)
        x["lot_id"] = "1"
        data = analyze([r], [x])
        self.assertEqual(data["metric"]["lots"], 1)
        self.assertEqual(data["exclusions"], {"no_matching_list": 1})
        self.assertIsNone(analyze([r], [dict(x, lot_id="2")])["metric"])

        # Different dates and winners in one folder are still two lots of one procedure.
        second = r["results"][1]
        second["award_date"] = "2024-06-03"
        second["winners"][0]["identifiers"][0]["value"] = U
        y = dict(x, result_index=2, lot_id="2")
        pair = analyze([r], [x, y])["metric"]["pairs"][0]
        self.assertEqual((pair["joint_lots"], pair["distinct_buyer_folders"]), (2, 1))
        self.assertEqual((pair["comparable_transitions"], pair["winner_changes"]), (1, 1))
        self.assertEqual(pair["cross_folder"], dict(comparable_transitions=0, winner_changes=None))
        second["award_date"] = r["results"][0]["award_date"]
        tied = analyze([r], [x, y])["metric"]["pairs"][0]
        self.assertEqual((tied["comparable_transitions"], tied["winner_changes"]), (0, None))
        self.assertEqual(tied["cross_folder"], dict(comparable_transitions=0, winner_changes=None))

    def test_only_valid_distinct_legal_identifiers(self):
        _, x = example("first", A, "2024-06-01")
        x.update(parser_version=b.PARSER_VERSION, description_sha256="f"*64, member="one.atom", ordinal=1,
                 url="https://contrataciondelestado.es/example")
        b.check(x)
        for value in ("12345678Z", A, "A12345670", "Example"):
            x["bidders"][1]["nif"] = value
            with self.assertRaises(ValueError):
                b.check(x)

    def test_compiler_requires_identifiers_inside_correct_result(self):
        from test_ute import fixture
        from procurement.parser import nodes, parse_entry
        _, entry, _, spec = fixture()
        description = nodes(entry, "ext:ContractFolderStatus/cac:TenderResult/cbc:Description")[0]
        description.text = "Presentados NIF " + A + " y NIF " + U
        spec.update(version_sha256=parse_entry(entry)["version_sha256"], complete=True,
                    bidders=[dict(nif=n, state="submitted", quote="NIF "+n) for n in (A, U)])
        anchor = dict(parser_version=b.PARSER_VERSION, member="one.atom", ordinal=1,
                      dataset="placsp_profiles", period="2024-06", archive_sha256="a"*64)
        event = b.compile_review(entry, spec, anchor)
        self.assertEqual(event["bidders"][1]["offset"], description.text.index(U))
        with self.assertRaises(ValueError):
            b.compile_review(entry, dict(spec, lot_id="2"), anchor)
        spec["bidders"][0].update(nif=B, quote="NIF "+B)
        with self.assertRaises(ValueError):
            b.compile_review(entry, spec, anchor)

    def test_duplicate_folder_and_disallowed_winner_scheme(self):
        r, x = example("first", A, "2024-06-01")
        other = dict(r, source_id="other")
        result = analyze([r, other], [x])
        self.assertEqual(result["exclusions"], {"duplicate_folder_lot": 2})
        r["results"][0]["winners"][0]["identifiers"][0]["scheme"] = "VAT"
        self.assertIsNone(analyze([r], [x])["metric"])
