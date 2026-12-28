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


def test_multi_year_scope_and_page():
    meta = dict(years=[2022, 2023], scope_page=1, scope_anchor="Ejercicios 2022 y 2023",
                approval=["2025-03-01", 2, "Aprobado el 1 de marzo de 2025"],
                sections={3: "4. Conclusiones"}, subject="Tema", sha256="d"*64,
                url="https://example.org/report.pdf")
    pages = [meta["scope_anchor"], meta["approval"][2], "4. Conclusiones"]

    def extract(**changes):
        return ocex.extract("aragon:test", dict(meta, **changes), None, lambda *_: pages)

    result = extract()
    assert result["year"] is None and result["years"] == [2022, 2023]
    assert result["approval_reference"]["page"] == 2 and result["dates"]["published"] is None
    for changes in (dict(years=[2025]), dict(sections={1: "4. Conclusiones"}), dict(scope_page=2)):
        with pytest.raises(ValueError):
            extract(**changes)
    with pytest.raises(ValueError):
        ocex.query(None, dict(authority="aragon", number="1"))


def test_catalan_split_order_and_reference():
    meta = dict(META, lot=None, appeal="N-2025-0012")
    header = "Barcelona, 2 de maig de 2025 Resolució núm.: 70/2025 (recurs N-2025-0012)"
    pages = [header, "ACORDA 1.- Desestimar el recurs especial del",
             "Hospital Ficticio (expedient ABC/1). 2.- Notificar. Aquesta resolució posa fi a la via "
             "administrativa. Recurs contenciós administratiu. " + source.BODIES["tccsp"]]
    result = source.extract("tccsp:70/2025", meta, None, lambda *_: pages)
    assert result["operative_pages"] == [2, 3] and result["lot_scope"] == "unverified"
    assert result["decided"] == "2025-05-02" and result["suspension_lifted"] is None
    with pytest.raises(ValueError):
        main.query(None, dict(tribunal="tccsp", appeal="12/2025"))
    with pytest.raises(ValueError):
        main.query(None, dict(tribunal="tacgal", appeal=meta["appeal"]))
    with pytest.raises(ValueError):
        source.extract("tccsp:70/2025", dict(meta, lot="1"), None, lambda *_: pages)


def test_review_file_does_not_identify_contract():
    meta = dict(META, folder=None)
    pages = [source.BODIES["tacpn"] + " Expediente 42/2025 ACUERDO 70/2025, de 5 de septiembre, "
             "antecedentes sobre el lote 2",
             "ACUERDA: 1º. Estimar parcialmente la reclamación del Hospital Ficticio lote 3. "
             "2º. Notificar. Es firme en la vía administrativa. Recurso contencioso-administrativo. "
             "Pamplona, 5 de septiembre de 2025."]
    r = source.extract("tacpn:70/2025", meta, None, lambda *_: pages)
    assert r["outcome"] == "partially_upheld" and r["appeal_kind"] == "review_file"
    assert r["folder"] is None and r["lot"] == "3"
    for patch in (dict(lot="2"), dict(folder="42/2025")):
        with pytest.raises(ValueError):
            source.extract("tacpn:70/2025", dict(meta, **patch), None, lambda *_: pages)


def test_galician_suspension_is_separate_from_outcome():
    pages = ["Recurso nº 42/2025 Resolución nº 70/2025 " + source.BODIES["tacgal"] +
             " En Santiago de Compostela, a 2 de febreiro de 2025",
             "RESOLVE: 1. Desestimar o recurso Hospital Ficticio (Lote 3), expediente ABC/1, "
             "2. Levantar a suspensión.",
             "É definitiva na vía administrativa. Sala do contencioso-administrativo."]
    r = source.extract("tacgal:70/2025", META, None, lambda *_: pages)
    assert r["outcome"] == "dismissed" and r["suspension_lifted"] is True
    assert r["operative_pages"] == [2] and r["notice_page"] == 3


def test_conflicting_card_and_pdf_dates():
    meta = dict(years=[2023], scope_page=1, scope_anchor="Ejercicio 2023",
                approval=["2025-03-02", 2, "Sesión 02/03/2025"], card_approval="2025-03-04",
                sections={3: "Conclusiones"}, subject="Tema", sha256="d"*64,
                url_kind="official_card", url="https://example.org/card")
    pages = [meta["scope_anchor"], meta["approval"][2], "Conclusiones"]
    result = ocex.scoped_report("balears:test", meta, pages)
    assert result["dates"]["approved"] is None
    assert result["approval_conflict"] == dict(pdf="2025-03-02", official_card="2025-03-04",
                                               status="unresolved")
    assert result["navigation"][0]["url"] == meta["url"]
    with pytest.raises(ValueError):
        ocex.scoped_report("balears:test", meta, [pages[0], "Sesión 04/03/2025", pages[2]])
    meta["signature"] = meta.pop("approval")
    del meta["card_approval"]
    assert ocex.scoped_report("clm:test", meta, pages)["dates"] == dict(
        signed="2025-03-02", approved=None, published=None)


def test_termination_distinct_from_dismissal():
    ref = "Recurso 42/2025 Resolución 70/2025, de 5 de septiembre"
    meta = dict(META, header_reference=ref, decided="2025-09-05", decision_page=2, notice_page=2)
    header = ref + " " + source.BODIES["tarccyl"] + " Hospital Ficticio expediente ABC/1"
    order = ("RESUELVE\nPrimero.- Declarar la terminación del procedimiento, por pérdida del objeto, "
             "lote 3, expediente ABC/1. Segundo.- Notificar. Resolución ejecutiva en sus propios términos. "
             "Recurso contencioso-administrativo.")
    key = "tarccyl:70/2025"
    r = source.spanish_review(key, meta, [header, order])
    assert r["outcome"] == "terminated_loss_of_object" and r["suspension_lifted"] is None
    for changes in (dict(appeal="43/2025"), dict(folder="ABC/11"), dict(lot="2"), dict(notice_page=1)):
        with pytest.raises(ValueError):
            source.spanish_review(key, dict(meta, **changes), [header, order])
    with pytest.raises(ValueError):
        source.spanish_review(key, meta, [header, order.replace("RESUELVE", "ANTECEDENTES")])


@pytest.mark.parametrize("body,field,value,wrong", [
    ("oarc", "resolution", "001/2025", "1/2025"),
    ("oarc", "appeal", "EB 2024/11", "11/2024"),
    ("tacpc", "appeal", "12-2025", "12/2025"),
    ("tacpa", "appeal", "12/2025", "12-2025"),
])
def test_local_formats(body, field, value, wrong):
    assert main.query(None, {"tribunal": body, field: value})["status"] == "unavailable"
    with pytest.raises(ValueError):
        main.query(None, {"tribunal": body, field: wrong})
