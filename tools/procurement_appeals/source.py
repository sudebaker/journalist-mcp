"""Administrative remedies. Evidence locators are physical PDF pages."""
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


def extract(key, meta, path, reader=pdf):
    tribunal, number = key.split(":")
    pages = reader(path, meta["sha256"], 81)
    check(0 < len(pages) <= 80, "Documento excesivo o vacío")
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
