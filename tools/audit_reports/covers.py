"""Conservative OCEX cover locators. Never index signatures or body text."""
import re
from urllib.parse import unquote, urlsplit

from common.release_archive import digest
from official_sources.main import norm
from .cyl import words
from .ocex import BODIES
from .source import check

VERSION = "ocex-cover-1"
SOURCES = set(BODIES) - {"balears"}


def identify(source, url, pages):
    cover = " ".join(pages[0].split())
    check(2 <= len(pages) <= ({"clm": 12, "madrid": 10}.get(source, 8)) and 25 <= len(cover) <= 1400, "invalid_cover")
    file = unquote(urlsplit(url).path.split("/")[-1]).lower()
    issuer_page = next((i for i, p in enumerate(pages, 1)
                        if words(BODIES[source]) in words(p)), None)
    if source == "euskadi" and not issuer_page:
        issuer_page = next((i for i, p in enumerate(pages, 1)
                            if "herrikontueneuskalepaitegia" in words(p)), None)
    if source == "madrid":
        check("https://sede.camaradecuentasmadrid.org " in cover, "issuer_mismatch")
        issuer_page = 1
        if file.endswith(".pdf") and "-cuenta-general-cm-" in file and cover.count("EJERCICIO ") > 1:
            from .historical import account
            return account(url, pages)
    check(issuer_page, "issuer_mismatch")
    if source == "euskadi" and cover.startswith("Hauteskundekontabilitateei "):
        from .historical import opinion
        return opinion(url, pages, issuer_page)
    if ((source == "clm" and "Ejercicio" not in cover) or
            (source == "galicia" and (cover.startswith("EXERCICIO ") or cover.partition(" Cod. Validación:")[0].endswith("]")))):
        from .historical import repeated
        return repeated(source, url, pages, issuer_page)
    if source == "aragon" and "ejercicio" not in norm(cover):
        from .historical import record
        hit = re.fullmatch(r"(.+?) Informe de fiscalización (.+)", cover)
        check(hit and words(hit[1]) == words(BODIES[source]) and
              words(pages[1]).startswith(words("Informe de fiscalización "+hit[2]+" El Consejo")) and
              file.startswith("informe-definitivo-") and
              words(re.sub(r"(-\d+)?\.pdf$", "", file.removeprefix("informe-definitivo-"))) in words(hit[2])
              and len(file) > 40, "index_mismatch")
        return record(source, url, hit[2], 1, issuer_page, corroboration_page=2)
    number = None
    if source == "cataluna":
        if re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", file):
            file = urlsplit(url).path.split("/")[-2].lower()
        hit = re.fullmatch(r"INFORME ([1-9]\d{0,3})/(20\d\d) (.+?) (?:EXERCICI|EJERCICIO) (20\d\d)", cover)
        check(hit and file in (f"{hit[2]}_{hit[1]}_ca.pdf", f"{hit[2]}_{hit[1]}_es.pdf"), "locator_mismatch")
        number, title, year = hit[1]+"/"+hit[2], hit[3], hit[4]
    elif source == "andalucia":
        hit = re.search(r"\b(FISCALIZACIÓN DE .+?)\.? EJERCICIO (20\d\d) "
                        r"\(([A-Z]{2}) (\d{2})/(20\d\d)\)", cover)
        check(hit and file == f"{hit[3].lower()}-{hit[4]}-{hit[5]}-def.pdf", "locator_mismatch")
        number, title, year = f"{hit[3]} {hit[4]}/{hit[5]}", hit[1], hit[2]
    elif source == "valencia":
        volume = re.search(r"(?m)^VOLUMEN [IVX]+\. ", pages[0])
        if volume:
            block = re.split(r"\n\s*\n", pages[0][volume.start():], maxsplit=1)
            if len(block) > 1 and block[1].strip():
                check(len(pages) >= 3 and words(block[0]) in words(pages[2]), "volume_mismatch")
                cover = " ".join((pages[0][:volume.start()] + block[0]).split())
        hit = re.fullmatch(re.escape(BODIES[source].upper()) + r" (INFORME DE FISCALIZACIÓN DE .+?) "
                           r"Ejercicio (20\d\d) (VOLUMEN ([IVX]+)\. Informes de fiscalización de .+)", cover)
        check(hit and "_"+hit[2]+"_" in file and (
            file.startswith("volumen_"+hit[4].lower()+"_") or (
                file.startswith("informes_fiscalizacion_") and len(pages) >= 3
                and words(hit[3]) in words(pages[2]))),
              "locator_mismatch")
        title, year = hit[1]+" "+hit[3], hit[2]
    elif source == "madrid":
        hit = re.fullmatch(r"EJERCICIO (20\d\d) URL de verificación: \S+ CÓDIGO SEGURO DE VERIFICACIÓN "
                           r"\(CSV\): \S+ (INFORME DE LA FISCALIZACIÓN DE .+)", cover)
        if not hit:
            old = re.match(r"(INFORME DE FISCALIZACIÓN DE .+?) EJERCICIO (20\d\d) URL de verificación: "
                           r"https://sede\.camaradecuentasmadrid\.org ", cover)
            check(old and "-"+old[2]+"-" in file and
                  norm(pages[1]).startswith("aprobado por acuerdo del consejo de la camara de cuentas "),
                  "locator_mismatch")
            title, year = old[1], old[2]
        else:
            check(re.search(hit[1]+r"(?!\d)", file), "locator_mismatch")
            title, year = hit[2], hit[1]
    elif source == "galicia":
        ref = re.match(r"Actuación \[(\d{7})-(\d{2})\]", cover, re.I)
        hit = re.search(r"\b(INFORME DE FISCALIZACIÓN .+?) EXERCICIO (20\d\d)$", cover)
        check(ref and hit and file.startswith(ref[1]+"_"+ref[2]+"_"), "locator_mismatch")
        number, title, year = ref[1]+"-"+ref[2], hit[1], hit[2]
    elif source == "canarias":
        hit = re.match(r"(INFORME DE FISCALIZACIÓN .+?), EJERCICIO (20\d\d)\.? (\d{1,2} DE [A-Z]+ DE 20\d\d) ", cover)
        check(hit and (file.endswith(hit[3][-4:]+".pdf") or
                       re.fullmatch(r"\d+__id\d{2}20\d\d\.pdf", file)) and len(pages) >= 3
              and norm(pages[2]).startswith(norm(hit[1]+", EJERCICIO "+hit[2])), "locator_mismatch")
        title, year = hit[1], hit[2]
    elif source == "clm":
        hit = re.fullmatch(r"(?:Informe )?(Informe definitivo de fiscalización .+?) Ejercicio (20\d\d)", cover)
        check(hit and "_"+hit[2]+"_" in file, "locator_mismatch")
        title, year = hit[1], hit[2]
    elif source == "asturias":
        hit = re.match(r"(SOBRE .+?) EJERCICIO (20\d\d) Cód\. Validación:", cover)
        check(hit and file.endswith(hit[2][-2:]+".pdf") and "https://sindicastur.sedelectronica.es/" in cover,
              "locator_mismatch")
        title, year = hit[1], hit[2]
    elif source == "euskadi":
        hit = re.match(r"(.+? Udala Ayuntamiento de (.+?)) (20\d\d) Baliozkotze Kod\.:", cover)
        if not hit:
            hit = re.fullmatch(r"Fiskalizazio Txostena Informe de Fiscalización (.+? Udala Ayuntamiento de (.+?)) (20\d\d)", cover)
            check(hit and file == norm(hit[2])+"-"+hit[3]+"sin.pdf", "locator_mismatch")
        else:
            check(file == norm(hit[2])+"-"+hit[3]+".pdf", "locator_mismatch")
        title, year = hit[1], hit[3]
    elif source == "navarra":
        hit = re.search(r" ADMINISTRACIÓN LOCAL (.+?), (20\d\d)$", cover)
        if not hit:
            hit = re.search(r" Administración Local (.+?), (20\d\d)$", cover)
            check(hit and len(pages) >= 3 and re.fullmatch(r"informecomptos\d{4}firmado\.pdf", file),
                  "locator_mismatch")
            def heading(text):
                return words(re.sub(r"\ben (?:los|las) ", "en ", norm(text)))

            topic = re.fullmatch(r"(.+?) del (Ayuntamiento de .+)", hit[1])
            if heading(hit[1]+" "+hit[2]) in heading(pages[1])[:360]:
                topic = None
            if topic:
                check(len(pages) >= 4, "missing_scope")
                labels = re.split(", | y ", norm(topic[1]))
                scope = norm(pages[3])
                check(len(labels) >= 2 and "objetivo y alcance" in scope and
                      "ejercicio "+hit[2] in scope and all("• "+label+" " in scope.replace(":", " ")
                                                           for label in labels), "scope_mismatch")
            expected = heading((topic[2] if topic else hit[1])+" "+hit[2])
            for page in pages[1:3]:
                check(words(page).startswith("informedefiscalizacion") and
                      expected in heading(page)[:360],
                      "heading_mismatch")
        else:
            check(hit and "camaradecomptos.navarra.es" in cover and norm(hit[0].strip().removeprefix(
                "ADMINISTRACIÓN LOCAL ")) in norm(pages[1]) and "indice" in norm(pages[1]), "locator_mismatch")
        title, year = hit[1], hit[2]
    elif source == "aragon" and " del ejercicio " in cover:
        hit = re.search(r"Informe de fiscalización (.+?) del ejercicio (20\d\d)$", cover)
        check(hit and "-"+hit[2]+"-" in file and words(pages[1]).startswith(
            words("Informe de fiscalización "+hit[1]+" ejercicio "+hit[2])), "locator_mismatch")
        title, year = hit[1], hit[2]
    elif source == "aragon":
        # The cover may include a stale template and different scopes. Never merge periods.
        hit = re.search(r"Informe de fiscalización (.+?), ejercicios (20\d\d) a (20\d\d) Y (.+?) "
                        r"en los ejercicios (20\d\d) a (20\d\d),", cover)
        check(hit and file.endswith(hit[2]+"_"+hit[3]+".pdf")
              and words(hit[1]) in words(pages[1]) and words(hit[4]) in words(pages[1]), "locator_mismatch")
        title = hit[1]+" / "+hit[4]
        check(all(8 <= len(t) <= 240 and not re.search(r"[\d@:/=]", t) for t in (hit[1], hit[4])),
              "unsafe_title")
        periods = [dict(subject=hit[i], start=int(hit[i+1]), end=int(hit[i+2])) for i in (1, 4)]
        check(all(p["start"] <= p["end"] for p in periods), "ambiguous_period")
        return dict(key=source+":cover-"+digest(norm(title+file).encode()), parser=VERSION,
                    authority=source, subject=title, report_reference=None, year=None, years=[],
                    periods=periods, verification="cover_only", issuer_page=issuer_page, page=1,
                    url=url, citation=url+"#page=1", navigation=[], resolution_status="not_verified",
                    dates=dict(approved=None, signed=None, published=None),
                    limits="Dos ámbitos de portada contrastados en página 2. Revisar la cabecera de plantilla.")
    else:
        raise ValueError("unsupported_layout")
    safe = norm(title)
    if source in {"canarias", "navarra"}:
        safe = re.sub(r"(?<!\d)\d{1,3}\.\d{3}(?: y \d{1,3}\.\d{3})? habitantes\b", "habitantes", safe)
        safe = re.sub(r"\by/o\b", "y", safe)
    check(12 <= len(title) <= 320 and not re.search(r"\d|[@:/=]|\b(?:firma|firmado|csv|dni|https?)\b",
                                                   safe), "unsafe_title")
    check(len(re.findall(r"\b(?:ejercicio|exercici|exercicio)\b", norm(cover))) ==
          (0 if source in {"navarra", "euskadi"} else 1), "ambiguous_period")
    identity = number or digest((norm(title)+" "+year).encode())
    return dict(key=source+":cover-"+identity, parser=VERSION, authority=source, subject=title,
                report_reference=number, year=int(year), years=[int(year)], verification="cover_only",
                issuer_page=issuer_page, page=1, url=url, citation=url+"#page=1", navigation=[],
                dates=dict(approved=None, signed=None, published=None), resolution_status="not_verified",
                limits="Solo portada y ejercicio. Sin análisis de conclusiones, aprobación ni vigencia.")
