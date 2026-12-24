"""Conservative extraction of published BORME A mentions, scoped to one notice."""
from datetime import date
import re

# Only recognize explicit headings. Unknown prose ends the current role list.
ACTIONS = {"Ceses/Dimisiones": "cessation", "Nombramientos": "appointment",
           "Revocaciones": "revocation", "Reelecciones": "reappointment"}
HEADING = re.compile(r"(?:^|(?<=\. ))(Ceses/Dimisiones|Nombramientos|Revocaciones|Reelecciones|"
                     r"Cambio de denominación social|Declaración de unipersonalidad|"
                     r"Cambio de identidad del socio único)\. +")
ROLE = re.compile(r"(Adm\. (?:[UÚ]nico|Mancom\.|Solid\.)|LiqUnico|Apoderado|"
                  r"Presidente|Vicepresidente|Consejero|Secretario|Tesorero|Socio [uú]nico): +")
REGISTER = re.compile(r"\bH +([A-Z]{1,3} +\d+) *, *I/A +([0-9]+) +"
                      r"\( *(\d{1,2})\.(\d{1,2})\.(\d{2}|\d{4})\)")
MAX_EVENTS = 32


def registration(raw, published):
    matches = list(REGISTER.finditer(raw))
    if len(matches) != 1:
        return None
    sheet, entry, day, month, year = matches[0].groups()
    result = {"sheet": sheet, "entry": entry, "registration_date": None}
    try:
        publication = date.fromisoformat(published)
        # Do not silently assign a century to ambiguous historical references.
        yyyy = int(year) if len(year) == 4 else publication.year // 100 * 100 + int(year)
        recorded = date(yyyy, int(month), int(day))
        if recorded <= publication and (len(year) == 4 or publication.year - yyyy < 50):
            result["registration_date"] = recorded.isoformat()
    except (ValueError, TypeError):
        pass
    return result


def mentions(body):
    # A correction can quote an entire earlier appointment. Never replay it.
    correction = re.search(r"\b(?:Fe de erratas|Rectificación)[:.]", body, re.I)
    if correction:
        text = body[correction.start():]
        event = {"kind": "correction", "text": text, "requires_review": True}
        role = re.search(r"\b(?:apoderad[oa] mancomunad[oa] y solidari[oa]|administrador[a]? únic[oa])\b", text, re.I)
        if role:
            event["role_mentioned"] = role[0]
        yield event
        return
    for heading in HEADING.finditer(body):
        category = heading[1]
        pos = heading.end()
        if category == "Cambio de denominación social":
            name = body[pos:].split(". ", 1)[0].rstrip(".")
            if name:
                yield {"kind": "name_change", "published_name": name}
            continue
        action = ACTIONS.get(category, "sole_shareholder_declaration")
        while role := ROLE.match(body, pos):
            if role[1].startswith("Socio ") != (action == "sole_shareholder_declaration"):
                break
            stop = body.find(". ", role.end())
            names = body[role.end():stop if stop >= 0 else None].rstrip(".")
            if ":" in names or len(names) > 2000:
                break
            for name in names.split(";"):
                if name.strip():
                    yield {"kind": action, "role": role[1], "published_name": name.strip()}
            if stop < 0:
                break
            pos = stop + 2


def extract(record):
    """Keep events nested under the original publication and raw acts."""
    meta = record.get("metadata") or {}
    if meta.get("seccion") != "A":
        return None
    published = record.get("date")
    result = {"publication_date": published, "current_status": "unverified",
              "identity": "unlinked_mentions", "extraction": "partial", "events": []}
    acts = meta.get("actos")
    if not (meta.get("identificador") and meta.get("numero_anuncio") and isinstance(acts, list)):
        return result
    seen = set()
    for index, paragraph in enumerate(acts):
        if not isinstance(paragraph, str):
            continue
        normalized = " ".join(paragraph.split())
        if normalized in seen:
            continue
        seen.add(normalized)
        body, _, raw = normalized.partition("Datos registrales.")
        registry = registration(raw, published)
        for mention in mentions(body.strip()):
            if len(result["events"]) >= MAX_EVENTS:
                result["truncated"] = True
                return result
            result["events"].append(dict(mention, act_index=index, registry=registry))
    return result
