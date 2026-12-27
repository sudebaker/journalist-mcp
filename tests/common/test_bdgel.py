from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from common.release_archive import digest
from local_accounts import registry_query
from local_accounts.main import query
from local_accounts.registry_ingest import admit
from local_accounts.bdgel import parse


def sample(percent=60, duplicate=False):
    town = dict(provinciaCodigo="09", corporacion="001", tipoEntePrincipalCodigo="A",
                tipoEntePrincipalODependienteCodigo="A", secuencialOrganismo="000",
                nombreCorporacion="Villa Sintética", cif="P0000000A",
                fechaConstitucion="01/01/1900", fechaDisolucion="01/01/9999")
    company = dict(town, tipoEntePrincipalODependienteCodigo="P", secuencialOrganismo="001",
                   nombreCorporacion="Sociedad de Prueba", cif="A00000000")
    first = dict(company, compProvinciaCodigo="09", compCorporacion="001", compTipo1Codigo="A",
                 compTipo2Codigo="A", compSecuencial="000", compNombreCorporacion=town["nombreCorporacion"],
                 porcentaje=percent)
    other = dict(first, compProvinciaCodigo="00", compNombreCorporacion=town["nombreCorporacion"],
                 porcentaje=20)
    rows = [first, first if duplicate else other]
    originals = dict(inventory=json.dumps(dict(informeInventario=[town, company])).encode(),
                     companies=json.dumps(dict(informeEmpresas=rows)).encode())
    meta = dict(name="Prueba", code="09", observed="2026-01-01", selector=1,
                inventory=[2, digest(originals["inventory"])], companies=[2, digest(originals["companies"])])
    return meta, originals


def test_ambiguous():
    for meta, bodies in [sample(duplicate=True), sample(95), sample(-1)]:
        with pytest.raises(ValueError):
            parse(meta, bodies)
    meta, originals = sample()
    with pytest.raises(ValueError):
        parse(dict(meta, code="10"), originals)


def test_paired_release(tmp_path, monkeypatch):
    path = tmp_path / "bdgel"
    monkeypatch.setenv("BDGEL_ARCHIVE", str(path))
    meta, bodies = sample()
    monkeypatch.setattr(registry_query, "province", lambda _: meta)
    args = dict(view="registry", province="09", code="09001AP001")
    with closing(sqlite3.connect(path)) as db:
        assert admit(db, meta, lambda _: bodies) == "accepted"
        assert admit(db, meta, lambda _: pytest.fail("unexpected fetch")) == "reused"
        entry = query(None, args)["results"][0]
        assert entry["conprel"]["status"] == "unavailable"
        assert entry["registered"] is None and entry["dissolved"] is None
        assert [x["type"] for x in entry["components"]] == ["local_code", "unresolved_or_category"]
        town = query(None, dict(args, code="09001AA000"))["results"][0]
        assert len(town["participations"]) == 1
        new, edited = sample(70)
        for invalid in [dict(bodies, companies=b'{"informeEmpresas":[]}'), edited]:
            with pytest.raises(ValueError):
                admit(db, meta, lambda _: invalid, refresh=True)
            result = query(None, args)
            assert result["status"] == "last_good" and result["results"][0] == entry
        admit(db, meta, lambda _: bodies, refresh=True)
        assert query(None, args)["status"] == "available"
        admit(db, new, lambda _: edited)
        monkeypatch.setattr(registry_query, "province", lambda _: new)
        assert query(None, args)["results"][0]["components"][0]["percent"] == "70"
        assert db.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 2
        db.execute("UPDATE originals SET body=x'00'")
        db.commit()
        assert query(None, args)["status"] == "integrity_error"
    for extra in [dict(year="2024"), dict(chapter="1"), dict(cif="P0000000A")]:
        with pytest.raises(ValueError):
            query(None, dict(args, **extra))
