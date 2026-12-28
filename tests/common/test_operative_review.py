from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import admission, covers, discover, listings, ocex
from common.release_archive import digest
from procurement_appeals import main, opaque, orders
from procurement_appeals.source import BODIES

URL = "https://tacgal.xunta.gal/sixtacweb/resolucions/download/883/"
ROW = ('<tr><td>0123/2025</td><td>0090/2025</td><td>21-10-2025</td><td>Desestima</td>'
       '<td></td><td></td><td></td><td><a id="883" class="descargaDocumento"></a></td></tr>')
FRONT = ("Recurso nº 90/2025 Resolución nº 123/2025 Resolución do "+BODIES["tacgal"]+
         " En Santiago de Compostela, a 21 de outubro de 2025")
PDF = b"%PDF-1.6\nsynthetic\n%%EOF"


def test_opaque_to_query_and_conflict(tmp_path, monkeypatch):
    html = ("<html>"+ROW+"</html>").encode()
    path = tmp_path / "index.db"
    with closing(sqlite3.connect(":memory:")) as queue, closing(sqlite3.connect(path)) as db:
        item = discover.discover(queue, "tacgal", lambda *_: (html, None), 1, listing_root=tmp_path)
        discover.stage(queue, "tacgal", item["sample"][0]["candidate"], tmp_path, lambda *_: (PDF, None))
        row = admission.candidates(queue, "tacgal", 0, 1)[0]
        pages = [FRONT, "RESOLVE:\n1. Estimar o recurso especial\n2. Notificar"]
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: pages)
        with pytest.raises(ValueError, match="listing_outcome_mismatch"):
            admission.process("tacgal", row, tmp_path, db, review_orders=True)
        assert not db.execute("SELECT * FROM editions").fetchall()
        pages[1] = pages[1].replace("Estimar", "Desestimar")
        assert admission.process("tacgal", row, tmp_path, db)["status"] == "accepted"
        args = dict(tribunal="tacgal", resolution="123/2025")
        assert "document_reviews" not in main.query(path, args)
        assert admission.process("tacgal", row, tmp_path, db, review_orders=True)["order_status"] == "accepted"
        result = main.query(path, args)
        assert result["document_reviews"][0]["finding"] == "dismissed"
        assert result["results"][0]["outcome"] is None
        assert "document_reviews" not in main.query(path, dict(args, lot="1"))
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: pytest.fail("re-read"))
        assert admission.process("tacgal", row, tmp_path, db, review_orders=True)["status"] == "reused"
        (tmp_path/(digest(html)+".listing")).write_bytes(b"modified")
        with pytest.raises(ValueError, match="listing_mismatch"):
            opaque.witness("tacgal", URL, tmp_path, digest(html))


def test_ambiguous_download_and_date(tmp_path):
    body = (2*ROW).encode()
    opaque.preserve(tmp_path, digest(body), body)
    with pytest.raises(ValueError, match="ambiguous"):
        opaque.witness("tacgal", URL, tmp_path, digest(body))
    with pytest.raises(ValueError, match="date_mismatch"):
        opaque.identify("tacgal", FRONT, ("123/2025", "90/2025", "2025-11-21", "desestima"))


def test_aragon_requires_exact_appeal(tmp_path):
    body = ('<h2 class="azul">Título: Acuerdo 98/2025, </h2>Número: 98/2025 (Recurso 8/2025) '
            'Sentido del acuerdo: Estimación Fecha de adopción del acuerdo: 20/10/25 '
            "Abrirobjeto('MLKOB=77')").encode("latin1")
    opaque.preserve(tmp_path, digest(body), body)
    row = opaque.witness("tacpa", "https://example.invalid/?MLKOB=77", tmp_path, digest(body))
    page = "RE 8/2025 Acuerdo 98/2025, de 20 de octubre, del "+BODIES["tacpa"]+","
    assert opaque.identify("tacpa", page, row)["listing_outcome"] == "upheld"
    with pytest.raises(ValueError):
        opaque.identify("tacpa", page.replace("RE 8", "RE 7"), row)


def test_separate_correction(tmp_path):
    url = ("https://www.juntadeandalucia.es/sites/default/files/2025-04/"
           "Resolucion_Rectificacion_7_2025_(Resolución_91_2025_Recurso_89_2025).pdf")
    front = ("Resolución de rectificación 7/2025 (Resolución 91/2025) Recurso 89/2025 Sección Primera "
             "Resolución del "+BODIES["tarc_an"]+" Sevilla, 3 de abril de 2025")
    point = "ACUERDA\nÚnico. No ha lugar a la aclaración de la resolución 91/2025."
    data = orders.correction(url, [front, point])
    path = tmp_path/"index"
    with closing(sqlite3.connect(path)) as db:
        admission.admit_header(db, orders.note("tarc_an", data, url, digest(PDF), "a"*64))
    result = main.query(path, dict(tribunal="tarc_an", resolution="91/2025"))
    assert not result["results"] and result["document_reviews"][0]["target_check"] == "original_not_loaded"
    assert result["document_reviews"][0]["finding"] == "clarification_denied"
    assert "document_reviews" not in main.query(path, dict(tribunal="tarc_an", resolution="7/2025"))
    positive = point.replace("No ha lugar a la aclaración", "Rectificar el error material")
    assert orders.correction(url, [front, positive])["finding"] == "material_correction_ordered"
    with pytest.raises(ValueError):
        orders.correction(url, [front, point.replace("91/", "92/")])


