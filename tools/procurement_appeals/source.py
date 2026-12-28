"""Administrative remedies. Evidence locators are physical PDF pages."""
import datetime
import re

from audit_reports.cyl import DATE, pdf, spanish
from audit_reports.source import check, clean
from official_sources.main import norm

VERSION = "appeals-2"
BODIES = {
    "tacrc": "Tribunal Administrativo Central de Recursos Contractuales",
    "tacp_md": "Tribunal Administrativo de Contratación Pública de la Comunidad de Madrid",
    "tarc_an": "Tribunal Administrativo de Recursos Contractuales de la Junta de Andalucía",
}
NUMBER = r"[1-9][0-9]{0,5}/[0-9]{4}"
OUTCOMES = {"estimar": "upheld", "estimar parcialmente": "partially_upheld",
            "desestimar": "dismissed", "inadmitir": "inadmissible"}


REGIONAL = {
    "tacgal": "Tribunal Administrativo de Contratación Pública da Comunidade Autónoma de Galicia",
    "tccsp": "Tribunal Català de Contractes del Sector Públic",
    "tacpn": "Tribunal Administrativo de Contratos Públicos de Navarra",
}
BODIES.update(REGIONAL)
SPANISH_REVIEW = {
    "tacpa": "Tribunal Administrativo de Contratos Públicos de Aragón",
    "tacpc": "Tribunal Administrativo de Contratos Públicos de la Comunidad Autónoma de Canarias",
    "tarccyl": "Tribunal Administrativo de Recursos Contractuales de Castilla y León",
    "oarc": "Órgano Administrativo de Recursos Contractuales de la Comunidad Autónoma de Euskadi",
    "cjex": "Comisión Jurídica de Extremadura",
}
BODIES.update(SPANISH_REVIEW)
CAT_NUMBER = r"N-[0-9]{4}-[0-9]{4}"
MONTHS = {
    "tacgal": "xaneiro febreiro marzo abril maio xuño xullo agosto setembro outubro novembro decembro",
    "tccsp": "gener febrer març abril maig juny juliol agost setembre octubre novembre desembre",
}


# References from the first page, separate from the procurement file in the ruling.
HEADERS = {
    "tacpa": r"re (?P<appeal>\d+/\d{4}) acuerdo ",
    "tarccyl": r"recurso (?P<appeal>\d+/\d{4}) resolucion ",
    "tacpc": r"remc (?P<appeal>\d+-\d{4}) .{1,100}?resolucion (?:nº\.|n\.º) ",
    "oarc": r"(?P<appeal>eb \d{4}/\d+) resolucion ",
    "cjex": r"resolucion nº ",
}
APPEAL_PATTERNS = {"tccsp": CAT_NUMBER, "oarc": r"EB [0-9]{4}/[0-9]{1,6}",
                   "tacpc": r"[1-9][0-9]{0,5}-[0-9]{4}"}
PADDED_NUMBER = r"[0-9]{3}/[0-9]{4}"


