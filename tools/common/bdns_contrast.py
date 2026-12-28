"""One public BDNS call per operator invocation. Offline documentary checks."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import json
import re
import sqlite3
from time import monotonic

from common.release_archive import digest

CODE = r"[1-9][0-9]{4,6}"
VERSION = "bdns-call/1"


def url(code):
    if not isinstance(code, str) or not re.fullmatch(CODE, code):
        raise ValueError("Código de convocatoria BDNS inválido")
    return "https://www.infosubvenciones.es/bdnstrans/api/convocatorias?numConv=" + code


def references(text):
    return set(re.findall(r"(?i)\bBDNS\s*(?:\(Identif\.\))?\s*[:.]?\s*(" + CODE + r")(?!\w|[./-]\w)", text))


def table_refs(pages):
    """Only labelled first columns. Stop on table boundaries or unrelated text."""
    found = {}
    for page, text in enumerate(pages, 1):
        lines = text.splitlines()
        for i, line in enumerate(lines):
            if not re.match(r"^\s*BDNS(?:\s{2,}|$)", line, re.I):
                continue
            if not any(re.match(r"^\s*C[ÓO]DIGO\b", s, re.I) for s in lines[max(0, i-2):i]):
                continue
            for j, row in enumerate(lines[i+1:i+61], i+2):
                if not row.strip() and j < len(lines) and re.match(r"^ {0,3}" + CODE + r"\s{2,}", lines[j]):
                    continue
                if not row.strip() or re.match(r"^\s*(?:Fuente:|Total\b|Cuadro\b|Tabla\b)", row, re.I):
                    break
                m = re.match(r"^ {0,3}(" + CODE + r")\s{2,}", row)
                if m:
                    found.setdefault(m[1], []).append([page, i+1, j])
                elif row[:7].strip():
                    break
    return found


def project(body, code):
    if len(body) > 262144:
        raise ValueError("Ficha excesiva")
    row = json.loads(body)
    if not isinstance(row, dict) or row.get("codigoBDNS") != code:
        raise ValueError("Convocatoria distinta")
    received = date.fromisoformat(row["fechaRecepcion"])
    agency = {k: row["organo"].get(k) for k in ("nivel1", "nivel2", "nivel3")}
    if not agency["nivel1"] or not isinstance(row["descripcion"], str) or not row["descripcion"].strip() or not all(
            isinstance(v, str) and len(v) <= 2000 for v in [row["descripcion"], *agency.values()] if v is not None):
        raise ValueError("Ficha incompleta")
    return dict(code=code, received=received.isoformat(), title=row["descripcion"], agency=agency, replay=url(code))


def download(code):
    import requests
    from common.user_agent import new_user_agent
    start = monotonic()
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url(code), headers={"User-Agent": new_user_agent()}, stream=True,
                         timeout=(4, 8), allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError(f"HTTP {response.status_code}")
            body = bytearray()
            for chunk in response.iter_content(8192):
                body.extend(chunk)
                if len(body) > 262144 or monotonic() - start > 20:
                    raise ValueError("Límite de adquisición")
            return bytes(body)


def admit(db, code, refresh=False, fetch=download):
    url(code)
    db.execute("""CREATE TABLE IF NOT EXISTS bdns_calls(
        seq INTEGER PRIMARY KEY, code TEXT, checked TEXT, sha TEXT, body BLOB)""")
    db.execute("CREATE INDEX IF NOT EXISTS call_history ON bdns_calls(code,seq)")
    with db:
        db.execute("BEGIN IMMEDIATE")
        old = lookup(db, code)
        if old["status"] == "integrity_error":
            raise ValueError("Archivo dañado")
        if old["status"] == "verified_snapshot" and not refresh:
            return "reused"
        now = datetime.now(timezone.utc).isoformat()
        try:
            body = fetch(code)
            project(body, code)
        except Exception as exc:
            db.execute("INSERT INTO bdns_calls(code,checked) VALUES(?,?)", (code, now))
            db.commit()
            raise ValueError("Fallo al comprobar convocatoria") from exc
        db.execute("INSERT INTO bdns_calls(code,checked,sha,body) VALUES(?,?,?,?)", (code, now, digest(body), body))
    return "accepted"


def lookup(db, code):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='bdns_calls'").fetchone():
        return dict(status="not_archived")
    try:
        last = db.execute("SELECT checked,sha FROM bdns_calls WHERE code=? ORDER BY seq DESC LIMIT 1", (code,)).fetchone()
        if not last:
            return dict(status="not_archived")
        saved = db.execute("SELECT checked,sha,body FROM bdns_calls WHERE code=? AND sha IS NOT NULL "
                           "ORDER BY seq DESC LIMIT 1", (code,)).fetchone()
        if not saved:
            return dict(status="acquisition_failed", checked=last[0])
        if digest(saved[2]) != saved[1]:
            return dict(status="integrity_error")
        return dict(status="verified_snapshot" if last[1] else "last_good", checked=last[0],
                    accepted=saved[0], sha256=saved[1], parser=VERSION, **project(saved[2], code))
    except (ValueError, KeyError, TypeError, AttributeError, sqlite3.Error):
        return dict(status="integrity_error")


def hints(codes, field):
    if codes is None:
        return dict(status="not_indexed", field=field)
    unique = sorted(set(codes))
    return dict(status="partial", field=field, distinct_codes=len(unique), sample=unique[:10],
                truncated=len(unique) > 10, scope="Códigos detectados, no concesiones. Contrasta cada ficha.")


def contrast(db, code, citations):
    data = lookup(db, code)
    status = "not_indexed" if citations is None else "no_explicit_reference"
    if citations:
        status = "documented_reference" if data["status"] == "verified_snapshot" else "unverified_reference"
    return dict(status=status, requested=code, call=data, citations=(citations or [])[:5],
                matches=None if citations is None else len(citations),
                scope="Una ficha y una convocatoria. Solo referencia documental al código. "
                      "Recepción BDNS distinta de firma, ejercicio o concesión. Sin acreditar beneficiario, "
                      "concesión individual, pago ni fiscalización del convenio. No sumar importes.")


if __name__ == "__main__":
    from pathlib import Path
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("code")
    p.add_argument("--refresh", action="store_true")
    args = p.parse_args()
    with closing(sqlite3.connect(args.archive.resolve().as_uri() + "?mode=rw", uri=True)) as db:
        print(admit(db, args.code, args.refresh))
