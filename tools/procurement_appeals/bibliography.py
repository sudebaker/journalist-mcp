"""Conservative first-page indexing. Never extract a holding or a party from free text."""
from urllib.parse import unquote_plus, urlsplit
import re

from audit_reports.cyl import spanish
from audit_reports.source import check
from official_sources.main import norm
from .source import BODIES, NUMBER, PADDED_NUMBER, MONTHS, CAT_NUMBER

VERSION = "appeals-header-1"
REGIONAL = {
    "tacp_md": r"resolucion[ _](\d+)-(\d{4})[ _]expediente[ _](\d+)-(\d{4}) *\.+pdf",
    "tarc_an": r"resolucion_(\d+)_(\d{2}|\d{4})_recurso_(\d+)_(\d{2}|\d{4})\.pdf",
    "tarccyl": r"\d+-resolucion (\d+)-(\d{4}) ?\.pdf",
    "tacpn": r"acuerdo (\d+)-(\d{4})\.pdf",
}
FILES = {
    **REGIONAL,
    "tacrc": (r"/tacrc/resoluciones/año (20\d\d)/recurso 0*([1-9]\d{0,5})-(20\d\d)"
              r"(?: [a-z]{2,4} 0*([1-9]\d{0,5})-(20\d\d))? \(res 0*([1-9]\d{0,5})\) "
              r"(\d\d-\d\d-20\d\d)\.pdf"),
    "tccsp": r"/(20[0-9]{2})/resolucio_num\.[_-]([1-9][0-9]*)_([0-9]{4})\.pdf$",
    "cjex": r"/R0*([1-9][0-9]*)-([0-9]{4})\.pdf/",
    "oarc": r"/([1-9][0-9]*)_([0-9]{4})/es_def/adjuntos/Resolucion([0-9]+)_([0-9]{4})\.pdf$",
    "tacpc": r"/TACP_([0-9]{4})/RES-0*([1-9][0-9]*)-([0-9]{4})-REMC-([0-9]+-[0-9]{4})\.pdf$",
}
HEADER = re.compile(r"\bresolucion (?:n[.º]+ )?([0-9]{1,6}/[0-9]{4})\b")


def regional(source, url, front, listed=None):
    path = norm(unquote_plus(urlsplit(url).path))
    file = re.fullmatch(REGIONAL[source], path.split("/")[-2 if source == "tacpn" else -1])
    refs = listed if source == "tacp_md" and listed else (file.groups() if file else ())
    check(refs, "unsupported_locator")
    number = refs[0]+"/"+("20" if len(refs[1]) == 2 else "")+refs[1]
    check(re.fullmatch(NUMBER, number), "invalid_number")
    issuer = re.escape(norm(BODIES[source]))
    if source in {"tacp_md", "tarc_an"}:
        prefix, city = (("n[.º]+ ", "en madrid, a") if source == "tacp_md"
                        else ("", "sevilla,"))
        section = r"(?:seccion [a-z]+ )?" if source == "tarc_an" else ""
        act = "(?:resolucion|acuerdo)" if source == "tacp_md" else "resolucion"
        pattern = (rf"recurso {prefix}({NUMBER}) resolucion {prefix}{number} "
                   rf"{section}{act} del {issuer} {city} (\d{{1,2}} de [a-z]+) de (\d{{4}})\b")
    elif source == "tarccyl":
        check(f"/resoluciones-ano-{file[2]}/resolucion-{file[1]}-{file[2]}.ficheros/" in path,
              "locator_mismatch")
        pattern = (rf"recurso ({NUMBER}) resolucion {number} resolucion {number}, "
                   rf"de (\d{{1,2}} de [a-z]+)(?: de (\d{{4}}))?, del {issuer},")
    else:
        pattern = (rf"{issuer} .{{1,180}}? expediente:? ({NUMBER}) acuerdo {number}, "
                   rf"de (\d{{1,2}} de [a-z]+)(?: de (\d{{4}}))?, del {issuer},")
    hit = re.match(pattern, front)
    check(hit, "header_mismatch")
    if len(refs) == 4:
        appeal = refs[2]+"/"+("20" if len(refs[3]) == 2 else "")+refs[3]
        check(hit[1] == appeal and hit[3] == number[-4:], "reference_mismatch")
    check(hit[3] in (None, number[-4:]), "date_mismatch")
    return number, hit[1], spanish(hit[2]+" de "+number[-4:]), bool(hit[3])


def catalan(url, front, pages):
    import datetime
    loc = re.search(FILES["tccsp"], url)
    header = re.match(rf".{{0,140}}?barcelona, (\d{{1,2}}) de ([a-z]+) de (20\d\d) resolucio num\.: "
                      rf"({NUMBER}) \(recurs ({CAT_NUMBER.lower()})\)", front)
    check(loc and header and loc[1] == loc[3] == header[3] and header[4] == loc[2]+"/"+loc[1],
          "locator_mismatch")
    check(any(norm(BODIES["tccsp"]) in norm(p) for p in pages), "issuer_mismatch")
    month = norm(MONTHS["tccsp"]).split().index(header[2]) + 1
    return header[4], header[5].upper(), datetime.date(int(header[3]), month, int(header[1])).isoformat(), True


