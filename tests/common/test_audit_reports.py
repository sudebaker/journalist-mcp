from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports.source import BOE, card, headings, resolution
from audit_reports.ingest import admit
from audit_reports.main import query

TITLE = "Informe de fiscalización de recursos ficticios, ejercicio 2020"
ID = "BOE-A-2023-99999"


def fixture(link=True):
    fields = {"Número de fiscalización": "789", "Fecha de aprobación": "20/12/2021"}
    if link:
        fields.update({"Debatido con resolución": "03/06/2022", "Fecha de publicación en el BOE": "10/01/2023"})
    items = "".join(f'<div class="detalleResultado"><div class="detalleResultadoEtiqueta">{k}:</div>'
                    f'<div class="detalleResultadoValor">{v}</div></div>' for k, v in fields.items())
    href = f'<div data-detalle="comisionMixta"><a href="{BOE}txt.php?id={ID}">BOE</a></div>' if link else ""
    page = f"""<html><div class="InformeTcu"><div class="tituloResultado" title="{TITLE}"></div>
        <a title="Descargar" href="/export/sites/portal/repositorio2/INFORME/2021/I789.pdf">Informe</a>
        {items}{href}</div></html>"""
    xml = f"""<documento fecha_actualizacion="20230110000000"><metadatos><identificador>{ID}</identificador>
        <rango>Resolución</rango><departamento>Cortes Generales</departamento>
        <titulo>Comisión Mixta para las Relaciones con el Tribunal de Cuentas, en relación con el {TITLE}.</titulo>
        <fecha_disposicion>20220603</fecha_disposicion><fecha_publicacion>20230110</fecha_publicacion>
        </metadatos><texto><p>Acuerdo</p><p>1. Instar a la entidad a:</p><p>Revisar el inventario.</p>
        <p>Otra medida</p><p>Palacio del Congreso de los Diputados, firma</p></texto></documento>"""
    return dict(card=page.encode(), report=b"fixture", resolution=xml.encode())


def ingest(db, bodies, refresh=False):
    return admit(db, "789", lambda part, *_: bodies[part], refresh,
                 reader=lambda _, r: headings([f"N.º 789 {TITLE}", "III. CONCLUSIONES"], r))


def test_review_and_recovery(tmp_path):
    path = tmp_path / "archive"
    with closing(sqlite3.connect(path)) as db:
        ingest(db, fixture(False))
        assert query(path, {"number": "789"})["results"][0]["resolution_status"] == "no_link_in_card"
        assert admit(db, "789", lambda *_: pytest.fail("unexpected network")) == "reused"
        data = fixture()
        ingest(db, data, True)
        args = dict(cve=ID, term="inventario")
        r = query(path, args)["results"][0]
        assert r["dates"] == dict(approved="2021-12-20", presented=None, decided="2022-06-03", published="2023-01-10")
        p = r["resolution"]["excerpts"][0]
        assert p["locator"].endswith("p[3]") and p["context"]["text"].startswith("1.")
        assert r["navigation"]["headings"][0]["page"] == 2
        assert query(path, dict(number="789"))["results"][0]["resolution"]["next_paragraph_offset"] == 3
        assert query(path, dict(title="RECURSOS"))["local_matches"] == 1
        for bad in (fixture(False), dict(data, report=b"changed"),
                    dict(data, resolution=data["resolution"].replace(b"20220603", b"20220604")),
                    dict(data, resolution=data["resolution"].replace(b"99999", b"99998")),
                    dict(data, resolution=data["resolution"].replace(b"20230110000000", b"20230111000000")
                         .replace(b"<p>Otra medida</p>", b"")),
                    dict(data, resolution=data["resolution"].replace(b"Palacio", b"xxxx")),
                    dict(data, card=data["card"].replace(b"</html>", b""))):
            with pytest.raises(ValueError):
                ingest(db, bad, True)
            last = query(path, args)["results"][0]
            assert last["check_status"] == "failed" and last["hashes"] == r["hashes"]
        data["resolution"] = data["resolution"].replace(b"20230110000000", b"20230111000000").replace(
            b"Revisar", b"Contrastar")
        ingest(db, data, True)
        after = query(path, args)["results"][0]
        assert after["check_status"] == "accepted"
        assert after["resolution"]["excerpts"][0]["text"].startswith("Contrastar")
        assert db.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 3
        db.execute("UPDATE originals SET body=x'00'")
        db.commit()
        assert query(path, args)["status"] == "integrity_error"


def test_rejections():
    data = fixture()
    item = card(data["card"], "789")
    with pytest.raises(ValueError):
        headings([f"N.º 780 {TITLE}"], item)
    with pytest.raises(ValueError):
        card(data["card"].replace(b"www.boe.es", b"example.org"), "789")
    with pytest.raises(ValueError):
        resolution(b'<!DOCTYPE documento>' + data["resolution"], item)
    for args in [{}, dict(number="123", cve=ID), dict(title="texto", term="agua"), dict(number="../1")]:
        with pytest.raises(ValueError):
            query(None, args)


def test_call_table_and_reviewed_publication(tmp_path):
    from common import bdns_contrast as calls

    bodies = fixture()
    bodies["resolution"] = bodies["resolution"].replace(b"20230110</", b"20230109</")
    table = "CÓDIGO\n               CONCEDIDO\n BDNS\n123456  Primera\n\n234567  Segunda\nTOTAL\n345678  Otra"
    cover = f"N.º 789 {TITLE}"
    archive = tmp_path / "audit.db"

    def review(day):
        return admit(db, "789", lambda k, *_: bodies[k], reviewed_publication=day,
                     reader=lambda _, r: headings([cover, table, table, "234567  Sin cabecera"], r))

    with closing(sqlite3.connect(archive)) as db:
        for day in [None, "2023-01-08"]:
            with pytest.raises(ValueError):
                review(day)
        assert review("2023-01-09") == "accepted"
        args = dict(number="789", bdns_call="234567")
        row = query(archive, args)["results"][0]
        assert row["publication_conflict"]["boe"] == "2023-01-09"
        assert row["dates"]["published"] == "2023-01-10"
        assert [c["page"] for c in row["bdns_contrast"]["citations"]] == [2, 3]
        assert "bdns_columns" not in row["navigation"]
        assert "345678" not in calls.table_refs([table])
        assert calls.contrast(db, "234567", None)["matches"] is None
        with pytest.raises(ValueError):
            query(archive, dict(args, authority="madrid"))


def test_upgrade_archived_tables_offline(tmp_path):
    archive = tmp_path / "old.db"
    with closing(sqlite3.connect(archive)) as db:
        ingest(db, fixture())
        for table in ("checks", "editions"):
            db.execute(f"UPDATE {table} SET parser='tcu-1'")
        db.commit()
        assert query(archive, {"number": "789"})["results"][0]["edition_parser"] == "tcu-1"
        assert ingest(db, {}) == "accepted"
        row = query(archive, {"number": "789"})["results"][0]
        assert row["edition_parser"] == "tcu-2"
        assert row["bdns_references"]["sample"] == []
        assert db.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 2
