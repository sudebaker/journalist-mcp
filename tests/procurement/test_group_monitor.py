"""Simulated BOE daily ledgers, with no network or private database."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_company_groups import groups, xml, notice, CVE, PARENT, FIRST, SECOND
import maintenance
from procurement import group_monitor as monitor

DAY = "2025-01-07"
CAL = b"/borme/dias/2025/01/07/ /borme/dias/2025/01/08/"


def summary(ids, day=DAY, number=4, nested=False):
    items = [dict(identificador=c, url_xml=monitor.BOE+"/diario_borme/xml.php?id="+c,
                  url_pdf=dict(texto=f"{monitor.BOE}/borme/dias/{day.replace('-', '/')}/pdfs/{c}.pdf"))
             for c in ids]
    part = dict(codigo="003", nombre=monitor.SECTION)
    if nested:
        part["texto"] = dict(item=items[0])
    else:
        part["item"] = items
    issue = dict(numero=number, sumario_diario=dict(identificador=f"BORME-S-2025-{number}"),
                 seccion=dict(codigo="C", apartado=part))
    meta = dict(publicacion="BORME", fecha_publicacion=day.replace("-", ""))
    return json.dumps(dict(status=dict(code=200), data=dict(sumario=dict(metadatos=meta, diario=[issue])))).encode()


def doc(cve=CVE):
    return xml().replace(CVE.encode(), cve.encode()).replace(b"<titulo>", b"<diario_numero>4</diario_numero><titulo>")


class Monitor(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.job = dict(source="borme_groups", archive=str(self.root), nifs=["B12345674"], watch=[],
                        start=DAY, end=DAY, max_age_hours=24, min_free_mib=1)
        self.now = datetime(2025, 2, 1, tzinfo=timezone.utc)
        self.state = {}
        self.enterContext(patch.object(monitor.time, "sleep"))

    def step(self, replies, apply=True):
        maintenance.validate(self.job)
        with patch.object(monitor, "download", side_effect=replies) as get:
            self.state, result = maintenance.evaluate(self.job, self.state, apply, self.now)
        self.assertEqual(get.call_count, len(replies))
        return result

    def test_exact_identity_proposal_to_dossier(self):
        self.assertFalse(self.step([], False)["details"]["inventoried"])
        out = self.step([CAL, summary([CVE], nested=True), doc()])
        self.assertEqual(out["events"][-1]["event"], "ownership_candidate")
        pin = out["details"]["proposal_sha256"]
        proposals = json.loads(monitor.load(self.root, pin, ".review.json"))
        catalog = groups.build(self.root, proposals)
        raw = json.dumps(catalog).encode()
        path = self.root / "catalog"
        path.write_bytes(raw)
        with patch.dict("os.environ", GROUP_REVIEW_FILE=str(path), GROUP_REVIEW_SHA256=groups.digest(raw)):
            match = groups.lookup("B12345674")
            self.assertEqual(match["notices"][0]["counterparty_nifs"], ["A12345674"])
            self.assertEqual(match["current_status"], "unverified")
        self.assertEqual(self.step([])["events"], [])
        (self.root / (groups.digest(doc())+".xml")).write_bytes(b"broken")
        self.assertIn("unavailable", self.step([])["alerts"])

    def test_resume_and_reject_incomplete_refresh(self):
        ids = [f"BORME-C-2025-{i}" for i in range(1, 6)]
        self.assertEqual(self.step([CAL, summary(ids), *map(doc, ids[:4])])["details"]["staged"], 4)
        self.assertEqual(self.step([CAL, summary(ids), doc(ids[-1])])["details"]["documents"], 5)
        previous = self.state["ledger"]
        self.now += timedelta(days=2)
        bad = [CAL, summary(ids[1:])]
        first = self.step(bad)
        self.assertIn("incomplete_revision", first["alerts"])
        self.assertEqual(self.step(bad)["events"], [])
        self.assertEqual(previous, self.state["ledger"])
        self.assertNotEqual(first["details"]["verified_at_by_day"][DAY], first["checked_at"])
        self.step([CAL, summary(ids), *map(doc, ids[:4])])
        out = self.step([CAL, summary(ids), doc(ids[-1])])
        self.assertEqual(out["alerts"], {})
        self.assertIn(dict(code="incomplete_revision", event="resolved"), out["events"])

    def test_failure_change_and_no_false_matches(self):
        self.job["nifs"] = ["A23456783"]
        self.assertEqual(self.step([CAL, summary([CVE]), OSError()])["details"]["documents"], 0)
        out = self.step([CAL, summary([CVE]), doc()])
        self.assertEqual(out["details"]["classification"], {"outside_watch": 1})
        self.assertNotIn("proposal_sha256", out["details"])
        self.now += timedelta(days=2)
        new = doc().replace(b"</texto>", b"<p>Otro texto.</p></texto>")
        out = self.step([CAL, summary([CVE]), new])
        self.assertEqual(out["events"][0]["previous_sha256"], groups.digest(doc()))
        self.assertEqual(monitor.load(self.root, groups.digest(doc()), ".xml"), doc())

    def test_later_notice_replaces_document_only(self):
        self.job["end"] = "2025-01-08"
        self.step([CAL, summary([CVE]), doc()])
        new = "BORME-C-2025-345"
        title = f"{PARENT} (SOCIEDAD ABSORBENTE) {SECOND}, {FIRST} (SOCIEDADES ABSORBIDAS)"
        line = ("Esta publicación deja sin efecto los anuncios de fusión por absorción de estas sociedades "
                "publicados en el BORME número 4 de fecha 7 de enero de 2025.")
        out = self.step([CAL, summary([new], self.job["end"], 5), notice(new, title, [line], "20250108", 5)])
        self.assertEqual(out["events"][-1]["event"], "replacement_candidate")
        reviews = json.loads(monitor.load(self.root, out["details"]["proposal_sha256"], ".review.json"))
        catalog = groups.build(self.root, reviews)
        self.assertEqual(catalog["notices"], [])
        self.assertEqual(catalog["superseded"][0]["replacement"]["cve"], new)

    def test_calendar_and_bad_link(self):
        broken = summary([CVE]).replace(b"www.boe.es", b"untrusted.invalid")
        self.assertIn("incomplete_revision", self.step([CAL, broken])["alerts"])
        gone = b'/borme/dias/2025/01/ <td class="diaNOP" title="sin diario">7</td>'
        self.assertEqual(self.step([gone])["details"]["day_status"], {"no_issue": 1})

    def test_partial_summary_change_does_not_splice_versions(self):
        ids = [f"BORME-C-2025-{i}" for i in range(1, 6)]
        self.step([CAL, summary(ids), *map(doc, ids[:4])])
        out = self.step([CAL, summary(ids[1:])])
        self.assertIn("incomplete_revision", out["alerts"])
        self.assertEqual(out["details"]["inventoried"], 0)
        self.assertFalse(out["events"] == [])
        self.assertEqual(self.step([CAL, summary(ids[1:])])["events"], [])
        out = self.step([CAL, summary(ids), doc(ids[-1])])
        self.assertEqual(out["details"]["documents"], 5)

    def test_no_id_never_becomes_a_link(self):
        raw = doc().replace(b"B-12345674", b"---").replace(b"A-12345674", b"---").replace(b"B-23456783", b"---")
        out = self.step([CAL, summary([CVE]), raw])
        self.assertEqual(out["details"]["classification"], {"no_supported_identifier": 1})
        self.assertEqual(out["details"]["proposal_count"], 0)
        self.assertEqual(out["events"], [])

    def test_no_section_is_not_an_outage(self):
        response = json.loads(summary([CVE]))
        response["data"]["sumario"]["diario"][0]["seccion"] = {"codigo": "A"}
        out = self.step([CAL, json.dumps(response).encode()])
        self.assertEqual(out["details"]["day_status"], {"no_notices": 1})
        self.assertEqual(out["alerts"], {})
