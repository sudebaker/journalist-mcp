"""Conservative first-page indexing. Never extract a holding or a party from free text."""
import json
import re

from audit_reports.cyl import spanish
from audit_reports.source import check
from common.release_archive import digest
from official_sources.main import norm
from .source import BODIES, NUMBER, PADDED_NUMBER

VERSION = "appeals-header-1"
FILES = {
    "cjex": r"/R0*([1-9][0-9]*)-([0-9]{4})\.pdf/",
    "oarc": r"/([1-9][0-9]*)_([0-9]{4})/es_def/adjuntos/Resolucion([0-9]+)_([0-9]{4})\.pdf$",
    "tacpc": r"/TACP_([0-9]{4})/RES-0*([1-9][0-9]*)-([0-9]{4})-REMC-([0-9]+-[0-9]{4})\.pdf$",
}
HEADER = re.compile(r"\bresolucion (?:n[.º]+ )?([0-9]{1,6}/[0-9]{4})\b")


def identify(source, url, page):
    front = norm(page)
    check(norm(BODIES[source]) in front, "issuer_mismatch")
    hits = list(HEADER.finditer(front))
    check(len(hits) == 1 and hits[0].start() < 450, "ambiguous_header")
    hit = hits[0]
    number = hit[1]
    check(re.fullmatch(PADDED_NUMBER if source == "oarc" else NUMBER, number), "invalid_number")
    n, year = number.split("/")
    match = re.search(FILES[source], url)
    check(match, "unsupported_locator")
    appeal = None
    if source == "oarc":
        check(match.groups() == (str(int(n)), year, str(int(n)), year), "locator_mismatch")
        refs = re.findall(r"\beb [0-9]{4}/[0-9]{1,6}\b", front)
        check(len(refs) == 1 and front[:hit.start()].strip() == refs[0], "appeal_mismatch")
        appeal = refs[0].upper()
    elif source == "tacpc":
        check(match.groups()[:3] == (year, n, year), "locator_mismatch")
        refs = re.findall(r"\bremc ([0-9]+-[0-9]{4})\b", front[:hit.start()])
        check(refs == [match[4]], "appeal_mismatch")
        appeal = match[4]
    else:
        check(match.groups() == (n, year), "locator_mismatch")
    date = re.match(r",? de (\d{1,2} de [a-z]+)\b(?: de (\d{4})\b)?", front[hit.end():])
    check(date and date[2] in (None, year), "ambiguous_date")
    decided = spanish(date[1] + " de " + year)
    if source == "cjex":
        check(date[1] + " de " + year in front[hit.end():hit.end()+160], "date_mismatch")
    return dict(key=f"{source}:{number}", issuer=BODIES[source], resolution=number, appeal=appeal,
                decided=decided, date_basis="header" if date[2] else "day_month_and_resolution_year",
                verification="header_only", parser=VERSION, page=1, url=url, citation=url+"#page=1",
                outcome=None, buyer=None, folder=None, lot=None,
                limits="Solo cabecera. Sin revisión del fallo, expediente, partes, lotes o vigencia.")


def read(db, key):
    row = db.execute("""SELECT e.payload,e.checksum,e.sha,c.checked FROM editions e JOIN checks c
        USING(scope,sha,parser) WHERE scope=? AND parser=? AND c.status='accepted'
        ORDER BY c.seq DESC LIMIT 1""", (key, VERSION)).fetchone()
    if not row:
        return None
    check(digest(row[0].encode()) == row[1], "Integridad de cabecera")
    data = json.loads(row[0])
    check(data["key"] == key and data["sha256"] == row[2] and data["verification"] == "header_only",
          "Identidad de cabecera")
    return dict(data, accepted_at=row[3])
