"""Three independent investment tables linked only by published unit and quarter."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from zipfile import ZipFile

VERSION = "unit-quarter-v1"
FIELDS = ("excluding_vat", "including_vat")
KINDS = ("unit", "campaign", "support")


def cents(value, strict=False):
    # Remove sub-microeuro Excel representation noise before half-cent ties.
    if not strict:
        value = value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    return int((value * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def money(value):
    if type(value) not in (float, int):
        raise ValueError("numeric cells required, no formulas")
    number = Decimal(str(value))
    if not number.is_finite() or not 0 <= number < Decimal("1e12"):
        raise ValueError("invalid investment")
    return number


def label(value):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 500:
        raise ValueError("missing label")
    return value.strip()


def header(values, year):
    cells = tuple(" ".join(label(v).upper().split()) for v in values)
    amounts = ("IMPORTE SIN IVA", "IMPORTE CON IVA", "TRIMESTRE")
    options = {
        ("UNIDAD", f"IMPORTE EJECUTADO AÑO {year} (IVA NO INCLUIDO)",
         f"IMPORTE EJECUTADO AÑO {year} (IVA INCLUIDO)"): "unit",
        ("UNIDAD", "CAMPAÑAS NACIONALES", *amounts): "campaign",
        ("UNIDAD", "MEDIO", "SOPORTE", *amounts): "support",
    }
    if cells not in options:
        raise ValueError("unsupported header, geography or year")
    return options[cells]


def extract(sheets, year):
    seen = set()
    units = set()
    records = []
    totals = defaultdict(lambda: defaultdict(Counter))
    groups = defaultdict(Counter)
    for index, (sheet, rows) in enumerate(sheets, 1):
        rows = iter(rows)
        kind = header(next(rows, ()), year)
        if kind in seen:
            raise ValueError("duplicate sheet type")
        seen.add(kind)
        for n, values in enumerate(rows, 2):
            if all(v is None for v in values):
                continue
            if len(values) != {"unit": 3, "campaign": 5, "support": 6}[kind]:
                raise ValueError("unexpected columns")
            unit = label(values[0])
            quarter = None if kind == "unit" else values[-1]
            if kind == "unit":
                if unit in units:
                    raise ValueError("duplicate unit")
                units.add(unit)
            elif type(quarter) is not int or not 1 <= quarter <= 4:
                raise ValueError("invalid quarter")
            labels = [label(v) for v in values[1:-3]] if quarter else []
            if any(v.upper().split()[0] in {"TOTAL", "SUBTOTAL"} for v in [unit]+labels):
                raise ValueError("unexpected subtotal")
            amounts = tuple(map(money, values[-3:-1] if quarter else values[1:]))
            row = dict(id=f"{index}:{n}", sheet=sheet, row=n, kind=kind, unit=unit,
                       quarter=quarter, currency="EUR", name=labels[0] if kind == "campaign" else None)
            if kind == "support":
                row.update(medium=labels[0], support=labels[1])
                groups[unit, quarter, labels[0]][labels[1]] += amounts[0]
            for key, amount in zip(FIELDS, amounts):
                row[key+"_eur"] = str(amount)
                row[key+"_cents"] = cents(amount)
                totals[unit, None][kind][key] += amount
                if quarter:
                    totals[unit, quarter][kind][key] += amount
            records.append(row)
    if seen != set(KINDS) or not units or {r["unit"] for r in records} != units:
        raise ValueError("missing table or unknown unit")

    def aligned(key, strict=False):
        views = totals[key]
        required = KINDS if key[1] is None else KINDS[1:]
        return all(k in views for k in required) and all(
            len({cents(views[k][field], strict) for k in required}) == 1 for field in FIELDS)

    ok = {key: aligned(key) for key in totals}
    sensitive = {k for k in ok if ok[k] and not aligned(k, True)}
    for row in records:
        unit, q = row["unit"], row["quarter"]
        row["rounding_sensitive"] = (unit, None) in sensitive or (unit, q) in sensitive
        row["annual_match"] = ok[unit, None]
        row["quarter_match"] = ok[unit, q] if q else None
        matched = ok[unit, None] and ok[unit, q]
        row["status"] = "arithmetic_match" if matched else "unreconciled"
        if matched and row["kind"] == "support":
            group = groups[unit, q, row["medium"]]
            base = sum(group.values())
            if cents(base):
                row["distribution"] = dict(basis="excluding_vat", denominator_cents=cents(base),
                    labels=len(group), share_pct=str(round(100*group[row["support"]]/base, 2)),
                    hhi_10000=str(round(10000*sum(v*v for v in group.values())/(base*base), 2)))
    matched = sum(r["status"] == "arithmetic_match" for r in records)
    stats = dict(coverage="published_rows_only", parsed=len(records), reconciled=matched,
                 unreconciled=len(records)-matched, rows_by_kind=dict(Counter(r["kind"] for r in records)),
                 annual_execution_cents={f:cents(sum(totals[u, None]["unit"][f] for u in sorted(units)))
                                         for f in FIELDS},
                 rounding_sensitive_groups=len(sensitive),
                 rounding_sensitive_rows=sum(r["rounding_sensitive"] for r in records),
                 unmatched_groups=sum(not v for v in ok.values()))
    return stats, records


def read(path, year):
    from openpyxl import load_workbook
    with ZipFile(path) as archive:
        if len(archive.infolist()) > 256 or sum(i.file_size for i in archive.infolist()) > 48*1024**2:
            raise ValueError("workbook budget")
    book = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    try:
        if len(book.worksheets) != 3 or any(not s.max_row or s.max_row > 10000 or
                                           not s.max_column or s.max_column > 6 for s in book):
            raise ValueError("unexpected workbook")
        return extract(((s.title, s.values) for s in book), year)
    finally:
        book.close()
