"""Offline admission of selected corporate cards in public quarterly registers."""
import argparse
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

from .analytics import corporate_number
from .archive import archive_local
from .bidder_pdf import extract, digest, read_file, MAX_PDF
from .ute import load_events, MAX_FILE

VERSION = "quarterly-cards-es-1"
# Layout and issuer must be reviewed together before adding a new origin.
ISSUERS = {"transparencia.burgos.es": "P0900000A"}
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DAY = r"\d{1,2} de [a-z]+ de \d{4}"
EUR = r"((?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}) €"
CARD = re.compile(
    r"([A-Z]\d{7}[A-Z0-9]) - .+? Objeto del contrato: (.+?) Duración: (.+?) "
    r"Importe con IVA: " + EUR + r" Adjudicatario: ([AB]\d{8}) - .+? "
    r"Fecha Adjudicación: (" + DAY + r") Importe adjudicado trimestre: " + EUR + r"(?= |$)"
)


def day(raw):
    d, m, y = raw.split(" de ")
    return date(int(y), MONTHS.index(m) + 1, int(d)).isoformat()


def money(raw):
    return str(Decimal(raw.replace(".", "").replace(",", ".")))


def issuer(url):
    u = urlsplit(url)
    if (u.scheme != "https" or u.netloc not in ISSUERS or u.fragment or u.query
            or not re.fullmatch(r"/[a-zA-Z0-9_./-]{1,400}\.pdf", u.path) or ".." in u.path):
        raise ValueError("unreviewed origin")
    return ISSUERS[u.netloc]


def parse(pages, url, sha, extractor, selection):
    buyer = issuer(url)
    header = re.match(f"Desde el ({DAY}) hasta el día ({DAY}), .*? con CIF ([A-Z0-9]+),", pages[0])
    if not header or header[3] != buyer:
        raise ValueError("unexpected register header")
    start, end = map(day, header.groups()[:2])
    rows = []
    for key in selection:
        if not re.fullmatch(r"[1-9]\d?:[1-9]\d?", key):
            raise ValueError("expected page:ordinal")
        page, ordinal = map(int, key.split(":"))
        blocks = pages[page-1].split("Entidad: ") if page <= len(pages) else []
        match = CARD.match(blocks[ordinal]) if ordinal < len(blocks) else None
        if not match or match[1] != buyer or not corporate_number(match[5]):
            raise ValueError("unsupported, incomplete or noncorporate card")
        # Never span two entries or copy free text, contact details or names.
        for label in ("Objeto del contrato:", "Duración:", "Adjudicatario:", "Fecha Adjudicación:",
                      "Importe con IVA:", "Importe adjudicado trimestre:"):
            if match[0].count(label) != 1:
                raise ValueError("ambiguous card")
        row = dict(adapter=VERSION, extractor=extractor, url=url, document_sha256=sha,
                   page=page, ordinal=ordinal, start=start, end=end, buyer_id=buyer,
                   winner_id=match[5], award_date=day(match[6]), gross_eur=money(match[4]),
                   subject_sha256=digest(match[2].encode()), quarter_context_eur=money(match[7]),
                   folder_id=None, lot_id=None)
        validate(row)
        rows.append(row)
    unique(rows)
    return sorted(rows, key=lambda r: (r["page"], r["ordinal"]))


def validate(row):
    fields = {"adapter", "extractor", "url", "document_sha256", "page", "ordinal", "start", "end",
              "buyer_id", "winner_id", "award_date", "gross_eur", "subject_sha256",
              "quarter_context_eur", "folder_id", "lot_id"}
    if (not isinstance(row, dict) or set(row) != fields
            or not re.fullmatch(r"[0-9.]{1,24}", row["extractor"])
            or row["adapter"] != VERSION or issuer(row["url"]) != row["buyer_id"]
            or not corporate_number(row["winner_id"])
            or not date.fromisoformat(row["start"]) <= date.fromisoformat(row["award_date"]) <= date.fromisoformat(row["end"])
            or any(not re.fullmatch("[a-f0-9]{64}", row[k]) for k in ("subject_sha256", "document_sha256"))
            or any(not re.fullmatch(r"[0-9]{1,14}\.[0-9]{2}", row[k]) for k in ("gross_eur", "quarter_context_eur"))
            or any(type(row[k]) is not int or not 1 <= row[k] <= 99 for k in ("page", "ordinal"))
            or row["folder_id"] is not None or row["lot_id"] is not None):
        raise ValueError("invalid corporate evidence")


