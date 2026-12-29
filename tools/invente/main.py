"""Read-only local SPI snapshots, never a reconstruction of legal validity."""
from contextlib import closing
from datetime import date
import json
import os
from pathlib import Path
import sqlite3
import sys
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project
from common.release_archive import digest
from invente.source import VERSION, parse, validate


def norm(name):
    return " ".join("".join(c for c in unicodedata.normalize("NFD", name.casefold())
                            if not unicodedata.combining(c)).split())


def query(path, args):
    keys = {"code", "nif", "dir3", "name"}
    if not isinstance(args, dict) or set(args) - keys - {"observed_by", "offset"} or len(keys & args.keys()) != 1:
        raise ValueError("Indica solo uno de code, nif, dir3 o name")
    field = next(iter(keys & args.keys()))
    value = args[field]
    if field == "name":
        if not isinstance(value, str) or not 3 <= len(norm(value)) <= 120 or len(value) > 120:
            raise ValueError("Nombre de 3 a 120 caracteres")
    else:
        validate(field, value)
    cutoff = args.get("observed_by", "9999-12-31")
    if not isinstance(cutoff, str) or date.fromisoformat(cutoff).isoformat() != cutoff:
        raise ValueError("observed_by debe ser AAAA-MM-DD")
    offset = args.get("offset", 0)
    if type(offset) is not int or not 0 <= offset < 500:
        raise ValueError("offset de 0 a 499")
    result = dict(source="igae.invente", publisher="IGAE, INVENTE SPI", filters=args, next_offset=None,
                  scope="Muestra parcial. Última ficha observada por código hasta el corte UTC incluido. "
                        "Alta en SPI, no necesariamente constitución. Sin historial anterior a las capturas.",
                  match="name_candidate" if field == "name" else "published_identifier",
                  limits="No fusionar por nombre ni asumir vigencia, adscripción, dominio o equivalencia con comprador.",
                  domain_report="https://www.pap.hacienda.gob.es/Invente2/pagConsultaComponentes.aspx?accion=11&entorno=2",
                  results=[])
    if not path:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
            rows = db.execute("""WITH latest AS (
                SELECT scope, max(seq) last, max(CASE WHEN status='accepted' THEN seq END) good
                FROM checks WHERE substr(checked,1,10)<=? AND (? IS NULL OR scope=?)
                GROUP BY scope ORDER BY scope LIMIT 501)
                SELECT l.scope,c.status,c.checked,a.checked,a.sha,a.parser,e.payload,e.checksum,o.body
                FROM latest l JOIN checks c ON c.seq=l.last LEFT JOIN checks a ON a.seq=l.good
                LEFT JOIN editions e ON e.scope=l.scope AND e.sha=a.sha AND e.parser=a.parser
                LEFT JOIN originals o ON o.sha=a.sha ORDER BY l.scope""",
                              (cutoff, args.get("code"), args.get("code")))
            matches = []
            failed = scanned = 0
            for code, status, checked, accepted, sha, parser, payload, checksum, body in rows:
                scanned += 1
                if scanned > 500:
                    return dict(result, status="scope_limit")
                failed += status == "failed"
                if not accepted:
                    continue
                if (parser != VERSION or not body or digest(body) != sha or not payload
                        or digest(payload.encode()) != checksum):
                    return dict(result, status="integrity_error")
                item = json.loads(payload)
                if (norm(value) in norm(item[field]) if field == "name" else item[field] == value):
                    if parse(code, body) != item:
                        return dict(result, status="integrity_error")
                    matches.append(dict(item, accepted_at=accepted, checked_at=checked, check_status=status,
                                        capture_sha256=sha, parser=parser, dependency="unverified"))
    except (sqlite3.Error, OSError):
        return dict(result, status="unavailable")
    except (ValueError, KeyError, TypeError):
        return dict(result, status="integrity_error")
    if offset + 5 < len(matches):
        result["next_offset"] = offset + 5
    status = "partial" if matches else ("acquisition_failed" if failed else "not_in_sample")
    if matches and offset >= len(matches):
        status = "empty_page"
    return dict(result, status=status, local_matches=len(matches), codes_checked=scanned,
                failed_checks=failed, results=matches[offset:offset+5])


if __name__ == "__main__":
    req = json.load(sys.stdin)
    try:
        data = project("public_entities", lambda a: query(os.environ.get("INVENTE_ARCHIVE"), a), req.get("arguments"))
        out = dict(success=True, content=[dict(type="text", text=json.dumps(data, ensure_ascii=False))])
    except ValueError as exc:
        out = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(out, request_id=req.get("request_id", ""))))