def spanish_review(key, meta, pages):
    tribunal, number = key.split(":")
    front = norm(pages[0])
    check(norm(SPANISH_REVIEW[tribunal]) in front and norm(meta["header_reference"]) in front,
          "Cabecera incompatible")
    match = re.search(HEADERS[tribunal] + r"(\d+[-/]\d{4})\b", front)
    check(match and match.groups()[-1].replace("-", "/") == number, "Resolución incompatible")
    check(match.groupdict().get("appeal") == (norm(meta["appeal"]) if meta["appeal"] else None),
          "Referencia del recurso incompatible")
    published_number = match.groups()[-1]
    short = re.search(re.escape(published_number) + r", de (\d{1,2} de [a-z]+)\b", norm(meta["header_reference"]))
    check(short and spanish(short[1] + " de " + number[-4:]) == meta["decided"], "Fecha incompatible")

    normalized = [norm(p) for p in pages]
    i, j = meta["decision_page"], meta["notice_page"]
    check(1 <= i <= j <= len(pages), "Localizadores inválidos")
    # The heading can be alone at the bottom of the preceding physical page.
    marker = "iii. acuerdo" if tribunal == "tacpa" else "resuelve"
    hits = [n for n, p in enumerate(pages, 1)
            if any(norm(line).rstrip(":") == marker for line in p.splitlines())]
    check(len(hits) == 1 and hits[0] in (i, i-1), "Parte dispositiva ambigua")
    page = normalized[i-1]
    if hits[0] == i:
        page = page.rsplit(marker, 1)[-1].lstrip(": ")
    parts = re.match(r"primero[.:]\s*[-–]?\s*(.*?) segundo[.:]", page)
    check(parts, "Fallo incompleto")
    first = parts[1]
    if first.startswith("declarar la terminacion del procedimiento, por perdida del objeto"):
        outcome = "terminated_loss_of_object"
    else:
        verb = re.match(r"(estimar parcialmente|desestimar|estimar|inadmitir)(?: integramente)? el recurso\b", first)
        check(verb, "Sentido no reconocido")
        outcome = OUTCOMES[verb[1]]
    buyer_page = meta.get("buyer_page", 1)
    anchor = norm(meta.get("buyer_anchor", meta["buyer"]))
    check(1 <= buyer_page <= i and norm(meta["buyer"]) in anchor
          and anchor in normalized[buyer_page-1], "Comprador no corroborado")
    folder = meta["folder"]
    folders = re.findall(r"\bexpediente (?:de contratacion )?([\w./-]+)", first)
    check([f.rstrip(".") for f in folders] == ([norm(folder)] if folder else []),
          "Expediente no corroborado en el fallo")
    check(re.findall(r"\blote (\d+)\b", first) == ([meta["lot"]] if meta["lot"] else []),
          "Lote no corroborado")
    if buyer_page != 1:
        check(folder and norm(folder) in normalized[buyer_page-1], "Comprador sin expediente")
    check(norm(meta["buyer"]) in first or (folder and norm(folder) in normalized[buyer_page-1]),
          "No se puede asociar el fallo con la cabecera")
    notice = normalized[j-1]
    check(re.search(r"recurso contencioso- ?administrativo", notice), "Pie de recursos ausente")
    definitive = re.search(r"definitiv[oa] en (?:la )?via administrativa", notice)
    check(definitive or "ejecutiva en sus propios terminos" in notice, "Estado administrativo incierto")
    lift = re.search(r"(?:segundo|tercero)[.:] ?[-–]? ?(?:levantar la suspension|"
                     r"acordar,.{0,110}levantamiento de la suspension)", page)
    return dict(meta, key=key, tribunal=tribunal, issuer=SPANISH_REVIEW[tribunal],
                resolution=number, published_resolution=published_number, buyer_page=buyer_page,
                lot_scope="specific_lot" if meta["lot"] else "unverified",
                outcome=outcome, suspension_lifted=True if lift else None,
                administrative_status="definitive" if definitive else "executive_at_notice",
                judicial_review="available_at_notice", judicial_history="unverified",
                implementation="unverified")


def territorial(key, meta, pages):
    tribunal, number = key.split(":")
    header = clean(pages[0])
    text = "\f".join(pages)
    check(norm(REGIONAL[tribunal]) in norm(text), "Órgano incompatible")
    if tribunal == "tacpn":
        ref = re.search(r"Expediente (" + NUMBER + r") ACUERDO (" + NUMBER + r"),", header)
        date = re.search("Pamplona, " + DATE, clean(pages[-1]))
        check(date and f"ACUERDO {number}, de {date[1].rsplit(' de ', 1)[0]}," in header, "Fecha incompatible")
        decided = spanish(date[1])
        marker, first, second = "ACUERDA:", "1º.", "2º."
        notice = "firme en la via administrativa"
    else:
        if tribunal == "tacgal":
            ref = re.search(r"Recurso nº (" + NUMBER + r") Resolución nº (" + NUMBER + r") ", header)
            marker, first, second = "RESOLVE:", "1.", "2."
            notice = "definitiva na via administrativa"
        else:
            ref = re.search(r"Resolució núm\.: (" + NUMBER + r") \(recurs (" + CAT_NUMBER + r")\)", header)
            marker, first, second = "ACORDA", "1.-", "2.-"
            notice = "posa fi a la via administrativa"
        date = re.search(DATE, header)
        check(date, "Sin fecha")
        day, month, year = date[1].split(" de ")
        decided = datetime.date(int(year), MONTHS[tribunal].split().index(month) + 1, int(day)).isoformat()

    expected = (meta["appeal"], number)
    check(ref and ref.groups() == (expected[::-1] if tribunal == "tccsp" else expected)
          and number.endswith("/" + decided[:4]), "Referencia incompatible")
    check(text.count(marker) == 1, "Fallo ambiguo")
    before, after = text.split(marker)
    disposition = norm(after)
    point, delimiter, rest = disposition.partition(" " + second + " ")
    check(delimiter and point.startswith(first + " ") and norm(meta["buyer"]) in point,
          "Punto dispositivo o comprador incompatible")
    claim = point[len(first):].strip()
    outcome = re.match(r"(estimar parcialmente|estimar parcialment|estimar|desestimar|inadmitir|inadmetre) "
                       r"(?:el recurs|o recurso|la reclamacion)\b", claim)
    check(outcome, "Fallo sin revisar")
    statuses = {**OUTCOMES, "estimar parcialment": "partially_upheld", "inadmetre": "inadmissible"}
    lots = re.findall(r"\blote? (\d+)\b", point)
    check(lots == ([meta["lot"]] if meta["lot"] else []), "Lote discordante")
    folders = re.findall(r"\bexpediente? ([^),]+)[),]", point)
    check(folders == ([norm(meta["folder"])] if meta["folder"] else []), "Expediente discordante")
    check(notice in rest and re.search(r"contencioso?-? ?administrati[uv]", rest), "Pie de recursos ausente")
    locators = [i for i, p in enumerate(pages, 1) if notice in norm(p)]
    decision = before.count("\f") + 1
    check(len(locators) == 1 and locators[0] >= decision, "Pie ambiguo")
    split = re.search(r"\s" + re.escape(second) + r"\s", after)
    check(split, "Sin fin de fallo")
    end = decision + after[:split.start()].rstrip().count("\f")
    effects = []
    for item in meta.get("effects", []):
        check(all(norm(t) in point for t in item["anchors"]) and
              all(norm(t) in norm(pages[decision-1]) for t in item["anchors"]), "Efecto no corroborado")
        effects.append(dict(page=decision, effect=item["effect"]))
    return dict({k: v for k, v in meta.items() if k != "effects"}, key=key, tribunal=tribunal,
                issuer=REGIONAL[tribunal], resolution=number, decided=decided,
                appeal_kind="review_file" if tribunal == "tacpn" else "appeal",
                lot_scope="specific_lot" if lots else "unverified",
                outcome=statuses[outcome[1]], decision_page=decision, notice_page=locators[0],
                operative_pages=list(range(decision, end + 1)),
                suspension_lifted=True if re.match(r"levantar a suspension\b", rest) else None,
                operative_effects=effects, administrative_status="definitive",
                judicial_review="available_at_notice", judicial_history="unverified", implementation="unverified")


