"""Conservative page-local roster and resolution candidates, never admitted evidence."""
from collections import Counter
import re

from . import bidders
from .bidder_pdf import digest
from .bidder_mentions import check_label

HEADER = re.compile(
    r"\b(?:se han presentado (?:\w+ ){1,5}(?:proposiciones|ofertas)"
    r"(?: correspondientes a las (?:siguientes )?empresas)?|"
    r"(?:relación de )?(?:licitadores|empresas|ofertas|proposiciones) presentad[oa]s)\s*:", re.I)
ROW = re.compile(r"(?:[-•] ?)?(?:NIF|CIF)\s*:\s*([A-Z0-9*.-]{5,16})\s+", re.I)
FORM = re.compile(r"\bS\.? ?[AL]\.?(?:[UP]\.?)?(?=\s|,|;|$)", re.I)
ORDER = re.compile(
    r"(?:(?:^|\s)\d{1,2}[ºª]?\.?-\s*|(?:^|[.:;] )(?:se acuerda|se resuelve)\s+)"
    r"(admitir|excluir)(?: (?:del|en el|al) procedimiento(?: de licitación)?)?"
    r" a (?:(?:la empresa|las empresas) )?", re.I)
STATUS = re.compile(r"\s*[-:|]\s*(admitid[oa]|excluid[oa])(?=$|\s*[-•]?\s*(?:NIF|CIF)\s*:)", re.I)
LOT = re.compile(r"\b(?:lotes?|lots?)\b", re.I)


def cite(pages, page, a, b):
    text = pages[page-1]
    return dict(page=page, offset=a, length=b-a, quote_sha256=digest(text[a:b].encode()))


def label_key(label):
    return " ".join(
        label.upper().replace(",", " ").replace(".", "").split())


def decision(word):
    return "excluded" if word.lower().startswith("excl") else "admitted"


RANK_TITLE = (
    r"\bclasificación de las (?:proposiciones|ofertas) admitidas"
    r"(?:, [^:]{0,200})?: ")
RANK = re.compile(RANK_TITLE + "Nº ", re.I)
TABLE = re.compile(
    RANK_TITLE + r"\| N[º°](?: DE ORDEN)? \| (?:EMPRESAS|LICITADORES) \|"
    r"(?: [^|]{1,120} \|){1,16} \|(?: :?-{3,}:? \|){3,18}", re.I)
TABLE_ROW = re.compile(
    r" \| (?P<rank>[1-9]\d{0,2}) \| (?P<label>[^|]{2,200}) \|"
    r"(?P<cells>(?: [^|]{1,160} \|){1,16})")
RANK_ROW = re.compile(
    r"(?<!\S)[1-9]\d{0,2} (?P<label>[^0-9:;]{2,190}?\bS\.? ?[AL]\.?(?:[UP]\.?)?)"
    r"(?= [0-9][0-9.,]* (?:Euros?|Puntos?|€)(?: |$))", re.I)


def table_rows(text, start, end):
    # Solo filas consecutivas de la tabla identificada. Nunca saltar a otra tabla.
    for rank in range(1, 129):
        row = TABLE_ROW.match(text, start, end)
        if not row or int(row["rank"]) != rank:
            return
        if re.search(r" [0-9][0-9.,]* (?:Euros?|Puntos?|€) ", row["cells"], re.I):
            yield row
        start = row.end()


def classifications(pages, unique, markdown=False):
    for n, text in enumerate(pages, 1):
        headers = list(RANK.finditer(text))
        if markdown:
            headers.extend(TABLE.finditer(text))
        if len(headers) != 1:
            continue
        header = headers[0]
        stop = re.search(r"\b(?:documento firmado|resuelve|acuerda|excluir|exclusiones|"
                         r"adjudicar|propuesta|licitadores excluidos)\b|\d+[ºª]\.?-", text[header.end():], re.I)
        end = header.end() + stop.start() if stop else len(text)
        rows = (table_rows(text, header.end(), end) if header.re is TABLE
                else RANK_ROW.finditer(text, header.end(), end))
        for row in rows:
            item = unique.get(label_key(row["label"]))
            if item:
                item["decisions"].append(dict(
                    state="admitted", basis="ranked_local_name_only",
                    header=cite(pages, n, header.start(), header.end()),
                    citation=cite(pages, n, row.start(), row.end())))


def candidates(pages, *, markdown=False):
    headers = [(n, h) for n, text in enumerate(pages, 1) for h in HEADER.finditer(text)]
    if len(headers) != 1:
        return dict(status="no_unique_roster", entries=[])
    page, header = headers[0]
    text = pages[page-1]
    pos = header.end()
    entries = []
    skipped = 0
    for _ in range(128):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        row = ROW.match(text, pos)
        if not row:
            break
        nif = row[1]
        end = FORM.search(text, row.end(), min(len(text), row.end()+201))
        following = ROW.search(text, row.end(), min(len(text), row.end()+201))
        if not end or (following and following.start() < end.start()):
            skipped += 1
            if not following:
                break
            pos = following.start()
            continue
        label = text[row.end():end.end()]
        pos = end.end()
        status = STATUS.match(text, pos)
        if status:
            pos = status.end()
        if not bidders.valid(nif):
            skipped += 1
            continue
        try:
            check_label(label, "ute" if nif.startswith("U") else "company")
        except ValueError:
            skipped += 1
            continue
        item = dict(identifier=nif, label=label, participation="submitted",
                    citation=cite(pages, page, row.start(), end.end()), decisions=[])
        if status:
            item["decisions"].append(dict(state=decision(status[1]), basis="same_row",
                                          citation=cite(pages, page, row.start(), status.end())))
        entries.append(item)

    names = Counter(label_key(e["label"]) for e in entries)
    ids = Counter(e["identifier"] for e in entries)
    scoped = any(LOT.search(t) for t in pages)
    # A name in a separate resolution is only a local lead, never a fiscal link.
    if not scoped and not any(re.search(r"\b(?:propuesta de resolución|se propone excluir|se propone admitir|no se acuerda|no se resuelve)\b", t, re.I) for t in pages):
        unique = {label_key(e["label"]): e for e in entries
                  if names[label_key(e["label"])] == ids[e["identifier"]] == 1}
        classifications(pages, unique, markdown)
        for n, t in enumerate(pages, 1):
            for order in ORDER.finditer(t):
                start = order.end()
                for _ in range(128):
                    end = FORM.search(t, start, min(len(t), start+201))
                    if not end:
                        break
                    item = unique.get(label_key(t[start:end.end()]))
                    if not item:
                        break
                    item["decisions"].append(dict(state=decision(order[1]), basis="local_name_only",
                                                  citation=cite(pages, n, order.start(), end.end())))
                    separator = re.compile(r"(?:, |; | )(?:(?:y |e )?(?:a )?)").match(t, end.end())
                    if not separator:
                        break
                    start = separator.end()
    for e in entries:
        states = {d["state"] for d in e["decisions"]}
        e["assessment"] = ("ambiguous" if ids[e["identifier"]] > 1 or names[label_key(e["label"])] > 1
                           else "conflict" if len(states) > 1
                           else next(iter(states)) if states else "unknown")
    return dict(scope="document_only", status="document_only" if scoped else "review_required",
                roster_header=cite(pages, page, header.start(), header.end()),
                skipped_rows=skipped, entries=entries)
