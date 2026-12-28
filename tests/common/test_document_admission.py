from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import admission, discover
from common.release_archive import digest
from procurement_appeals import bibliography as bib, main
from procurement_appeals.source import BODIES

URL = ("https://www.gobiernodecanarias.org/cmsgob1/export/sites/hacienda/contratacion/tacp/"
       "TACP_2024/RES-991-2024-REMC-888-2023.pdf")
FRONT = BODIES["tacpc"] + " REMC 888-2023 Resolución 991/2024 de 29 de febrero"
PDF = b"%PDF-1.6\nsynthetic\n%%EOF"


def prepared(root):
    with closing(sqlite3.connect(":memory:")) as queue:
        page = f'<html><a href="{URL}">documento</a></html>'.encode()
        row = discover.discover(queue, "tacpc", lambda *_: (page, None), 1)["sample"][0]
        discover.stage(queue, "tacpc", row["candidate"], root, lambda *_: (PDF, None))
        return admission.candidates(queue, "tacpc", 0, 1)[0]


def test_admission_and_readback(tmp_path, monkeypatch):
    row = prepared(tmp_path)
    path = tmp_path / "decisions"
    monkeypatch.setattr(admission.cyl, "pdf", lambda *_: [FRONT + " Texto ajeno"])
    assert admission.process("tacpc", row, tmp_path)["status"] == "eligible"
    with closing(sqlite3.connect(path)) as db:
        assert admission.process("tacpc", row, tmp_path, db)["status"] == "accepted"
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: pytest.fail("second extraction"))
        assert admission.process("tacpc", row, tmp_path, db)["status"] == "reused"
        assert db.execute("SELECT count(*) FROM editions").fetchone()[0] == 1
        data = main.query(path, dict(tribunal="tacpc", resolution="991/2024"))
        assert data["status"] == "partial" and data["parser"] == bib.VERSION
        hit = data["results"][0]
        assert hit["outcome"] is None and hit["citation"] == URL + "#page=1"
        assert hit["decided"] == "2024-02-29" and "Texto ajeno" not in str(hit)
        for filters in [dict(appeal="888-2023"), dict(resolution="991/2024", lot="1")]:
            assert not main.query(path, dict(tribunal="tacpc", **filters))["results"]
        with pytest.raises(ValueError, match="edition_conflict"):
            admission.admit_header(db, dict(hit, sha256="d"*64))
        (tmp_path / (digest(PDF) + ".pdf")).write_bytes(b"corrupt")
        with pytest.raises(ValueError):
            admission.process("tacpc", row, tmp_path, db)
        db.execute("UPDATE editions SET payload='{}'")
        db.commit()
        assert main.query(path, dict(tribunal="tacpc", resolution="991/2024"))["status"] == "integrity_error"


@pytest.mark.parametrize("page", [FRONT + " Resolución 991/2024", FRONT.replace("991", "992"),
                                  FRONT.replace("888", "887"), FRONT.replace("29", "31"),
                                  FRONT.replace(BODIES["tacpc"], "Otra administración"), ""])
def test_conflicting_headers(page):
    with pytest.raises(ValueError):
        bib.identify("tacpc", URL, page)


def test_snapshot_wrong_index_and_reserved(tmp_path, monkeypatch):
    row = prepared(tmp_path)
    with pytest.raises(ValueError, match="portal_required"):
        admission.process("tacpc", (*row[:3], "local_snapshot", *row[4:]), tmp_path)
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE unrelated(a)")
        with pytest.raises(ValueError, match="wrong_index"):
            admission.process("tacpc", row, tmp_path, db)
    monkeypatch.setattr(admission.cyl, "pdf", lambda *_: [FRONT])
    monkeypatch.setattr(admission.reviewed, "catalog", lambda _: {"tacpc:991/2024": {}})
    with pytest.raises(ValueError, match="reserved"):
        admission.process("tacpc", row, tmp_path)


def test_tcu_reuses_original_and_detects_conflict(tmp_path):
    from tests.common.test_audit_reports import ingest, fixture
    with closing(sqlite3.connect(":memory:")) as db:
        bodies = fixture()
        ingest(db, bodies)
        url = "https://www.tcu.es/export/sites/portal/repositorio2/INFORME/2021/I789.pdf"
        assert admission.tcu(db, tmp_path, url, digest(bodies["report"]), None)["status"] == "reused"
        with pytest.raises(ValueError, match="edition_conflict"):
            admission.tcu(db, tmp_path, url, "0"*64, None)
        assert db.execute("SELECT count(*) FROM editions").fetchone()[0] == 1


def test_oarc_number_and_independent_appeal_year():
    url = ("https://www.contratacion.euskadi.eus/webkpe00-kpeoarc/es/contenidos/"
           "resolucion_oarc/9_2024/es_def/adjuntos/Resolucion9_2024.pdf")
    page = "EB 2023/11 Resolución 009/2024, de 8 de enero " + BODIES["oarc"]
    result = bib.identify("oarc", url, page)
    assert result["resolution"] == "009/2024" and result["appeal"] == "EB 2023/11"
    with pytest.raises(ValueError):
        bib.identify("oarc", url.replace("Resolucion9", "Resolucion10"), page)


def test_cjex_requires_consistent_date():
    url = "https://www.juntaex.es/documents/77055/33562668/R098-2024.pdf/example"
    page = "Resolución n.º 98/2024, de 6 de febrero. En Mérida a 6 de febrero de 2024 " + BODIES["cjex"]
    assert bib.identify("cjex", url, page)["decided"] == "2024-02-06"
    with pytest.raises(ValueError):
        bib.identify("cjex", url, page.replace("de 2024", "de 2023"))
