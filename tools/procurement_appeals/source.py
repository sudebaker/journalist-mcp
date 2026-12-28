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
CAT_NUMBER = r"N-[0-9]{4}-[0-9]{4}"
MONTHS = {
    "tacgal": "xaneiro febreiro marzo abril maio xuño xullo agosto setembro outubro novembro decembro",
    "tccsp": "gener febrer març abril maig juny juliol agost setembre octubre novembre desembre",
}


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
