"""Fixed public entry points and per-publisher candidate boundaries."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import quote, urljoin

from .source import check
from .archives import ANNUAL, annual_content, validate_archive
from .history import FILTERS, PAGED, same_view, validate, view_url

NAME = r"(?:[a-zA-Z0-9._+(),-]|%(?!2[fFeE]|5[cC]|25|0[0-9A-Fa-f])[0-9a-fA-F]{2})+"
UUID = r"[a-f0-9-]{36}"
CARDS = {"asturias", "cyl", "cataluna", "clm", "balears", "oarc"}
CAPTURES = {"cjex", "balears", "tacrc"}
MAX_LIST = 2 * 1024**2

# Each expression is matched against the entire URL. Directory and issuer may differ.
LISTINGS = {
    "asturias": (
        "https://sindicastur.es/",
        r"https://sindicastur\.es/informe/[0-9]{4}-[0-9]{1,6}/",
        "ocex",
    ),
    "tacpc": (
        "https://www.gobiernodecanarias.org/hacienda/contratacion/tacp/visor_resoluciones/index.jsp",
        r"https://www\.gobiernodecanarias\.org/cmsgob1/export/sites/hacienda/contratacion/tacp/"
        r"TACP_[0-9]{4}/[a-zA-Z0-9_.-]+\.pdf",
        "appeals",
    ),
    "cyl": (
        "https://www.consejodecuentas.es/es/informes/informes",
        r"https://www\.consejodecuentas\.es/es/informes/informes/"
        r"[a-z0-9-]+",
        "ocex",
    ),
    "estado": (
        "https://www.tcu.es/es/fiscalizacion/actividad-fiscalizadora/resultados-de-las-fiscalizaciones/",
        r"https://www\.tcu\.es/export/sites/portal/repositorio2/INFORME/"
        r"[0-9]{4}/I[0-9]+\.pdf",
        "ocex",
    ),
    "navarra": (
        "https://camaradecomptos.navarra.es/es/actividad/informes",
        r"https://camaradecomptos\.navarra\.es/sites/default/files/assets/files/informes/"
        r"(?i:informe)" + NAME + r"\.pdf",
        "ocex",
    ),
    "madrid": (
        "https://www.camaradecuentasmadrid.org/pag/informes/",
        r"https://www\.camaradecuentasmadrid\.org/admin/uploads/"
        r"(?i:if-|informe)" + NAME + r"\.pdf",
        "ocex",
    ),
    "cataluna": (
        "https://www.sindicatura.cat/es/darrers-informes",
        r"https://www\.sindicatura\.cat/es/-/"
        r"[0-9]+/[0-9]{4}-" + NAME,
        "ocex",
    ),
    "galicia": (
        "https://www.ccontasgalicia.es/gl/menus-consello/fiscalizacion/informes",
        r"https://www\.ccontasgalicia\.es/sites/consello_de_contas/files/contents/documents/"
        r"[0-9]{4}/(?!(?i:.*(?:resumo|resumen|executivo)))" + NAME + r"\.pdf",
        "ocex",
    ),
    "clm": (
        "https://camaradecuentasclm.es/",
        r"https://camaradecuentasclm\.es/informe/"
        r"[a-z0-9-]+/",
        "ocex",
    ),
    "euskadi": (
        "https://hkee-tvcp.eus/publicaciones/informes-y-notas-de-prensa/",
        r"https://hkee-tvcp\.eus/wp-content/uploads/"
        r"(?!(?i:.*(?:nota|certificado|ziurtagiria|prensa)))" + NAME + r"\.pdf",
        "ocex",
    ),
    "canarias": (
        "https://acuentascanarias.org/",
        r"https://acuentascanarias\.org/informes/"
        r"[0-9]{4}/" + NAME + r"\.pdf",
        "ocex",
    ),
    "aragon": (
        "https://www.camaracuentasaragon.es/informes-de-fiscalizacion/",
        r"https://www\.camaracuentasaragon\.es/wp-content/uploads/"
        r"[0-9]{4}/[0-9]{2}/PF(?!.*_RD)" + NAME + r"\.pdf",
        "ocex",
    ),
    "andalucia": (
        "https://asocex.es/informes/",
        r"https://www\.ccuentas\.es/sites/default/files/"
        r"[0-9]{4}-[0-9]{2}/" + NAME + r"-DEF\.pdf",
        "ocex",
    ),
    "valencia": (
        "https://asocex.es/informes/",
        r"https://www\.sindicom\.es/public/Attachment/"
        r"[0-9]{4}/[0-9]{2}/" + NAME + r"_(?:cas_firmado|val_signat)\.pdf",
        "ocex",
    ),
    "balears": (
        "https://www.sindicaturaib.org/transparencia/informes",
        r"https://www\.sindicaturaib\.org/transparencia/informes"
        r"\?search=[0-9]+",
        "ocex",
    ),
    "tacpa": (
        "https://gd.aragon.es/cgi-bin/ACTA/BRSCGI?CMD=VERLST&BASE=ACTA&docs=1-100&SEC=ACTA_PUBL&SORT=-FEPU,-FERE,-NUME&SEPARADOR=&TEMA-C=&NUME-C=&OP1=Y&TIPO-C=&SENA-C=&@FEPU-GE=20180101&@FERE-LE=lafechaxx",
        r"https://gd\.aragon\.es/cgi-bin/ACTA/BRSCGI\?CMD=VEROBJ\&MLKOB="
        r"[0-9]{1,20}",
        "appeals",
    ),
    "tacgal": (
        "https://tacgal.xunta.gal/sixtacweb/resolucions/?locale=gl",
        r"https://tacgal\.xunta\.gal/sixtacweb/resolucions/download/"
        r"[0-9]{1,12}/",
        "appeals",
    ),
    "tacp_md": (
        "https://www.comunidad.madrid/info/tacp/resoluciones",
        r"https://www\.comunidad\.madrid/info/docs/"
        r"(?:[0-9]{4}/Resoluci|documents/(?i:resoluci|expte?|expediente))" + NAME + r"\.pdf(?:\?VersionId=[\w.-]+)?",
        "appeals",
    ),
    "tarc_an": (
        "https://www.juntadeandalucia.es/organismos/tarc/servicios/resoluciones.html",
        r"https://www\.juntadeandalucia\.es/sites/default/files/"
        r"[0-9]{4}-[0-9]{2}/(?i:resoluci)" + NAME + r"\.pdf",
        "appeals",
    ),
    "tccsp": (
        "https://contractacio.gencat.cat/ca/contacte/tccsp/cercador-resolucions/",
        r"https://contractacio\.gencat\.cat/\.content/contacte/tccsp/resolucions/"
        r"[0-9]{4}/resolucio" + NAME + r"\.pdf",
        "appeals",
    ),
    "tarccyl": (
        "https://www.cccyl.es/es/tribunal-administrativo-recursos-contractuales-castilla-leo/resoluciones/resoluciones-ano-2026",
        r"https://www\.cccyl\.es/es/tribunal-administrativo-recursos-contractuales-castilla-leo/resoluciones/resoluciones-ano-2026/"
        r"resolucion-[0-9]+-2026\.ficheros/[0-9]+-Resoluci" + NAME + r"\.pdf",
        "appeals",
    ),
    "tacpn": (
        "https://portalcontratacion.navarra.es/es/todos-acuerdos",
        r"https://portalcontratacion\.navarra\.es/documents/880958/(?:0|1690342)/"
        r"Acuerdo" + NAME + r"\.pdf/" + UUID + r"(?:\?t=[0-9]+)?",
        "appeals",
    ),
    "oarc": (
        "https://www.contratacion.euskadi.eus/y96aResolucionesWar/busqueda/buscarListado?anio=2026&idSubcriterio=",
        r"https://www\.contratacion\.euskadi\.eus/w32-kpeoarc/es/contenidos/resolucion_oarc/"
        r"[0-9]+_2026/es_def/index\.shtml",
        "appeals",
    ),
    "tacrc": (
        "https://www.hacienda.gob.es/es-ES/Areas%20Tematicas/Contratacion/TACRC/Paginas/BuscadordeResoluciones.aspx",
        r"https://www\.hacienda\.gob\.es/(?i:TACRC/Resoluciones/A%C3%B1o%20[0-9]{4}/Recurso%20)" + NAME + r"\.pdf",
        "appeals",
    ),
    "cjex": (
        "https://www.juntaex.es/cjex/resoluciones-de-recursos",
        r"https://www\.juntaex\.es/documents/77055/33562668/"
        r"RI?[0-9]+-[0-9]{4}\.pdf/" + UUID + r"\?version=[0-9.]+&t=[0-9]+&download=true",
        "appeals",
    ),
}


# Additional direct files in the association directory. Host and issuer path remain fixed.
EXTRA = {
    "asturias": r"https://sindicastur\.es/informe/[a-z0-9][a-z0-9-]{1,250}/",
    "valencia": (r"https://www\.sindicom\.gva\.es/public/Attachment/[0-9]{4}/[0-9]{2}/"
                 + NAME + r"_(?:cas_firmado|val_signat)\.pdf"),
    "cataluna": (r"https://www\.sindicatura\.cat/documents/36414/85841/[0-9]{4}_[0-9]+_(?:ca|es)\.pdf"
                 r"(?:/" + UUID + r"(?:\?version=[0-9.]+&t=[0-9]+)?)?"),
    "clm": r"https://camaradecuentasclm\.es/wp-content/uploads/[0-9]{4}/[0-9]{2}/" + NAME + r"\.pdf",
    "andalucia": r"https://www\.ccuentas\.es/files/reports/complete/" + NAME + r"(?i:\.pdf)",
    "canarias": (r"https://acuentascanarias\.org/(?:informes/[0-9]{4}|wp-content/uploads/"
                 r"[0-9]{4}/[0-9]{2})/" + NAME + r"(?i:\.pdf)"),
    "aragon": (r"https://www\.camaracuentasaragon\.es/wp-content/uploads/[0-9]{4}/[0-9]{2}/"
               r"(?!.*_RD)(?i:(?:[0-9]+_)?(?:informe|pf))" + NAME + r"\.pdf"),
    "madrid": r"https://www\.camaradecuentasmadrid\.org/admin/uploads/[0-9]+-if-" + NAME + r"\.pdf",
}


def is_card(source, url):
    return source in CARDS and not (source in {"cataluna", "clm"} and re.fullmatch(EXTRA[source], url))


SERIES = {"oarc", "tarccyl"}
YEARS = range(2023, 2027)


def listing(source, year=None, page=1):
    url, pattern, _ = LISTINGS[source]
    check(year is None or (source in SERIES | FILTERS.keys() and year in YEARS), "Serie no admitida")
    check(page == 1 or (source in PAGED and 2 <= page <= 200), "Página no admitida")
    if year and source in EXTRA:
        pattern = "(?:" + pattern + "|" + EXTRA[source] + ")"
    if source in SERIES:
        value = str(year or 2026)
        url = url.replace("2026", value)
        pattern = pattern.replace("2026", value)
        if page > 1:
            url += f".nodos,{10 * (page - 1)},10"
    elif source in PAGED or source in ANNUAL:
        url = view_url(source, url, year, page)
    return url, pattern


def admissible(source, url, year=None):
    if source == "andalucia" and year is None:
        from .andalucia import HOST, PATH
        if re.fullmatch(re.escape(HOST) + PATH, url):
            return True
    if year is None and source in EXTRA and re.fullmatch(EXTRA[source], url):
        return True
    years = YEARS if source in SERIES and year is None else (year,)
    return any(re.fullmatch(listing(source, y)[1], url) for y in years)


def card_url(source, url):
    check(admissible(source, url), "Ficha incompatible")
    # Same issuer and document key, canonical prefix published by OARC (308).
    return url.replace("/w32-kpeoarc/", "/webkpe00-kpeoarc/") if source == "oarc" else url


class Links(HTMLParser):
    def __init__(self, source, card=None, year=None, page=1):
        super().__init__()
        self.source = source
        self.base, self.pattern = listing(source, year, page)
        self.next_page = None
        self.next_url = (listing(source, year, page + 1)[0]
                         if source in PAGED - {"estado","tacpa"} and page < 200 and not card else None)
        self.page = page
        self.year = year
        self.anchor = None
        self.urls = {}
        if card:
            self.base = card_url(source, card)
            self.pattern = attachment(source, card)

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        self.anchor = None
        fields = dict(attrs)
        href = (fields.get("href") or "").strip()
        if self.source == "tacgal" and "descargaDocumento" in (fields.get("class") or "").split():
            key = fields.get("id") or ""
            if re.fullmatch("[0-9]{1,12}", key):
                href = f"/sixtacweb/resolucions/download/{key}/"
        if self.source == "tacpa" and fields.get("title") == "Acuerdo completo":
            match = re.fullmatch(r"javascript:Abrirobjeto\('MLKOB=([0-9]{1,20})'\)", href)
            if match:
                href = "?CMD=VEROBJ&MLKOB=" + match[1]
        if self.source == "cataluna":
            href = href.partition("?redirect=")[0]
        if self.source == "asturias" and href.endswith("#informe-definitivo"):
            href = href.removesuffix("#informe-definitivo")
        if self.source == "tacrc":
            href = quote(href, safe=":/%._-")
        if href and len(href) <= 1024:
            dest = urljoin(self.base, href)
            if self.next_url and same_view(dest, self.next_url):
                self.next_page = self.page + 1
            if self.source == "tarccyl" and ".ficheros/" in dest and dest.startswith(
                    self.base.split("resoluciones-ano-")[0] + "resoluciones-ano-"):
                check(dest.startswith(self.base.split(".nodos")[0] + "/"), "Listado de ejercicios mezclados")
            if re.fullmatch(self.pattern, dest):
                self.anchor = dest
                self.urls.setdefault(dest, None)
                check(len(self.urls) <= (1000 if self.source == "euskadi" else 500), "Listado excesivo")


    def handle_endtag(self, tag):
        if tag == "a":
            self.anchor = None

    def handle_data(self, data):
        if self.anchor and self.source == "tarc_an" and self.year:
            match = re.search(r"\b[0-9]+/(20[0-9]{2})\b", data)
            if match and int(match[1]) != self.year:
                self.urls[self.anchor] = int(match[1])


def delivery(source, url):
    if source == "tccsp":
        check(admissible(source, url), "invalid_reference")
        return url.replace("https://contractacio.gencat.cat/.content/",
                           "https://contractacio.gencat.cat/web/.content/", 1)
    return url


def attachment(source, card):
    check(admissible(source, card), "Ficha incompatible")
    if source == "oarc":
        key = card.split("/")[-3]
        return (r"https://www\.contratacion\.euskadi\.eus/webkpe00-kpeoarc/es/contenidos/"
                + "resolucion_oarc/" + key + "/es_def/adjuntos/" + NAME + r"\.pdf")
    if source == "asturias":
        return r"https://sindicastur\.es/wp-content/uploads/20\d\d/\d\d/[A-Za-z0-9._-]+\.pdf"
    if source == "cyl":
        return re.escape(card) + r"\.ficheros/[0-9]+-" + NAME + r"\.pdf"
    raise ValueError("Ficha de revisión manual")


def references(source, body, card=None, *, year=None, page=1, view=None):
    check(0 < len(body) <= MAX_LIST, "Listado incompatible")
    if source == "oarc" and not card:
        records = json.loads(body)
        check(isinstance(records, list) and 0 < len(records) <= 500, "Listado incompatible")
        urls = {}
        for record in records:
            url = record.get("urlFichaResolucion") if isinstance(record, dict) else None
            check(isinstance(url, str) and url.lower().startswith("https://"), "Ficha inválida")
            url = "https://" + url[8:]
            check(admissible(source, url, year or 2026), "Ficha incompatible")
            key = url.split("/")[-3].split("_")[0]
            date = record.get("fechaResolucion")
            if date is not None:
                check(isinstance(date, str) and date.endswith(f"/{year or 2026}"), "Fecha incompatible")
            number = record.get("numResolucion")
            if number is not None:
                check(isinstance(number, str) and re.fullmatch(
                    rf"0*{key}/{year or 2026}", number), "Número de resolución incompatible")
            urls[url] = None
        return urls
    check(b"</html>" in body.lower(), "Página incompleta")
    if card and source == "asturias":
        # Read only the final report's viewer configuration. Never execute scripts.
        blocks = body.decode("utf8").split('class="vc_tta-panel-heading"')
        targets = []
        for block in blocks[1:]:
            title = block.split("</h4>")[0]
            if not re.search(r">\s*Informe definitivo\s*<", title, re.I):
                continue
            configs = re.findall(r'window\.option_df_\d+\s*=\s*(\{[^{}]{1,2048}\});', block)
            check(len(configs) == 1, "Visor ambiguo")
            target = json.loads(configs[0]).get("source")
            check(isinstance(target, str) and re.fullmatch(attachment(source, card), target), "Visor incompatible")
            targets.append(target)
        check(len(targets) == 1, "Informe definitivo ambiguo")
        return {targets[0]: None}
    if source == "tarccyl":
        markers = re.findall(rb'<span class="cmNavPage">([0-9]+)</span>', body)
        check(markers and set(markers) == {str(page).encode()}, "Página distinta de la solicitada")
    links = Links(source, card, year, page)
    text = body.decode("utf-8", errors="replace")
    links.feed(annual_content(source, text, year) if year else text)
    links.close()
    validate(source, text, year, page, links.urls)
    if view is not None and source in PAGED:
        view["next_page"] = links.next_page
    validate_archive(source, text, year, page, links.urls, view)
    check(links.urls or (view is not None and view.get("directory_reports") == 0),
          "Sin referencias reconocibles")
    return links.urls


def document(source, body):
    """TACGal sometimes serves the original upload envelope as application/pdf."""
    if source != "tacgal" or body.startswith(b"%PDF-"):
        return body
    boundary, _, rest = body.partition(b"\r\n")
    check(re.fullmatch(rb"--[a-zA-Z0-9_-]{10,70}", boundary), "Separador incompatible")
    headers, sep, payload = rest.partition(b"\r\n\r\n")
    end = b"\r\n" + boundary + b"--\r\n"
    check(sep and re.fullmatch(
        rb'Content-Disposition: form-data; name="file"; filename="[^"\r\n]{1,512}\.pdf"\r\n'
        rb'Content-Type: application/pdf', headers, re.I)
        and payload.endswith(end) and payload.count(boundary) == 1, "Adjunto ambiguo o incompleto")
    return payload[:-len(end)]
