"""Operator-reviewed BORME C statements. Each notice is its own historical scope."""
import argparse
from datetime import date, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys

from lxml import etree

from common.user_agent import OPERATOR_AGENT
from .analytics import corporate_number
from .bidder_pdf import read_file

LEGACY = "borme-c-ownership-v1"
VERSION = "borme-c-ownership-v2"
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
        "de la fusión, vigencia, perímetro consolidado ni titularidad indirecta. holder no precisa vía directa. Consultar solo las contrapartes del anuncio. No sumar importes.")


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


# En anuncios de dos partes la cabecera delimita las razones sociales.
# La mera identificación de ambas en una fusión no acredita titularidad.
LEGAL = r"(?:S\.[AL]\.(?:U\.)?|SOCIEDAD (?:ANÓNIMA|LIMITADA)(?: UNIPERSONAL)?)"
PARTY = r"[\w .&'’,-]{1,140}?,? " + LEGAL
PAIR = re.compile(r"(" + PARTY + r") \(SOCIEDAD ABSORBENTE\) (" + PARTY + r") \(SOCIEDAD ABSORBIDA\)")
TAX = re.compile(r"\bN\.?I\.?F\.?(?:\))?(?: número)?\s*:?\s*" + NIF + r"\b", re.I)


def pair_members(lines, title):
    pair = PAIR.fullmatch(title)
    require(pair)
    holder, subsidiary = pair.groups()
    require(holder != subsidiary and not re.search(r"\b(?:CIF|C\.I\.F)\b", " ".join(lines), re.I))
    ids = [(n, "".join(m.groups())) for n, line in enumerate(lines, 1) for m in TAX.finditer(line)]
    require(len(ids) == 2 and sum(len(re.findall(r"\bN\.?I\.?F\b", t, re.I)) for t in lines) == 2)
    (a, first), (b, second) = ids
    require(corporate_number(first) and corporate_number(second))

    def party(name, nif, number):
        return dict(name=name, nif=nif, paragraph=number)

    owner, child = party(holder, first, a), party(subsidiary, second, b)
    if a == b:
        # Cada identificación termina antes del siguiente rol. El nombre anterior
        # de la absorbente no se convierte en alias ni en una tercera entidad.
        prefix = r"El socio único de "
        location = r",? con domicilio social en [^()]{1,240}? y número de identificación fiscal \(NIF\): "
        pattern = (prefix + re.escape(holder) + r"(?: \(anteriormente denominada " + PARTY + r"\))?"
                   + location + NIF + r" \(Sociedad Absorbente\) y el socio único de "
                   + re.escape(subsidiary) + location + NIF + r", han acordado .{0,80}?su fusión, "
                   + r"mediante la absorción por " + re.escape(holder) + " de la sociedad "
                   + re.escape(subsidiary) + r"(?=,|\.|$)")
        require(re.match(pattern, lines[a-1], re.I))
        phrase = holder + " es titular de todas las participaciones de la sociedad absorbida"
        number, = [i for i, t in enumerate(lines, 1)
                   if t.upper().endswith(", DADO QUE " + phrase.upper() + ".")]
        require(number > a)
        statement = lines[number-1][-len(phrase)-1:-1]
        return owner, child, "wholly_owned", statement, [number]

    # Identificación por apartados consecutivos: cabecera de rol seguida de su ficha fiscal.
    require(a >= 2 and b == a + 2)
    for n, label, name, role, item in ((a, "A", holder, "ABSORBENTE", owner),
                                        (b, "B", subsidiary, "ABSORBIDA", child)):
        heading = lines[n-2].upper().replace(". UNIPERSONAL (", ".U. (")
        require(heading == f"{label}. {name} (SOCIEDAD {role})")
        require(re.fullmatch(r"Domiciliada en .{1,1600}? y con N\.I\.F\. número " + NIF + r"\.",
                             lines[n-1], re.I))
        item["name_paragraph"] = n-1
    phrase = "La Sociedad Absorbida está íntegramente participada de forma directa por " + holder
    number, = [i for i, line in enumerate(lines, 1)
               if re.match(re.escape(phrase) + r"(?: por lo que |$)", line, re.I)]
    return owner, child, "direct_wholly_owned", lines[number-1][:len(phrase)], [number]


def connections(record, identifier):
    """Solo aristas incidentes en el NIF consultado, sin cierre transitivo."""
    owner = record["owner"]
    role = ("direct_holder" if record["kind"] == "direct_wholly_owned" else "holder")
    if not owner:
        role = peer = "shared_holder_company"
        others = [x for x in record["companies"] if x["nif"] != identifier]
    elif owner["nif"] == identifier:
        peer, others = "subsidiary", record["companies"]
    else:
        role, peer, others = "subsidiary", role, [owner]
    return dict(record, query_role=role, counterparty_role=peer,
                counterparty_nifs=[x["nif"] for x in others])


