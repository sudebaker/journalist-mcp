import json
from pathlib import Path
import sqlite3
import sys
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from administrative_agreements.ingest import admit
from administrative_agreements.main import query
from administrative_agreements.source import NUMBER, TOTAL, parse, replay

ID = "2024/12/1234"


def fixture(number=ID, version=1, **change):
    fields = {NUMBER: number, "codi_secci": number.split("/")[1],
              "secci": "Sección de prueba", "t_tol_conveni": "Adenda de prueba",
              ":id": "test", ":version": f"v{version}", ":updated_at": f"2025-01-0{version}T10:00:00Z",
              "data_signatura": "2023-02-01T00:00:00.000", "data_vig_ncia": "2027-01-01",
              "convenis_relacionats": "2022/5/0001; 2024/5/0002",
              "total_aportacions_previstes": "1.25", "total_aportacions_previstes_1": "0",
              "total_aportacions_previstes_2": "1.10", TOTAL: "2.35",
              "descarrega_annex_1": {"url": "https://documents.dadesobertes.gencat.cat/convenis/docs/test.pdf"}}
    return json.dumps([{**fields, **change}]).encode()


def test_amounts():
    item = parse(fixture(), ID)
    assert item["signed"] == "2023-02-01"
    assert item["planned_eur"]["sum_minus_total"] == "0.00"
    assert item["planned_eur"]["components"]["local"] == "0"
    assert item["documents"]["descarrega_annex_1"].endswith("test.pdf")
    assert parse(fixture(total_aportacions_previstes_1=None), ID)["planned_eur"]["sum_minus_total"] is None
    assert parse(fixture(**{TOTAL: "0"}), ID)["planned_eur"]["sum_minus_total"] == "2.35"


@pytest.mark.parametrize("number", ["2025/8/0001", "2024/12/1' OR true", "a", "", 0])
def test_id(number):
    with pytest.raises(ValueError):
        replay(number)


@pytest.mark.parametrize("body", [b"[]", b"[{},{}]", b"{}", fixture(codi_secci="5"),
                                  fixture(desc_rrega_pdf_conveni="https://invalid.example/doc"),
                                  fixture(**{TOTAL: "NaN"}), fixture(**{":id": None})])
def test_invalid(body):
    with pytest.raises(ValueError):
        parse(body, ID)


def test_lifecycle(tmp_path):
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    fetch = Mock(return_value=fixture())
    assert admit(db, ID, fetch=fetch) == "accepted"
    assert admit(db, ID, fetch=fetch) == "reused"
    fetch.assert_called_once()
    for bad in [b"[]", fixture(version=2, total_aportacions_previstes=None), fixture(**{TOTAL: "99"})]:
        with pytest.raises(ValueError):
            admit(db, ID, True, lambda _: bad)
        old = query(path, {"number": ID})["results"][0]
        assert old["freshness"] == "last_good" and old["version"] == "v1"
    assert admit(db, ID, True, lambda _: fixture(version=2)) == "refreshed"
    assert query(path, {"number": ID})["results"][0]["version"] == "v2"
    assert db.execute("SELECT COUNT(*) FROM originals").fetchone()[0] == 2
    assert query(path, {"year": 2024})["status"] == "not_in_sample"
    other = "2023/9/0002"
    with pytest.raises(ValueError):
        admit(db, other, fetch=lambda _: b"[]")
    assert query(path, {"number": other})["status"] == "acquisition_failed"
    admit(db, other, fetch=lambda _: fixture(other))
    result = query(path, {"year": 2023, "limit": 1})
    assert result["next_offset"] == 1 and result["local_matches"] == 2
    assert query(path, {"year": 2023, "offset": 2})["status"] == "empty_page"
    db.execute("UPDATE originals SET body=x'00'")
    db.commit()
    assert query(path, {"year": 2023})["status"] == "integrity_error"
    db.close()


