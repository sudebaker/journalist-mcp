from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import ocex, reviewed
from audit_reports.regional import admit_review
from common.release_archive import initialize
from procurement_appeals import main, source


KEY = "tarc_an:70/2025"
META = dict(buyer="Hospital Ficticio", appeal="42/2025", folder="ABC/1", lot="3", sha256="a"*64)
HEADER = ("Recurso 42/2025 Resolución 70/2025 " + source.BODIES["tarc_an"] +
          " Sevilla, 5 de septiembre de 2025 VISTO el escrito que solicita estimar el recurso")
ORDER = ("ACUERDA\nPRIMERO. Desestimar el recurso especial (Expediente ABC/1) respecto del lote 3, "
         "convocado por el Hospital Ficticio. Inadmitir la pretensión subsidiaria. "
         "SEGUNDO. Levantar la suspensión. Esta resolución es definitiva en vía administrativa "
         "y cabe interponer recurso contencioso-administrativo.")


def decision(header=HEADER, order=ORDER):
    return source.extract(KEY, META, None, reader=lambda *_: [header, order])


def test_decision_scope():
    r = decision()
    assert r["outcome"] == "dismissed" and r["subsidiary_outcome"] == "inadmissible"
    assert r["decision_page"] == 2 and r["suspension_lifted"]
    assert r["judicial_history"] == "unverified" and r["decided"] == "2025-09-05"
    for old, new in [("lote 3", "lote 30"), ("ABC/1", "ABC/11"), ("ACUERDA", "ACUERDA ACUERDA")]:
        with pytest.raises(ValueError):
            decision(order=ORDER.replace(old, new))
    with pytest.raises(ValueError):
        decision(header=HEADER.replace("42/2025", "70/2025"))


def test_last_accepted_and_coverage(tmp_path, monkeypatch):
    monkeypatch.setattr(reviewed, "catalog", lambda _: {KEY: META})
    path = tmp_path / "decisions.db"
    args = dict(tribunal="tarc_an", folder="ABC/1", lot="3")

    def read(**changes):
        return main.query(path, {**args, **changes})

    assert read()["status"] == "unavailable"
    with closing(sqlite3.connect(path)) as db:
        initialize(db)
        assert read()["status"] == "not_loaded"

        def load(fn, refresh=False):
            return admit_review(db, KEY, META, source.VERSION, fn, refresh)

        def bad():
            return decision(order="")

        with pytest.raises(ValueError):
            load(bad)
        assert read()["status"] == "acquisition_failed"
        assert load(decision) == "accepted"
        assert load(bad) == "reused"
        with pytest.raises(ValueError):
            load(bad, True)
        r = read()
        assert r["status"] == "partial" and r["results"][0]["check_status"] == "failed"
        assert read(lot="4")["status"] == read(tribunal="tacrc")["status"] == "not_in_sample"
        assert read(offset=2)["status"] == "empty_page"
        with pytest.raises(ValueError):
            read(appeal="42/2025")
        assert load(decision, True) == "accepted"
        assert read()["results"][0]["check_status"] == "accepted"
        with db:
            db.execute("UPDATE editions SET payload='{}'")
        assert read()["status"] == "integrity_error"


def test_report_year_is_not_approval():
    pages = ["Cámara de Cuentas de Madrid ejercicio 2023",
             "Aprobado por Acuerdo del Consejo de la Cámara de Cuentas de 25 de septiembre de 2025",
             "IV. CONCLUSIONES"]
    meta = dict(year=2023, url="https://example.org/a.pdf", sha256="b"*64)
    r = ocex.extract("madrid:12", meta, None, reader=lambda *_: pages)
    assert r["dates"] == dict(approved="2025-09-25", signed=None, published=None)
    assert r["number_type"] == "news_card" and r["navigation"][0]["page"] == 3
    with pytest.raises(ValueError):
        ocex.extract("madrid:12", dict(meta, year=2025), None, reader=lambda *_: pages)
