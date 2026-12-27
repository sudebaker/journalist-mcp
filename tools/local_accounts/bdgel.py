"""Reviewed provincial BDGEL observations. Never infer a company from a category."""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import re

import yaml

from common.release_archive import digest
from .source import CODE

ROOT = "https://serviciostelematicosext.hacienda.gob.es/sgcief/InventarioBDGEL/"
VERSION = "bdgel-1"
CIF = r"[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-Z]"
MAX_BYTES = 4000000
REPORTS = {"inventory": ("GetInventario", "Tipo", "I", "informeInventario"),
           "companies": ("GetEmpresas", "TipoEmpresa", "P", "informeEmpresas")}


def province(key):
    data = yaml.safe_load(Path(__file__).with_name("bdgel.yaml").read_text())
    if not isinstance(key, str) or key not in data:
        raise ValueError("Provincia fuera de los cortes revisados")
    return dict(data[key], code=key)


def reference(meta, part):
    route, param, value, table = REPORTS[part]
    return dict(url=ROOT + "Reports/" + route, method="POST", table=table,
                form={"ProvinciaId": meta["selector"], "ComunidadId": 1, "Ambito": 2, param: value},
                rows=meta[part][0], sha256=meta[part][1])


def identifier(row, component=False):
    fields = ("compProvinciaCodigo", "compCorporacion", "compTipo1Codigo", "compTipo2Codigo", "compSecuencial"
              ) if component else ("provinciaCodigo", "corporacion", "tipoEntePrincipalCodigo",
                                   "tipoEntePrincipalODependienteCodigo", "secuencialOrganismo")
    parts = [row[k] for k in fields]
    if [len(x) for x in parts] != [2, 3, 1, 1, 3] or not re.fullmatch(CODE, "".join(parts)):
        raise ValueError("Código BDGEL ambiguo")
    return "".join(parts)


def date_field(raw):
    if raw in ("01/01/1900", "01/01/9999", "", None):
        return None
    return datetime.strptime(raw, "%d/%m/%Y").date().isoformat()


def parse(meta, originals):
    def read(part):
        body = originals[part]
        count, sha = meta[part]
        if len(body) > MAX_BYTES or digest(body) != sha:
            raise ValueError("Revisión distinta o incompleta")
        rows = json.loads(body, parse_float=Decimal)[REPORTS[part][3]]
        if not isinstance(rows, list) or not rows or len(rows) != count:
            raise ValueError("Cobertura no verificada")
        return enumerate(rows)

    entities = {}
    for index, row in read("inventory"):
        code = identifier(row)
        name = row["nombreCorporacion"].strip()
        cif = row["cif"].strip() or None
        if (code in entities or code[:2] != meta["code"] or not name
                or (cif and not re.fullmatch(CIF, cif))):
            raise ValueError("Entidad duplicada, incompatible o de otra provincia")
        entities[code] = dict(code=code, name=name, cif=cif, inventory_index=index,
                              registered=date_field(row["fechaConstitucion"]),
                              dissolved=date_field(row["fechaDisolucion"]),
                              raw_dates=[row["fechaConstitucion"], row["fechaDisolucion"]],
                              components=[], participations=[])
    seen = set()
    for index, row in read("companies"):
        company, owner = identifier(row), identifier(row, True)
        entry = entities.get(company)
        pct = row["porcentaje"]
        if (not entry or not entry["cif"] or entry["cif"] != row["cif"].strip()
                or entry["name"] != row["nombreCorporacion"].strip()
                or (company, owner) in seen or owner == company
                or type(pct) not in (int, Decimal) or not 0 <= pct <= 100):
            raise ValueError("Composición duplicada o incoherente")
        seen.add((company, owner))
        label = row["compNombreCorporacion"].strip()
        local = entities.get(owner) if not owner.startswith("00") else None
        if local and label != local["name"]:
            raise ValueError("Componente discordante")
        edge = dict(companies_index=index, percent=str(pct))
        entry["components"].append(dict(edge, reported_code=owner, name=label,
                                        type="local_code" if local else "unresolved_or_category"))
        if local:
            local["participations"].append(dict(edge, company_code=company, name=entry["name"]))
    for e in entities.values():
        if e["components"] and sum(Decimal(c["percent"]) for c in e["components"]) > 100:
            raise ValueError("Porcentajes incompatibles")
    return entities


def identity(meta):
    return digest(json.dumps(meta, sort_keys=True).encode())
