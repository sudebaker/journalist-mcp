import tempfile
from pathlib import Path
import unittest
from zipfile import ZipFile
from test_acquisition import DATASETS, entry, feed
from procurement.archive import Limits
from procurement.pilot import summarize

class PilotTests(unittest.TestCase):
    def test_geography_and_exact_dedup_without_title_inference(self):
        target = entry().replace("<cac:BudgetAmount>", "<cac:RealizedLocation><cac:Address><cbc:CountrySubentityCode>ES412</cbc:CountrySubentityCode></cac:Address></cac:RealizedLocation><cac:BudgetAmount>", 1)
        unrelated = entry(identifier="fixture:2").replace("<title>Fixture</title>", "<title>Burgos</title>")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "data.zip"
            with ZipFile(path, "w") as z:
                z.writestr("a.atom", feed(target, target, unrelated))
            data = summarize(path, DATASETS["placsp_profiles"], "a"*64, Limits())
        self.assertEqual(data["counts"]["source_entries"], 3)
        self.assertEqual(data["counts"]["burgos_candidate_observations"], 2)
        self.assertEqual(data["candidate_distinct_versions"], 1)
        self.assertEqual(data["counts"]["raw_execution_nuts_missing_normalized"], 0)
        self.assertEqual(data["quality_per_distinct_candidate_version"]["award_amount_present"], 1)
