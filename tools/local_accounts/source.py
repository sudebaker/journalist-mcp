"""Reviewed CONPREL final releases. No Access macros or stored queries."""
import csv
from decimal import Decimal
import hashlib
import io
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

import yaml

from common.release_archive import digest

VERSION = "conprel-1"
BASE = "https://serviciostelematicosext.hacienda.gob.es/SGFAL/CONPREL/"
CODE = r"[0-9]{5}[A-Z]{2}[0-9]{3}"
FIELDS = {"imported": "final_appropriation", "importer": "recognized_obligations",
          "importel": "net_payments", "importec": "closed_year_payments"}


def release(year):
    data = yaml.safe_load(Path(__file__).with_name("releases.yaml").read_text())
    if not isinstance(year, str) or year not in data:
        raise ValueError("Ejercicio sin revisión")
    return dict(data[year], url=BASE + "Consulta/DescargaFichero?CCAA=&TipoDato=Liquidaciones&Ejercicio="
                + year + "&TipoPublicacion=Access")


def money(value):
    if value == "":
        return None
    if not re.fullmatch(r"-?[0-9]{1,16}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Importe inválido")
    return format(Decimal(value), ".2f")


def extract(inventory, economic):
    entities = {}
    codes = set()
    for row in inventory:
        if row["id"] != row["idente"]:
            continue
        key, code = row["id"], row["codbdgel"]
        if (key in entities or code in codes or not re.fullmatch(CODE, code)
                or row["codente"] != code or row["estado"] not in ("C", "E")
                or not row["nombreppal"].strip() or not key.isdigit()):
            raise ValueError("Inventario ambiguo o no compatible")
        codes.add(code)
        entities[key] = dict(id=key, code=code, name=row["nombreppal"].strip(), kind=code[5:7],
                             state=row["estado"], chapters={})
    for row in economic:
        chapter = row["cdcta"].strip()
        if row["tipreig"] != "G" or not re.fullmatch("[1-9]", chapter):
            continue
        chapters = entities[row["id"]]["chapters"]
        if chapter in chapters:
            raise ValueError("Capítulo duplicado")
        chapters[chapter] = {label: money(row[k]) for k, label in FIELDS.items()}
    if not entities or not any(e["chapters"] for e in entities.values()):
        raise ValueError("Sin capítulos verificables")
    return entities


def export(path, table, count):
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", newline="") as out:
        subprocess.run(["mdb-export", str(path), table], stdout=out, check=True, timeout=240)
        out.seek(0)
        seen = 0
        for row in csv.DictReader(out):
            seen += 1
            if seen > count or None in row or None in row.values():
                raise ValueError("Exportación incompatible")
            yield row
        if seen != count:
            raise ValueError("Exportación incompleta")


def read_zip(path, meta):
    with path.open("rb") as stream:
        body = stream.read(96 * 1024**2 + 1)
    if len(body) > 96 * 1024**2 or digest(body) != meta["sha256"]:
        raise ValueError("Original distinto de la revisión autorizada")
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(io.BytesIO(body)) as archive:
        if archive.namelist() != [meta["member"]]:
            raise ValueError("Contenido de ZIP inesperado")
        target = Path(tmp) / "data.accdb"
        sha = hashlib.sha256()
        with archive.open(meta["member"]) as src, target.open("wb") as out:
            while chunk := src.read(1048576):
                if out.tell() + len(chunk) > 768 * 1024**2:
                    raise ValueError("Base excesiva")
                out.write(chunk)
                sha.update(chunk)
        if sha.hexdigest() != meta["member_sha256"]:
            raise ValueError("Huella del miembro incorrecta")
        return body, extract(*(export(target, t, meta[t]) for t in ("tb_inventario", "tb_economica_cons")))
