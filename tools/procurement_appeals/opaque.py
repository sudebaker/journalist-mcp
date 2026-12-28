"""Reconcile opaque download IDs against the exact, hash-bound publisher listing."""
from datetime import datetime
import html
import re

from audit_reports.cyl import MONTHS, spanish
from audit_reports.listings import MAX_LIST
from audit_reports.source import check
from common.release_archive import digest
from official_sources.main import norm
from .source import BODIES, NUMBER

SOURCES = {"tacpa", "tacgal"}
GAL = "xaneiro febreiro marzo abril maio xuño xullo agosto setembro outubro novembro decembro".split()


def preserve(root, sha, body):
    check(root.is_dir() and not root.is_symlink() and not root.stat().st_mode & 0o077, "private_root_required")
    check(digest(body) == sha and len(body) <= MAX_LIST, "listing_mismatch")
    path = root / (sha+".listing")
    if not path.exists():
        with path.open("xb") as out:
            out.write(body)
    check(not path.is_symlink() and path.is_file() and path.stat().st_size == len(body)
          and path.read_bytes() == body, "listing_mismatch")


def text(fragment):
    return norm(html.unescape(re.sub(r"<[^>]*>", " ", fragment)))


def witness(source, url, root, sha):
    path = root / (sha+".listing")
    check(not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_LIST, "listing_required")
    body = path.read_bytes()
    check(digest(body) == sha, "listing_mismatch")
    if source == "tacgal":
        key = url.rstrip("/").split("/")[-1]
        rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", body.decode("utf8"), re.S | re.I)
        matches = [row for row in rows if f'id="{key}" class="descargaDocumento"' in row]
        check(len(matches) == 1 and matches[0].count("descargaDocumento") == 1, "ambiguous_listing")
        cells = [text(x) for x in re.findall(r"<td\b[^>]*>(.*?)</td>", matches[0], re.S | re.I)]
        check(len(cells) == 8 and all(re.fullmatch("0*"+NUMBER, x) for x in cells[:2]), "listing_layout")
        return (cells[0].lstrip("0"), cells[1].lstrip("0"),
                datetime.strptime(cells[2], "%d-%m-%Y").date().isoformat(), cells[3])
    key = url.split("=")[-1]
    chunks = body.decode("latin1").split('<h2 class="azul">')[1:]
    matches = [x for x in chunks if f"Abrirobjeto('MLKOB={key}')" in x]
    check(len(matches) == 1 and matches[0].replace("function Abrirobjeto(urlobjeto)", "").count("Abrirobjeto(") == 1, "ambiguous_listing")
    row = text(matches[0])
    refs = re.findall(rf"numero: ({NUMBER}) \(recurso ({NUMBER})\)", row)
    dates = re.findall(r"fecha de adopcion del acuerdo: (\d\d/\d\d/\d\d)\b", row)
    result = re.findall(r"sentido del acuerdo: (.*?) fecha de adopcion", row)
    check(len(refs) == len(dates) == len(result) == 1 and row.startswith("titulo: acuerdo "+refs[0][0]+","),
          "listing_layout")
    return (*refs[0], datetime.strptime(dates[0], "%d/%m/%y").date().isoformat(), result[0])


def identify(source, page, listed):
    number, appeal, date, label = listed
    issuer = re.escape(norm(BODIES[source]))
    front = norm(page)
    if source == "tacgal":
        pattern = (rf"recurso nº {appeal} resolucion nº {number} resolucion do {issuer} "
                   rf"en santiago de compostela, a (\d{{1,2}}) de ([a-z]+) de (\d{{4}})\b")
        match = re.match(pattern, front)
        check(match and match[3] == number[-4:], "header_mismatch")
        month = MONTHS[[norm(m) for m in GAL].index(match[2])]
    else:
        match = re.match(rf".{{0,150}}?\bre {appeal} acuerdo {number}, de (\d{{1,2}}) de ([a-z]+), del {issuer},", front)
        check(match, "header_mismatch")
        month = match[2]
    check(spanish(f"{match[1]} de {month} de {number[-4:]}") == date, "date_mismatch")
    result = {"desestima": "dismissed", "desestimacion": "dismissed", "estimacion": "upheld",
              "estima": "upheld", "estimacion parcial": "partially_upheld", "inadmision": "inadmissible", "inadmite": "inadmissible"}
    return dict(key=source+":"+number, issuer=BODIES[source], resolution=number, appeal=appeal,
                decided=date, date_basis="listing_and_header", listing_outcome=result.get(label))
