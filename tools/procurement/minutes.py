"""Discover PLACSP minutes for pinned observations. Operator only, offline by default."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from zipfile import BadZipFile
from urllib.parse import parse_qsl, urlsplit

from common.user_agent import OPERATOR_AGENT
from . import bidder_pdf as pdf, bidders, minute_roles, ute
from .parser import nodes, value

KEYS = ("folder_id", "source_id", "version_sha256", "lot_id", "result_index")
MAX_DOCS = 12


def allowed(url):
    if not url or not url.isascii() or not url.isprintable() or not pdf.official(url):
        return False
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    params = dict(pairs)
    if len(params) != len(pairs) or not re.fullmatch(
            r"[A-Za-z0-9+/=_ -]{1,2048}", params.pop("DocumentIdParam", "")):
        return False
    if parts.path.endswith("/docAccCmpnt"):
        return params == dict(srv="cmpnt", cmpntname="GetDocumentsById", source="library")
    return not params or (set(params) == {"cifrado"} and
                          bool(re.fullmatch(r"[A-Za-z0-9+/= -]{1,256}", params["cifrado"])))


def discover(entry, spec, anchor):
    record = bidders.checked_record(entry, spec)
    result = pdf.scoped_result(entry, record, spec)
    if len(nodes(entry, "ext:ContractFolderStatus")) != 1:
        raise ValueError("ambiguous folder")
    links = []
    skipped = 0
    for phase, (tag, code) in pdf.TYPES.items():
        for ref in nodes(entry, "ext:ContractFolderStatus//ext:" + tag):
            fields = nodes(ref, "cbc:DocumentTypeCode")
            urls = nodes(ref, ".//cbc:URI")
            if len(fields) != 1 or value(ref, "cbc:DocumentTypeCode") != code:
                skipped += 1
                continue
            if len(urls) != 1 or not allowed(urls[0].text):
                skipped += 1
                continue
            links.append((phase, code, urls[0].text))
    if len(links) > 100:
        raise ValueError("too many document references")
    counts = Counter(url for _, _, url in links)
    docs = [dict(phase=p, code=c, url=u, status="pending" if counts[u] == 1 else "ambiguous")
            for p, c, u in dict.fromkeys(links)]
    return dict(anchor, **{k: spec[k] for k in KEYS}, received_tenders=result["received_tenders"],
                documents=docs, other_or_unsupported=skipped,
                discovery="references" if docs else "no_supported_reference")


def download(url):
    # Isolate slow peers (including DNS and trickling bodies) behind a wall clock limit.
    if not allowed(url):
        raise ValueError("unsupported URL")
    script = """
import sys, requests
s = requests.Session()
s.trust_env = False
with s.get(sys.stdin.read(), stream=True, allow_redirects=False, timeout=(5, 8),
           headers={'User-Agent':sys.argv[2], 'Accept-Encoding':'identity'}) as r:
    limit = int(sys.argv[1])
    length = r.headers.get('Content-Length')
    if r.status_code in (401, 403, 429, 503):
        sys.exit(2)
    if (r.status_code != 200 or r.headers.get('Content-Encoding','identity') != 'identity'
            or (length is not None and not 0 < int(length) <= limit)):
        sys.exit(1)
    data = r.raw.read(limit+1)
    if not data.startswith(b'%PDF-') and b'Request Rejected' in data[:1024]:
        sys.exit(2)
    if len(data)>limit or (length and len(data)!=int(length)) or not data.startswith(b'%PDF-'):
        sys.exit(1)
    sys.stdout.buffer.write(data)