def parse_notice(raw, cve, pin):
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
    require(0 < len(title) <= 4096)
    lines = [" ".join("".join(p.itertext()).split()) for p in body.findall("p")]
    issue = int(field("diario_numero")) if meta.findall("diario_numero") else None
    ref = dict(cve=cve, publication_date=day.isoformat(), pdf=pdf, xml_sha256=pin, issue=issue,
               xml="https://www.boe.es/diario_borme/xml.php?id="+cve,
               url="https://www.boe.es/diario_borme/txt.php?id="+cve)
    return issue, title, lines, ref


def compile_notice(raw, cve, pin):
    return ownership(*parse_notice(raw, cve, pin))


def ownership(_issue, title, lines, ref):
    require(not re.search(r"corrección de errores|rectificación|fe de erratas|deja[n]? sin efecto|"
                          r"fusión inversa|absorción inversa|anula y sustituye|desistimiento",
                          " ".join([title]+lines), re.I))
    direct = [i for i, t in enumerate(lines, 1) if "toda vez que " + DIRECT + "," in t]
    common = [i for i, t in enumerate(lines, 1) if COMMON in t]
    require(not (direct and common))
    references = direct or common
    if direct:
        owner, members = direct_members(lines)
        kind, phrase = "direct_wholly_owned", DIRECT
        parties = [owner, *members]
    elif common:
        number, = common
        members = common_members(lines[number-1], number)
        owner = None
        kind, phrase = "same_sole_holder_unidentified", COMMON
        parties = members
    else:
        owner, child, kind, phrase, references = pair_members(lines, title)
        members = [child]
        parties = [owner, child]
    require(len({x["nif"] for x in parties}) == len(parties))
    expected = parties[0]["name"] + " (SOCIEDAD ABSORBENTE) " + " ".join(x["name"] for x in parties[1:])
    expected += " (SOCIEDADES ABSORBIDAS)" if len(parties) > 2 else " (SOCIEDAD ABSORBIDA)"
    require(expected.upper() == title)
    return dict(**ref,
                kind=kind, owner=owner, companies=members, statement=phrase, paragraphs=references)


MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
REFERENCE = re.compile(r"en el BORME número ([0-9]{1,3}) de fecha ([0-9]{1,2}) de ([a-z]+) de ([0-9]{4})")


def title_key(title):
    # Solo para comprobar los roles de una sustitución revisada. Nunca asigna NIF.
    value = title.translate(str.maketrans("ÁÉÍÓÚ", "AEIOU"))
    value = value.replace("SOCIEDAD LIMITADA", "S.L.").replace("SOCIEDAD ANONIMA", "S.A.")
    value = value.replace(". UNIPERSONAL", ".U.")
    match = re.fullmatch(r"(.+?) \( ?SOCIEDAD ABSORBENTE\) (.+?) \(SOCIEDAD(?:ES)? ABSORBIDAS?\)", value)
    require(match)

    def parties(names):
        result = []
        label = re.compile(r"([^()]{1,160}?) (S\.[AL]\.(?:U\.)?)(?=,? |$)")
        while names:
            match = label.match(names)
            require(match and len(result) < 12)
            result.append((match[1].strip(" ,"), match[2]))
            names = names[match.end():]
        require(result and len(set(result)) == len(result))
        return sorted(result)

    parent, children = parties(match[1]), parties(match[2])
    require(len(parent) == 1 and parent[0] not in children)
    return parent, children


def replacement(directory, original, review):
    _, title, _, ref = original
    number, new_title, lines, new_ref = read_notice(directory, review)
    require(ref["issue"] and number and ref["publication_date"] < new_ref["publication_date"])
    require(title_key(title) == title_key(new_title))
    paragraph, = [i for i, t in enumerate(lines, 1)
                  if t.startswith("Esta publicación deja sin efecto los anuncios de fusión por absorción "
                                  "de estas sociedades publicados en el BORME número ")]
    dates = []
    for issue, day, month, year in REFERENCE.findall(lines[paragraph-1]):
        dates.append((int(issue), date(int(year), MONTHS.index(month)+1, int(day)).isoformat()))
    require(dates.count((ref["issue"], ref["publication_date"])) == 1)
    require(all(day < new_ref["publication_date"] for _, day in dates))
    return dict(original=ref, replacement=new_ref, paragraph=paragraph,
                scope="notice_only", basis="operator_review_issue_date_and_roles")


def read_notice(directory, review):
    pin = review["sha256"]
    require(re.fullmatch("[a-f0-9]{64}", pin))
    return parse_notice(read_file(directory/(pin+".xml"), LIMIT), review["cve"], pin)


