"""Historical public listings. Only fixed search forms and publisher-specific targets."""
import html
import re
from urllib.parse import parse_qs, urlencode, urlsplit

from .source import check

DIRECTORY = dict(cataluna=11, valencia=12, andalucia=15, canarias=16,
                 balears=18, asturias=20, aragon=21, clm=22)
ANNUAL = {"madrid": "chamber_listing", "euskadi": "publication",
          **dict.fromkeys(DIRECTORY, "asocex_listing"), "estado": "tcu_listing",
          "tacpc": "resolution", "cjex": "resolution"}
PORTLET = "juntaex_buscador_recursos_portlet_JuntaexBuscadorRecursosPortlet_INSTANCE_FklHxEEPiOnc"
PREFIX = "_" + PORTLET + "_"


def archive_url(source, base, year, page):
    if source == "tacpa":
        return base.replace("docs=1-100", f"docs={100*page-99}-{100*page}")
    if not year:
        return base
    if source in DIRECTORY:
        return f"https://asocex.es/informes/?ocex={DIRECTORY[source]}&idioma=&ano={year}&tipo="
    if source == "estado":
        return base + f"?page={page}"
    if source == "tacpc":
        return base.rsplit("/", 1)[0] + "/"
    return base


def cjex_request(url, page, year):
    # Reconstruct the verified public search action. Never forward arbitrary form URLs or fields.
    forms = re.findall(r'<form\b[^>]*action="([^"]+)"[^>]*>(.*?)</form>', page.decode(), re.S)
    matches = [html.unescape(action) for action, body in forms if PREFIX + "numResolucionRecursos" in body]
    check(len(matches) == 1 and matches[0].partition("?")[0] == url, "Formulario incompatible")
    fields = parse_qs(urlsplit(matches[0]).query, keep_blank_values=True)
    token = fields.pop("p_auth", [])
    expected = {"p_p_id": PORTLET, "p_p_lifecycle": "1", "p_p_state": "normal", "p_p_mode": "view",
                PREFIX + "javax.portlet.action": "/command/action/searchResource"}
    check(fields == {k: [v] for k, v in expected.items()} and len(token) == 1
          and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", token[0]), "Acción incompatible")
    data = dict(filtroFechasRecursos="1", anioDictamen2016Recursos=f"01/01/{year}",
                actoRecurridoRecursos="0", tipoResolucionRecursos="0", tipoContrato="0",
                numResolucionRecursos="", dictamenRecursos="", desdeRecursos="", hastaRecursos="",
                inputBusquedaRecursos="")
    action = url + "?" + urlencode(dict(expected, p_auth=token[0]))
    return action, {**{PREFIX+k: v for k, v in data.items()}, "botonBuscarRecursos": "Buscar"}


def acquire(get, source, url, year, limit):
    if source == "cjex" and year:
        try:
            page, _ = get(url, None, limit)
            action, form = cjex_request(url, page, year)
            return get(action, None, limit, form=form, same_session=True)[0]
        finally:
            get.clear_session()
    if source == "estado" and year:
        return get(url, None, limit, form={"anioDesde": year, "anioHasta": year})[0]
    if source == "tacpc" and year:
        field = "chpae_resolucion_fecharesolucion_es_dt"
        return get(url, None, limit, form={"param_accion": "buscar", field + "_d": f"01/01/{year}",
                                          field: f"31/12/{year}"})[0]
    return get(url, None, limit)[0]


def selected(text, field, value):
    selects = re.findall(fr'<select\b[^>]*name="{re.escape(field)}"[^>]*>(.*?)</select>', text, re.S)
    return len(selects) == 1 and re.findall(
        r'<option\b[^>]*\bselected\s+value="([^"]*)"', selects[0]) == [str(value)]


def annual_content(source, text, year):
    """Select the publication panel, never the year in a subject or file name."""
    if source == "madrid":
        rows = re.findall(fr'data-filter-y="y{year}">\s*(<a title="DOCUMENTO ORIGINAL"[^>]+>)', text)
        check(rows, "Grupo de informes ausente")
        return "".join(rows)
    if source == "euskadi":
        panels = text.split(f'id="00000-{year}"')
        check(len(panels) == 2 and "</table>" in panels[1], "Panel incompatible")
        table = panels[1].split("</table>", 1)[0]
        check(f"Informes publicados en {year}</th>" in table and ">Informe</th>" in table,
              "Cabecera incompatible")
        cells = [re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S) for row in table.split("</tr>")]
        return "".join(row[1] for row in cells if len(row) >= 2)
    if source in DIRECTORY:
        check("Total Informes:" in text, "Directorio no reconocido")
        return text.split("Total Informes:", 1)[1]
    return text


def validate_archive(source, text, year, page, urls, view):
    if source == "tacpa" and (page > 1 or "Documentos 1 a " in text):
        ranges = re.findall(r"Documentos (\d+) a (\d+) de (\d+)", text)
        check(len(set(ranges)) == 1, "Intervalo ambiguo")
        first, last, total = map(int, ranges[0])
        check(first == 100*page-99 and last == min(100*page, total) and last >= first,
              "Bloque no corroborado")
        if view is not None:
            view.update(first=first, last=last, listed_total=total,
                        next_page=page+1 if last < total and page < 200
                        and f"docs={last+1}-{last+100}&" in text else None)
    if not year:
        return
    if source in DIRECTORY:
        check(selected(text, "ocex", DIRECTORY[source]) and selected(text, "ano", year),
              "Directorio fuera de ámbito")
        counts = re.findall(r"Total Informes:\s*(\d+)", text)
        check(len(counts) == 1 and (int(counts[0]) > 0 or not urls), "Total de informes no corroborado")
        if view is not None:
            view.update(directory_reports=int(counts[0]))
    elif source == "estado":
        for key in ("anioDesde", "anioHasta"):
            check(f'name="{key}" value="{year}"' in text, "Filtro TCu incompatible")
        markers = re.findall(r'data-paginaactual="(\d+)" data-totalpaginas="(\d+)"', text)
        check(len(markers) == 1 and int(markers[0][0]) == page <= int(markers[0][1]),
              "Página TCu incompatible")
        if view is not None:
            view["next_page"] = page + 1 if page < min(200, int(markers[0][1])) else None
    elif source == "tacpc":
        dates = re.findall(r'class="doc-date">\d\d-\d\d-(\d{4})<', text)
        check(len(dates) >= len(urls) and set(dates) == {str(year)}, "Fechas canarias incompatibles")
    elif source == "cjex":
        check(selected(text, PREFIX+"anioDictamen2016Recursos", f"01/01/{year}")
              and selected(text, PREFIX+"filtroFechasRecursos", "1")
              and all(selected(text, PREFIX+k, "0") for k in (
                  "tipoResolucionRecursos", "actoRecurridoRecursos", "tipoContrato")),
              "Filtros CJEx incompatibles")
