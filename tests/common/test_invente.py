from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from invente.ingest import admit
from invente.main import query
from invente.source import candidates, lookup, MAX_BYTES


def fixture(code, name="Entidad Ficticia", nif="Q0000000J", dir3=None):
    def get(url):
        data = {"FormasJuridicas": {"FormasJuridicas": [{"id": 6, "Descripcion": " Fundación "}]},
                "CausasAlta": {"CausasAlta": [{"id": 2, "Descripcion": "Incorporación"}]}}
        return json.dumps(data.get(url.split("/")[-1], dict(
            codigoInvente=code, nombre=name, nif=nif, codigoDir3=dir3, tipoEnte=6,
            causaAlta=2, fechaAlta="2000-01-10T00:00:00"))).encode()
    return get


def test_history_and_failure(tmp_path):
    path = tmp_path / "spi"
    code = "INV00000001"
    with closing(sqlite3.connect(path)) as db:
        admit(db, code, fixture(code))
        assert admit(db, code, lambda _: pytest.fail("unexpected network")) == "reused"
        db.execute("UPDATE checks SET checked='2020-01-01T04:00:00+00:00'")
        db.commit()
        admit(db, code, fixture(code, name="Instituto Ficticio"), True)
        for fetch in [fixture("INV00000002"), fixture(code, nif=None), lambda _: b"x" * (MAX_BYTES + 1)]:
            with pytest.raises(ValueError):
                admit(db, code, fetch, True)
        latest = query(path, {"code": code})["results"][0]
        assert latest["check_status"] == "failed" and latest["name"] == "Instituto Ficticio"
        assert latest["registered"] == "2000-01-10" and latest["dependency"] == "unverified"
        assert latest["dir3"] is None and latest["legal_form"] == "Fundación"
        assert not query(path, {"name": "Entidad"})["results"]
        old = query(path, {"name": "éntidad", "observed_by": "2020-01-01"})
        assert old["results"][0]["name"] == "Entidad Ficticia" and old["match"] == "name_candidate"
        assert not query(path, {"code": code, "observed_by": "2019-12-31"})["results"]
        db.execute("UPDATE originals SET body=x'00'")
        db.commit()
        assert query(path, {"code": code})["status"] == "integrity_error"


def test_identifiers_and_paging(tmp_path):
    path = tmp_path / "sample"
    with closing(sqlite3.connect(path)) as db:
        for i in range(6):
            code = f"INV{i:08d}"
            admit(db, code, fixture(code))
    first = query(path, {"nif": "Q0000000J"})
    assert first["local_matches"] == 6 and first["next_offset"] == 5
    assert len(query(path, {"name": "Entidad", "offset": 5})["results"]) == 1
    assert query(path, {"dir3": "U00000000"})["status"] == "not_in_sample"
    assert query(None, {"code": code})["status"] == "unavailable"
    for args in [{}, {"code": code, "name": "test"}, {"nif": "12345678Z"}, {"code": "../"},
                 {"name": "a"}, {"name": "test", "offset": True}]:
        with pytest.raises(ValueError):
            query(path, args)
    with pytest.raises(ValueError):
        lookup("name", " ")
    with pytest.raises(ValueError):
        candidates(b'{"Total":2,"EntidadesSPI":[{}]}')
