"""Junta de Castilla y León. Annual published labels, not corporate identifiers."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import json
import re
from urllib.parse import urlencode

VERSION = "annual-label-v1"
HEADER = ["Año", "Consejería", "Medio", "Tipo", "Importe"]
API = "https://analisis.datosabiertos.jcyl.es/api/explore/v2.1/catalog/datasets/publicidad-institucional"
CONTROL = API + "/records?" + urlencode(dict(
    select="ano,tipo,count(*) as n,sum(importe) as amount", group_by="ano,tipo", limit=100))

NOTE = ("Junta de Castilla y León. Importe publicado en EUR, IVA y comisiones sin precisar. "
        "filter_totals incluye todas las páginas por año y tipo. No acumular páginas. "
        "Cuota y HHI por etiqueta exacta en su año, consejería y tipo antes de filtrar. "
        "Agencia es un tipo publicado. Sin campaña, NIF, provincia, titularidad ni prueba de pago. "
        "Las coincidencias de texto no acreditan identidad. Citar SHA-256 y fila CSV.")


def extract(stream):
    reader = csv.reader(stream, delimiter=";", strict=True)
    if next(reader, None) != HEADER:
        raise ValueError("unexpected CSV layout")
    items, totals, counts = [], Counter(), Counter()
    groups = defaultdict(Counter)
    for index, values in enumerate(reader, 2):
        if index > 40001 or len(values) != len(HEADER) or reader.line_num != index:
            raise ValueError("unexpected row or budget")
        year, unit, published, category, raw = values
        if (not re.fullmatch(r"[12][0-9]{3}", year)
                or not re.fullmatch(r"-?[0-9]{1,12}(?:\.[0-9]{1,4})?", raw)
                or any(not v.strip() or len(v) > 500 or v.strip().casefold() in {"total", "subtotal"}
                       for v in (unit, published, category))):
            raise ValueError("invalid annual detail")
        value = Decimal(raw)
        totals[year, category] += value
        counts[year, category] += 1
        groups[year, unit, category][published] += value
        items.append(dict(id=f"csv-{index}", row=index, year=int(year), unit=unit,
                          published_label=published, medium=category, amount_eur=raw))
    if not items:
        raise ValueError("empty publication")
    distributions = {}
    for key, amounts in groups.items():
        total = sum(amounts.values())
        if min(amounts.values()) < 0 or total <= 0:
            continue
        hhi = round(10000 * sum(v*v for v in amounts.values()) / (total*total), 2)
        distributions[key] = {
            k: dict(denominator_eur=str(total), labels=len(amounts), hhi_10000=str(hhi),
                    share_pct=str(round(100*v/total, 2))) for k, v in amounts.items()}
    for item in items:
        group = distributions.get((str(item["year"]), item["unit"], item["medium"]))
        if group:
            item["distribution"] = group[item["published_label"]]
    return items, counts, totals


def reconcile(counts, totals, control):
    rows = control["results"]
    if not len(rows) == control["total_count"] == len(counts):
        raise ValueError("incomplete aggregate")
    seen = set()
    for row in rows:
        key = row["ano"][:4], row["tipo"]
        amount = Decimal(str(row["amount"]))
        if (key in seen or key not in counts or row["n"] != counts[key]
                or not amount.is_finite() or abs(amount - totals[key]) > Decimal("0.000001")):
            raise ValueError("annual category mismatch")
        seen.add(key)


def read(path):
    import requests
    from common.user_agent import OPERATOR_AGENT
    with path.open(encoding="utf-8-sig", newline="") as stream:
        items, counts, totals = extract(stream)
    with requests.get(CONTROL, headers={"User-Agent": OPERATOR_AGENT}, stream=True, timeout=(5, 15), allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("control unavailable")
        body = bytearray()
        for block in response.iter_content(4096):
            body.extend(block)
            if len(body) > 65536:
                raise ValueError("aggregate budget")
    control = json.loads(body)
    reconcile(counts, totals, control)
    stats = dict(coverage="published_rows_only", parsed=len(items), reconciled=len(items),
                 rows_by_year=dict(Counter(str(row["year"]) for row in items)),
                 control_url=CONTROL, control_groups=len(counts), control_rows=control["results"])
    return stats, items


def filters(args):
    fields = set(args) - {"catalog", "card_id", "offset"}
    if (fields - {"year", "unit", "medium", "published_label", "label_contains"}
            or ("card_id" in args and fields)
            or {"published_label", "label_contains"} <= fields):
        raise ValueError
    if "year" in fields and (type(args["year"]) is not int or not 1000 <= args["year"] <= 2999):
        raise ValueError
    for key in fields - {"year"}:
        if not isinstance(args[key], str) or not args[key].strip() or len(args[key]) > 500:
            raise ValueError
    return {key: args[key] for key in fields - {"label_contains"}}
