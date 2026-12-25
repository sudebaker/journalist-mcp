import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from procurement import local_register as register
from procurement.query import RecoverableQueryError

URL = "https://test.example.org/registro.pdf"
HEADER = 'Desde el 1 de enero de 2025 hasta el día 31 de marzo de 2025, entidad con CIF P0000000A, '
CARD = ('Entidad: P0000000A - Administración Objeto del contrato: Señalización Duración: 1 mes '
        'Importe con IVA: 1.200,10 € Adjudicatario: B12345674 - Ficticia SL '
        'Fecha Adjudicación: 2 de febrero de 2025 Importe adjudicado trimestre: 2.400,20 € ')
ARGS = dict(dataset="local_minor", source_id="B12345674")


def parse(body=CARD, selection=("1:1",)):
    return register.parse([HEADER+body], URL, "a"*64, "5.9.0", selection)


def party(value):
    return dict(identifiers=[dict(scheme="NIF", value=value)])


@patch.dict(register.ISSUERS, {"test.example.org": "P0000000A"})
class TestRegister(unittest.TestCase):
    def test_subtotal_repeats_equal_values_are_distinct_evidence(self):
        rows = parse(CARD+CARD.replace("2 de febrero", "3 de febrero"), ["1:2", "1:1"])
        self.assertEqual([r["gross_eur"] for r in rows], ["1200.10"]*2)
        self.assertEqual([r["quarter_context_eur"] for r in rows], ["2400.20"]*2)
        self.assertNotIn("Ficticia", json.dumps(rows))
        with self.assertRaises(ValueError):
            parse(CARD, ["1:1", "1:1"])

    def test_fail_closed(self):
        for old, new in [("B12345674", "12345678Z"), ("B12345674", "B12345678"),
                         ("febrero", "abril"), ("con IVA", "sin IVA"),
                         ("P0000000A", "P1111111B"), ("Duración:", "Duración: Duración:")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                parse(CARD.replace(old, new))
        with self.assertRaises(ValueError):
            register.issuer(URL.replace("org/", "org.invalid/"))
        with self.assertRaises(RecoverableQueryError):
            register.lookup(dict(ARGS, period="2025-02"))

    def test_unverified_even_if_equal_and_never_compare_payable(self):
        row = parse()[0]
        record = dict(buyer=party(row["buyer_id"]))
        result = dict(winners=[party(row["winner_id"])], award_date=row["award_date"])
        amount = dict(kind="award", tax="included", currency="EUR", value="1200.1")
        project = dict(amounts=[amount])
        def check():
            return register.contrast(row, record, result, project)
        self.assertEqual(check()["link"], "unverified")
        self.assertEqual(check()["gross_eur"], "equal")
        result["winners"] = [party("A12345674")]
        self.assertEqual(check()["winner"], "different")
        result["winners"].append(party(row["winner_id"]))
        self.assertEqual(check()["winner"], "ambiguous")
        project["amounts"].append(dict(amount, value="11"))
        self.assertEqual(check()["gross_eur"], "ambiguous")
        project["amounts"] = [dict(amount, kind="award_reported_payable", tax="unknown"),
                              dict(amount, tax="excluded"), dict(amount, currency="USD")]
        self.assertEqual(check()["gross_eur"], "unknown")

    def test_review_limits_and_corruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"review"
            rows = parse(CARD+CARD, ["1:1", "1:2"])
            for data, state in [(rows,"loaded"), (rows*2,"unavailable"),
                                ([dict(rows[0], private_text="x")],"unavailable")]:
                path.write_text(json.dumps(data))
                path.chmod(0o600)
                with patch.dict(os.environ, REGISTER_REVIEW_FILE=str(path),
                                REGISTER_REVIEW_SHA256=register.digest(path.read_bytes())):
                    page = register.lookup(dict(ARGS, limit=1))
                    self.assertEqual(page["register_scope"], state)
                    if state == "loaded":
                        self.assertEqual(page["next_offset"], 1)
                        self.assertEqual(page["selected_cards"], 2)
                    path.write_text("[]")
                    self.assertIsNone(register.lookup(ARGS)["selected_cards"])