def build(directory, reviews):
    require(isinstance(reviews, list) and 1 <= len(reviews) <= MAX_DOCS)
    records, withheld, versions = {}, {}, {}
    for review in reviews:
        require(set(review) in ({"cve", "sha256"}, {"cve", "sha256", "superseded_by"}))
        cve = review["cve"]
        require(versions.setdefault(cve, review["sha256"]) == review["sha256"])
        parsed = read_notice(directory, review)
        if "superseded_by" in review:
            new = review["superseded_by"]
            require(set(new) == {"cve", "sha256"} and new["cve"] != cve)
            require(versions.setdefault(new["cve"], new["sha256"]) == new["sha256"])
            item = replacement(directory, parsed, new)
            require(withheld.setdefault(cve, item) == item and cve not in records)
        else:
            require(cve not in withheld)
            record = ownership(*parsed)
            require(records.setdefault(cve, record) == record)
    require(len(versions) <= MAX_DOCS)
    # Si el mismo anuncio posterior se revisa para varias fechas, se conserva
    # la misma versión. Una fecha no puede señalar dos originales del mismo grupo.
    targets = {(x["replacement"]["cve"], x["original"]["publication_date"]) for x in withheld.values()}
    require(len(targets) == len(withheld))
    return dict(version=VERSION, notices=sorted(records.values(), key=lambda x: (x["publication_date"], x["cve"])),
                superseded=[withheld[key] for key in sorted(withheld)])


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
        withheld = data["superseded"] if data["version"] == VERSION else []
        require(data["version"] in (LEGACY, VERSION) and 1 <= len(records)+len(withheld) <= MAX_DOCS)
        require(not {x["cve"] for x in records}.intersection(x["original"]["cve"] for x in withheld))
        out["excluded_superseded_notices"] = len(withheld)
        if not records:
            return dict(out, version=data["version"], status="no_eligible_notices", catalog_sha256=pin, reviewed=0,
                        continuous_coverage=False)
        require(len({x["cve"] for x in records}) == len(records))
        matches = []
        for record in records:
            owner = record["owner"]
            if ((owner and owner["nif"] == identifier)
                    or any(x["nif"] == identifier for x in record["companies"])):
                matches.append(connections(record, identifier))
        return dict(out, version=data["version"], catalog_sha256=pin, reviewed=len(records),
                    status="observed" if matches else "not_found_in_reviewed_notices",
                    catalog_publication_bounds=[records[0]["publication_date"], records[-1]["publication_date"]],
                    continuous_coverage=False, matched=len(matches), truncated=len(matches) > MAX_RESULTS,
                    notices=matches[-MAX_RESULTS:])
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return dict(out, status="unavailable")


def recheck(data):
    """Verificar el mismo XML, sin publicar revisiones ni interpretar bajas."""
    import requests
    import time
    from urllib3.exceptions import HTTPError

    refs = {r["cve"]: r["xml_sha256"] for r in data["notices"]}
    for item in data["superseded"]:
        for key in ("original", "replacement"):
            ref = item[key]
            refs[ref["cve"]] = ref["xml_sha256"]
    require(1 <= len(refs) <= 4)
    results = []
    with requests.Session() as session:
        session.trust_env = False
        for cve, pin in sorted(refs.items()):
            if results:
                time.sleep(1)
            url = "https://www.boe.es/diario_borme/xml.php?id=" + cve
            item = dict(cve=cve, expected_sha256=pin, status="unavailable")
            results.append(item)
            try:
                with session.get(url, timeout=(4, 10), allow_redirects=False, stream=True,
                                 headers={"User-Agent": OPERATOR_AGENT, "Accept-Encoding": "identity"}) as response:
                    item["http"] = response.status_code
                    if response.status_code != 200:
                        continue
                    raw = response.raw.read(LIMIT+1, decode_content=False)
                    new = digest(raw)
                    parse_notice(raw, cve, new)
                    item.update(observed_sha256=new, status="unchanged" if pin == new else "review_required")
            except (requests.RequestException, HTTPError, OSError, ValueError, etree.XMLSyntaxError):
                continue
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-origin", action="store_true", help="Revisar hasta 4 XML en BOE, sin publicar")
    for key in ("directory", "review"):
        parser.add_argument(key, type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    args = parser.parse_args()
    require(args.check_origin == (args.output is None))
    data = build(args.directory, json.loads(read_file(args.review, LIMIT)))
    if args.check_origin:
        from datetime import timezone
        checks = recheck(data)
        print(json.dumps(dict(checked_at=datetime.now(timezone.utc).isoformat(), checks=checks)))
        sys.exit(int(any(x["status"] != "unchanged" for x in checks)))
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