def unique(rows):
    if not 1 <= len(rows) <= 100 or len({(r["document_sha256"], r["page"], r["ordinal"]) for r in rows}) != len(rows):
        raise ValueError("duplicate or excessive selection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("url")
    parser.add_argument("sha256")
    parser.add_argument("archive", type=Path)
    parser.add_argument("cards", nargs="+")
    args = parser.parse_args()
    issuer(args.url)
    raw = read_file(args.pdf, MAX_PDF)
    if digest(raw) != args.sha256:
        raise ValueError("reviewed digest mismatch")
    version, pages = extract(raw)
    rows = parse(pages, args.url, args.sha256, version, args.cards)
    review = json.dumps(rows, sort_keys=True).encode()
    if len(review) > MAX_FILE:
        raise ValueError("review exceeds budget")
    args.archive.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.archive.is_symlink() or args.archive.stat().st_mode & 0o077:
        raise ValueError("private archive required")
    with tempfile.TemporaryDirectory(dir=args.archive) as tmp:
        for data in (raw, review):
            path = Path(tmp) / "stage"
            path.write_bytes(data)
            archive_local(path, digest(data), len(data), args.archive)
    print(json.dumps(dict(review_sha256=digest(review), cards=len(rows), document_sha256=args.sha256)))



def fiscal(parties, expected):
    if not parties:
        return "unknown"
    values = {i["value"] for party in parties if party for i in party["identifiers"]
              if i["scheme"] in ("NIF", "CIF")}
    if len(parties) != 1 or len(values) > 1:
        return "ambiguous"
    if not values:
        return "unknown"
    return "equal" if expected in values else "different"


def contrast(card, record, result, project):
    gross = {Decimal(a["value"]) for a in project.get("amounts", [])
             if (a["kind"], a["tax"], a["currency"]) == ("award", "included", "EUR")}
    amount = "unknown"
    if len(gross) > 1:
        amount = "ambiguous"
    elif gross:
        amount = "equal" if Decimal(card["gross_eur"]) in gross else "different"
    when = result["award_date"]
    return dict(buyer=fiscal([record["buyer"]], card["buyer_id"]),
                winner=fiscal(result["winners"], card["winner_id"]),
                date=("equal" if when == card["award_date"] else "different") if when else "unknown",
                gross_eur=amount, folder="unknown", lot="unknown", link="unverified")


def compare(rows, records):
    comparisons = []
    for record in records:
        for index, result in enumerate(record["results"] or []):
            for j, project in enumerate(result["awarded_projects"] or [{}]):
                if len(comparisons) >= 20:
                    return comparisons, True
                comparisons.append(dict(source_id=record["source_id"], version_sha256=record["version_sha256"],
                    folder_id=record["folder_id"], result_index=index, project_index=j if project else None,
                    lot_id=project.get("lot_id") or result.get("lot_id"), award_date=result["award_date"],
                    amounts=project.get("amounts", []),
                    by_card=[contrast(r, record, result, project) for r in rows]))
    return comparisons, False


def lookup(args):
    from .query import RecoverableQueryError, shape, query, integer, string
    winner = string(args, "source_id", True, 9)
    if not corporate_number(winner):
        raise RecoverableQueryError("source_id requires a corporate A/B NIF")
    args = {k: v for k, v in args.items()
            if not (v is False and k in {"include_execution", "include_ute", "include_local_unverified"})}
    allowed = {"dataset", "source_id", "offset", "limit"}
    q = None
    if "compare_dataset" in args:
        allowed.update({"compare_dataset", "compare_source_id", "period", "periods"})
        q = shape("contract", dict(dataset=args["compare_dataset"], source_id=args.get("compare_source_id"),
                                   **{k: args[k] for k in ("period", "periods") if k in args}))
    if set(args) - allowed:
        raise RecoverableQueryError("unsupported register filters; periods require a PLACSP comparison")
    offset = integer(args, "offset", 0, 0, 100)
    limit = min(5, integer(args, "limit", 5, 1, 50))
    events, state = load_events("REGISTER", validate)
    if state == "loaded":
        try:
            unique(events)
        except ValueError:
            events, state = [], "unavailable"
    selected = [e for e in events if e["winner_id"] == winner]
    rows = selected[offset:offset+limit]
    data = dict(register_scope=state, coverage="partial" if state == "loaded" else "unknown",
                winner_id=winner, rows=rows, selected_cards=len(selected) if state == "loaded" else None,
                next_offset=offset+limit if offset+limit < len(selected) else None,
                comparison="not_requested" if not q else "no_cards_on_page",
                note="Solo fichas revisadas. Importe con IVA en EUR. El subtotal trimestral es contexto repetido. "
                     "No sumar fichas, versiones ni fuentes. Sin prueba de pago. Sin expediente ni lote provincial. "
                     "by_card sigue el orden de rows. Solo se contrasta el Atom solicitado. "
                     "Sin enlace acreditado ni conclusión de ausencia nacional.")
    if rows and q:
        import psycopg2
        data["requested"] = q
        try:
            conn = psycopg2.connect(os.environ["PROCUREMENT_READ_DATABASE_URL"], connect_timeout=4)
            try:
                result = query(conn, "contract", q)
            finally:
                conn.close()
            items, clipped = compare(rows, result["rows"])
            if len(json.dumps(items).encode()) > 90000:
                raise RecoverableQueryError("comparison exceeds budget")
            data.update(comparison="partial" if clipped or result["has_more"] else
                        "compared" if items else "no_observed_results",
                        versions_examined=result["count"], comparisons=items)
        except (KeyError, psycopg2.Error, RecoverableQueryError):
            data.update(comparison="unavailable")
    return data


if __name__ == "__main__":
    main()
