from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import cyl, regional
from audit_reports.main import query

TITLE = "Fiscalización de servicios de prueba, ejercicio 2020"
CV = "BOCYL-D-11032024-8"
URL = "https://example.org/1-" + CV + ".pdf"
HEADER = "Núm. 50 Lunes, 11 de marzo de 2024"
FOOTER = "CV: " + CV


def certificate(year=2021):
    return (f"sesión celebrada el día 2 de junio de {year}, adoptó el Acuerdo 12/2021, por el que se "
            f"aprueba el informe “{TITLE}”")


def bulletin():
    return [f"{HEADER}\nCORRECCIÓN de errores de la Resolución de 1 de marzo de 2024 sobre {TITLE}. "
            f"Boletín Oficial de Castilla y León número 48, de fecha 6 de marzo de 2024, donde dice:\n"
            f"ACUERDA\n1. Texto anterior\n2. Texto sustituido\n{FOOTER}",
            f"{HEADER}\nDebe decir:\nen su sesión del día 1 de marzo de 2024 a la vista del Informe de "
            f"{TITLE}\nACUERDA\n1. Texto corregido\n{FOOTER}"]


def test_replacement_only():
    pages = bulletin()
    result = cyl.resolution(pages, URL, cyl.words(TITLE))
    assert result["points"] == [dict(point=1, page=2)]
    assert result["corrects"]["published"] == "2024-03-06"
    assert result["published"] == "2024-03-11"
    assert result["decided"] == "2024-03-01"
    for old, new in [("Debe decir:", ""), ("ejercicio 2020", "ejercicio 2019"),
                     (CV, "BOCYL-D-11032024-9"), ("1. Texto", "2. Texto")]:
        with pytest.raises(ValueError):
            cyl.resolution([pages[0], pages[1].replace(old, new)], URL, cyl.words(TITLE))


def test_conflict_and_erratum():
    title, item = cyl.certificate(certificate(2022), 2020)
    assert item["date_conflict"] and item["approved"] is None
    assert title == cyl.words(TITLE)
    meta = dict(year=2020, report_published="2021-06-08", report={"sha256": "a"}, erratum={"sha256": "b"})
    correction = certificate().replace("12/2021", "13/2021").replace("el informe", "la corrección al informe")
    pages = dict(report=[certificate(), "IV. RECOMENDACIONES"], erratum=[correction+" Acuerdo 99/2021,"])
    files = {f: f for f in pages}
    with pytest.raises(ValueError):
        cyl.extract("789", meta, files, read=lambda f, *_: pages[f])
    pages["erratum"] = [correction+" Acuerdo 12/2021,"]
    record = cyl.extract("789", meta, files, read=lambda f, *_: pages[f])
    assert record["report_correction"]["agreement"] == "13/2021"
    assert record["resolution_status"] == "not_verified"


def test_reuse_failure_and_recovery(tmp_path, monkeypatch):
    path = tmp_path / "regional"
    monkeypatch.setenv("OCEX_ARCHIVE", str(path))
    meta = dict(year=2020, report_published="2021-06-08", report={"sha256": "a"}, subject="Prueba")
    monkeypatch.setattr(cyl, "catalog", lambda: {"789": meta})
    extract = cyl.extract
    monkeypatch.setattr(cyl, "extract", lambda *a: extract(*a, read=lambda *_: [certificate(), "III. CONCLUSIONES"]))
    args = dict(authority="cyl", number="789")
    with closing(sqlite3.connect(path)) as db:
        assert regional.admit(db, "789", {"report": "sample"}) == "accepted"
        assert regional.admit(db, "789", {}) == "reused"
        with pytest.raises(ValueError):
            regional.admit(db, "789", {}, True)
        assert query(None, args)["results"][0]["check_status"] == "failed"
        regional.admit(db, "789", {"report": "sample"}, True)
        assert query(None, args)["results"][0]["check_status"] == "accepted"
        assert db.execute("SELECT COUNT(*) FROM originals").fetchone()[0] == 0
    assert query(None, dict(args, number="788"))["status"] == "not_in_sample"
    for extra in [dict(term="prueba"), dict(cve="BOE-A-2024-99"), dict(title="test")]:
        with pytest.raises(ValueError):
            query(None, dict(args, **extra))
    with pytest.raises(ValueError):
        cyl.pdf(path, "0"*64, 1)
