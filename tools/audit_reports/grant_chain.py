"""Reviewed direct grant renewals. Public institutional documents only."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
from time import monotonic

from common.release_archive import digest
from common.bdns_contrast import lookup, url
from .source import check, validate

BASE = "https://www.infosubvenciones.es/bdnstrans/api/convocatorias/documentos?idDocumento="
VERSION = "direct-renewal/3"


def download(link, size):
    import requests
    from common.user_agent import new_user_agent
    start = monotonic()
    with requests.Session() as session:
        session.trust_env = False
        with session.get(link, stream=True, timeout=(4, 10), allow_redirects=False,
                         headers={"User-Agent": new_user_agent()}) as response:
            check(response.status_code == 200, "Adjunto inaccesible")
            data = bytearray()
            for chunk in response.iter_content(16384):
                data.extend(chunk)
                check(len(data) <= size and monotonic()-start <= 24, "Límite de descarga")
            return bytes(data)


def pages(body):
    check(body.startswith(b"%PDF-") and b"%%EOF" in body[-1024:], "PDF incompleto")
    with tempfile.TemporaryFile() as out:
        subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", "-l", "160", "-", "-"],
                       input=body, stdout=out, check=True, timeout=25)
        check(out.tell() <= 4000000, "Texto excesivo")
        out.seek(0)
        return out.read().decode().removesuffix("\f").split("\f")


def clean(s):
    return " ".join(s.casefold().split())


def attachment(documents, spec, fetch):
    ident, sha = spec["id"], spec["sha256"]
    check(type(ident) is int and ident > 0 and re.fullmatch("[a-f0-9]{64}", sha), "Adjunto inválido")
    items = [d for d in documents if d["id"] == ident]
    check(len(items) == 1, "Adjunto ajeno o ambiguo")
    size = items[0]["long"]
    check(type(size) is int and 0 < size <= 5000000, "Tamaño no admitido")
    link = BASE + str(ident)
    body = fetch(link, size)
    check(len(body) == size and digest(body) == sha, "El adjunto difiere del revisado")
    return dict(id=ident, sha256=sha, url=link), pages(body)


def money(s):
    return Decimal(s.replace(".", "").replace(",", "."))


def reconcile(review, original, decision, report, rows, agency, code):
    party = review["institution"]
    check(re.fullmatch(r"[\w .,'À-ÿ()-]{4,110}", party) and not party.isspace(), "Institución inválida")
    year = review["agreement_year"]
    day = date.fromisoformat(review["decision_date"])
    folder = review["folder"]
    check(type(year) is int and 1900 <= year < day.year and re.fullmatch(r"[A-Z0-9./-]{3,48}", folder),
          "Ejercicio o expediente inválido")
    check(len(decision) == 1 and 1 <= len(original) <= 100, "Formato fuera del adaptador")
    base, act = clean(" ".join(original)), clean(decision[0])
    check(not re.search(r"\b(borrador|proyecto de convenio)\b", base + " " + act), "Posible borrador")
    cover = clean(original[0])
    beneficiary = r"\by " + re.escape(clean(party)) + r" para\b"
    check(clean(agency) in cover and re.search(beneficiary, cover) and "convenio" in cover
          and re.search(r"\b" + str(year) + r"\b", cover) and "firmado" in cover,
          "Falta el convenio revisado")
    issuers = [set(re.findall(r"\bnif\s*:?\s*(p[0-9]{7}[a-z])\b", s)) for s in (base, act)]
    check(len(issuers[0]) == 1 and issuers[0] == issuers[1], "Órgano fiscal ambiguo")
    check(re.search(r"\bexpediente\s+" + re.escape(folder.lower()) + r"(?![\w./-])", act)
          and day.strftime("%d/%m/%Y") in act
          and "acuerdo jgl " + day.strftime("%d-%m-%Y") in act, "Falta la decisión individual")
    clauses = re.findall(r"aprobar la prórroga del convenio\b(.{1,900}?)\baño (\d{4}),? con una aportación "
                         r"municipal de ([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{2})?)\s*€", act)
    check("no aprobar" not in act and "denegar" not in act and len(clauses) == 1 and re.search(beneficiary, clauses[0][0]) and int(clauses[0][1]) == day.year,
          "Prórroga o beneficiario no corroborado")
    amount = money(clauses[0][2])
    check(amount > 0 and len(rows) == 2 and rows[1][0] == rows[0][0]+1, "Falta el par de cuadros")
    refs = []
    for pos, (page, header, line) in enumerate(rows):
        lines = report[page-1].splitlines()
        title = clean(" ".join(lines[max(0, header-14):header+1]))
        check("concedido" in title and "personas" in title and "organizaciones" in title and "€" in title,
              "Columnas incompatibles")
        if pos == 0:
            check(clean(agency) in title and f"concedidas en {day.year}" in title,
                  "Órgano o periodo de fiscalización distinto")
        else:
            check("examinadas" in title and not re.search(r"\bno\s+examinadas", title), "La mera relación no prueba examen")
        m = re.fullmatch(r"\s*" + code + r"\s{2,}.*?\s+([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2})\s+0\s+1\s*",
                         lines[line-1])
        check(m and money(m[1]) == amount, "Importe distinto o sin beneficiario institucional único")
        refs.append(dict(page=page, line=line, role="examined" if pos else "listed"))
    check(re.search(r"\bconvenios?\b.{0,50}\bprorrogad[oa]s?\b.{0,25}\b" + str(day.year)
                    + r"\b.{0,50}\b(?:concediéndose|otorgándose)\b", clean(report[rows[1][0]-1])),
          "Sin confirmación del otorgamiento en el informe")
    return dict(institution=party, issuer_nif=next(iter(issuers[0])).upper(), agreement_year=year,
                decision_date=day.isoformat(), folder=folder, approved_eur=format(amount, ".2f"),
                audit_rows=refs, grant_basis="municipal_decision", codConcesion=None,
                limits="Contraste documental revisado. El NIF es del ayuntamiento. Sin identidad fiscal "
                       "del beneficiario ni código individual BDNS verificados. La prórroga corresponde "
                       "a otro ejercicio. No sumar cuadros, deducir pago, validez jurídica ni responsabilidad.")


def read(db, record, call):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='grant_reviews'").fetchone():
        return dict(status="not_reviewed")
    row = db.execute("SELECT payload,checksum FROM grant_reviews WHERE number=? AND code=? ORDER BY seq DESC LIMIT 1",
                     (record["number"], call["requested"])).fetchone()
    if not row:
        return dict(status="not_reviewed")
    if digest(row[0].encode()) != row[1]:
        return dict(status="integrity_error")
    item = json.loads(row[0])
    if (item["parser"] != VERSION or record["hashes"] != item["report_hashes"]
            or item["call_sha256"] != call["call"].get("sha256") or call["status"] != "documented_reference"
            or record["check_status"] != "accepted"):
        return dict(status="review_required")
    return dict(status="reviewed_documentary_chain", **item)


def admit(path, number, code, review, fetch=download):
    from .main import query
    validate(number)
    url(code)
    check(review["institutional_review"] is True, "Se requiere revisión institucional")
    result = query(path, dict(number=number, bdns_call=code))
    check(len(result["results"]) == 1, "Informe no disponible")
    r = result["results"][0]
    c = r["bdns_contrast"]
    check(c["status"] == "documented_reference" and r["check_status"] == "accepted", "Referencia no comprobada")
    check(r["hashes"]["report"] == review["report_sha256"] and c["call"]["sha256"] == review["call_sha256"],
          "Edición distinta de la revisada")
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=rw", uri=True)) as db:
        raw = db.execute("SELECT body FROM bdns_calls WHERE code=? AND sha=?", (code, review["call_sha256"])).fetchone()[0]
        pdf = db.execute("SELECT body FROM originals WHERE sha=?", (review["report_sha256"],)).fetchone()[0]
        check(digest(raw) == review["call_sha256"] and digest(pdf) == review["report_sha256"], "Integridad")
        call = json.loads(raw)
        check(call["tipoConvocatoria"].startswith("Concesión directa") and call["organo"]["nivel1"] == "LOCAL",
              "Fuera del ámbito de concesión directa local")
        review_sha = digest(json.dumps(review, sort_keys=True).encode())
        if c["individual"].get("review_sha256") == review_sha:
            return "reused"
        check(review["agreement"]["sha256"] != review["decision"]["sha256"], "Adjuntos duplicados")
        agreement, original = attachment(call["documentos"], review["agreement"], fetch)
        decision, act = attachment(call["documentos"], review["decision"], fetch)
        check(c["matches"] == 2, "Referencia múltiple o incompleta")
        rows = [(x["page"], x["header_line"], x["row_line"]) for x in c["citations"]]
        data = reconcile(review, original, act, pages(pdf), rows, call["organo"]["nivel3"], code)
        agreement["page"] = decision["page"] = 1
        data.update(agreement=agreement, decision=decision, report_hashes=r["hashes"], call_sha256=digest(raw),
                    parser=VERSION, review_sha256=review_sha, reviewed_at=datetime.now(timezone.utc).isoformat())
        payload = json.dumps(data, sort_keys=True, ensure_ascii=False)
        with db:
            db.execute("BEGIN IMMEDIATE")
            check(lookup(db, code) == c["call"], "Convocatoria modificada")
            db.execute("""CREATE TABLE IF NOT EXISTS grant_reviews(
                seq INTEGER PRIMARY KEY, number TEXT, code TEXT, payload TEXT, checksum TEXT)""")
            current = db.execute("SELECT status,sha FROM checks WHERE scope=? ORDER BY seq DESC LIMIT 1",
                                 (number,)).fetchone()
            expected = digest(json.dumps(r["hashes"], sort_keys=True).encode())
            check(current == ("accepted", expected), "Informe modificado")
            previous = read(db, r, c)
            if previous.get("review_sha256") == review_sha:
                return "reused"
            check(previous["status"] in ("review_required", "not_reviewed"), "Revisión contradictoria")
            db.execute("INSERT INTO grant_reviews(number,code,payload,checksum) VALUES(?,?,?,?)",
                       (number, code, payload, digest(payload.encode())))
    return "accepted"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive")
    parser.add_argument("number")
    parser.add_argument("code")
    parser.add_argument("review", type=Path)
    args = parser.parse_args()
    print(admit(args.archive, args.number, args.code, json.loads(args.review.read_text())))
