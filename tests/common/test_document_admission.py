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


def test_cover_is_distinct_from_reviewed_report(tmp_path, monkeypatch):
    from audit_reports import ocex
    url = "https://www.sindicatura.cat/documents/36414/85841/2025_912_ca.pdf"
    row = (1, url, "c"*64, "partial", None, None, digest(PDF))
    (tmp_path / (digest(PDF)+".pdf")).write_bytes(PDF)
    pages = ["INFORME 912/2025 INSTITUT DE PROVES EXERCICI 2023", ocex.BODIES["cataluna"]+" no indexar"]
    monkeypatch.setattr(admission.cyl, "pdf", lambda *_: pages)
    path = tmp_path / "indice"
    with closing(sqlite3.connect(path)) as db:
        with pytest.raises(ValueError, match="locator_mismatch"):
            admission.process("cataluna", (1, url.replace("912", "911"), *row[2:]), tmp_path, db)
        assert admission.process("cataluna", row, tmp_path, db)["status"] == "accepted"
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: pytest.fail("second extraction"))
        assert admission.process("cataluna", row, tmp_path, db)["status"] == "reused"
        args = dict(authority="cataluna", title="proves")
        result = ocex.query(path, args)
        record, = result["results"]
        assert result["status"] == "partial" and record["verification"] == "cover_only"
        assert record["year"] == 2023 and record["report_reference"] == "912/2025"
        assert record["issuer_page"] == 2 and record["citation"] == url+"#page=1"
        assert "no indexar" not in str(record) and not any(record["dates"].values())
        assert not ocex.query(path, dict(args, authority="madrid"))["results"]
        with pytest.raises(ValueError, match="wrong_index"):
            admission.process("tacpc", prepared(tmp_path), tmp_path, db)
        with db:
            db.execute("UPDATE editions SET checksum='damaged'")
        assert ocex.query(path, args)["status"] == "integrity_error"


@pytest.mark.parametrize("source,file,front", [
    ("tacpn", "Acuerdo+87-2025.pdf/id", "{issuer} Sede Expediente 18/2024 ACUERDO 87/2025, de 4 de marzo, del {issuer},"),
    ("tarccyl", "resoluciones-ano-2025/resolucion-87-2025.ficheros/12-Resolución%2087-2025.pdf",
     "Recurso 18/2024 Resolución 87/2025 Resolución 87/2025, de 4 de marzo, del {issuer},"),
    ("tacp_md", "Resolución 87-2025 Expediente 18-2024.pdf",
     "Recurso nº 18/2024 Resolución nº 87/2025 Resolución del {issuer} En Madrid, a 4 de marzo de 2025"),
    ("tarc_an", "Resolución_87_2025_Recurso_18_2024.pdf",
     "Recurso 18/2024 Resolución 87/2025 Sección Primera Resolución del {issuer} Sevilla, 4 de marzo de 2025"),
])
def test_regional_decisions(source, file, front):
    url = "https://example.invalid/"+file
    page = front.format(issuer=BODIES[source])
    hit = bib.identify(source, url, page)
    assert hit["decided"] == "2025-03-04" and hit["appeal"] == "18/2024"
    assert hit["resolution"] == "87/2025" and hit["outcome"] is None
    with pytest.raises(ValueError):
        bib.identify(source, url, page.replace("87/2025", "88/2025"))
    with pytest.raises(ValueError):
        bib.identify(source, url, "Resolución de rectificación 2/2025 "+page)
    with pytest.raises(ValueError):
        bib.identify(source, url, page.replace("4 de marzo", "31 de febrero"))


def test_cover_privacy_and_extent():
    from audit_reports import covers, ocex
    for source, file, page in [
        ("valencia", "volumen_ii_prueba_2022_es.pdf", ocex.BODIES["valencia"].upper()+
         " INFORME DE FISCALIZACIÓN DE ENTIDADES LOCALES Ejercicio 2022 VOLUMEN II. Informes de fiscalización de entidades"),
        ("andalucia", "AA-03-2025-DEF.pdf", "FISCALIZACIÓN DE ENTIDADES LOCALES. EJERCICIO 2022 (AA 03/2025) Firmado: excluir"),
        ("madrid", "if-2022.pdf", "EJERCICIO 2022 URL de verificación: https://sede.camaradecuentasmadrid.org "
         "CÓDIGO SEGURO DE VERIFICACIÓN (CSV): excluir INFORME DE LA FISCALIZACIÓN DE ENTIDADES LOCALES"),
    ]:
        result = covers.identify(source, file, [page, ocex.BODIES[source]])
        assert result["year"] == 2022 and "excluir" not in str(result)
        with pytest.raises(ValueError):
            covers.identify(source, file, [page+" EJERCICIO 2021", ocex.BODIES[source]])


def test_historical_references_are_contrasted():
    url = "https://example.org/resolucion_15_24_recurso_82_23.pdf"
    front = ("Recurso 82/2023 Resolución 15/2024 Resolución del " + BODIES["tarc_an"]
             + " Sevilla, 3 de abril de 2024")
    assert bib.identify("tarc_an", url, front)["appeal"] == "82/2023"
    for wrong in ("82/2023", "15/2024", "abril de 2024"):
        with pytest.raises(ValueError):
            bib.identify("tarc_an", url, front.replace(wrong, wrong[:-1]+"2"))
    assert bib.identify("tacpc", URL, FRONT.replace("888-", "888/"))["appeal"] == "888-2023"
    with pytest.raises(ValueError):
        bib.identify("tacpc", URL, FRONT.replace("888-", "887/"))


def test_catalog_uuid_does_not_replace_reference():
    from audit_reports import covers
    pages = ["INFORME 9/2023 SERVEIS DEL MUNICIPI EXERCICI 2021", covers.BODIES["cataluna"]]
    url = "https://example.org/2023_9_ca.pdf/01234567-abcd-efab-1234-0123456789ab"
    assert covers.identify("cataluna", url, pages)["year"] == 2021
    for wrong in (url.replace("_9_", "_8_"), url+"0"):
        with pytest.raises(ValueError):
            covers.identify("cataluna", wrong, pages)


def test_period_not_from_archive_id():
    from audit_reports import covers
    title = "INFORME DE FISCALIZACIÓN DE ENTIDADES DE 5.000 Y 8.000 HABITANTES, EJERCICIO 2018"
    url = "https://example.org/12345__ID122022.pdf"
    pages = [title+". 3 DE ABRIL DE 2024 Página", covers.BODIES["canarias"], title]
    assert covers.identify("canarias", url, pages)["year"] == 2018
    with pytest.raises(ValueError):
        covers.identify("canarias", url, pages[:2]+[title.replace("2018", "2022")])
    with pytest.raises(ValueError):
        covers.identify("canarias", url, [p.replace("ENTIDADES", "CSV 123") for p in pages])


def test_historical_index_and_body_must_agree():
    from audit_reports import covers
    title = "Eficiencia en municipios de más de 12.000 habitantes, 2021"
    front = "Resumen Administración Local " + title
    body = "Informe de fiscalización de la " + title.replace("en municipios", "en los municipios")
    url = "https://example.org/informeComptos2112firmado.pdf"
    pages = [front, body+" Índice "+covers.BODIES["navarra"], body]
    assert covers.identify("navarra", url, pages)["subject"] == title.split(",")[0]
    with pytest.raises(ValueError):
        covers.identify("navarra", url, pages[:2]+[body.replace("12.000", "10.000")])
