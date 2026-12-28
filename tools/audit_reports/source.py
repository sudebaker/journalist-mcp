"""Conservative adapter for TCu report cards and explicitly linked BOE resolutions."""
from datetime import datetime
import re
import subprocess
import tempfile

from lxml import etree, html

from official_sources.main import norm

VERSION = "tcu-2"
CATALOG = "https://www.tcu.es/es/fiscalizacion/actividad-fiscalizadora/resultados-de-las-fiscalizaciones/?page=1"
BOE = "https://www.boe.es/diario_boe/"
CVE = r"BOE-A-[0-9]{4}-[1-9][0-9]{0,5}"
LIMITS = {"card": 512000, "report": 32 * 1024**2, "resolution": 1000000}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def validate(number):
    check(isinstance(number, str) and re.fullmatch("[1-9][0-9]{0,5}", number), "Número de informe inválido")


def clean(text):
    return " ".join(text.split())


def card(body, number):
    validate(number)
    check(b"</html>" in body.lower(), "Página incompleta")
    cards = html.fromstring(body.decode()).find_class("InformeTcu")
    check(len(cards) == 1, "Ficha ausente o ambigua")
    item = cards[0]
    fields = {}
    for detail in item.find_class("detalleResultado"):
        labels = detail.find_class("detalleResultadoEtiqueta")
        values = detail.find_class("detalleResultadoValor")
        if labels and values:
            key = norm(labels[0].text_content()).rstrip(":")
            check(key not in fields, "Campo repetido")
            fields[key] = clean(values[0].text_content())

    def date(label):
        return datetime.strptime(fields[label], "%d/%m/%Y").date().isoformat() if label in fields else None

    approved = date("fecha de aprobacion")
    check(fields.get("numero de fiscalizacion") == number and approved, "Número o aprobación incompatible")
    titles = item.find_class("tituloResultado")
    check(len(titles) == 1, "Título ambiguo")
    title = clean(titles[0].get("title", ""))
    check(norm(title).startswith("informe de fiscalizacion ") and len(title) <= 650, "Tipo no admitido")
    pdf = f"/export/sites/portal/repositorio2/INFORME/{approved[:4]}/I{number}.pdf"
    check(set(item.xpath('.//a[@title="Descargar"]/@href')) == {pdf}, "Enlace PDF incompatible")
    links = set(item.xpath('.//*[@data-detalle="comisionMixta"]//a/@href'))
    boe_links = {x for x in item.xpath('.//a/@href') if "boe.es/" in x}
    check(links == boe_links and len(links) <= 1, "Resolución ambigua")
    cve = None
    if links:
        match = re.fullmatch(re.escape(BOE + "txt.php?id=") + f"({CVE})", links.pop())
        check(match, "Enlace BOE no admitido")
        cve = match[1]
    dates = dict(approved=approved, presented=date("fecha de presentacion en la comision mixta"),
                 decided=date("debatido con resolucion"), published=date("fecha de publicacion en el boe"))
    known = [d for d in dates.values() if d]
    check(known == sorted(known) and bool(dates["published"]) == bool(cve), "Cronología o enlace incompleto")
    return dict(number=number, title=title, dates=dates, report_url="https://www.tcu.es" + pdf,
                territories=fields.get("comunidad(es) autonoma(s)"), entity_types=fields.get("tipo(s) de entidad(es)"),
                cve=cve, resolution_status="linked" if cve else "no_link_in_card")


def resolution(body, record, reviewed_publication=None):
    root = etree.fromstring(body, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    check(root.tag == "documento" and not root.getroottree().docinfo.doctype, "XML incompatible")
    m = root.find("metadatos")
    check(m is not None and m.findtext("identificador") == record["cve"]
          and m.findtext("departamento") == "Cortes Generales" and m.findtext("rango") == "Resolución",
          "Identificador u órgano incompatible")
    title = norm(m.findtext("titulo", ""))
    check("comision mixta para las relaciones con el tribunal de cuentas" in title
          and title.rstrip(".").endswith(norm(record["title"]).rstrip(".")), "Objeto no corroborado")
    for field, tag in [("decided", "fecha_disposicion"), ("published", "fecha_publicacion")]:
        if field == "published" and reviewed_publication is not None:
            actual = datetime.strptime(m.findtext(tag, ""), "%Y%m%d").date().isoformat()
            check(reviewed_publication == actual and actual >= record["dates"]["decided"]
                  and record["dates"]["published"] != actual, "Revisión de publicación incompatible")
            record["publication_conflict"] = dict(card=record["dates"]["published"], boe=actual,
                                                   scope="dates.published procede de la ficha. Para publicación cita el BOE.")
            continue
        check(record["dates"][field] and record["dates"][field].replace("-", "") == m.findtext(tag),
              "Fechas contradictorias")
    paragraphs = []
    signed = False
    for index, p in enumerate(root.findall("texto/p"), 1):
        if p.find(".//img") is not None:
            continue
        text = clean("".join(p.itertext()))
        if text.startswith("Palacio del Congreso"):
            signed = True
            break
        if text:
            paragraphs.append(dict(locator=f"/documento/texto/p[{index}]", text=text))
    check(len(paragraphs) >= 2 and signed, "Texto incompleto o sin firma")
    check(re.fullmatch(r"[0-9]{14}", root.get("fecha_actualizacion", "")), "Revisión XML ausente")
    return dict(updated=root.get("fecha_actualizacion"), url=BOE + "txt.php?id=" + record["cve"],
                xml=BOE + "xml.php?id=" + record["cve"], paragraphs=paragraphs)


def headings(pages, record):
    cover = clean(pages[0])
    match = re.fullmatch(r"N\.º ([0-9.]+) (.+)", cover)
    check(match and match[1].replace(".", "") == record["number"], "Portada incompatible")
    contrast = {}
    if norm(match[2]) != norm(record["title"]):
        def subject(title):
            return re.fullmatch(r"informe de fiscalizacion (?:de|sobre) (.{30,})", norm(title))

        left, right = subject(match[2]), subject(record["title"])
        check(left and right and left[1] == right[1], "Portada incompatible")
        contrast = dict(cover_title=match[2], title_discrepancy="preposition", cover_page=1)
    hits = []
    for i, page in enumerate(pages, 1):
        for line in page.splitlines():
            label = clean(line)
            if re.fullmatch(r"[IVX]+\. (?:CONCLUSIONES(?: Y RECOMENDACIONES)?|RECOMENDACIONES|"
                            r"SEGUIMIENTO DE LAS RECOMENDACIONES(?: [A-ZÁÉÍÓÚÑ ]+)?[ ]*INFORMES)", label):
                hits.append(dict(heading=label, page=i, url=record["report_url"] + f"#page={i}"))
    from common.bdns_contrast import table_refs
    return dict(bdns_columns=table_refs(pages), pages_scanned=len(pages), headings=hits[:10], truncated=len(hits) > 10, **contrast)


def inspect_pdf(body, record):
    check(body.startswith(b"%PDF-") and b"%%EOF" in body[-1024:], "PDF incompleto")
    with tempfile.TemporaryFile() as out:
        subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", "-l", "160", "-", "-"],
                       input=body, stdout=out, check=True, timeout=30)
        check(out.tell() <= 4000000, "Texto excesivo")
        out.seek(0)
        return headings(out.read().decode().removesuffix("\f").split("\f"), record)
