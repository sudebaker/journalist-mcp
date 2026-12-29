"""Read-only selection of registered institutional agreements."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project
from common.release_archive import digest
from common import bdns_contrast
from administrative_agreements.source import SOURCE, VERSION, replay


def query(path, args):
    if isinstance(args, dict) and "bdns_call" in args:
        if set(args) != {"number", "bdns_call"}:
            raise ValueError("Para el contraste indica solo number y bdns_call")
        bdns_contrast.url(args["bdns_call"])
    if not isinstance(args, dict) or set(args) - {"number", "year", "section", "offset", "limit", "bdns_call"}:
        raise ValueError("Filtros desconocidos")
    where = []
    params = []
    if "number" in args:
        replay(args["number"])
        where.append("number=?")
        params.append(args["number"])
    if "year" in args:
        year = args["year"]
        if type(year) is not int or not 1900 <= year <= 2100:
            raise ValueError("Año de firma inválido")
        where.append("signed>=? AND signed<?")
        params.extend([f"{year}-01-01", f"{year+1}-01-01"])
    if not where:
        raise ValueError("Indica number o year")
    if "section" in args:
        if args["section"] not in ("5", "9", "11", "12"):
            raise ValueError("Sección no admitida")
        where.append("section=?")
        params.append(args["section"])
    offset, limit = args.get("offset", 0), args.get("limit", 3)
    if type(offset) is not int or not 0 <= offset <= 10000 or type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("offset 0–10000 y limit 1–5")
    result = dict(source=SOURCE, publisher="Generalitat de Catalunya, exh2-diuf",
                  catalog="https://analisi.transparenciacatalunya.cat/d/exh2-diuf",
                  scope="Muestra local parcial por firma. Sin cobertura exhaustiva ni verificación de vigencia actual.",
                  limits="Sección registral, no calificación jurídica. Distinguir título y anexos. "
                         "Aportaciones previstas en EUR, no pagos. No sumar vinculados ni adendas. "
                         "Códigos AOC sin asignación automática por nombre. Contrastar el documento.",
                  filters=args, next_offset=None, results=[])
    if not path:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            sql = " FROM agreements WHERE " + " AND ".join(where)
            count = db.execute("SELECT COUNT(*)" + sql, params).fetchone()[0]
            rows = db.execute("SELECT number,sha,parser" + sql + " ORDER BY signed,number LIMIT ? OFFSET ?",
                              [*params, limit, offset])
            items = []
            for number, sha, parser in rows:
                item = db.execute("""SELECT payload,checksum,body FROM editions JOIN originals USING(sha)
                    WHERE scope=? AND sha=? AND parser=?""", (number, sha, parser)).fetchone()
                if not item or parser != VERSION or digest(item[0].encode()) != item[1] or digest(item[2]) != sha:
                    return dict(result, status="integrity_error")
                checked, status = db.execute("SELECT checked,status FROM checks WHERE scope=? "
                                             "ORDER BY seq DESC LIMIT 1", (number,)).fetchone()
                accepted = db.execute("SELECT checked FROM checks WHERE scope=? AND sha=? AND status!='failed' "
                                      "ORDER BY seq DESC LIMIT 1", (number, sha)).fetchone()[0]
                record = json.loads(item[0])
                transition = db.execute("""SELECT seq FROM checks WHERE scope=? AND sha=? AND status='reconciled'
                    ORDER BY seq DESC LIMIT 1""", (number, sha)).fetchone()
                if transition:
                    previous = db.execute("""SELECT sha FROM checks WHERE scope=? AND seq<? AND status!='failed'
                        ORDER BY seq DESC LIMIT 1""", (number, transition[0])).fetchone()
                    if not previous:
                        return dict(result, status="integrity_error")
                    record["reconciliation"] = dict(kind="equivalent_republication", previous_sha256=previous[0])
                if status == "reconciled":
                    status = "refreshed"
                if record["number"] != number:
                    return dict(result, status="integrity_error")
                if "number" not in args:
                    record.pop("replay")
                codes = bdns_contrast.references(record["title"])
                record["bdns_references"] = bdns_contrast.hints(codes, "t_tol_conveni")
                if "bdns_call" in args:
                    code = args["bdns_call"]
                    refs = [dict(field="t_tol_conveni", url=record["replay"])] if code in codes else []
                    record["bdns_contrast"] = bdns_contrast.contrast(db, code, refs)
                items.append(dict(record, sha256=sha, parser=parser, accepted_at=accepted,
                                  checked_at=checked, check_status=status,
                                  freshness="last_good" if status == "failed" else "snapshot"))
            if not count and "number" in args:
                last = db.execute("SELECT status FROM checks WHERE scope=? ORDER BY seq DESC LIMIT 1",
                                  (args["number"],)).fetchone()
                if last == ("failed",):
                    return dict(result, status="acquisition_failed")
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError):
        return dict(result, status="unavailable")
    if offset + limit < count:
        result["next_offset"] = offset + limit
    status = "partial" if items else ("empty_page" if count else "not_in_sample")
    return dict(result, status=status, local_matches=count, results=items)


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        data = project("administrative_agreements", lambda a: query(os.environ.get("AGREEMENTS_ARCHIVE"), a), req.get("arguments"))
        out = dict(success=True, content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])
    except ValueError as exc:
        out = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(out, request_id=req.get("request_id", ""))))
