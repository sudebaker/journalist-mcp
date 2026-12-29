"""Offline local government expenditure, by economic chapter."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project
from common.release_archive import digest
from local_accounts.source import CODE, FIELDS, VERSION, release
from official_sources.main import norm


def query(path, args):
    if isinstance(args, dict) and args.get("view") == "registry":
        from local_accounts.registry_query import query as registry_query
        return registry_query(os.environ.get("BDGEL_ARCHIVE"), args, lambda filters: query(path, filters))
    if (not isinstance(args, dict) or set(args) - {"year", "name", "code", "chapter", "offset"}
            or ("code" in args) == ("name" in args)):
        raise ValueError("Indica year y solo uno de code o name")
    year = args.get("year")
    meta = release(year)
    offset = args.get("offset", 0)
    if type(offset) is not int or not 0 <= offset <= 10000:
        raise ValueError("offset de 0 a 10000")
    if "code" in args and (not isinstance(args["code"], str) or not re.fullmatch(CODE, args["code"])):
        raise ValueError("Código BDGEL inválido")
    if "name" in args and (not isinstance(args["name"], str) or len(args["name"]) > 120
                           or len(norm(args["name"])) < 2):
        raise ValueError("Nombre de 2 a 120 caracteres")
    if "chapter" in args and args["chapter"] not in list("123456789"):
        raise ValueError("Capítulo de 1 a 9 en texto")
    result = dict(source="hacienda.conprel.definitiva", publisher="Ministerio de Hacienda, SGFAL",
                  filters=args, next_offset=None, results=[], currency="EUR", parser=VERSION,
                  scope="Liquidación definitiva local. Gastos por capítulo económico, consolidación C. "
                        "E indica administración general sin consolidación acreditada. "
                        "Nombres solo candidatos. No sumar capítulos ausentes ni pagos de ejercicios cerrados "
                        "al corriente. Sin atribución a proveedores.",
                  reference=dict(**meta, inventory="tb_inventario id=idente",
                                 table="tb_economica_cons", tipreig="G", cdcta="chapter", fields=FIELDS))
    if not path:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            row = db.execute("""SELECT payload,checksum,checked FROM editions JOIN checks USING(scope,sha,parser)
                WHERE scope=? AND sha=? AND parser=? AND status='accepted'""",
                             (year, meta["sha256"], VERSION)).fetchone()
        if not row:
            return dict(result, status="not_loaded")
        if digest(row[0].encode()) != row[1]:
            return dict(result, status="integrity_error")
        result["admitted_at"] = row[2]
        entities = json.loads(row[0])
        if "code" in args:
            matches = [r for r in entities.values() if r["code"] == args["code"]]
        else:
            needle = norm(args["name"])
            matches = sorted((r for r in entities.values() if needle in norm(r["name"])), key=lambda r: r["code"])
    except (sqlite3.Error, OSError):
        return dict(result, status="unavailable")
    except (ValueError, KeyError, TypeError):
        return dict(result, status="integrity_error")
    if offset + 3 < len(matches):
        result["next_offset"] = offset + 3
    for entity in matches[offset:offset+3]:
        chapters = entity["chapters"]
        if entity["state"] != "C" or not chapters:
            entity.update(status="no_consolidated_data", chapters={})
        elif "chapter" in args and args["chapter"] not in chapters:
            entity.update(status="chapter_not_reported", chapters={})
        else:
            if "chapter" in args:
                entity["chapters"] = {args["chapter"]: chapters[args["chapter"]]}
            entity["status"] = "reported"
        result["results"].append(entity)
    status = "available" if result["results"] else ("empty_page" if matches else "not_in_inventory")
    return dict(result, local_matches=len(matches), status=status)


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        data = project("local_accounts", lambda a: query(os.environ.get("LOCAL_ACCOUNTS_ARCHIVE"), a), req.get("arguments"))
        out = dict(success=True, content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])
    except ValueError as exc:
        out = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(out, request_id=req.get("request_id", ""))))
