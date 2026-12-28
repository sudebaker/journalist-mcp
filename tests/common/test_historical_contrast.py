from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import andalucia, balears, covers, historical, source
from common.release_archive import digest
from procurement_appeals import bibliography as bib, opaque


def test_catalogue_distinguishes_summary_and_rejects_conflicting_identifiers(tmp_path):
    link = "/sites/default/files/2024-01/documento.pdf"
    row = ('<div class="ejercicio-informe-fiscalizacion">SL 07/2021</div>'
           '<div class="informe-completo-fiscalizacion"> <a class="icono-descarga" href="\n'
           + link+'\n">PDF</a></div>')
    body = (row+row.replace("completo", "resumen").replace("documento", "resumen")).encode()
    url = andalucia.HOST+link
    assert andalucia.links(body) == {url: "SL 07/2021"}
    with pytest.raises(ValueError):
        andalucia.links(body+body)
    sha = digest(body)
    (tmp_path/(sha+".listing")).write_bytes(body)
    cover = "REVISIÓN DE LOS SERVICIOS MUNICIPALES Ejercicio 2020 (SL 07/2021)"
    pages = [cover, "", cover+" El Pleno de la Cámara de Cuentas de Andalucía"]
    assert andalucia.identify(tmp_path, sha, url, pages)["year"] == 2020
    with pytest.raises(ValueError):
        andalucia.identify(tmp_path, sha, url, pages[:2]+[pages[2].replace("07/", "08/")])


def test_card_variant_requires_independent_dated_reference(tmp_path):
    url = "https://example.org/1"
    title = "Informe 81/2025 de las cuentas del Consejo Insular de Ejemplo correspondiente al ejercicio 2023"
    meta = dict(title=title.replace("Ejemplo", "Exemple"), start=2023, end=2023, card_approval="2025-03-04")
    key = balears.bind(tmp_path, url, "f"*64, meta)
    text = ("En la sesión de 4 de marzo de 2025, el Consejo de la Sindicatura tuvo conocimiento de que "
            "no se habían presentado alegaciones al "+title+", por lo que devino definitivo")
    def identify(fragment):
        return balears.identify(tmp_path, url, "f"*64, key, title, lambda: [title, fragment])
    assert identify(text)["title_discrepancy"] and identify(text)["corroboration_page"] == 2
    for wrong in ("", text.replace("4 de", "5 de"), text.replace("81/", "82/"), text+text):
        with pytest.raises(ValueError):
            identify(wrong)


def test_plan_year_is_not_exercise():
    title = "Análisis de los servicios locales"
    url = "https://example.org/CE_73_2025 informe.pdf"
    issuer = "Consejo de Cuentas de Castilla y León"
    page = (issuer+", en sesión celebrada el día 2 de abril de 2025, adoptó el Acuerdo 73/2025, "
            "por el que se aprueba el informe “"+title+"”, correspondiente al Plan Anual de "
            "Fiscalizaciones para el ejercicio 2022.")
    pages = [page, "PLAN ANUAL DE FISCALIZACIONES 2022 "+title, issuer+" "+title+" ÍNDICE I."]
    row = historical.castile(url, pages)
    assert row["year"] is None and row["plan_year"] == 2022 and row["declared_session"] == "2025-04-02"
    with pytest.raises(ValueError):
        historical.castile(url.replace("_73_", "_74_"), pages)
    with pytest.raises(ValueError):
        historical.castile(url, [page, pages[1].replace("2022", "2023"), pages[2]])


def test_same_action_different_municipalities():
    def municipal(name, header):
        url = f"https://example.org/1234567-01_Concello_de_{name}_2024.pdf"
        subject = "1234567-01 Informe de fiscalización de obras Concello de "+name
        pages = ["ACTUACIÓN [1234567-01] Cod. Validación: ejemplo", "", subject+" ÍNDICE I.", "", "",
                 subject.replace(name, header)+" I. Consello de Contas de Galicia"]
        return covers.identify("galicia", url, pages)
    a, b = municipal("Alfa", "Alfa"), municipal("Beta", "Beta")
    assert a["key"] != b["key"] and a["year"] is None
    with pytest.raises(ValueError):
        municipal("Alfa", "Beta")


def test_tcu_preposition_only():
    title = "Informe de fiscalización sobre los servicios generales en las administraciones locales"
    meta = dict(title=title, number="1729")
    cover = "N.º 1.729 "+title.replace("sobre", "de")
    assert source.headings([cover], meta)["cover_title"] == cover[10:]
    with pytest.raises(ValueError):
        source.headings([cover.replace("locales", "autonómicas")], meta)


def test_madrid_requires_exact_link_and_two_numbers(tmp_path):
    link = "/info/docs/documents/expte_123-2023_resolucion_web.pdf?VersionId=example"
    body = ('<a href="'+link+'"><span class="buscador-resoluciones-result__link-text">'
            'Resolución 999-2024 — Expediente 123-2023</span></a>').encode()
    url = "https://www.comunidad.madrid"+link
    opaque.preserve(tmp_path, digest(body), body)
    listed = bib.madrid_listing(tmp_path, digest(body), url)
    front = ("Recurso nº 123/2023 Resolución nº 999/2024 Acuerdo del "+bib.BODIES["tacp_md"]+
             " En Madrid, a 1 de marzo de 2024")
    assert bib.identify("tacp_md", url, front, listed=listed)["resolution"] == "999/2024"
    with pytest.raises(ValueError):
        bib.identify("tacp_md", url, front.replace("999/", "998/"), listed=listed)
    with pytest.raises(ValueError):
        bib.madrid_listing(tmp_path, digest(body), url+"2")
