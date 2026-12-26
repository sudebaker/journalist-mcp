"""Revisión OCR privada de una referencia descubierta por procurement.minutes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Protocol

from . import bidder_pdf as pdf, minutes, transcriptor as tr, ute


class OCRProvider(Protocol):
    """Transporte con recibo, estado y entrega compatible con el paquete v2."""

    def submit(self, pdf: bytes) -> str: ...
    def status(self, jid: str, sha: str) -> str: ...
    def result(self, jid: str) -> bytes: ...


def select(report, folder, sha):
    tr.require(re.fullmatch("[a-f0-9]{64}", sha))
    matches = [(r, d) for r in report["results"] for d in r["documents"]
               if d.get("sha256") == sha and r["folder_id"] == folder]
    tr.require(len(matches) == 1)
    row, doc = matches[0]
    tr.require(doc["status"] in ("review_required", "extraction_failed")
               and minutes.allowed(doc["url"]) and doc["code"] == pdf.TYPES[doc["phase"]][1])
    return row, doc


def fetch(cache, raw, count, client: OCRProvider | None, submit, wait):
    sha = pdf.digest(raw)
    job = cache / (sha + ".job")
    package = cache / (sha + ".tar.gz")
    if not os.path.lexists(job):
        tr.require(not os.path.lexists(package))
        if not submit:
            return dict(status="not_submitted"), []
        tr.require(client is not None)
        # El marcador impide repetir el POST tras una respuesta perdida.
        minutes.publish(job, b"uncertain")
        jid = client.submit(raw)
        tr.require(tr.JOB.fullmatch(jid))
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as tmp:
            tmp.write(jid.encode())
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, job)
    jid = pdf.read_file(job, 16).decode()
    if jid == "uncertain":
        return dict(status="check_submission"), []
    tr.require(tr.JOB.fullmatch(jid))
    reused = os.path.lexists(package)
    if reused:
        data = pdf.read_file(package, tr.MAX_PACKAGE)
    else:
        tr.require(client is not None)
        deadline = time.monotonic() + wait
        while True:
            state = client.status(jid, sha)
            if state in ("terminado", "listo"):
                break
            if state in ("caducado", "fallido") or time.monotonic() >= deadline:
                return dict(status=state, job=jid), []
            time.sleep(min(5, max(0, deadline - time.monotonic())))
        try:
            data = client.result(jid)
        except FileNotFoundError:
            return dict(status="caducado", job=jid), []
    evidence, pages = tr.unpack(data, sha, jid, count)
    if not reused:
        minutes.publish(package, data)
    return dict(evidence, job=jid, package_sha256=pdf.digest(data), reused=reused,
                status="review_required" if pages else "uncertified"), pages


def compare(raw, row, pages):
    ocr = minutes.inspect_text(pages, row["folder_id"], markdown=True)
    info = dict(ocr=ocr, native_status="unavailable")
    try:
        native = minutes.inspect_pages(raw, row["folder_id"])
    except ValueError:
        return info

    def identifiers(item):
        return {s for hint in item["hints"] for s in hint["corporate_ids"]}

    def decisions(item):
        return {(e["identifier"], d["state"]) for e in item["participation_candidates"]["entries"]
                for d in e["decisions"]}

    left, right = identifiers(native), identifiers(ocr)
    native_states, ocr_states = decisions(native), decisions(ocr)
    info.update(native_status="extracted", native_ids=len(left), ocr_ids=len(right),
                only_native=len(left-right), only_ocr=len(right-left),
                native_decisions=len(native_states), ocr_decisions=len(ocr_states),
                decision_disagreements=len(native_states ^ ocr_states),
                native_candidates=len(native["participation_candidates"]["entries"]),
                ocr_candidates=len(ocr["participation_candidates"]["entries"]))
    return info


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("documents", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--folder", required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--wait", type=int, default=0)
    args = parser.parse_args()
    cache = args.cache
    tr.require(cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
               and not cache.stat().st_mode & 0o077 and 0 <= args.wait <= 600)
    row, doc = select(json.loads(pdf.read_file(args.report, ute.MAX_FILE)), args.folder, args.sha256)
    fields = (*minutes.KEYS, "archive_sha256", "period", "dataset", "member", "ordinal", "parser_version")
    anchor = {k: row[k] for k in fields}
    tr.require(all(re.fullmatch("[0-9a-f]{64}", anchor[k]) for k in ("archive_sha256", "version_sha256")))
    raw = pdf.read_file(args.documents / (args.sha256 + ".pdf"), pdf.MAX_PDF)
    tr.require(raw.startswith(b"%PDF-") and pdf.digest(raw) == args.sha256)
    count = pdf.extract(raw, count_only=True)
    fd = os.open(cache, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        client = tr.Transcriptor(os.environ["OCR_API"]) if "OCR_API" in os.environ else None
        result, pages = fetch(cache, raw, count, client, args.submit, args.wait)
        result.update(anchor=anchor,
                      phase=doc["phase"], url=doc["url"], sha256=args.sha256, pages=count,
                      received_tenders=row["received_tenders"], admitted=False)
        if pages:
            result.update(compare(raw, row, pages))
        result["scope"] = "document_only"
        result["notice"] = ("Candidaturas para cotejar con el PDF. Las citas se refieren al texto OCR "
                            "normalizado. No acreditan identificación fiscal, adjudicación ni admisión.")
        print(json.dumps(result, ensure_ascii=False))
        return 0 if pages else 3
    finally:
        os.close(fd)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BlockingIOError:
        print('{"status":"cache_busy"}', file=sys.stderr)
        sys.exit(2)
    except tr.requests.RequestException:
        print('{"status":"transport_error_check_receipt"}', file=sys.stderr)
        sys.exit(2)
    except Exception:
        print('{"status":"check_configuration_source_or_package"}', file=sys.stderr)
        sys.exit(2)
