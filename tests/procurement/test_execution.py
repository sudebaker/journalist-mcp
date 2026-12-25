import io
from unittest import TestCase
from unittest.mock import patch

from test_acquisition import feed, entry
from procurement import execution, pscp
from procurement.parser import read_atom, NS, parse_entry

START = "2024-01-01T12:00:00Z"
END = "2024-06-30T22:00:00Z"


def doc(award=False):
    lot = dict(publicacioExpedientId=12 if award else 34, dataAdjudicacio=START, importAdjudicacio=100)
    if award:
        lot.update(importAdjudicacioIva=121, empresesAdjudicataries=[{}])
    else:
        lot.update(modificacions=[dict(tipusActuacioExecucio=dict(ca="Modificació"),
                                      tipusModificacio=dict(ca="Objectiva"),
                                      incrementPreu="-1.25", dataModificacio=START)],
                   extincions=[dict(tipusActuacioExecucio=dict(ca="Extinció"),
                                    preuFinal="95.75", dataLiquidacio=END)])
    return dict(organ=dict(organContractacioId=999), idExpedient="test", codiExpedient="E1",
                publicacio=dict(expedientId="test", teLots=False, dadesPublicacioLot=[lot],
                                fase=dict(ca="Adjudicació" if award else "Execució")),
                versio="1", dataPublicacioReal=START if award else END)


def run(d, a, currency="EUR"):
    rows = [dict(codi_organ="999", codi_expedient="E1", numero_lot="0",
                 url_json=pscp.ROOT+"json/34", tipus_actuacio_execucio=k,
                 import_sense_iva=v) for k, v in [("Modificació (Objectiva)", "-1.25"), ("Extinció", "95.75")]]
    return pscp.extract(d, "a"*64, rows, currency, (a, "b"*64) if a else None,
                        [dict(codi_organ="999", codi_expedient="E1",
                              url_json_adjudicacio=dict(url=pscp.ROOT+"json/12"))])


class Execution(TestCase):
    def test_negative_reconciliation_and_date(self):
        lot = run(doc(), doc(True))["lots"][0]
        self.assertEqual(lot["events"][1]["dates"]["dataLiquidacio"], "2024-07-01")
        self.assertEqual(lot["comparison"]["delta"], "-4.25")
        self.assertEqual(lot["comparison"]["difference_vs_single_modification"], "-3.00")
        self.assertEqual(lot["original_award"]["gross"], "121")

    def test_incomparable(self):
        for currency in (None, "EUR"):
            self.assertIsNone(run(doc(), None, currency)["lots"][0]["comparison"]["delta"])
        self.assertIsNone(run(doc(), doc(True), None)["lots"][0]["comparison"]["delta"])
        for field in ("importAdjudicacio", "importAdjudicacioIva"):
            a = doc(True)
            a["publicacio"]["dadesPublicacioLot"][0][field] = 0
            self.assertIsNone(run(doc(), a)["lots"][0]["original_award"])
        for value in (None, 110):
            d = doc()
            d["publicacio"]["dadesPublicacioLot"][0]["extincions"][0]["preuFinal"] = value
            self.assertIsNone(run(d, doc(True))["lots"][0]["comparison"]["delta"])
        a = doc(True)
        a["organ"]["organContractacioId"] = 1
        with self.assertRaises(ValueError):
            run(doc(), a)

    def test_extension_not_award_or_delta(self):
        d = doc()
        l = d["publicacio"]["dadesPublicacioLot"][0]
        l.update(importAdjudicacio=0, modificacions=[], extincions=[],
                 prorrogues=[dict(tipusActuacioExecucio=dict(ca="Pròrroga"), importProrroga=120)])
        row = run(d, doc(True))["lots"][0]
        self.assertEqual(row["events"][0]["dates"], {})
        self.assertIsNone(row["original_award"])
        self.assertIsNone(row["comparison"]["delta"])

    def test_lots_and_ambiguous_final(self):
        d = doc()
        p = d["publicacio"]
        rows = p["dadesPublicacioLot"]
        rows[0]["extincions"] *= 2
        with self.assertRaises(ValueError):
            run(d, doc(True))
        rows[0]["extincions"].pop()
        p["teLots"] = True
        rows[0]["numeroLot"] = 1
        rows.append(dict(rows[0], numeroLot=2))
        self.assertEqual([l["lot_id"] for l in run(d, None)["lots"]], ["1", "2"])
        with self.assertRaises(ValueError):
            run(d, doc(True))
        rows[1]["numeroLot"] = 1
        with self.assertRaises(ValueError):
            run(d, None)

    def test_versions(self):
        row = run(doc(), None)
        alt = dict(row, source=dict(row["source"], sha256="f"*64))
        args = dict(dataset="pscp_execution", source_id="34")
        with patch.object(pscp, "load_events", return_value=([row, row, alt], "loaded")):
            self.assertEqual(pscp.lookup(args)["status"], "select_version")
            self.assertEqual(pscp.lookup(dict(args, execution_sha256="a"*64))["status"], "partial")
            self.assertEqual(pscp.lookup(dict(args, source_id="35"))["status"], "not_in_snapshot")
        with patch.object(pscp, "load_events", return_value=([row, dict(row, lots=[])], "loaded")):
            self.assertEqual(pscp.lookup(args)["status"], "conflicting_reviews")

    def test_codice_reused_id(self):
        fragment = """<cac:ContractModification><cbc:ID>1</cbc:ID>
        <cac:FinalLegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="EUR">20.00</cbc:TaxExclusiveAmount>
        </cac:FinalLegalMonetaryTotal></cac:ContractModification>"""
        xml = feed(entry())
        end = xml.rindex("ContractFolderStatus>")
        idx = xml.rindex("</", 0, end)
        node = read_atom(io.BytesIO((xml[:idx]+fragment*2+xml[idx:]).encode())).find("a:entry", NS)
        expected = parse_entry(node)
        events = execution.compile_entry(node, expected, {})["events"]
        self.assertEqual([x["position"] for x in events], [1, 2])
        self.assertIsNone(events[0]["lot_id"])
        self.assertEqual(events[0]["amounts"][0]["tax"], "excluded")
        with self.assertRaises(ValueError):
            execution.compile_entry(node, dict(expected, version_sha256="bad"), {})
