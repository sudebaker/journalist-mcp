import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"tools"))
from procurement import query
from procurement.local_contrast import compare

BASE = dict(dataset="placsp_minor", period="2024", role="buyer", scheme="NIF", identifier="P1234567D")
ARGS = dict(BASE, accounts_year="2024", accounts_province="09", accounts_chapter="2")


def row():
    return dict(record_kind="contract", source_id="fixture", version_sha256="b"*64, source_updated_at=None,
                buyer=dict(name="Unidad A", identifiers=[dict(scheme="NIF", value=BASE["identifier"])]),
                results=[dict(award_date="2024-12-17", winners=[{}], lot_id="A")])


class LocalContrast(unittest.TestCase):
    def setUp(self):
        registry = patch("local_accounts.registry_query.query")
        accounts = patch("local_accounts.main.query")
        self.reg, self.acc = registry.start(), accounts.start()
        self.addCleanup(registry.stop)
        self.addCleanup(accounts.stop)
        self.entity = dict(code="09001AA000", cif=BASE["identifier"], name="Municipio A",
                           registered=None, dissolved=None, inventory_index=9)
        self.reg.return_value = dict(status="available", references={"inventory": {"sha256": "a"*64}},
                                     local_matches=1, results=[self.entity])
        self.item = dict(code=self.entity["code"], name="Municipio B", status="reported", id="10",
                         chapters={"2": {"net_payments": "500.01"}})
        self.acc.return_value = dict(status="available", currency="EUR", local_matches=1, results=[self.item])

    def test_exact_scope_and_cursor(self):
        for changes in (dict(role="winner"), dict(scheme="CIF"), dict(identifier="P1234567A"),
                        dict(accounts_year="2023"), dict(include_local_unverified=True),
                        dict(accounts_chapter=2), dict(accounts_province="08")):
            with self.assertRaises(query.RecoverableQueryError):
                query.shape("party", ARGS | changes)
        with self.assertRaises(query.RecoverableQueryError):
            query.shape("party", dict(BASE, accounts_year="2024"))
        conn = MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.description = [(key,) for key in row()]
        cur.fetchall.return_value = [tuple(row().values())]*2
        old = query.query(conn, "party", query.shape("party", BASE))
        self.assertNotIn("local_contrast", old)
        self.reg.assert_not_called()
        page = query.query(conn, "party", query.shape("party", dict(ARGS, limit=1)))
        follow = page["next_arguments"]
        self.assertEqual(query.shape("party", follow)["accounts_chapter"], "2")
        with self.assertRaises(query.RecoverableQueryError):
            query.shape("party", dict(follow, accounts_chapter="3"))
        self.assertEqual(page["local_contrast"]["page_versions"], 1)

    def test_lots_versions_and_labels_are_not_additive(self):
        first = row()
        first["results"].extend([dict(award_date=d, winners=[{}]) for d in ("2023-12-20", None)])
        first["results"].append(dict(winners=[]))
        second = dict(row(), version_sha256="c"*64)
        out = compare(ARGS, [first, second])
        self.assertEqual(out["status"], "linked_context")
        self.assertEqual((out["page_versions"], out["source_ids"]), (2, 1))
        self.assertFalse(out["accounts"]["same_registry_label"])
        self.assertFalse(out["evidence"][0]["same_label"])
        self.assertEqual(out["evidence"][1]["pointer"], "/rows/1/results/0")
        self.assertEqual(out["result_counts"], dict(examined=5, compatible=2, in_year=2,
                         no_winner=1, unknown_date=1, other_year=1, excluded_versions=0))
        self.acc.assert_called_once()
        self.assertEqual(self.acc.call_args.args[1], dict(code=self.entity["code"], chapter="2", year="2024"))

    def test_conflicts_and_homonyms(self):
        bad = row()
        bad["buyer"]["identifiers"].append(dict(scheme="NIF", value="P0000001I"))
        self.assertEqual(compare(ARGS, [bad])["status"], "no_eligible_observation")
        self.reg.assert_not_called()
        self.entity.update(name="Unidad A", cif="P0000001I")
        self.assertEqual(compare(ARGS, [row()])["status"], "identifier_conflict")
        self.entity.update(cif=BASE["identifier"], dissolved="2024-12-17")
        self.assertEqual(compare(ARGS, [row()])["status"], "date_conflict")
        self.reg.return_value.update(local_matches=2)
        self.assertEqual(compare(ARGS, [row()])["status"], "ambiguous_registry")
        self.reg.return_value.update(status="last_good", local_matches=1)
        self.assertEqual(compare(ARGS, [row()])["status"], "unresolved_registry")
        self.acc.assert_not_called()

    def test_missing_is_not_zero(self):
        self.item.update(status="chapter_not_reported", chapters={})
        self.assertEqual(compare(ARGS, [row()])["status"], "linked_without_chapter")
        self.acc.return_value = dict(status="unavailable", results=[])
        out = compare(ARGS, [row()])
        self.assertEqual(out["status"], "registry_only")
        self.assertNotIn("entity", out["accounts"])
