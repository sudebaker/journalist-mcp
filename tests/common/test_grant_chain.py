import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import grant_chain as chain
from common.bdns_contrast import admit as snapshot
from common.release_archive import digest

AGENCY = "Ayuntamiento de Ejemplo"
BASE = "Firmado. Convenio Ayuntamiento de Ejemplo y Asociación Simulada para actividades 2022 NIF: P0200000A"
ACT = ("Expediente 45/23 Acuerdo JGL 01-04-2023 01/04/2023 NIF: P0200000A "
       "Aprobar la prórroga del convenio entre la entidad y Asociación Simulada para actividades "
       "del año 2023, con una aportación municipal de 1.250 €")
HEADER = "Código Importe concedido (€) Personas Organizaciones"
ROW = "123456  Actividades   1.250,00   0    1"
REPORT = [f"Concedidas en 2023 Ayuntamiento de Ejemplo\n{HEADER}\nBDNS\n{ROW}",
          f"Subvenciones examinadas\n{HEADER}\nBDNS\n{ROW}\nConvenios prorrogados en 2023, otorgándose ayudas"]
REVIEW = dict(institution="Asociación Simulada", agreement_year=2022, decision_date="2023-04-01", folder="45/23")
ROWS = [(1, 3, 4), (2, 3, 4)]


def test_individual():
    item = chain.reconcile(REVIEW, [BASE], [ACT], REPORT, ROWS, AGENCY, "123456")
    assert item["approved_eur"] == "1250.00"
    assert item["codConcesion"] is None and len(item["audit_rows"]) == 2


@pytest.mark.parametrize("old,new", [
    ("Aprobar", "No aprobar"), ("examinadas", "no examinadas"), ("(€)", "(USD)"),
    ("2022", "2021"), ("Firmado", "Borrador"), ("Asociación Simulada para", "Asociación Simulada II para"),
    ("45/23", "45/230"), ("JGL 01", "JGL 02"), ("año 2023", "año 2022"), ("1.250 €", "1.200 €"),
    ("Concedidas en 2023", "Concedidas en 2022"), ("123456", "123457"),
    ("0    1", "1    0"), ("0    1", "0    2"), ("examinadas", "listadas"),
    ("otorgándose", "sin otorgar"), ("1.250,00", "1.260,00"),
])
def test_unproven(old, new):
    with pytest.raises(ValueError):
        chain.reconcile(REVIEW, [BASE.replace(old, new)], [ACT.replace(old, new)],
                        [p.replace(old, new) for p in REPORT], ROWS, AGENCY, "123456")


def test_review_integrity(tmp_path, monkeypatch):
    from audit_reports import main
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    body = json.dumps(dict(codigoBDNS="123456", tipoConvocatoria="Concesión directa", fechaRecepcion="2023-05-01",
                           descripcion="Ayudas", organo=dict(nivel1="LOCAL", nivel3=AGENCY),
                           documentos=[dict(id=11, long=1), dict(id=12, long=1)])).encode()
    snapshot(db, "123456", fetch=lambda _: body)
    hashes = dict(report=digest(b"r"))
    db.execute("CREATE TABLE originals (sha,body)")
    db.execute("INSERT INTO originals VALUES(?,?)", (hashes["report"], b"r"))
    db.execute("CREATE TABLE checks (scope,status,sha,seq)")
    db.execute("INSERT INTO checks VALUES('22','accepted',?,1)", (digest(json.dumps(hashes).encode()),))
    db.commit()
    call = dict(status="documented_reference", requested="123456", call=chain.lookup(db, "123456"),
                individual=dict(status="not_reviewed"), matches=2,
                citations=[dict(page=p, header_line=h, row_line=j) for p,h,j in ROWS])
    record = dict(number="22", hashes=hashes, bdns_contrast=call, check_status="accepted")
    monkeypatch.setattr(main, "query", lambda *_: dict(results=[record]))
    monkeypatch.setattr(chain, "pages", lambda b: {b"a":[BASE], b"d":[ACT], b"r":REPORT}[b])
    review = dict(REVIEW, institutional_review=True, report_sha256=hashes["report"], call_sha256=digest(body),
                  agreement=dict(id=11, sha256=digest(b"a")), decision=dict(id=12, sha256=digest(b"d")))
    fetch = Mock(side_effect=[b"a", b"d"])
    assert chain.admit(path, "22", "123456", review, fetch) == "accepted"
    call["individual"] = chain.read(db, record, call)
    assert chain.admit(path, "22", "123456", review, fetch) == "reused"
    assert fetch.call_count == 2
    for doc in [dict(id=14, sha256=digest(b"a")), dict(id=11, sha256=digest(b"d"))]:
        with pytest.raises(ValueError):
            chain.admit(path, "22", "123456", dict(review, agreement=doc), fetch)
    record["check_status"] = "failed"
    assert chain.read(db, record, call)["status"] == "review_required"
    db.execute("UPDATE grant_reviews SET checksum='damaged'")
    assert chain.read(db, record, call)["status"] == "integrity_error"
    db.close()
