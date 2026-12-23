import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from test_acquisition import DATASETS, entry, feed
from procurement.archive import Limits, download, observations
from procurement.buyers import BuyerIndex, header_map, buyer_row
from procurement.pilot import summarize
from openpyxl import Workbook

class Response(io.BytesIO):
    status = 200
    def __init__(self, content, length=None):
        super().__init__(content)
        self.headers = {"Content-Length": str(len(content) if length is None else length)}

class HardeningTests(unittest.TestCase):
    def test_retry_truncated_response_and_replace(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/"file"
            diag={}
            with patch("procurement.archive.build_opener") as opener, patch("procurement.archive.time.sleep"):
                opener.return_value.open.side_effect=[Response(b"bad",10),Response(b"complete")]
                sha,size=download("https://example.invalid",target,Limits(seconds=60),diag)
            self.assertEqual(target.read_bytes(),b"complete")
            self.assertEqual(size,8)
            self.assertEqual(diag["attempts"],2)
            self.assertEqual(diag["attempt_failures"][0]["kind"],"IncompleteRead")
    def test_no_retry_oversize(self):
        with tempfile.TemporaryDirectory() as d, patch("procurement.archive.build_opener") as opener:
            opener.return_value.open.return_value=Response(b"too-large")
            with self.assertRaisesRegex(ValueError,"byte limit"):
                download("https://example.invalid",Path(d)/"file",Limits(archive=4))
            self.assertEqual(opener.return_value.open.call_count,1)
    def test_tombstones_are_versions_not_contracts(self):
        tomb='<at:deleted-entry xmlns:at="http://purl.org/atompub/tombstones/1.0" ref="fixture:1" when="2025-01-03T00:00:00Z"/>'
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.zip"
            with ZipFile(p,"w") as z:
                z.writestr("a.atom",feed(tomb,entry()))
            records=list(observations(p,DATASETS["placsp_profiles"],"a"*64))
            result=summarize(p,DATASETS["placsp_profiles"],"a"*64,Limits())
        self.assertEqual([x[1] for x in records],[1,2])
        self.assertEqual(records[0][2]["record_kind"],"withdrawal")
        self.assertEqual(records[0][2]["source_id"],records[1][2]["source_id"])
        self.assertEqual(result["counts"]["withdrawal_events"],1)
        self.assertEqual(result["counts"]["parsed_entries"],1)
    def test_catalog_mapping_and_scoped_ids(self):
        headers=["ID Plataforma","Nombre Órgano Contratación","NIF","DIR3","Código Postal","Dependencia Segundo Nivel"]
        data=buyer_row(["123","Organismo A","Q000","A000",9001,"Burgos"],header_map(headers))
        other=buyer_row(["456","Organismo B","Q000","A001",28001,"Madrid"],header_map(headers))
        index=BuyerIndex([{"buyer_catalog":data},{"buyer_catalog":other}])
        self.assertEqual(data["postal"],"09001")
        def ident(s,v):return {"identifiers":[{"scheme":s,"value":v}]}
        self.assertEqual(index.candidates(ident("ID_OC_PLAT","123"),"placsp_profiles"),data)
        self.assertIsNone(index.candidates(ident("ID_OC_PLAT","123"),"placsp_aggregated"))
        self.assertIsNone(index.candidates(ident("NIF","Q000"),"placsp_profiles"))
        self.assertEqual(index.candidates(ident("DIR3","A000"),"placsp_aggregated"),data)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"x.xlsx"
            wb=Workbook()
            wb.active.append(headers)
            wb.active.append(["123","Organismo A","Q000","A000",9001,"Burgos"])
            wb.save(path)
            report=summarize(path,DATASETS["placsp_buyers"],"a"*64,Limits())
        self.assertEqual(report["counts"]["mapped_rows"],1)
        self.assertEqual(report["counts"]["burgos_current_candidates"],1)
    def test_postal_and_parent_signals_not_title(self):
        rec=entry().replace("<cac:BudgetAmount>","<cac:RealizedLocation><cac:Address><cbc:PostalZone>09001</cbc:PostalZone></cac:Address></cac:RealizedLocation><cac:BudgetAmount>",1)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"a.zip"
            with ZipFile(path,"w") as z:
                z.writestr("a.atom",feed(rec))
            report=summarize(path,DATASETS["placsp_profiles"],"a"*64,Limits())
        self.assertEqual(report["geography_signals_observations_overlap"]["execution_postal_candidate"],1)
