"""Page-bound first operative points, independent of curated holdings."""
import re
from urllib.parse import unquote, urlsplit

from audit_reports.cyl import spanish
from audit_reports.source import check
from official_sources.main import norm
from .source import NUMBER, BODIES, OUTCOMES

VERSION = "appeals-order-1"
MARKERS = {"tacrc": "acuerda", "cjex": "resuelve", "tccsp": "acorda", "tacpn": "acuerda", "tacpa": "iii. acuerdo", "tacgal": "resolve", "tacp_md": "acuerda",
           "tarc_an": "acuerda", "tarccyl": "resuelve", "tacpc": "resuelve", "oarc": "resuelve"}


def operative(source, pages):
    marker = MARKERS.get(source)
    check(marker, "unsupported_order")
    hits = []
    for i, page in enumerate(pages):
        lines = page.splitlines()
        for j, line in enumerate(lines):
            label = norm(line).rstrip(":")
            central = source == "tacrc" and re.fullmatch(
                r"este tribunal, en sesion celebrada (?:en )?el dia de la fecha,? acuerda", label)
            if label == marker or central or (source == "tacgal" and label.endswith(", resolve")):
                hits.append((i, norm(" ".join(lines[j+1:]))))
    check(len(hits) == 1, "ambiguous_order")
    i, body = hits[0]
    if (not body or re.fullmatch(rf"{i+1}(?: {i+1})?", body)) and i+1 < len(pages):
        i += 1
        body = norm(pages[i])
    prefix, end = ((r"1\.", r" 2\.") if source == "tacgal"
                   else (r"(?:primero|unico)[.:]", r" segundo[.:-]"))
    if source == "tccsp":
        prefix, end = r"1\.-", r" 2\.-"
    elif source == "tacpn":
        prefix, end = r"1º\.", r" 2º\."
    hit = re.match(prefix+r"\s*[-–]?\s*(.+)", body)
    check(hit, "missing_first_point")
    text = hit[1]
    if not body.startswith("unico") and not re.search(end, text):
        check(i+1 < len(pages), "missing_second_point")
        text += " "+norm(pages[i+1])
        check(re.search(end, text), "missing_second_point")
    return i+1, re.split(end, text, maxsplit=1)[0]


def review(source, record, pages):
    page, first = operative(source, pages)
    hit = re.match(r"(estimar parcialmente|desestimar|estimar|inadmitir) (?:el recurso especial|o recurso|la reclamacion especial)\b", first)
    outcomes = OUTCOMES
    if source == "tacrc":
        hit = re.match(r"(estimar parcialmente|desestimar|estimar|inadmitir) el recurso (?:especial|interpuesto)\b", first)
    if source == "oarc" and not hit:
        hit = re.match(r"(estimar parcialmente|desestimar|estimar|inadmitir) el recurso presentado por\b", first)
    if source == "oarc" and first.startswith("declarar concluso"):
        hit = re.match(r"(declarar concluso) el procedimiento del recurso especial\b", first)
        outcomes = {"declarar concluso": "procedure_closed"}
    if source == "tccsp":
        hit = re.match(r"(inadmetre|desestimar|estimar parcialment|estimar)(?:, per manca de legitimacio,)? el recurs especial\b", first)
        outcomes = dict(OUTCOMES, inadmetre="inadmissible")
        outcomes["estimar parcialment"] = "partially_upheld"
    check(hit and not re.search(r"\b(?:estimar|estimar parcialmente|desestimar|inadmitir|parcialmente|"
                                r"inadmetre|parcialment|salvo|excepto|subsidiari\w*)\b", first[hit.end():]), "ambiguous_outcome")
    result = outcomes[hit[1]]
    if "listing_outcome" in record:
        check(result == record["listing_outcome"], "listing_outcome_mismatch")
    return dict(kind="first_point", finding=result, page=page, target=record["resolution"],
                decided=record["decided"], appeal=record["appeal"],
                limits="Solo verbo del primer punto. Revisar alcance, lotes y demás pretensiones.")


def correction(url, pages):
    filename = norm(unquote(urlsplit(url).path.split("/")[-1])).replace("_", " ")
    filename = " ".join(filename.split())
    loc = re.fullmatch(r"resolucion (?:de )?rectificacion (\d+) (\d{4}) \(resolucion (\d+) (\d{4}) "
                       r"recurso (\d+) (\d{4})\)(?: 0)?\.pdf", filename)
    check(loc, "unsupported_correction")
    issuer = re.escape(norm(BODIES["tarc_an"]))
    hit = re.match(rf"resolucion de rectificacion ({NUMBER}) \(resolucion ({NUMBER})\) recurso ({NUMBER}) "
                   rf"seccion [a-z]+ resolucion del {issuer} sevilla, (\d+ de [a-z]+ de \d{{4}})\b", norm(pages[0]))
    check(hit and tuple(x for ref in hit.groups()[:3] for x in ref.split("/")) == loc.groups(),
          "correction_mismatch")
    decided = spanish(hit[4])
    check(decided.startswith(loc[2]), "date_mismatch")
    page, first = operative("tarc_an", pages)
    refs = re.findall(rf"\bresolucion ({NUMBER})\b", first)
    check(refs == [hit[2]] and all(x == hit[3] for x in re.findall(
        rf"\brecurso (?:especial en materia de contratacion numero )?({NUMBER})\b", first)), "target_mismatch")
    if re.match(r"(?:acordar que )?no ha lugar a la aclaracion\b", first):
        finding = "clarification_denied"
    elif re.match(r"(?:acordar )?rectificar el error material (?:de|en) la resolucion ", first):
        finding = "material_correction_ordered"
    else:
        raise ValueError("ambiguous_correction")
    return dict(kind="correction", reference=hit[1], target=hit[2], appeal=hit[3], decided=decided,
                finding=finding, page=page, limits="Decisión separada. No sustituye el original ni acredita su vigencia.")


def note(source, data, url, sha, listing_sha):
    key = source+":order-"+data["target"]+"-"+data.get("reference", "first")
    return dict(data, key=key, parser=VERSION, verification="operative_point",
                url=url, citation=url+"#page="+str(data["page"]), sha256=sha, listing_sha256=listing_sha)