def central(url, front):
    from datetime import datetime
    from urllib.parse import unquote
    file = re.fullmatch(FILES["tacrc"], unquote(urlsplit(url).path).lower())
    check(file, "unsupported_locator")
    issuer = re.escape(norm(BODIES["tacrc"]))
    header = re.search(rf"\brecurso (?:nº )?({NUMBER}) (?:c\.a\. [a-z ]{{2,55}} ({NUMBER}) )?"
                       rf"resolucion (?:nº )?({NUMBER}) (?:seccion \d{{1,2}}ª )?resolucion del {issuer} "
                       rf"en madrid, a (\d{{1,2}} de [a-z]+ de 20\d\d)\.? visto\b", front[:600])
    check(header and header.start() < 240 and len(re.findall(rf"\bresolucion (?:nº )?{NUMBER}\b",
          front[:header.end()])) == 1, "header_mismatch")
    regional = file[4]+"/"+file[5] if file[4] else None
    check(header[1] == file[2]+"/"+file[3] and header[2] == regional and
          header[3] == file[6]+"/"+file[1], "locator_mismatch")
    decided = spanish(header[4])
    check(decided.startswith(file[1]) and decided == datetime.strptime(file[7], "%d-%m-%Y").date().isoformat(),
          "date_mismatch")
    return header[3], header[1], decided, True


def identify(source, url, page, pages=(), *, listed=None):
    front = norm(page)
    if source == "tacrc":
        number, appeal, decided, explicit = central(url, front)
    elif source == "tccsp":
        number, appeal, decided, explicit = catalan(url, front, pages)
    elif source in REGIONAL:
        number, appeal, decided, explicit = regional(source, url, front, listed)
    else:
        number, appeal, decided, explicit = standard(source, url, front)
    return dict(key=f"{source}:{number}", issuer=BODIES[source], resolution=number, appeal=appeal,
                appeal_kind="review_file" if source == "tacpn" else "appeal",
                decided=decided, date_basis="header" if explicit else "day_month_and_resolution_year",
                verification="header_only", parser=VERSION, page=1, url=url, citation=url+"#page=1",
                outcome=None, buyer=None, folder=None, lot=None,
                limits="Solo cabecera. Sin revisión del fallo, expediente, partes, lotes o vigencia.")


def standard(source, url, front):
    check(norm(BODIES[source]) in front, "issuer_mismatch")
    hits = list(HEADER.finditer(front))
    check(len(hits) == 1 and hits[0].start() < 450, "ambiguous_header")
    hit = hits[0]
    number = hit[1]
    if source == "cjex":
        number = number.lstrip("0")
    check(re.fullmatch(PADDED_NUMBER if source == "oarc" else NUMBER, number), "invalid_number")
    n, year = number.split("/")
    match = re.search(FILES[source], url)
    check(match, "unsupported_locator")
    appeal = None
    if source == "oarc":
        check(match.groups() == (str(int(n)), year, str(int(n)), year), "locator_mismatch")
        refs = re.findall(r"\beb [0-9]{4}/[0-9]{1,6}\b", front)
        check(len(refs) == 1 and front[:hit.start()].strip() == refs[0], "appeal_mismatch")
        appeal = refs[0].upper()
    elif source == "tacpc":
        check(match.groups()[:3] == (year, n, year), "locator_mismatch")
        refs = [ref.replace("/", "-") for ref in
                re.findall(r"\bremc ([0-9]+[-/][0-9]{4})\b", front[:hit.start()])]
        check(refs == [match[4]], "appeal_mismatch")
        appeal = match[4]
    else:
        check(match.groups() == (n, year), "locator_mismatch")
    date = re.match(r",? de (\d{1,2} de [a-z]+)\b(?: de (\d{4})\b)?", front[hit.end():])
    check(date and date[2] in (None, year), "ambiguous_date")
    decided = spanish(date[1] + " de " + year)
    if source == "cjex":
        check(date[1] + " de " + year in front[hit.end():hit.end()+160], "date_mismatch")
    return number, appeal, decided, bool(date[2])


def madrid_listing(root, sha, url):
    """The old filename identifies only the appeal. Bind the complete URL to both numbers."""
    from lxml import html
    from urllib.parse import urljoin
    from audit_reports.listings import MAX_LIST
    from common.release_archive import digest

    path = root/(sha+".listing")
    check(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_LIST, "listing_required")
    body = path.read_bytes()
    check(digest(body) == sha, "listing_mismatch")
    anchors = html.fromstring(body.decode("utf8")).xpath("//a[@href]")
    rows = [a for a in anchors if urljoin("https://www.comunidad.madrid", a.get("href")) == url]
    check(len(rows) == 1, "ambiguous_listing")
    labels = rows[0].find_class("buscador-resoluciones-result__link-text")
    check(len(labels) == 1, "ambiguous_listing")
    hit = re.fullmatch(r"resolucion (\d+)-(20\d\d) — expediente (\d+)-(20\d\d)", norm(labels[0].text_content()))
    check(hit and urlsplit(url).path.endswith(f"/expte_{hit[3]}-{hit[4]}_resolucion_web.pdf"),
          "reference_mismatch")
    return hit.groups()
