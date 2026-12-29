"""Offline references for parliamentary scrutiny of TCu reports."""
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
from common import bdns_contrast
from official_sources.main import norm
from audit_reports.source import CATALOG, CVE, VERSION, check, validate


def excerpts(record, term, offset):
    paragraphs = record["resolution"].pop("paragraphs")
    context = None
    hits = []
    for p in paragraphs:
        if re.match(r"^\d+[.)] ", p["text"]):
            context = p if p["text"].endswith(":") else None
        if not term or norm(term) in norm(p["text"]):
            hits.append(dict(p, context=context if context != p else None))
    record["resolution"].update(matches=len(hits), excerpts=hits[offset:offset+3],
                                next_paragraph_offset=offset+3 if offset+3 < len(hits) else None)


def query(path, args):
    if isinstance(args, dict) and "bdns_call" in args:
        if set(args) != {"number", "bdns_call"}:
            raise ValueError("Para el contraste indica solo number y bdns_call")
        bdns_contrast.url(args["bdns_call"])
    from audit_reports.ocex import BODIES
    if isinstance(args, dict) and isinstance(args.get("authority"), str) and args["authority"] in BODIES:
        from audit_reports.ocex import query as ocex_query
        return ocex_query(os.environ.get("OCEX_ARCHIVE"), args)
    if isinstance(args, dict) and args.get("authority") == "cyl":
        from audit_reports.regional import query as regional_query
        return regional_query(os.environ.get("OCEX_ARCHIVE"), args)
    keys = {"number", "cve", "title"}
    check(isinstance(args, dict) and not set(args) - keys - {"term", "offset", "paragraph_offset", "bdns_call"}
          and len(keys & args.keys()) == 1, "Indica solo number, cve o title")
    if "number" in args:
        validate(args["number"])
    if "cve" in args:
        check(isinstance(args["cve"], str) and re.fullmatch(CVE, args["cve"]), "CVE no válido")
    for field in ("title", "term"):
        if field in args:
            value = args[field]
            check(isinstance(value, str) and len(value) <= 120 and len(norm(value)) >= 3, "Texto de 3 a 120 caracteres")
    offset, para = args.get("offset", 0), args.get("paragraph_offset", 0)
    check(all(type(n) is int and 0 <= n <= 10000 for n in (offset, para)), "Desplazamiento no válido")
    check("title" not in args or not {"term", "paragraph_offset"} & args.keys(), "Para párrafos indica number o cve")
    result = dict(source="estado.fiscalizacion", publisher="Tribunal de Cuentas y BOE", filters=args,
                  catalog=CATALOG, parser=VERSION, next_offset=None, results=[],
                  scope="Muestra local parcial por número TCu. Periodo fiscalizado según título. "
                        "Aprobación del informe, presentación, resolución y publicación son fechas distintas. "
                        "Página física del PDF, solo encabezados detectados. Párrafos de la Comisión Mixta, "
                        "no del informe. Sin verificación de cumplimiento, responsabilidad ni firmeza judicial.")
    if not path:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            db.execute("BEGIN")
            rows = db.execute("""WITH latest AS (
                SELECT scope,max(seq) last,max(CASE WHEN status='accepted' THEN seq END) good
                FROM checks WHERE (? IS NULL OR scope=?) GROUP BY scope LIMIT 251)
                SELECT l.scope,c.status,c.checked,a.checked,a.parser,e.payload,e.checksum
                FROM latest l JOIN checks c ON c.seq=l.last LEFT JOIN checks a ON a.seq=l.good
                LEFT JOIN editions e ON e.scope=l.scope AND e.sha=a.sha AND e.parser=a.parser
                ORDER BY CAST(l.scope AS INTEGER) DESC""", (args.get("number"), args.get("number")))
            matches = []
            failed = 0
            for i, (number, status, checked, accepted, parser, payload, checksum) in enumerate(rows):
                if i >= 250:
                    return dict(result, status="scope_limit")
                failed += status == "failed"
                if not accepted:
                    continue
                check(parser in ("tcu-1", VERSION) and payload and digest(payload.encode()) == checksum, "Integridad")
                r = json.loads(payload)
                check(r["number"] == number, "Identidad")
                if "cve" in args and r["cve"] != args["cve"]:
                    continue
                if "title" in args and norm(args["title"]) not in norm(r["title"]):
                    continue
                matches.append(dict(r, edition_parser=parser, accepted_at=accepted, checked_at=checked, check_status=status))
            page = matches[offset:offset+2]
            for r in page:
                for sha in r["hashes"].values():
                    original = db.execute("SELECT body FROM originals WHERE sha=?", (sha,)).fetchone()
                    check(original and digest(original[0]) == sha, "Original")
                columns = r["navigation"].pop("bdns_columns", None)
                r["bdns_references"] = bdns_contrast.hints(columns, "PDF, primera columna CÓDIGO BDNS")
                if "bdns_call" in args:
                    code = args["bdns_call"]
                    refs = None if columns is None else [
                        dict(page=p, header_line=h, row_line=j, url=r["report_url"] + f"#page={p}",
                             field="Primera columna CÓDIGO BDNS del informe, texto PDF -layout")
                        for p, h, j in columns.get(code, [])]
                    r["bdns_contrast"] = bdns_contrast.contrast(db, code, refs)
                    from audit_reports.grant_chain import read
                    contrast = r["bdns_contrast"]
                    contrast["individual"] = read(db, r, contrast)
                    if contrast["individual"]["status"] == "reviewed_documentary_chain":
                        contrast["scope"] = ("Una convocatoria y una concesión documentada por acuerdo municipal. "
                                             "Los localizadores del informe se refieren a la misma ayuda. "
                                             "La ficha de convocatoria por sí sola no acredita la concesión.")
                if r["cve"]:
                    if "title" in args:
                        r["resolution"].pop("paragraphs")
                    else:
                        excerpts(r, args.get("term"), para)
    except (OSError, sqlite3.Error):
        return dict(result, status="unavailable")
    except (TypeError, ValueError, KeyError):
        return dict(result, status="integrity_error")
    if offset + 2 < len(matches):
        result["next_offset"] = offset + 2
    status = "partial" if page else ("empty_page" if matches else "not_in_sample")
    if failed and not page and not matches:
        status = "acquisition_failed"
    return dict(result, status=status, results=page, local_matches=len(matches), failed_checks=failed)


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        data = project("audit_reports", lambda a: query(os.environ.get("AUDIT_REPORTS_ARCHIVE"), a), req.get("arguments"))
        out = dict(success=True, content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])
    except ValueError as exc:
        out = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(out, request_id=req.get("request_id", ""))))
