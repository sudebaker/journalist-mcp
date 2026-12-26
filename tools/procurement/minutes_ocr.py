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
        if client is None:
            return dict(status="ocr_not_configured"), []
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
        if client is None:
            return dict(status="ocr_not_configured"), []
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


def batch(args, report):
    """Only submit explicitly selected, pinned award documents. One shared wait budget."""
    from . import ocr_admission as admission

    rows = report["results"]
    tr.require(1 <= len(rows) <= minutes.MAX_DOCS and not os.path.lexists(args.admit_to))
    selected = []
    summary = []
    for row in rows:
        docs = [d for d in row["documents"] if d["phase"] == "award"]
        info = dict(folder_id=row["folder_id"], status="review_required")
        summary.append(info)
        if row["lot_id"] is not None or len(docs) != 1 or not docs[0].get("sha256"):
            info["reason"] = "missing_or_ambiguous_award"
            continue
        pin = docs[0]["sha256"]
        _, doc = select(report, row["folder_id"], pin)
        info["sha256"] = pin
        try:
            doc = admission.provenance(args.documents, row, doc, args.prior_review)
        except admission.ReviewRequired as exc:
            info["reason"] = str(exc)
            continue
        selected.append((row, doc, info))
    events = []
    if selected:
        first = selected[0][0]
        batch_keys = ("dataset", "period", "archive_sha256")
        scope = {k: first[k] for k in batch_keys}
        specs = []
        for i, (row, doc, _) in enumerate(selected):
            tr.require(all(row[k] == scope[k] for k in batch_keys))
            specs.append(dict({k: row[k] for k in (*minutes.KEYS, "member", "ordinal")}, index=i))
        tr.require(len({r["source_id"] for r, _, _ in selected}) == len(selected))
        start = time.monotonic()
        client = tr.Transcriptor(os.environ["OCR_API"]) if os.environ.get("OCR_API") else None
        submissions = 0
        configured = client is not None

        def process(entry, spec, anchor):
            nonlocal submissions, client
            row, doc, info = selected[spec["index"]]
            pin = doc["sha256"]
            fresh = minutes.discover(entry, spec, anchor)
            links = [d for d in fresh["documents"] if d["phase"] == "award"]
            tr.require(len(links) == 1 and links[0]["status"] == "pending"
                       and links[0]["url"] == doc["url"]
                       and fresh["received_tenders"] == row["received_tenders"])
            raw = pdf.read_file(args.documents / (pin + ".pdf"), pdf.MAX_PDF)
            tr.require(pdf.digest(raw) == pin and raw.startswith(b"%PDF-"))
            count = pdf.extract(raw, count_only=True)
            submit = args.submit and submissions < 4
            if submit and not os.path.lexists(args.cache / (pin + ".job")):
                submissions += 1
            wait = max(0, args.wait - (time.monotonic() - start))
            try:
                receipt, pages = fetch(args.cache, raw, count, client, submit, wait)
            except tr.requests.RequestException:
                # Preserve uncertain receipts. Continue offline for the rest of this batch.
                client = None
                info.update(status="transport_error_check_receipt")
                return
            if configured and receipt["status"] == "ocr_not_configured":
                receipt["status"] = "ocr_unavailable"
            info.update(status=receipt["status"], reused=receipt.get("reused", False))
            if not pages:
                return
            try:
                event = admission.compile_event(entry, spec, anchor, doc, args.documents, pages, receipt)
            except admission.ReviewRequired as exc:
                info.update(status="review_required", reason=str(exc))
                return
            events.append(event)
            info.update(status="compiled", rows=len(event["bidders"]),
                        name_hint_differences=event["pdf"]["corroboration"]["name_hint_differences"])

        ute.compile_package(args.archive, dict(scope, reviews=specs), process,
                            annual_preflight=scope["dataset"] == "placsp_profiles" and len(scope["period"]) == 4)
    result = dict(results=summary, compiled=len(events), pending=len(rows)-len(events))
    if events:
        body = json.dumps(events, ensure_ascii=False).encode()
        tr.require(len(body) <= ute.MAX_FILE)
        minutes.publish(args.admit_to, body)
        result["sha256"] = pdf.digest(body)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if len(events) == len(rows) else 3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("documents", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--folder")
    parser.add_argument("--sha256")
    parser.add_argument("--batch", action="store_true", help="Hasta 12 observaciones del mismo ZIP")
    parser.add_argument("--submit", action="store_true")
    parser.add_argument("--wait", type=int, default=0)
    parser.add_argument("--archive", type=Path, help="ZIP PLACSP para admisión contrastada")
    parser.add_argument("--admit-to", type=Path, help="Lista fiscal nueva, nunca sobrescribe")
    parser.add_argument("--prior-review", type=Path, help="Revisión previa con huellas verificadas")
    args = parser.parse_args()
    if bool(args.archive) != bool(args.admit_to) or (args.prior_review and not args.archive):
        parser.error("--archive and --admit-to required together")
    cache = args.cache
    tr.require(cache.is_dir() and not cache.is_symlink() and cache.stat().st_uid == os.getuid()
               and not cache.stat().st_mode & 0o077 and 0 <= args.wait <= 600)
    report = json.loads(pdf.read_file(args.report, ute.MAX_FILE))
    if args.batch:
        if not args.archive or args.folder or args.sha256:
            parser.error("--batch requires --archive and --admit-to without --folder or --sha256")
        fd = os.open(cache, os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return batch(args, report)
        finally:
            os.close(fd)
    if not args.folder or not args.sha256:
        parser.error("--folder and --sha256 required for a single document")
    row, doc = select(report, args.folder, args.sha256)
    if args.admit_to and args.submit:
        from . import ocr_admission
        try:
            ocr_admission.provenance(args.documents, row, doc, args.prior_review)
        except ocr_admission.ReviewRequired as exc:
            print(json.dumps(dict(status="review_required", admitted=False, reason=str(exc))))
            return 3
    fields = (*minutes.KEYS, "archive_sha256", "period", "dataset", "member", "ordinal", "parser_version")
    anchor = {k: row[k] for k in fields}
    tr.require(all(re.fullmatch("[0-9a-f]{64}", anchor[k]) for k in ("archive_sha256", "version_sha256")))
    raw = pdf.read_file(args.documents / (args.sha256 + ".pdf"), pdf.MAX_PDF)
    tr.require(raw.startswith(b"%PDF-") and pdf.digest(raw) == args.sha256)
    count = pdf.extract(raw, count_only=True)
    fd = os.open(cache, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        client = tr.Transcriptor(os.environ["OCR_API"]) if os.environ.get("OCR_API") else None
        result, pages = fetch(cache, raw, count, client, args.submit, args.wait)
        result.update(anchor=anchor,
                      phase=doc["phase"], url=doc["url"], sha256=args.sha256, pages=count,
                      received_tenders=row["received_tenders"], admitted=False)
        if pages:
            result.update(compare(raw, row, pages))
        result["scope"] = "document_only"
        result["notice"] = ("Candidaturas para cotejar con el PDF. Las citas se refieren al texto OCR "
                            "normalizado. No acreditan identificación fiscal, adjudicación ni admisión.")
        if args.admit_to:
            from . import ocr_admission
            result["admission"] = dict(status="not_ready")
            if pages:
                try:
                    result["admission"] = ocr_admission.admit(
                        args.archive, args.admit_to, args.documents, row, doc, pages, result,
                        args.prior_review)
                except ocr_admission.ReviewRequired as exc:
                    result["admission"] = dict(status="review_required", reason=str(exc))
                else:
                    result.update(admitted=True, scope="single_result", status="compiled",
                                  notice="Lista fiscal contrastada en archivo separado. "
                                         "Solo se atribuyen decisiones con NIF en la misma fila. "
                                         "Los indicios OCR siguen fuera de las métricas.")
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["admitted"] else 3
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
