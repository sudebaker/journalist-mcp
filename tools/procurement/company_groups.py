"""Operator-reviewed BORME C statements. Each notice is its own historical scope."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from lxml import etree

from .analytics import corporate_number
from .bidder_pdf import read_file

VERSION = "borme-c-ownership-v1"
LIMIT = 512_000
MAX_DOCS = 40
MAX_RESULTS = 5
NAME = r"[\wÁÉÍÓÚÑ .&'’,-]{1,140}?,? S\.[AL]\.U?\.?"
NIF = r"([AB])-?([0-9]{8})"
DIRECT = ("la Sociedad Absorbente es titular de forma directa de todas las "
          "participaciones sociales de las Sociedades Absorbidas")
COMMON = "sociedades íntegramente participadas por el mismo socio único"
NOTE = ("Solo declaraciones publicadas en los anuncios BORME C revisados, por NIF exacto. "
        "Fechas de publicación independientes de PLACSP, BDNS y BORME A. No acreditan inscripción "
        "de la fusión, vigencia, perímetro consolidado ni titularidad indirecta. No sumar importes.")


def require(ok):
    if not ok:
        raise ValueError("ambiguous or unsupported ownership statement")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def company(name, nif, paragraph):
    require(corporate_number(nif) and re.fullmatch(NAME, name))
    return dict(name=name, nif=nif, paragraph=paragraph)


def identified(text, paragraph, prefix=""):
    match = re.match(re.escape(prefix) + "(" + NAME + r")(?=, es una sociedad | \(anteriormente denominada )", text)
    ids = re.findall(r"\(NIF\) " + NIF + r"\b", text)
    require(match and len(ids) == 1 and text.count("(NIF)") == 1)
    return company(match[1], "".join(ids[0]), paragraph)


def direct_members(lines):
    start, = [i for i, t in enumerate(lines) if t == "Sociedad Absorbente"]
    require(lines[start+2:start+4] == ["Sociedades Absorbidas", "Los datos de las Sociedades Absorbidas son:"])
    owner = identified(lines[start+1], start+2, "La Sociedad Absorbente se denomina ")
    children = []
    for i in range(start+4, len(lines)):
        if lines[i].startswith("Procedimiento de fusión y calendario"):
            break
        children.append(identified(lines[i], i+1))
    else:
        raise ValueError("no section boundary")
    require(1 <= len(children) <= 12)
    return owner, children


def common_members(text, number):
    match = re.match(r"Con fecha \d{1,2} de \w+ de \d{4}, el socio único de (" + NAME +
                     r"), con NIF " + NIF + r", y accionista único de (" + NAME +
                     r"), con NIF " + NIF + r", acordó la fusión por absorción de ", text)
    require(match and text.endswith("al tratarse de una fusión de " + COMMON + ".")
            and text[match.end():].startswith(match[4] + " por " + match[1]))
    return [company(match[i], match[i+1]+match[i+2], number) for i in (1, 4)]


def compile_notice(raw, cve, pin):
    require(len(raw) <= LIMIT and digest(raw) == pin and re.fullmatch(r"BORME-C-\d{4}-\d{1,7}", cve))
    root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False))
    require(root.tag == "documento" and not root.getroottree().docinfo.doctype)
    meta, = root.findall("metadatos")
    body, = root.findall("texto")
    def field(key):
        element, = meta.findall(key)
        return element.text or ""
    section, = meta.findall("seccion")
    require(field("identificador") == cve and field("departamento") == "FUSIONES Y ABSORCIONES DE EMPRESAS"
            and section.get("codigo") == "C")
    day = datetime.strptime(field("fecha_publicacion"), "%Y%m%d").date()
    pdf = f"https://www.boe.es/borme/dias/{day:%Y/%m/%d}/pdfs/{cve}.pdf"
    require(field("url_pdf") == pdf and str(day.year) == cve.split("-")[2])
    title = " ".join(field("titulo").split()).upper()
    lines = [" ".join("".join(p.itertext()).split()) for p in body.findall("p")]
    require(not re.search(r"corrección de errores|rectificación|fe de erratas", " ".join([title]+lines), re.I))
    direct = [i for i, t in enumerate(lines, 1) if "toda vez que " + DIRECT + "," in t]
    common = [i for i, t in enumerate(lines, 1) if COMMON in t]
    require(bool(direct) != bool(common))
    if direct:
        owner, members = direct_members(lines)
        kind, phrase = "direct_wholly_owned", DIRECT
        parties = [owner, *members]
    else:
        number, = common
        members = common_members(lines[number-1], number)
        owner = None
        kind, phrase = "same_sole_holder_unidentified", COMMON
        parties = members
    require(len({x["nif"] for x in parties}) == len(parties))
    expected = parties[0]["name"] + " (SOCIEDAD ABSORBENTE) " + " ".join(x["name"] for x in parties[1:])
    expected += " (SOCIEDADES ABSORBIDAS)" if len(parties) > 2 else " (SOCIEDAD ABSORBIDA)"
    require(expected.upper() == title)
    return dict(cve=cve, publication_date=day.isoformat(), pdf=pdf, xml_sha256=pin,
                xml="https://www.boe.es/diario_borme/xml.php?id="+cve,
                url="https://www.boe.es/diario_borme/txt.php?id="+cve,
                kind=kind, owner=owner, companies=members, statement=phrase, paragraphs=direct or common)


def build(directory, reviews):
    require(1 <= len(reviews) <= MAX_DOCS)
    records = {}
    for review in reviews:
        pin = review["sha256"]
        require(re.fullmatch("[a-f0-9]{64}", pin))
        record = compile_notice(read_file(directory/(pin+".xml"), LIMIT), review["cve"], pin)
        require(records.setdefault(record["cve"], record) == record)
    return dict(version=VERSION, notices=sorted(records.values(), key=lambda x: (x["publication_date"], x["cve"])))


def lookup(identifier):
    out = dict(status="not_configured", coverage="reviewed_notices_only", current_status="unverified",
               interpretation=NOTE, notices=[])
    if not corporate_number(identifier):
        return dict(out, status="unsupported_identifier")
    path, pin = os.getenv("GROUP_REVIEW_FILE"), os.getenv("GROUP_REVIEW_SHA256")
    if not path and not pin:
        return out
    try:
        raw = read_file(Path(path), LIMIT)
        require(digest(raw) == pin)
        data = json.loads(raw)
        records = data["notices"]
        require(data["version"] == VERSION and 1 <= len(records) <= MAX_DOCS)
        require(len({x["cve"] for x in records}) == len(records))
        matches = []
        for record in records:
            owner = record["owner"]
            if owner and owner["nif"] == identifier:
                role = "direct_holder"
            elif any(x["nif"] == identifier for x in record["companies"]):
                role = "subsidiary" if owner else "shared_holder_company"
            else:
                continue
            matches.append(dict(record, query_role=role))
        return dict(out, version=VERSION, catalog_sha256=pin, reviewed=len(records),
                    status="observed" if matches else "not_found_in_reviewed_notices",
                    catalog_publication_bounds=[records[0]["publication_date"], records[-1]["publication_date"]],
                    continuous_coverage=False, matched=len(matches), truncated=len(matches) > MAX_RESULTS,
                    notices=matches[-MAX_RESULTS:])
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        return dict(out, status="unavailable")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("directory", "review", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    data = build(args.directory, json.loads(read_file(args.review, LIMIT)))
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    require(len(raw) <= LIMIT)
    with open(args.output, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(raw)
    print(digest(raw))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, etree.XMLSyntaxError):
        sys.exit("Review rejected. Check XML, roles, publication and digests.")
