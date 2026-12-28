"""Conservative OCEX cover locators. Never index signatures or body text."""
import re
from urllib.parse import unquote, urlsplit

from common.release_archive import digest
from official_sources.main import norm
from .cyl import words
from .ocex import BODIES
from .source import check

VERSION = "ocex-cover-1"
SOURCES = {"cataluna", "andalucia", "valencia", "madrid"}


def identify(source, url, pages):
    cover = " ".join(pages[0].split())
    check(2 <= len(pages) <= 6 and 25 <= len(cover) <= 1400, "invalid_cover")
    file = unquote(urlsplit(url).path.split("/")[-1]).lower()
    issuer_page = next((i for i, p in enumerate(pages, 1)
                        if words(BODIES[source]) in words(p)), None)
    if source == "madrid":
        check("https://sede.camaradecuentasmadrid.org " in cover, "issuer_mismatch")
        issuer_page = 1
    check(issuer_page, "issuer_mismatch")
    number = None
    if source == "cataluna":
        hit = re.fullmatch(r"INFORME ([1-9]\d{0,3})/(20\d\d) (.+?) (?:EXERCICI|EJERCICIO) (20\d\d)", cover)
        check(hit and file in (f"{hit[2]}_{hit[1]}_ca.pdf", f"{hit[2]}_{hit[1]}_es.pdf"), "locator_mismatch")
        number, title, year = hit[1]+"/"+hit[2], hit[3], hit[4]
    elif source == "andalucia":
        hit = re.search(r"\b(FISCALIZACIÓN DE .+?)\.? EJERCICIO (20\d\d) "
                        r"\(([A-Z]{2}) (\d{2})/(20\d\d)\)", cover)
        check(hit and file == f"{hit[3].lower()}-{hit[4]}-{hit[5]}-def.pdf", "locator_mismatch")
        number, title, year = f"{hit[3]} {hit[4]}/{hit[5]}", hit[1], hit[2]
    elif source == "valencia":
        hit = re.fullmatch(re.escape(BODIES[source].upper()) + r" (INFORME DE FISCALIZACIÓN DE .+?) "
                           r"Ejercicio (20\d\d) (VOLUMEN ([IVX]+)\. Informes de fiscalización de .+)", cover)
        check(hit and file.startswith("volumen_"+hit[4].lower()+"_") and "_"+hit[2]+"_" in file,
              "locator_mismatch")
        title, year = hit[1]+" "+hit[3], hit[2]
    elif source == "madrid":
        hit = re.fullmatch(r"EJERCICIO (20\d\d) URL de verificación: \S+ CÓDIGO SEGURO DE VERIFICACIÓN "
                           r"\(CSV\): \S+ (INFORME DE LA FISCALIZACIÓN DE .+)", cover)
        check(hit and re.search(hit[1]+r"(?!\d)", file), "locator_mismatch")
        title, year = hit[2], hit[1]
    else:
        raise ValueError("unsupported_layout")
    check(12 <= len(title) <= 320 and not re.search(r"\d|[@:/=]|\b(?:firma|firmado|csv|dni|https?)\b",
                                                   norm(title)), "unsafe_title")
    check(len(re.findall(r"\b(?:ejercicio|exercici)\b", norm(cover))) == 1, "ambiguous_period")
    identity = number or digest((norm(title)+" "+year).encode())
    return dict(key=source+":cover-"+identity, parser=VERSION, authority=source, subject=title,
                report_reference=number, year=int(year), years=[int(year)], verification="cover_only",
                issuer_page=issuer_page, page=1, url=url, citation=url+"#page=1", navigation=[],
                dates=dict(approved=None, signed=None, published=None), resolution_status="not_verified",
                limits="Solo portada y ejercicio. Sin análisis de conclusiones, aprobación ni vigencia.")
