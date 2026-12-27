"""Read the documented IGAE SPI API. Never request an unfiltered inventory."""
import base64
from datetime import datetime
import json
import re
from urllib.parse import urlencode

from common.release_archive import digest

API = "https://www.pap.hacienda.gob.es/Invente2/api/"
VERSION = "spi-1"
MAX_BYTES = 65536
PATTERNS = {"code": r"INV[0-9]{6,10}", "nif": r"[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]",
            "dir3": r"[A-Z0-9]{9}"}


def validate(field, value):
    if not isinstance(value, str) or not re.fullmatch(PATTERNS[field], value):
        raise ValueError(f"Formato incorrecto de {field}")
    return value


def lookup(field, value):
    if field == "name":
        if not isinstance(value, str) or not 4 <= len(value.strip()) <= 120 or not any(
                word.isalnum() and len(word) >= 4 for word in value.split()):
            raise ValueError("Nombre insuficiente")
    else:
        validate(field, value)
    key = {"name": "nombreEntidad", "nif": "nif", "dir3": "codDir3"}[field]
    return API + "EntidadesSPI_ConFiltros?" + urlencode({key: value})


def candidates(body):
    data = json.loads(body.decode("utf-8-sig"))
    rows = data["EntidadesSPI"]
    if not isinstance(rows, list) or not 0 < len(rows) <= 25 or data["Total"] != len(rows):
        raise ValueError("Muestra vacía, excesiva o incompleta. Precisa el filtro.")
    return dict(observed=data["Fecha"], candidates=[
        dict(code=validate("code", r["CodigoInvente"]), name=r["DenominacionSocial"]) for r in rows])


def urls(code):
    return [API + "EntidadesSPI/" + validate("code", code), API + "FormasJuridicas", API + "CausasAlta"]


def pack(code, fetch):
    return json.dumps([base64.b64encode(fetch(u)).decode() for u in urls(code)]).encode()


def parse(code, blob):
    bodies = [base64.b64decode(b, validate=True) for b in json.loads(blob)]
    if len(bodies) != 3 or any(not 0 < len(b) <= MAX_BYTES for b in bodies):
        raise ValueError("Captura incompleta o excesiva")
    row, forms, causes = [json.loads(b.decode("utf-8-sig")) for b in bodies]
    name = row["nombre"]
    if row["codigoInvente"] != code or not isinstance(name, str) or not 1 <= len(name.strip()) <= 500:
        raise ValueError("Ficha incoherente")

    def label(table, key, number):
        if type(number) is not int:
            raise ValueError("Código inválido")
        matches = [r["Descripcion"] for r in table[key] if r["id"] == number]
        if len(matches) != 1 or not isinstance(matches[0], str) or not matches[0].strip():
            raise ValueError("Catálogo ambiguo o incompleto")
        return matches[0].strip()

    identifiers = {}
    for key, raw in [("nif", row["nif"]), ("dir3", row["codigoDir3"])]:
        identifiers[key] = None if raw in (None, "") else validate(key, raw)
    return dict(code=code, name=name, **identifiers,
                legal_form_code=row["tipoEnte"], legal_form=label(forms, "FormasJuridicas", row["tipoEnte"]),
                registered=datetime.fromisoformat(row["fechaAlta"]).date().isoformat(),
                cause_code=row["causaAlta"], cause=label(causes, "CausasAlta", row["causaAlta"]),
                references=[dict(url=u, sha256=digest(b)) for u, b in zip(urls(code), bodies)])
