"""Read-only monthly operator plan. Catalogue HTML is strictly opt-in."""
from collections import Counter
import hashlib
import re
import stat
from html.parser import HTMLParser
from urllib.request import build_opener, Request
from http.client import HTTPException

from common.user_agent import OPERATOR_AGENT
from . import PARSER_VERSION
from .archive import Limits, NoRedirect, strong_etag
from .catalog import DATASETS
from .refresh import previous_row
from .storage import connect


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            # HTML links can carry surrounding ASCII whitespace.
            self.urls.add((dict(attrs).get("href") or "").strip(" \t\r\n\f"))


def catalogue(dataset):
    """Never follow links or redirects, only compare exact catalogue URLs."""
    try:
        request = Request(dataset.documentation, headers={"User-Agent": OPERATOR_AGENT, "Accept": "text/html", "Accept-Encoding": "identity"})
        with build_opener(NoRedirect()).open(request, timeout=6) as response:
            if response.status != 200 or response.headers.get_content_type() != "text/html":
                return None
            body = response.read(2_000_001)
        if len(body) > 2_000_000:
            return None
        links = Links()
        links.feed(body.decode("utf-8", "replace"))
        links.close()
        return links.urls if any(url and url.startswith(dataset.feed.removesuffix(".atom") + "_") for url in links.urls) else None
    except (OSError, HTTPException, ValueError):
        return None


def months(dataset, start, end):
    if dataset.kind != "atom_zip" or len(start) != 7 or len(end) != 7:
        raise ValueError("monthly contract datasets only")
    dataset.package(start)
    dataset.package(end)
    first, last = (int(p[:4])*12 + int(p[5:])-1 for p in (start, end))
    if not 0 <= last-first < 24:
        raise ValueError("expected 1-24 consecutive publication months")
    return [f"{m//12:04d}-{m%12+1:02d}" for m in range(first, last+1)]


def metadata(cur, dataset, period):
    url = dataset.package(period)
    old = previous_row(cur, dataset, period)
    cur.execute("""SELECT acquisition_mode,status,parser_version,archive_sha256,source_url=%s,
                          archive_size,archive_locator='local:sha256:' || archive_sha256
                   FROM procurement.batch WHERE dataset_id=%s AND period=%s
                   ORDER BY observed_at DESC,batch_id DESC""", (url, dataset.key, period))
    rows = cur.fetchall()
    cur.execute("""SELECT outcome,checked_at FROM procurement.package_check
                   WHERE dataset_id=%s AND period=%s AND source_url=%s
                   ORDER BY check_id DESC LIMIT 1""", (dataset.key, period, url))
    check = cur.fetchone()
    official = [r for r in rows if r[0] == "official" and r[4]]
    current = any(r[1] == "processed" and r[2] == PARSER_VERSION and old and r[3] == old.sha
                  for r in official)
    # A parser replay can create another batch for the same stored object.
    history = {}
    for _, status, _, sha, _, size, local in official:
        if status == "processed" and local and (not old or sha != old.sha):
            history.setdefault(sha, set()).add(size)
    return dict(dataset=dataset.key, period=period, old=old, history=history, current_parser_processed=current,
                official_batches=dict(Counter(r[1] for r in official)),
                other_url_official_batches=sum(r[0] == "official" and not r[4] for r in rows),
                local_unverified=dict(Counter(r[1] for r in rows if r[0] == "local_unverified")),
                last_attempt=check[0] if check else None,
                last_attempt_at=check[1].isoformat() if check else None,
                last_verified_at=old.checked_at.isoformat() if old and old.checked_at else None)


def integrity(directory, sha, size):
    if not re.fullmatch("[0-9a-f]{64}", sha):
        return "unsafe"
    path = directory / sha
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or not 0 < size <= Limits().archive:
            return "unsafe"
        if info.st_size != size:
            return "corrupt"
        with path.open("rb") as src:
            return "verified" if hashlib.file_digest(src, "sha256").hexdigest() == sha else "corrupt"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "unreadable"