"""
    return subprocess.run([sys.executable, "-I", "-c", script, str(pdf.MAX_PDF), OPERATOR_AGENT],
                          input=url.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env={}, timeout=18, check=True).stdout


def publish(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
        temp.write(data)
        temp.flush()
        os.fsync(temp.fileno())
        os.link(temp.name, path)


def inspect_pages(raw, folder):
    version, pages = pdf.extract(raw)
    return dict(pypdf=version, **inspect_text(pages, folder))


def inspect_text(pages, folder, *, markdown=False):
    hints = []
    for i, text in enumerate(pages, 1):
        ids = {}
        for match_id in pdf.IDENTIFIER.finditer(text):
            if bidders.valid(match_id.group()):
                ids.setdefault(match_id.group(), []).append(match_id.start())
        if len(ids) > 128:
            raise ValueError("page identifier budget")
        lots = sorted(set(re.findall(r"(?ai)\blote?\s+([0-9]{1,4})\s*:", text)))
        match = bool(re.search(r"(?<![\w/.-])" + re.escape(folder) + r"(?![\w/-])", text))
        if ids or lots or match:
            hints.append(dict(page=i, page_sha256=pdf.digest(text.encode()),
                              corporate_ids=sorted(ids), offsets=ids, lot_headings=lots, folder_literal=match))
    return dict(page_count=len(pages), hints=hints,
                participation_candidates=minute_roles.candidates(pages, markdown=markdown))


def slot(row, url):
    return pdf.digest(json.dumps([row["version_sha256"], url]).encode())


def handoff(rows):
    # Private offline index. No scripts, automatic requests or inline document text.
    parts = ['<!doctype html><html lang="es"><meta charset="utf-8">',
             '<meta name="referrer" content="no-referrer">',
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; base-uri \'none\'">',
             '<title>Actas PLACSP</title><h1>Actas para revisión</h1>',
             '<p>Comprueba el expediente en el portal y guarda cada PDF con el nombre indicado. '
             'El nombre sirve para organizar la revisión, no verifica el origen.</p><ol>']
    seen = set()
    for row in rows:
        for doc in row["documents"]:
            if doc["status"] in ("ambiguous", "review_required", "before_offset", "limit"):
                continue
            url = doc["url"]
            key = slot(row, url)
            if key in seen or not allowed(url):
                continue
            seen.add(key)
            parts.append(f'<li>{escape(row["folder_id"])} · {escape(doc["phase"])} · '
                         f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
                         f'Abrir documento oficial</a> · <code>{key[:24]}.pdf</code></li>')
    return ("".join(parts) + "</ol></html>").encode()


def process(rows, directory, fetch=0, pins=None, offset=0, inbox=None):
    if directory.is_symlink() or not directory.is_dir() or directory.stat().st_mode & 0o077:
        raise ValueError("private directory required")
    if inbox is not None and (fetch or inbox.is_symlink() or not inbox.is_dir()
                              or inbox.stat().st_mode & 0o077):
        raise ValueError("private offline inbox required")
    cache = {}
    attempted = 0
    blocked = False
    for row in rows:
        for doc in row["documents"]:
            if doc["status"] != "pending":
                continue
            url = doc["url"]
            key = slot(row, url)
            if key in cache:
                doc.update(cache[key])
                continue
            item = cache[key] = {}
            if len(cache) <= offset:
                item.update(status="before_offset")
                doc.update(item)
                continue
            if len(cache) > offset + MAX_DOCS:
                item.update(status="limit")
                doc.update(item)
                continue
            receipt = directory / (key + ".json")
            try:
                local = inbox / (key[:24] + ".pdf") if inbox else None
                if local is not None and local.exists():
                    item.update(status="integrity_failed")
                    raw = pdf.read_file(local, pdf.MAX_PDF)
                    if not raw.startswith(b"%PDF-"):
                        continue
                    pin = pdf.digest(raw)
                    if url in (pins or {}) and pin != pins[url]:
                        item.update(status="pin_conflict")
                        continue
                    if receipt.exists():
                        old = json.loads(pdf.read_file(receipt, 8192))
                        if old["sha256"] != pin or old["url"] != url or old["version_sha256"] != row["version_sha256"]:
                            item.update(status="receipt_conflict")
                            continue
                    path = directory / (pin + ".pdf")
                    if not path.exists():
                        publish(path, raw)
                    item.update(origin="operator_unverified", acquired_at=None)
                elif receipt.exists():
                    meta = json.loads(pdf.read_file(receipt, 8192))
                    if meta["url"] != url or meta["version_sha256"] != row["version_sha256"]:
                        raise ValueError("receipt mismatch")
                    pin = meta["sha256"]
                    if url in (pins or {}) and pin != pins[url]:
                        item.update(status="pin_conflict")
                        continue
                    item.update(origin="cached", acquired_at=meta["acquired_at"])
                elif url in (pins or {}):
                    pin = pins[url]
                    item.update(origin="operator_pin", acquired_at=None)
                elif blocked:
                    item.update(status="stopped_after_refusal")
                    continue
                elif attempted < fetch:
                    if attempted:
                        time.sleep(2)
                    attempted += 1
                    item.update(status="download_failed")
                    try:
                        raw = download(url)
                    except subprocess.CalledProcessError as error:
                        if error.returncode == 2:
                            blocked = True
                            item.update(status="source_refused")
                        continue
                    pin = pdf.digest(raw)
                    path = directory / (pin + ".pdf")
                    if not path.exists():
                        publish(path, raw)
                    item.update(origin="download", acquired_at=datetime.now(timezone.utc).isoformat())
                else:
                    item.update(status="fetch_limit" if fetch else "not_fetched")
                    continue
                item.update(status="integrity_failed")
                if not re.fullmatch("[a-f0-9]{64}", pin):
                    raise ValueError("bad pin")
                raw = pdf.read_file(directory / (pin + ".pdf"), pdf.MAX_PDF)
                if pdf.digest(raw) != pin or not raw.startswith(b"%PDF-"):
                    raise ValueError("bad bytes")
                item.update(sha256=pin, size=len(raw))
                if item["origin"] == "download":
                    publish(receipt, json.dumps(dict(url=url, version_sha256=row["version_sha256"],
                                                      sha256=pin, acquired_at=item["acquired_at"])).encode())
                item.update(status="extraction_failed")
                item.update(inspect_pages(raw, row["folder_id"]), status="review_required")
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                item.setdefault("status", "integrity_failed")
            finally:
                doc.update(item)
    for row in rows:
        for doc in row["documents"]:
            if doc["status"] == "review_required":
                seen = {n for page in doc["hints"] for n in page["corporate_ids"]}
                doc["distinct_corporate_ids_in_document"] = len(seen)
                doc["count_matches_xml"] = (len(seen) == row["received_tenders"]
                                            if row["received_tenders"] else None)
    return dict(results=rows, download_attempts=attempted, offset=offset,
                next_offset=offset+MAX_DOCS if len(cache) > offset+MAX_DOCS else None,
                status_by_reference=dict(Counter(d["status"] for r in rows for d in r["documents"])),
                notice="Referencias de expediente y pistas de página. Sin admisión de participantes, lotes ni estados.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "selection", "directory", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--fetch", type=int, choices=range(5), default=0)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--inbox", type=Path)
    parser.add_argument("--links", type=Path)
    parser.add_argument("--annual-preflight", action="store_true")
    args = parser.parse_args()
    batch = json.loads(pdf.read_file(args.selection, ute.MAX_FILE))
    if args.links and (args.links.exists() or args.links.resolve() == args.output.resolve()):
        parser.error("new distinct links path required")
    if (args.output.exists() or args.offset < 0 or len(batch["reviews"]) > 12
            or not isinstance(batch.get("pins", {}), dict)):
        parser.error("new output and up to twelve observations required")
    rows = ute.compile_package(args.archive, batch, discover, annual_preflight=args.annual_preflight)
    report = process(rows, args.directory, args.fetch, batch.get("pins"), args.offset, args.inbox)
    if args.links:
        publish(args.links, handoff(rows))
    publish(args.output, json.dumps(report, ensure_ascii=False, indent=2).encode())
    print(json.dumps(report["status_by_reference"]))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, BadZipFile):
        sys.exit("Check private archive, selection, observation version and output path.")
