"""Conservative first-page indexing. Never extract a holding or a party from free text."""
from urllib.parse import unquote_plus, urlsplit
import re

from audit_reports.cyl import spanish
from audit_reports.source import check
from official_sources.main import norm
from .source import BODIES, NUMBER, PADDED_NUMBER

VERSION = "appeals-header-1"
REGIONAL = {
    "tacp_md": r"resolucion (\d+)-(\d{4}) expediente (\d+)-(\d{4}) *\.+pdf",
    "tarc_an": r"resolucion_(\d+)_(\d{4})_recurso_(\d+)_(\d{4})\.pdf",
    "tarccyl": r"\d+-resolucion (\d+)-(\d{4})\.pdf",
    "tacpn": r"acuerdo (\d+)-(\d{4})\.pdf",
}
FILES = {
    **REGIONAL,
    "cjex": r"/R0*([1-9][0-9]*)-([0-9]{4})\.pdf/",
    "oarc": r"/([1-9][0-9]*)_([0-9]{4})/es_def/adjuntos/Resolucion([0-9]+)_([0-9]{4})\.pdf$",
    "tacpc": r"/TACP_([0-9]{4})/RES-0*([1-9][0-9]*)-([0-9]{4})-REMC-([0-9]+-[0-9]{4})\.pdf$",
}
HEADER = re.compile(r"\bresolucion (?:n[.º]+ )?([0-9]{1,6}/[0-9]{4})\b")


def regional(source, url, front):
    path = norm(unquote_plus(urlsplit(url).path))
    file = re.fullmatch(REGIONAL[source], path.split("/")[-2 if source == "tacpn" else -1])
    check(file, "unsupported_locator")
    number = file[1]+"/"+file[2]
    check(re.fullmatch(NUMBER, number), "invalid_number")
    issuer = re.escape(norm(BODIES[source]))
    if source in {"tacp_md", "tarc_an"}:
        prefix, city = (("n[.º]+ ", "en madrid, a") if source == "tacp_md"
                        else ("", "sevilla,"))
        section = r"(?:seccion [a-z]+ )?" if source == "tarc_an" else ""
        pattern = (rf"recurso {prefix}({NUMBER}) resolucion {prefix}{number} "
                   rf"{section}resolucion del {issuer} {city} (\d{{1,2}} de [a-z]+) de (\d{{4}})\b")
    elif source == "tarccyl":
        check(f"/resoluciones-ano-{file[2]}/resolucion-{file[1]}-{file[2]}.ficheros/" in path,
              "locator_mismatch")
        pattern = (rf"recurso ({NUMBER}) resolucion {number} resolucion {number}, "
                   rf"de (\d{{1,2}} de [a-z]+), del {issuer},")
    else:
        pattern = (rf"{issuer} .{{1,180}}? expediente ({NUMBER}) acuerdo {number}, "
                   rf"de (\d{{1,2}} de [a-z]+), del {issuer},")
    hit = re.match(pattern, front)
    check(hit, "header_mismatch")
    if len(file.groups()) == 4:
        check(hit[1] == file[3]+"/"+file[4] and hit[3] == file[2], "reference_mismatch")
    return number, hit[1], spanish(hit[2]+" de "+file[2]), len(file.groups()) == 4


def identify(source, url, page):
    front = norm(page)
    if source in REGIONAL:
        number, appeal, decided, explicit = regional(source, url, front)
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
        refs = re.findall(r"\bremc ([0-9]+-[0-9]{4})\b", front[:hit.start()])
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
