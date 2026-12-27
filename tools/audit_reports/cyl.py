"""Private operator extracts only dates, identifiers and page pointers, never narrative."""
import re
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path

import yaml

from common.release_archive import digest
from official_sources.main import norm
from .source import check, clean

VERSION = "ccyl-1"
CVE = r"BOCYL-D-([0-9]{8})-[0-9]+(?:-[0-9]+)?"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DATE = r"([0-9]{1,2} de [a-z]+ de [0-9]{4})"


def catalog():
    return yaml.safe_load(Path(__file__).with_name("cyl.yaml").read_text())


def spanish(text):
    day, month, year = text.split(" de ")
    return date(int(year), MONTHS.index(month) + 1, int(day)).isoformat()


def words(text):
    return re.sub(r"[^a-z0-9]", "", norm(text))


def pdf(path, sha, limit):
    with path.open("rb") as stream:
        body = stream.read(32 * 1024**2 + 1)
    check(len(body) <= 32 * 1024**2 and digest(body) == sha, "PDF no revisado o distinto del esperado")
    with tempfile.TemporaryFile() as out:
        subprocess.run(["pdftotext", "-enc", "UTF-8", "-l", str(limit), "-", "-"],
                       input=body, stdout=out, check=True, timeout=30)
        check(out.tell() <= 4000000, "Texto excesivo")
        out.seek(0)
        return out.read().decode().removesuffix("\f").split("\f")


def certificate(page, year, correction=False):
    text = clean(page)
    match = re.search(r"celebrada el día " + DATE + r".{0,110}?adoptó el Acuerdo ([0-9]+/[0-9]{4}),"
                      r" por el que se aprueba (.{0,90}?)“([^”]+)”", text)
    check(match and ("corrección" in match[3].lower()) == correction, "Certificado no reconocido")
    title = words(match[4])
    check(title.startswith("fiscalizacion") and title.endswith("ejercicio" + str(year)), "Ejercicio incompatible")
    declared = spanish(match[1])
    conflict = declared[:4] != match[2][-4:]
    return title, dict(agreement=match[2], declared_session=declared, page=1,
                       date_conflict=conflict, approved=None if conflict else declared)


def resolution(pages, url, title):
    codes = [re.findall(r"CV: (BOCYL-D-[0-9-]+)", p) for p in pages]
    check(codes and len(codes[0]) == 1 and all(c == codes[0] for c in codes), "CV incompleto")
    code = codes[0][0]
    m = re.fullmatch(CVE, code)
    check(m and url.endswith("-" + code + ".pdf"), "CV distinto del anexo revisado")
    published = datetime.strptime(m[1], "%d%m%Y").date().isoformat()
    first = clean(pages[0])
    issue = re.search(r"Núm\. ([0-9]+) \w+, " + DATE, first)
    check(issue and spanish(issue[2]) == published, "Cabecera incompatible")
    correction = "CORRECCIÓN de errores" in first
    order = re.search(r"(?:CORRECCIÓN de errores de la Resolución|RESOLUCIÓN) de " + DATE, first)
    check(order and title in words(first), "Objeto del boletín no acreditado")
    original = None
    if correction:
        ref = re.search(r"Boletín Oficial de Castilla y León número (\d+), de fecha " + DATE, first)
        check(ref, "Falta el boletín rectificado")
        original = dict(issue=ref[1], published=spanish(ref[2]))
        check(original["published"] < published, "Secuencia inválida")
    combined = "\f".join(pages)
    if correction:
        check(combined.count("Debe decir:") == combined.count("donde dice:") == 1
              and combined.index("donde dice:") < combined.index("Debe decir:"), "Corrección ambigua")
        start = combined.index("Debe decir:") + len("Debe decir:")
        combined = "\f" * combined[:start].count("\f") + combined[start:]
    check(combined.count("ACUERDA") == 1, "Acuerdo ambiguo")
    intro, body = combined.split("ACUERDA")
    session = re.search(r"en su sesión del día " + DATE + r" a la vista del Informe (.*)$", clean(intro))
    check(session and title in words(session[2]), "La parte dispositiva corresponde a otro informe")
    decided, ordered = spanish(session[1]), spanish(order[1])
    check(decided <= ordered <= (original or {"published": published})["published"], "Fechas contradictorias")
    points = []
    for i, block in enumerate(body.split("\f"), intro.count("\f") + 1):
        for n in re.findall(r"(?m)^(\d+)\.\s", block):
            check(int(n) == len(points) + 1, "Numeración discontinua")
            points.append(dict(point=int(n), page=i))
    check(0 < len(points) <= 50, "Sin puntos verificables")
    return dict(cve=code, published=published, issue=issue[1], decided=decided, publication_order=ordered,
                corrects=original, points=points, version="corrected" if correction else "as_published")


def extract(key, meta, files, read=pdf):
    expected = {k for k in ("report", "erratum", "bulletin") if k in meta}
    check(expected == set(files), "Faltan anexos o hay documentos ajenos a la revisión")
    pages = read(files["report"], meta["report"]["sha256"], 160)
    title, approval = certificate(pages[0], meta["year"])
    check(not approval["approved"] or approval["approved"] <= meta["report_published"], "Publicación anterior")
    navigation = [dict(page=i, heading=m[1]) for i, p in enumerate(pages, 1)
                  for m in re.finditer(r"(?m)^[IVX]+\. (CONCLUSIONES|RECOMENDACIONES)$", p)]
    check(0 < len(navigation) <= 10, "Revisar encabezados")
    record = dict(meta, number=key, approval=approval, navigation=navigation,
                  resolution_status="not_verified", cve=None)
    if "erratum" in meta:
        first = read(files["erratum"], meta["erratum"]["sha256"], 1)[0]
        target, correction = certificate(first, meta["year"], True)
        check(target == title and f'Acuerdo {approval["agreement"]},' in clean(first)
              and correction["declared_session"] >= approval["declared_session"], "Corrección de otro informe")
        record["report_correction"] = correction
    if "bulletin" in meta:
        bulletin = read(files["bulletin"], meta["bulletin"]["sha256"], 51)
        check(len(bulletin) <= 50, "Boletín excesivo")
        decision = resolution(bulletin, meta["bulletin"]["url"], title)
        check(not approval["approved"] or approval["approved"] <= decision["decided"], "Cronología incompatible")
        record.update(resolution=decision, cve=decision["cve"], resolution_status="published")
    return record