def classify(row, directory, links):
    old = row.pop("old")
    dataset = DATASETS[row["dataset"]]
    url = dataset.package(row["period"])
    listed = links is not None and url in links
    archive = integrity(directory, old.sha, old.size) if old else "no_processed_official"
    history = []
    for sha, sizes in row.pop("history").items():
        status = integrity(directory, sha, next(iter(sizes))) if len(sizes) == 1 else "inconsistent"
        history.append(dict(sha256=sha, archive=status))
    row["historical_archives"] = history
    valid = archive == "verified"
    statuses = row["official_batches"]
    if old:
        state = "processed"
    elif statuses.get("processing"):
        state = "pending"
    elif statuses.get("failed") or row["last_attempt"] == "failed":
        state = "failed"
    elif statuses or row["other_url_official_batches"]:
        state = "review_metadata"
    else:
        state = "local_unverified_only" if row["local_unverified"] else "absent"
    refresh = "download" if listed or old else "confirm_listing"
    if archive in ("corrupt", "unsafe", "unreadable"):
        refresh = "repair_archive"
    elif state in ("pending", "review_metadata"):
        refresh = "review"
    elif valid and strong_etag({"ETag": old.etag}):
        refresh = "conditional_get"
    row.update(state=state, archive=archive, sha256=old.sha if old else None,
               catalogue="listed" if listed else ("not_listed" if links is not None else "unknown"),
               url=url if listed or old else None, refresh=refresh,
               replay=("already_processed" if row["current_parser_processed"] else "parse") if valid else "blocked",
               estimated_full_download_bytes=old.size if valid else None,
               remote_validation="known_at_date" if row["last_attempt"] in ("downloaded", "revalidated") else "unknown")
    return row


def inventory(keys, start, end, directory, check_catalogue):
    datasets = [DATASETS[k] for k in dict.fromkeys(keys)]
    scope = [(d, p) for d in datasets for p in months(d, start, end)]
    if not directory.is_dir():
        raise ValueError("expected existing local archive directory")
    conn = connect()
    try:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with conn, conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout='5s'")
            rows = [metadata(cur, d, p) for d, p in scope]
    finally:
        conn.close()
    # No open snapshot during HTTP or local hashing.
    groups = []
    for d in datasets:
        links = catalogue(d) if check_catalogue else None
        items = [classify(r, directory, links) for r in rows if r["dataset"] == d.key]
        groups.append(dict(dataset=d.key, documentation=d.documentation,
                           catalogue_check=("ok" if links is not None else
                                            "unavailable" if check_catalogue else "not_requested"),
                           states=dict(Counter(r["state"] for r in items)),
                           verified_archives=sum(r["archive"] == "verified" for r in items),
                           packages=items))
    return dict(status="planned_only", publication_from=start, publication_to=end,
                parser_version=PARSER_VERSION, datasets=groups, coverage_status="unknown",
                note="Meses de publicación o actualización. No acreditan cobertura de adjudicaciones. "
                     "No sumar canales. No se ha revalidado ningún ZIP. Estimaciones según tamaño local verificado.")


def human(plan):
    lines = [plan["note"]]
    for g in plan["datasets"]:
        lines.append(f"\n{g['dataset']}   {g['verified_archives']}/{len(g['packages'])} ZIP vigentes verificados   "
                     f"catálogo {g['catalogue_check']}   {g['documentation']}")
        lines.append("Mes | catálogo | lote | locales sin verificar | archivo | último intento | última validación | refresh | replay | bytes estimados")
        for r in g["packages"]:
            lines.append(" | ".join(str(v) if v is not None else "?" for v in (
                r["period"], r["catalogue"], r["state"], sum(r["local_unverified"].values()), r["archive"],
                r["last_attempt"], r["last_verified_at"], r["refresh"], r["replay"], r["estimated_full_download_bytes"])))
            for item in r["historical_archives"]:
                lines.append(f"  histórico {item['sha256']} | {item['archive']}")
    return "\n".join(lines)