def extract(key, meta, path, reader=pdf):
    tribunal, number = key.split(":")
    pages = reader(path, meta["sha256"], 81)
    check(0 < len(pages) <= 80, "Documento excesivo o vacío")
    if tribunal in SPANISH_REVIEW:
        return spanish_review(key, meta, pages)
    if tribunal in REGIONAL:
        return territorial(key, meta, pages)
    header = clean(pages[0])
    refs = re.search(r"Recurso (?:nº )?(" + NUMBER + r") Resolución (?:nº )?(" + NUMBER + ")", header)
    check(refs and refs.groups() == (meta["appeal"], number) and norm(BODIES[tribunal]) in norm(header),
          "Órgano, recurso o resolución incompatibles")
    when = re.search(r"(?:En Madrid, a |Sevilla, )" + DATE + r"\.? VISTO", header)
    check(when, "Sin fecha de resolución")
    decided = spanish(when[1])
    check(number.endswith("/" + decided[:4]), "Ejercicio discordante")
    text = "\f".join(pages)
    check(text.count("ACUERDA") == 1, "Parte dispositiva ambigua")
    reasons, order = text.split("ACUERDA")
    page = reasons.count("\f") + 1
    ruling = norm(order.lstrip(":"))
    first = ruling.split("segundo.")[0]
    outcome = re.match(r"primero\. (?:[–-] )?(estimar parcialmente|estimar|desestimar|inadmitir) el recurso\b", first)
    check(outcome and "segundo." in ruling and norm(meta["buyer"]) in first, "Revisar fallo o comprador")
    folders = re.findall(r"\b(?:expediente|expte\.) ([^),]+)[),]", first)
    check(folders == ([norm(meta["folder"])] if meta["folder"] else []), "Expediente no corroborado")
    lots = re.findall(r"\blote (\d+)\b", first)
    if meta["lot"]:
        check(lots == [meta["lot"]], "Lote discordante")
        scope = "specific_lot"
    else:
        check(not lots and re.search(r"sin division (?:de|en) lotes", norm(header)), "Ámbito de lote incierto")
        scope = "undivided"
    secondary = None
    if "subsidiaria" in first:
        check("inadmitir la pretension subsidiaria" in first, "Pretensión subsidiaria sin resolver")
        secondary = "inadmissible"
    check(re.search(r"esta resolucion es definitiva en (?:la )?via administrativa", ruling)
          and "recurso contencioso-administrativo" in ruling, "Pie de recursos no reconocido")
    notice_page = next(i for i, p in enumerate(pages, 1) if "esta resolucion es definitiva" in norm(p))
    check(notice_page >= page, "Pie de recursos ambiguo")
    suspension = bool(re.search(r"(?:segundo|tercero)\. (?:[–-] )?(?:levantar la suspension|"
                                r"acordar,.{0,140}levantamiento de la suspension)", ruling))
    findings = []
    for item in meta.get("grounds", []):
        i = item["page"]
        check(1 <= i <= page and all(norm(t) in norm(reasons.split("\f")[i-1]) for t in item["anchors"]),
              "Fundamento no corroborado")
        findings.append(dict(page=i, effect=item["effect"]))
    return dict({k: v for k, v in meta.items() if k != "grounds"}, key=key, tribunal=tribunal,
                issuer=BODIES[tribunal], resolution=number, decided=decided, lot_scope=scope,
                decision_page=page, outcome=OUTCOMES[outcome[1]], subsidiary_outcome=secondary,
                grounds=findings, suspension_lifted=True if suspension else None, notice_page=notice_page,
                administrative_status="definitive", judicial_review="available_at_notice",
                judicial_history="unverified", implementation="unverified")
