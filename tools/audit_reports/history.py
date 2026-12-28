"""Public filters verified on the listing itself. A page is never a full inventory."""
import re
from urllib.parse import parse_qs, urlsplit

from .source import check
from .archives import ANNUAL, archive_url

PAGE_FILTERS = {"navarra": "publication", "tacp_md": "resolution",
           "tccsp": "resolution", "tarc_an": "resolution"}
FILTERS = PAGE_FILTERS | ANNUAL
PAGED = set(PAGE_FILTERS) | {"estado", "tacpa", "tarccyl", "cyl", "galicia", "tacgal", "tacpn"}
CAT_PAGE = "page74bdffe4-cd83-11ea-a60c-005056924a59"
PORTLET = "com_liferay_asset_publisher_web_portlet_AssetPublisherPortlet_INSTANCE_bJBLb1tjplPX"


def view_url(source, base, year, page):
    if source in ANNUAL or source == "tacpa":
        check(source != "estado" or page == 1 or year, "La paginación TCu requiere año")
        return archive_url(source, base, year, page)
    if source == "tccsp":
        query = ""
        if year:
            query = f"datainf=01%2F01%2F{year}&datasup=31%2F12%2F{year}"
        if page > 1:
            query += ("&" if query else "") + f"{CAT_PAGE}={page}&"
            if year:
                query += f"datasup=31%2F12%2F{year}"
            query += "&googleoff=1"
        return base + "index.html?" + query if query else base
    if year and source in FILTERS:
        query = {"navarra": f"field_fecha_publicacion_value={year}", "tacp_md": f"anio={year}",
                 "tarc_an": (f"date-year=2&field_res_num_fecha_fecha_value={year}-01-01"
                             f"&field_res_num_fecha_fecha_value_1={year}-12-31")}[source]
        base += "?" + query
    if page == 1:
        return base
    if source == "cyl":
        return base + f".nodos,{20*(page-1)},20"
    if source == "tacpn":
        return (f"{base}?p_p_id={PORTLET}&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view"
                f"&_{PORTLET}_delta=20&p_r_p_resetCur=false&_{PORTLET}_cur={page}")
    return base + ("&" if "?" in base else "?") + f"page={page-1}"


def same_view(actual, expected):
    if actual == expected:
        return True
    # The Catalan paginator repeats the upper date on subsequent pages.
    if CAT_PAGE not in expected or actual.partition("?")[0] != expected.partition("?")[0]:
        return False

    def params(url):
        return {k: set(v) for k, v in parse_qs(urlsplit(url).query, keep_blank_values=True).items()}

    return params(actual) == params(expected)


MARKERS = {
    "cyl": r'<span class="cmNavPage">([0-9]+)</span>',
    "galicia": r'<li class="pager-current[^"]*">([0-9]+)</li>',
    "tacpn": r'title="Página ([0-9]+) de [0-9]+"',
    "tacgal": r'class="active page-item"><span class="page-link">([0-9]+)<',
    "tccsp": r'class="actiu2" title="Vés a la pàgina ([0-9]+)"',
    "tarc_an": r'class="page-item simp-el active">\s*<span class="page-link">([0-9]+)<',
}


def validate(source, text, year, page, urls):
    if source in ANNUAL or source == "tacpa" or source not in PAGED or source == "tarccyl" or (not year and page == 1):
        return
    if source in ("navarra", "tacp_md"):
        markers = {int(n)+1 for n in re.findall(r'href="[^"]*[?;]page=([0-9]+)"[^>]*aria-current="page"', text)}
    else:
        markers = {int(n) for n in re.findall(MARKERS[source], text)}
    check(markers == {page}, "Página no corroborada")
    if not year:
        return
    if source == "tccsp":
        check(re.search(fr'name="datainf"[^>]*value="01/01/{year}"', text)
              and re.search(fr'name="datasup"[^>]*value="31/12/{year}"', text)
              and all(f"/resolucions/{year}/" in u for u in urls), "Intervalo incompatible")
        return
    if source == "tarc_an":
        for suffix, date in (("", "01-01"), ("_1", "12-31")):
            check(f'name="field_res_num_fecha_fecha_value{suffix}" value="{year}-{date}"' in text,
                  "Intervalo incompatible")
    else:
        name = "anio" if source == "tacp_md" else "field_fecha_publicacion_value"
        check(re.search(fr'name="{name}"[^>]*value="{year}"', text), "Filtro no corroborado")
    dates = re.findall(r'<time datetime="([0-9]{4})-', text)
    check(len(dates) >= len(urls) and set(dates) == {str(year)}, "Fechas incompatibles")
