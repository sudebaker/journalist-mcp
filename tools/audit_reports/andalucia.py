"""Current departmental catalogue. Full reports only, never the nearby summary."""
import re
from .listings import MAX_LIST
from .source import check
from .cyl import words
from .historical import record
from common.release_archive import digest

HOST = "https://www.ccuentas.es"
CATALOG = (r"https://www\.ccuentas\.es/(?:organismos-y-empresas-publicas|corporaciones-locales)"
           r"\?field_ejercicio_year_inf_value=20[0-9]{2}(?:&page=[1-9][0-9]?)?")
PATH = r"/sites/default/files/20[0-9]{2}-(?:0[1-9]|1[012])/[a-zA-Z0-9_-]{1,200}\.pdf"


def links(body):
    check(0 < len(body) <= MAX_LIST, "listing_size")
    rows = re.findall(r'<div class="ejercicio-informe-fiscalizacion">([A-Z]{2} \d\d/20\d\d)</div>\s*'
                      r'<div class="informe-completo-fiscalizacion">\s*<a class="icono-descarga" href="\s*('
                      + PATH + r')\s*"', body.decode("utf8"))
    result = {HOST + target: code for code, target in rows}
    check(result and len(result) == len(rows) == len(set(result.values())), "ambiguous_listing")
    return result


def identify(root, sha, url, pages):
    path = root/(sha+".listing")
    check(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_LIST, "missing_listing")
    body = path.read_bytes()
    check(digest(body) == sha, "listing_mismatch")
    ref = links(body).get(url)
    check(ref and len(pages) >= 3, "missing_reference")
    cover, index = (" ".join(p.split()) for p in (pages[0], pages[2]))
    check(all(re.findall(r"\(([A-Z]{2} \d\d/20\d\d)\)", text) == [ref] for text in (cover, index)),
          "reference_mismatch")
    hit = re.search(r"((?:FISCALIZACIÓN|REVISIÓN) [A-ZÁÉÍÓÚÜÑ.,() ]{10,300}) Ejercicio (20\d\d)\b", cover)
    check(hit and words(hit[0]) in words(index) and "El Pleno de la Cámara de Cuentas de Andalucía" in index,
          "heading_mismatch")
    return record("andalucia", url, hit[1], 1, 3, year=int(hit[2]), ref=ref, corroboration_page=3)