def test_first_point_boundaries():
    first = "ACUERDA\nPrimero. Estimar parcialmente el recurso especial"
    second = "Segundo. Levantar la suspensión"
    assert orders.review("tarc_an", {"resolution":"5/2025", "appeal":"9/2024", "decided":"2025-01-03"},
                         [first, second])["finding"] == "partially_upheld"
    for pages in ([first], [first, first, second], [first+" y desestimar el resto", second]):
        with pytest.raises(ValueError):
            orders.review("tarc_an", {}, pages)


def test_final_viewer_only():
    card = "https://sindicastur.es/informe/2025-169/"
    url = "https://sindicastur.es/wp-content/uploads/2025/10/Prueba23.pdf"
    block = ('<div class="vc_tta-panel-heading"><h4><span>Informe definitivo</span></h4>'
             'window.option_df_12 = {"source":"'+url+'"};</div>')
    html = block+block.replace("Informe definitivo", "Alegaciones").replace("Prueba", "Otra")+"</html>"
    assert list(listings.references("asturias", html.encode(), card)) == [url]
    with pytest.raises(ValueError):
        listings.references("asturias", (block+html).encode(), card)


@pytest.mark.parametrize("source,file,cover", [
    ("clm","c_2022_final.pdf","Informe definitivo de fiscalización de entidades municipales Ejercicio 2022"),
    ("asturias","id22.pdf","SOBRE EL SECTOR LOCAL EJERCICIO 2022 Cód. Validación: x https://sindicastur.sedelectronica.es/"),
    ("galicia","1232022_01_doc.pdf","Actuación [1232022-01] INFORME DE FISCALIZACIÓN DE ENTIDADES EXERCICIO 2022"),
    ("euskadi","ejemplo-2022.pdf","Ejemplo Udala Ayuntamiento de Ejemplo 2022 Baliozkotze Kod.: x"),
    ("canarias","ID032023.pdf","INFORME DE FISCALIZACIÓN DE CUENTAS, EJERCICIO 2022 1 DE JUNIO DE 2023 Firma"),
    ("navarra","test.pdf","camaradecomptos.navarra.es ADMINISTRACIÓN LOCAL Cuentas locales, 2022"),
])
def test_cover(source, file, cover):
    pages = [cover, ocex.BODIES[source]+" índice Cuentas locales, 2022", cover]
    record = covers.identify(source, file, pages)
    assert record["year"] == 2022 and "Validación" not in record["subject"]
    with pytest.raises(ValueError):
        covers.identify(source, file, [cover, "otro", cover])


def test_baleares_rendered_prefix_is_never_an_admission():
    from audit_reports.rendered import contrast
    url = "https://www.sindicaturaib.org/transparencia/informes?search=1234"
    title = "Informe 99/2025 de las cuentas anuales del instituto de prueba"
    page = title+" correspondiente al ejercicio 2023"
    html = f'<a href="{url}">{title}...</a>'.encode()
    report = contrast(url, html, page)
    assert report["status"] == "review_required" and report["year"] == 2023
    with pytest.raises(ValueError):
        contrast(url, html, page.replace("99/", "98/"))
    with pytest.raises(ValueError):
        contrast(url, html*2, page)


def test_two_scopes_not_a_single_exercise():
    issuer = ocex.BODIES["aragon"]
    body = ("Informe de fiscalización Instituto Experimental, ejercicios 2022 a 2023 Y "
            "Tasas municipales en los ejercicios 2019 a 2023, con anexos")
    report = covers.identify("aragon", "test-2022_2023.pdf", [issuer+" "+body, body])
    assert report["year"] is None and not report["years"]
    assert [r["start"] for r in report["periods"]] == [2022, 2019]
    with pytest.raises(ValueError):
        covers.identify("aragon", "test-2022_2023.pdf", [issuer+" "+body, "solo Tasas municipales"])


def test_catalan_delivery_and_decision():
    from procurement_appeals import bibliography
    url = "https://contractacio.gencat.cat/.content/contacte/tccsp/resolucions/2024/resolucio_num._13_2024.pdf"
    assert listings.delivery("tccsp", url) == url.replace("/.content/", "/web/.content/")
    with pytest.raises(ValueError):
        listings.delivery("tccsp", url.replace("contractacio.gencat.cat", "example.invalid"))
    page = "Barcelona, 1 de març de 2024 Resolució núm.: 13/2024 (recurs N-2023-0123)"
    pages = [page, BODIES["tccsp"], "ACORDA\n1.- Inadmetre el recurs especial\n2.- Notificar"]
    record = bibliography.identify("tccsp", url, page, pages)
    assert record["decided"] == "2024-03-01"
    assert orders.review("tccsp", record, pages)["finding"] == "inadmissible"
    with pytest.raises(ValueError):
        bibliography.identify("tccsp", url, page, [page])


def test_page_number_is_not_a_decision_or_a_reason():
    record = dict(resolution="8/2025", appeal="6/2025", decided="2025-03-10")
    pages = ["RESUELVE\n1 1", "Primero: Declarar concluso el procedimiento del recurso especial. Segundo: Notificar"]
    result = orders.review("oarc", record, pages)
    assert result["finding"] == "procedure_closed" and result["page"] == 2
    with pytest.raises(ValueError):
        orders.review("oarc", record, ["RESUELVE\nOtro texto", pages[1]])
