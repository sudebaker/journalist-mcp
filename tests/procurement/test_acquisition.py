import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from procurement.catalog import DATASETS
from procurement.parser import NS
from procurement.archive import Limits, observations, archive_local, stage

def entry(identifier="fixture:1", amount="100.10"):
    return f"""<entry xmlns="{NS['a']}" xmlns:cac="{NS['cac']}" xmlns:cbc="{NS['cbc']}" xmlns:ext="{NS['ext']}" xmlns:bext="{NS['bext']}">
      <id>{identifier}</id><title>Fixture</title><updated>2025-01-02T00:00:00Z</updated>
      <ext:ContractFolderStatus><cbc:ContractFolderID>EXP-1</cbc:ContractFolderID>
        <bext:ContractFolderStatusCode>RES</bext:ContractFolderStatusCode>
        <ext:LocatedContractingParty><cac:Party><cac:PartyName><cbc:Name>Buyer</cbc:Name></cac:PartyName>
        <cac:PartyIdentification><cbc:ID schemeName="NIF">Q123</cbc:ID></cac:PartyIdentification></cac:Party></ext:LocatedContractingParty>
        <cac:ProcurementProject><cac:BudgetAmount><cbc:EstimatedOverallContractAmount currencyID="EUR">200</cbc:EstimatedOverallContractAmount></cac:BudgetAmount></cac:ProcurementProject>
        <cac:ProcurementProjectLot><cbc:ID>1</cbc:ID><cac:ProcurementProject><cbc:Name>First lot</cbc:Name></cac:ProcurementProject></cac:ProcurementProjectLot>
        <cac:TenderResult><cbc:ReceivedTenderQuantity>2</cbc:ReceivedTenderQuantity>
          <cac:WinningParty><cac:PartyName><cbc:Name>Winner 1</cbc:Name></cac:PartyName></cac:WinningParty>
          <cac:WinningParty><cac:PartyName><cbc:Name>Winner 2</cbc:Name></cac:PartyName><cac:PartyIdentification><cbc:ID schemeName="NIF">B123</cbc:ID></cac:PartyIdentification></cac:WinningParty>
          <cac:AwardedTenderedProject><cbc:ProcurementProjectLotID>1</cbc:ProcurementProjectLotID><cac:LegalMonetaryTotal><cbc:TaxExclusiveAmount currencyID="EUR">{amount}</cbc:TaxExclusiveAmount></cac:LegalMonetaryTotal></cac:AwardedTenderedProject>
        </cac:TenderResult>
        <cac:TenderResult><cbc:ReceivedTenderQuantity>0</cbc:ReceivedTenderQuantity><cbc:ProcurementProjectLotID>2</cbc:ProcurementProjectLotID></cac:TenderResult>
      </ext:ContractFolderStatus></entry>"""

def feed(*entries):
    return f'<feed xmlns="{NS["a"]}">{"".join(entries)}</feed>'

class ProcurementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dataset = DATASETS["placsp_profiles"]
    def tearDown(self):
        self.temp.cleanup()
    def make_zip(self, members):
        p = self.root / "fixture.zip"
        with ZipFile(p, "w") as z:
            for name, content in members.items():
                z.writestr(name, content)
        return p
    def records(self, members, limits=Limits()):
        return list(observations(self.make_zip(members), self.dataset, "a"*64, limits))
    def test_catalog_correct_channels(self):
        self.assertIn("1044/PlataformasAgregadasSinMenores_202501.zip", DATASETS["placsp_aggregated"].package("2025-01"))
        self.assertIn("1143/contratosMenoresPerfilesContratantes_202501.zip", DATASETS["placsp_minor"].package("2025-01"))
        self.assertIn("643/", self.dataset.feed)
        self.assertTrue(DATASETS["placsp_buyers"].package("snapshot").endswith("OrganosContratacion.xlsx"))
        for period in ("2011", "2025-13", "../secret", "2025-1"):
            with self.assertRaises(ValueError):
                self.dataset.package(period)
    def test_role_lots_and_amounts(self):
        _, _, rec = self.records({"a.atom":feed(entry())})[0]
        self.assertEqual(rec["buyer"]["identifiers"][0]["value"], "Q123")
        self.assertEqual(rec["lots"][0]["lot_id"], "1")
        self.assertEqual(len(rec["results"][0]["winners"]), 2)
        self.assertEqual(rec["results"][0]["winners"][0]["identifiers"], [])
        a = rec["results"][0]["awarded_projects"][0]
        self.assertEqual(a["lot_id"], "1")
        self.assertEqual(a["amounts"], [{"kind":"award","value":"100.10","currency":"EUR","tax":"excluded"}])
        self.assertEqual(rec["results"][1]["received_tenders"], 0)
    def test_occurrences_and_versions(self):
        rows = self.records({"a.atom":feed(entry(), entry()), "b.atom":feed(entry(amount="110.00"))})
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0][2]["version_sha256"], rows[1][2]["version_sha256"])
        self.assertNotEqual(rows[0][2]["version_sha256"], rows[2][2]["version_sha256"])
    def test_malformed_and_unsafe_packages(self):
        for members in ({"../a.atom":feed(entry())}, {"a.atom":"<broken"}, {"a.txt":"not atom"},
                        {"a.atom":'<!DOCTYPE feed [<!ENTITY x "x">]>' + feed(entry())},
                        {"a.atom": "<notatom/>"}):
            with self.subTest(members=list(members)):
                with self.assertRaises(Exception):
                    self.records(members)
    def test_expansion_limit(self):
        with self.assertRaisesRegex(ValueError, "expansion"):
            self.records({"a.atom": feed(entry())}, Limits(member=8))
    def test_empty_feed_not_coverage(self):
        p = self.make_zip({"a.atom":feed()})
        result = self.cli("inspect","placsp_profiles","2025-01","--file",str(p))
        self.assertEqual(result["rows_seen"], 0)
        self.assertEqual(result["coverage_status"], "unknown")
        self.assertEqual(result["acquisition_mode"], "local_unverified")
    def test_archive_immutable_reuse(self):
        p = self.make_zip({"a.atom":feed(entry())})
        with stage(self.dataset,"2025-01",p) as (staged, sha, size, _):
            dest=self.root/"archive"
            first=archive_local(staged,sha,size,dest)
            self.assertEqual(first,archive_local(staged,sha,size,dest))
            (dest/sha).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError,"match hash"):
                archive_local(staged,sha,size,dest)
    def test_plan_and_inspect(self):
        plan = self.cli("plan","placsp_minor","2025-01")
        self.assertEqual(plan["status"],"planned_only")
        p = self.make_zip({"a.atom":feed(entry())})
        result = self.cli("inspect","placsp_profiles","2025-01","--file",str(p))
        self.assertEqual(result["rows_seen"],1)
        self.assertEqual(result["coverage_status"],"unknown")
    def test_xlsx_snapshot_unmapped(self):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(["Organismo","Identificador"])
        wb.active.append(["Fixture","ABC"])
        p = self.root/"buyers.xlsx"
        wb.save(p)
        with stage(DATASETS["placsp_buyers"],"snapshot",p) as (staged,sha,size,url):
            rows=list(observations(staged,DATASETS["placsp_buyers"],sha))
            self.assertEqual(rows[1][2]["catalog_values"],["Fixture","ABC"])
            self.assertIn("catalog_mapping_unverified",rows[1][2]["warnings"])
    def cli(self,*args):
        env={**os.environ,"PYTHONPATH":str(ROOT/"tools")}
        p=subprocess.run([sys.executable,"-m","procurement",*args],env=env,capture_output=True,text=True,check=True)
        return json.loads(p.stdout)

if __name__ == "__main__":
    unittest.main()
