"""Reviewed XLSX distributions only. No formula evaluation or article aggregation."""
import calendar
from decimal import Decimal
from io import BytesIO
import re
from zipfile import ZipFile

from official_sources.main import norm
from .regions import region_title

VERSION = "3"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
MEASURES = ("inicial", "modificaciones", "definitivo", "compromisos", "obligaciones", "pagos")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def amount(value):
    if value == "-":
        return None
    require(type(value) in (float, int), "Celda ausente o no numérica")
    number = Decimal(str(value))
    require(number.is_finite(), "Importe no finito")
    return str(number)


def parse_rows(rows, release):
    state = release["source"].startswith("igae.")
    year, month = map(int, release["period"].split("-"))
    month_name = MONTHS[month - 1]
    if state:
        day = calendar.monthrange(year, month)[1]
        title = f"presupuesto de gastos estado de ejecucion. por articulos hasta el {day} de {month_name}"
        require(norm(rows[1][0]) == title and norm(rows[0][8]) == "miles de euros", "Corte o unidad IGAE")
        require(release["territory"] == "Estado", "Ámbito IGAE")
        columns = "BCDEFG"
        labels = list(rows[2][1:4]) + list(rows[1][4:7])
        expected = ["iniciales", "modificaciones", "definitivos", "gastos comprometidos",
                    "obligaciones reconocidas netas", "pagos realizados"]
        labels = [re.sub(r"\s*\(\d\)$", "", norm(x)) for x in labels]
        total, tolerance = "totales", Decimal("5")
    else:
        require(release["source"] == "hacienda.cimca", "Adaptador desconocido")
        require(norm(rows[2][0]) == norm(region_title(release, month_name)), "Territorio CIMCA")
        require(norm(rows[4][0]) == f"ejercicio {year}: {month_name} (datos acumulados)", "Corte CIMCA")
        require(norm(rows[6][0]) == "unidad: miles de euros y porcentajes", "Unidad CIMCA")
        columns = "BCDFGH"
        labels = [" ".join(rows[9][ord(c)-65].split()) for c in columns]
        expected = ["creditos iniciales", "modificaciones de credito", "creditos totales",
                    "compromisos de gasto", "obligaciones reconocidas", "pagos ejercicio corriente"]
        total, tolerance = "total gastos", Decimal("0.05")
    unmarked = labels if state else [re.sub(r"(?:\s+\((?:\*{1,2}|[a-z])\))+$", "", norm(label)) for label in labels]
    require(unmarked == expected, "Columnas incompatibles")
    result = {}
    for i, row in enumerate(rows, 1):
        if not isinstance(row[0], str):
            continue
        label = norm(row[0])
        match = re.match(r"^([1-9])\.\s", label)
        if not match and label != total:
            continue
        key = match[1] if match else "total"
        require(key not in result, "Capítulo o total duplicado")
        result[key] = {"row": i, "label": row[0].strip(),
                       "values": {k: amount(row[ord(c)-65]) for k, c in zip(MEASURES, columns)}}
    require(set(result) == set("123456789") | {"total"}, "Tabla incompleta")
    reconciliation = {}
    for measure in MEASURES:
        values = [result[k]["values"][measure] for k in "123456789"]
        published = result["total"]["values"][measure]
        require(published is not None, "Total ausente")
        if None in values:
            reconciliation[measure] = None
        else:
            delta = sum(map(Decimal, values)) - Decimal(published)
            require(abs(delta) <= tolerance, "Descuadre superior al margen de redondeo")
            reconciliation[measure] = str(delta)
    return {"columns": dict(zip(MEASURES, columns)), "published_labels": dict(zip(MEASURES, labels)),
            "chapter_sum_minus_total": reconciliation, "rows": result}


def extract(data, release):
    from openpyxl import load_workbook
    with ZipFile(BytesIO(data)) as book:
        files = book.infolist()
        require(len(files) <= 256 and sum(x.file_size for x in files) <= 16_000_000, "Límite XLSX")
        require(all(x.file_size <= 100 * max(1, x.compress_size) for x in files), "Compresión excesiva")
    sheet = "GTOS 009" if release["source"].startswith("igae.") else "Ejecución Gastos"
    book = load_workbook(BytesIO(data), read_only=True, keep_links=False, data_only=False)
    try:
        table = book[sheet]
        require(0 < table.max_row <= 250 and 9 <= table.max_column <= 32, "Dimensiones")
        rows = list(table.values)
        report = parse_rows(rows, release)
        notes = {}
        if release["source"] == "hacienda.cimca":
            for i, row in enumerate(rows[report["rows"]["total"]["row"]:], report["rows"]["total"]["row"] + 1):
                if row[0]:
                    notes[f"{sheet}!A{i}"] = row[0]
            if "Notas Aclaratorias" in book.sheetnames:
                tab = book["Notas Aclaratorias"]
                require(tab.max_row <= 1000 and norm(tab["A3"].value) == norm(rows[2][0])
                        and norm(tab["A5"].value) == norm(rows[4][0]), "Notas de otro ámbito")
                for i, (text,) in enumerate(tab.iter_rows(min_row=9, max_col=1, values_only=True), 9):
                    if text:
                        notes[f"{tab.title}!A{i}"] = " ".join(text.split())
            require(sum(len(x) for x in notes.values()) < 6000, "Notas demasiado largas")
        return {"sheet": sheet, "notes": notes, **report}
    finally:
        book.close()
