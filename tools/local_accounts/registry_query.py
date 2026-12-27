"""Read-only BDGEL observations with optional independent CONPREL reference."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from common.release_archive import digest
from official_sources.main import norm
from .bdgel import CIF, CODE, REPORTS, VERSION, identity, province, reference


def query(path, args, accounts):
    fields = {"code", "cif", "name"}
    if set(args) - fields - {"view", "province", "offset"} or len(fields & args.keys()) != 1:
        raise ValueError("Registro BDGEL. Indica provincia y solo code, cif o name")
    meta = province(args.get("province"))
    offset = args.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 10000:
        raise ValueError("offset de 0 a 10000")
    key = next(iter(fields & args.keys()))
    value = args[key]
    if not isinstance(value, str) or not re.fullmatch({"code": CODE, "cif": CIF, "name": ".{2,120}"}[key], value):
        raise ValueError("Filtro de registro incorrecto")
    if key == "name" and len(norm(value)) < 2:
        raise ValueError("Nombre demasiado corto")
    result = dict(source="hacienda.bdgel", publisher="Hacienda, SGFAL", filters=args, parser=VERSION,
                  province=meta["name"], observed=meta["observed"], next_offset=None, results=[],
                  references={k: reference(meta, k) for k in REPORTS},
                  scope="Inventario provincial de vigentes y disueltas e informe Empresas Públicas (>50%). "
                        "Índices JSON desde cero. Fechas 01/01/1900 y 01/01/9999 sin interpretar. "
                        "CIF publicado sin validar. Nombres solo candidatos. Categorías sin identidad. "
                        "Listas vacías no descartan participaciones. Sin vigencia histórica ni atribución de gasto.")
    if not path:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            params = (meta["code"], identity(meta), VERSION)
            check = db.execute("SELECT checked,status FROM checks WHERE scope=? AND sha=? AND parser=? "
                               "ORDER BY seq DESC LIMIT 1", params).fetchone()
            row = db.execute("SELECT payload,checksum FROM editions WHERE scope=? AND sha=? AND parser=?",
                             params).fetchone()
            if check:
                result.update(checked_at=check[0], check_status=check[1])
            if not row:
                return dict(result, status="acquisition_failed" if check else "not_loaded")
            if not check or digest(row[0].encode()) != row[1]:
                return dict(result, status="integrity_error")
            for part in REPORTS:
                sha = meta[part][1]
                raw = db.execute("SELECT body FROM originals WHERE sha=?", (sha,)).fetchone()
                if not raw or digest(raw[0]) != sha:
                    return dict(result, status="integrity_error")
        entities = json.loads(row[0])
        if key == "name":
            matches = [r for r in entities.values() if norm(value) in norm(r[key])]
        else:
            matches = [r for r in entities.values() if r[key] == value]
    except (OSError, sqlite3.Error):
        return dict(result, status="unavailable")
    except (ValueError, KeyError, TypeError):
        return dict(result, status="integrity_error")
    if offset + 3 < len(matches):
        result["next_offset"] = offset + 3
    for entity in matches[offset:offset+3]:
        link = accounts({"code": entity["code"], "year": "2024"})
        comparison = dict(status=link["status"], year="2024", basis="exact_bdgel_code")
        if link["results"]:
            r = link["results"][0]
            comparison.update(name=r["name"], id=r["id"], same_name=r["name"] == entity["name"],
                              scope=r["state"], sha256=link["reference"]["sha256"])
        result["results"].append(dict(entity, conprel=comparison))
    status = "available" if result["results"] else ("empty_page" if matches else "not_in_sample")
    return dict(result, status="last_good" if check[1] == "failed" else status, local_matches=len(matches))
