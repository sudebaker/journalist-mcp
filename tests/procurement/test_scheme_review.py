import json
import os
import unittest
from unittest.mock import patch

from test_analytics import BASE, record, row
from procurement.analytics import canonical_sha256, run, shape
from procurement_company_dossier import main as adapter

NUMBER = "B12345674"


def published(sid, *ids):
    data = record(sid)
    data["results"][0]["winners"] = [dict(name="FICTICIA SL", identifiers=[
        dict(scheme=k, value=v) for k, v in ids])]
    return row(data)


def profile(primary, other, scheme="CIF", number=NUMBER, imported=None):
    months = BASE["periods"] if imported is None else imported
    q = shape("supplier_profile", dict(BASE, supplier_scheme=scheme, supplier_identifier=number, limit=1))
    responses = [(primary, months, ["manifest"]),
                 other if isinstance(other, Exception) else (other, months, ["manifest"])]
    with patch("procurement.analytics.fetch", side_effect=responses) as fetch:
        result = run(None, "supplier_profile", q)
        if "scheme_review" not in result:
            assert fetch.call_count == 1
    return result


class SchemeReview(unittest.TestCase):
    def test_both_directions_are_separate_and_replayable(self):
        for exact, alt in [("NIF", "CIF"), ("CIF", "NIF")]:
            rows = [published(x, (alt, NUMBER)) for x in ("a", "b")]
            data = profile([], rows + rows, exact)
            review = data["scheme_review"]
            self.assertEqual(data["eligible_award_observations"], 0)
            self.assertEqual(data["metric"]["observations"], [])
            self.assertEqual(review["candidate_count"], 2)
            self.assertTrue(review["truncated"])
            self.assertEqual(review["sample"][0]["version_sha256"], rows[1][1])
            self.assertEqual(review["strict_replay"]["arguments"], dict(
                BASE, supplier_scheme=alt, supplier_identifier=NUMBER, limit=1))
            ref = data.pop("analysis_reference")
            self.assertEqual(ref["replay"]["arguments"]["supplier_scheme"], exact)
            self.assertEqual(ref["result_sha256"], canonical_sha256(data))

    def test_conflicting_values_foreign_schemes_and_dual_label(self):
        nif, cif = ("NIF", NUMBER), ("CIF", NUMBER)
        dual = published("dual", nif, cif)
        clash = published("conflict", nif, ("CIF", "A12345674"))
        rows = [dual, clash, published("vat", nif, ("VAT", NUMBER)),
                published("other", ("NIF", "A12345674")), published("foreign", ("FR", NUMBER))]
        data = profile([dual], rows)
        self.assertEqual(data["eligible_award_observations"], 1)
        self.assertEqual(data["scheme_review"]["status"], "conflict")
        self.assertEqual(data["scheme_review"]["candidate_count"], 0)
        self.assertEqual(profile([clash], [], "NIF")["eligible_award_observations"], 0)
        self.assertEqual(profile([dual], [dual])["scheme_review"]["status"], "none_eligible")

    def test_no_expansion_or_substitution(self):
        for scheme, number in [("VAT", NUMBER), ("NIF", "B12345675"), ("CIF", "B00000000"),
                               ("CIF", "ES"+NUMBER), ("CIF", "12345678Z"), ("NIF", "B１２３４５６７４")]:
            self.assertNotIn("scheme_review", profile([], [], scheme, number))
        self.assertIsNone(profile([], [], imported=[])["eligible_award_observations"])
        data = profile([published("exact", ("CIF", NUMBER))], TimeoutError())
        self.assertEqual(data["scheme_review"]["status"], "unavailable")
        self.assertIsNone(data["scheme_review"]["candidate_count"])
        self.assertEqual(data["eligible_award_observations"], 1)

    def test_text_cannot_promote_a_candidate_to_the_timeline(self):
        args = {k: v for k, v in BASE.items() if k != "dataset"}
        args.update(identifier=NUMBER, scheme="CIF", name="FICTICIA SL", datasets=[BASE["dataset"]])
        for alt in ([published("candidate", ("NIF", NUMBER))], TimeoutError()):
            replies = [(profile([], alt), None), ({"results": []}, None)]
            with patch.dict(os.environ, PROCUREMENT_READ_DATABASE_URL="fixture"), \
                    patch.object(adapter.company, "call_tool", side_effect=replies):
                reply = adapter.respond({"arguments": args})
            data = json.loads(reply["content"][0]["text"])
            self.assertEqual(data, reply["structured_content"])
            summary = data["reading_guide"]["cobertura"][0]
            self.assertEqual((summary["status"], summary["outcome"]), ("partial", "needs_review"))
            self.assertEqual(data["timeline_sample"], [])
            self.assertEqual(data["documented_relations"]["items"], [])