def test_call_reference(tmp_path):
    from common import bdns_contrast as calls

    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    admit(db, ID, fetch=lambda _: fixture(t_tol_conveni="Conveni (Ref. BDNS 123456)."))
    args = dict(number=ID, bdns_call="123456")

    def read(**change):
        return query(path, {**args, **change})["results"][0]["bdns_contrast"]

    assert read()["status"] == "unverified_reference"
    assert read(bdns_call="12345")["status"] == "no_explicit_reference"
    for extra in [dict(year=2023), dict(bdns_call=123456), dict(bdns_call="1234567x")]:
        with pytest.raises(ValueError):
            read(**extra)
    assert not calls.references("Importe 123456 EUR, BDNS 123456/1 o BDNS 12345678")
    fetch = Mock(return_value=json.dumps(dict(codigoBDNS="123456", descripcion="Ayudas de prueba",
                 fechaRecepcion="2021-12-01", organo=dict(nivel1="LOCAL"))).encode())
    assert calls.admit(db, "123456", fetch=fetch) == "accepted"
    assert calls.admit(db, "123456", fetch=fetch) == "reused"
    fetch.assert_called_once()
    assert read()["status"] == "documented_reference"
    assert read()["call"]["received"] == "2021-12-01"
    with pytest.raises(ValueError):
        calls.admit(db, "123456", True, lambda _: b'{"codigoBDNS":"234567"}')
    assert read()["call"]["status"] == "last_good"
    assert read()["status"] == "unverified_reference"
    db.execute("UPDATE bdns_calls SET body=x'00' WHERE sha IS NOT NULL")
    db.commit()
    assert read()["call"]["status"] == "integrity_error"
    db.close()


def republication(version=2, **changes):
    item = {":id": "new" if version != 1 else "test",
            "organismes_signants_ens_locals": "B; A" if version != 1 else "A; B",
            "codi_aoc_organismes_signants": "0000000002; 0000000001" if version != 1 else "0000000001; 0000000002",
            "desc_rrega_pdf_conveni": "https://documents.dadesobertes.gencat.cat/convenis/docs/a.pdf"}
    return fixture(version=version, **{**item, **changes})


def test_republication_and_recovery(tmp_path):
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    admit(db, ID, fetch=lambda _: republication(1))
    first = query(path, {"number": ID})["results"][0]
    assert admit(db, ID, True, lambda _: republication()) == "reconciled"
    second = query(path, {"number": ID})["results"][0]
    assert second["reconciliation"]["previous_sha256"] == first["sha256"]
    assert second["local_bodies"] == "B; A" and second["check_status"] == "refreshed"
    assert second["row_id"] == "new" and second["sha256"] != first["sha256"]
    with pytest.raises(ValueError):
        admit(db, ID, True, lambda _: b"[]")
    assert admit(db, ID) == "reused"
    assert query(path, {"number": ID})["results"][0]["freshness"] == "last_good"
    assert admit(db, ID, True, lambda _: republication()) == "refreshed"
    assert query(path, {"number": ID})["results"][0]["freshness"] == "snapshot"
    assert db.execute("SELECT COUNT(*) FROM originals").fetchone()[0] == 2


@pytest.mark.parametrize("changes", [
    {"codi_aoc_organismes_signants": "0000000001; 0000000002"},
    {"organismes_signants_ens_locals": "A; A"},
    {"codi_aoc_organismes_signants": "0000000001"},
    {"codi_aoc_organismes_signants": "0000000001; 0000000001"},
    {"t_tol_conveni": "Otro"}, {"desc_rrega_pdf_conveni": None},
    {TOTAL: "3.25"}, {":version": "v1"}, {":updated_at": "2025-01-01T10:00:00Z"},
    {"data_signatura": "2023-02-01T12:00:00.000"},
    {":id": "test", "codi_aoc_organismes_signants": "0000000001; 0000000002"},
])
def test_conflicting_republication(tmp_path, changes):
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    admit(db, ID, fetch=lambda _: republication(1))
    with pytest.raises(ValueError):
        admit(db, ID, True, lambda _: republication(**changes))
    r = query(path, {"number": ID})["results"][0]
    assert r["version"] == "v1" and r["freshness"] == "last_good"
