"""Adapter for campaign cards with European amounts and trailing subtotals."""
from collections import Counter
from decimal import Decimal
import re

VERSION = "campaign-card-v1"
MONEY = re.compile(r"(.+?)\s+((?:\d{1,3}(?:\.\d{3})+|\d+),\d{2})\s*€")
SPACE = "Contratación de espacios en medios de comunicación"


def amount(line):
    m = MONEY.fullmatch(line)
    if m:
        return m[1], int(m[2].replace(".", "").replace(",", ""))


def distribution(rows):
    totals = Counter()
    for row in rows:
        totals[row["label"]] += row["cents"]
    base = sum(totals.values())
    if not base:
        return None
    return dict(denominator_cents=base, labels=len(totals),
                largest_share_pct=str(round(Decimal(100*max(totals.values()))/base, 2)),
                hhi_10000=str(round(Decimal(10000*sum(x*x for x in totals.values()))/(base*base), 2)))


def read_card(block):
    page, line, _ = block[0]
    title = []
    period = []
    total = None
    field = None
    for i, (p, n, text) in enumerate(block):
        if text.startswith("Nombre "):
            title = [text[7:]]
            field = title
        elif text.startswith("Fecha / Periodo "):
            period = [text.removeprefix("Fecha / Periodo ")]
            field = period
        elif text.startswith(("Objetivo", "Personas destinatarias", "Soportes utilizados")):
            field = None
        elif text.startswith("Inversión TOTAL"):
            parsed = amount(text)
            if parsed and parsed[0] == "Inversión TOTAL":
                total = parsed[1]
            break
        elif field is not None:
            field.append(text)
    if len(title) != 1 or len(period) != 1 or total is None or i+1 >= len(block) or block[i+1][2] != "DESGLOSE":
        return None
    card = dict(id=f"{page}:{line}", page=page, line=line, name=" ".join(title),
                period_raw=" ".join(period), investment_cents=total, total_page=p, total_line=n,
                status="unreconciled", tables=[])
    section = None
    rows = []
    error = False
    heading = None
    for p, n, text in block[i+2:]:
        if text in (SPACE, "Creatividad", "Producción", "Planificación"):
            if rows:
                if section == SPACE or not section:
                    error = True
                    break
                card["tables"].append(dict(kind="company", activity=section, rows=rows, **heading))
                rows = []
            section, heading = text, None
            continue
        if section and not heading and text == ("Medio Coste" if section == SPACE else "Empresa Coste"):
            heading = dict(header_page=p, header_line=n)
            continue
        parsed = amount(text)
        if not heading or not parsed:
            # A new section may start after a complete breakdown.
            if text.endswith("€") or "€" in text or section and not heading:
                error = True
            break
        label, cents = parsed
        if label.upper().startswith("TOTAL"):
            if section != SPACE or not rows or sum(r["cents"] for r in rows) != cents:
                error = True
                break
            card["tables"].append(dict(kind="media", activity=section, category=label,
                subtotal_cents=cents, subtotal_page=p, subtotal_line=n, rows=rows, **heading))
            rows = []
        else:
            rows.append(dict(label=label, cents=cents, page=p, line=n))
    if rows and section and section != SPACE:
        card["tables"].append(dict(kind="company", activity=section, rows=rows, **heading))
        rows = []
    observed = sum(row["cents"] for table in card["tables"] for row in table["rows"])
    if not error and not rows and observed == total and total > 0:
        card["status"] = "arithmetic_match"
        for table in card["tables"]:
            if table["kind"] == "media":
                table["distribution"] = distribution(table["rows"])
    else:
        card["tables"] = []
    return card


def extract(pages):
    lines = []
    for p, page in enumerate(pages, 1):
        for n, line in enumerate(page.splitlines(), 1):
            text = " ".join(line.split())
            if text and text != str(p) and not text.startswith("MEMORIA DE PUBLICIDAD "):
                lines.append((p, n, text))
    starts = [i for i, (_, _, text) in enumerate(lines) if text.startswith("Nombre ")]
    cards = []
    for start, end in zip(starts, starts[1:]+[len(lines)]):
        if not start or lines[start-1][2] != "CAMPAÑA":
            continue
        card = read_card(lines[start:end])
        if card:
            cards.append(card)
    return dict(pages=len(pages), campaign_headers=sum(text == "CAMPAÑA" for _, _, text in lines), parsed=len(cards),
                reconciled=sum(c["status"] == "arithmetic_match" for c in cards),
                coverage="partial"), cards
