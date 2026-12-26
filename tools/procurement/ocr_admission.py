"""Concordancia documental para listas íntegras. Ninguna lectura OCR es fuente fiscal."""
import json
import re

from . import bidder_pdf as pdf, bidders, minute_roles as roles, minutes, ute
from .parser import nodes


class ReviewRequired(ValueError):
    """Stable reason for manual review without quoting the document."""


def need(ok, reason):
    if not ok:
        raise ReviewRequired(reason)


NUMBERS = "una dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve veinte".split()


def read_roster(pages, folder, project, count, markdown):
    roster = roles.candidates(pages, markdown=markdown)
    rows = roster["entries"]
    need(roster["status"] == "review_required" and not roster["skipped_rows"]
         and len(rows) == count, "incomplete_or_ambiguous_roster")
    h = roster["roster_header"]
    page = h["page"]
    text = pages[page-1]
    header = text[h["offset"]:h["offset"]+h["length"]]
    words = {str(count)}
    if count <= len(NUMBERS):
        words.add(NUMBERS[count-1])
    match = re.match(r"se han presentado (\w+) (?:proposiciones|ofertas)\b", header, re.I)
    need(match and match[1].casefold() in words, "unconfirmed_count")
    before = text[:h["offset"]]
    scope = re.search(r"(?<![\w./-])" + re.escape(folder) + r"(?![\w/-]|\.\w)", before, re.I)
    if not scope and len(project) >= 24 and len(project.split()) >= 5:
        scope = re.search(r"(?<!\w)" + re.escape(project) + r"(?!\w)", before, re.I)
    need(scope, "missing_scope")
    # The project title may recur in the resolution. Bind the citation to its roster.
    excerpt = text[max(0, scope.start()-12):h["offset"]+h["length"]]
    need(len(excerpt) <= 12000 and text.count(excerpt) == 1, "ambiguous_scope")
    scope_ref = dict(page=page, quote=excerpt)
    signature, items = [], []
    for row in rows:
        need(row["assessment"] not in ("ambiguous", "conflict"), "ambiguous_decision")
        item = dict(nif=row["identifier"], state="submitted")
        ref = row["citation"]
        direct = [d for d in row["decisions"] if d["basis"] == "same_row"]
        if direct:
            ref = direct[0]["citation"]
            item.update(state=direct[0]["state"], state_reference=dict(
                page=page, quote=text[ref["offset"]:ref["offset"]+ref["length"]]))
        end = ref["offset"] + ref["length"]
        signature.append((item["nif"], roles.label_key(row["label"]), item["state"]))
        items.append(item)
    need(not re.match(r"\s*(?:[-•|]\s*)?(?:NIF|CIF|DNI|NIE|\*{2,}|[A-Z]\d{7})", text[end:], re.I),
         "possible_extra_row")
    need({m.group() for t in pages for m in pdf.IDENTIFIER.finditer(t)}
         == {b["nif"] for b in items}, "other_identifiers")
    return (page, signature, [r["assessment"] for r in rows]), items, dict(
        scope_reference=scope_ref, submitted_count=count,
        count_reference=dict(page=page, quote=header),
        sections=[dict(page=page, quote=text[h["offset"]:end])])


def compile_event(entry, spec, anchor, doc, directory, pages, receipt):
    need(doc["phase"] == "award", "phase_needs_review")
    record = bidders.checked_record(entry, spec)
    folder, = nodes(entry, "ext:ContractFolderStatus")
    need(spec["lot_id"] is None and not nodes(folder, ".//cbc:ProcurementProjectLotID")
         and not nodes(folder, ".//cac:ProcurementProjectLot")
         and len(nodes(folder, "cbc:ContractFolderID")) == 1
         and len(nodes(folder, "cac:TenderResult/cbc:ReceivedTenderQuantity")) == 1,
         "unsupported_scope")
    row = minutes.discover(entry, spec, anchor)
    matches = [d for d in row["documents"] if d["phase"] == doc["phase"]]
    need(len(matches) == 1 and matches[0]["status"] == "pending"
         and matches[0]["url"] == doc["url"], "ambiguous_document")
    count = row["received_tenders"]
    need(type(count) is int and 1 <= count <= 32, "invalid_count")
    raw = pdf.read_file(directory / (doc["sha256"] + ".pdf"), pdf.MAX_PDF)
    need(pdf.digest(raw) == doc["sha256"] and receipt["certified"], "unverified_document")
    try:
        native = pdf.extract(raw)[1]
    except ValueError as exc:
        raise ReviewRequired("native_text_unavailable") from exc
    need(len(native) == len(pages), "page_mismatch")
    project = " ".join((record["project"].get("name") or "").split()).rstrip(".")
    sig, items, refs = read_roster(native, spec["folder_id"], project, count, False)
    other, _, _ = read_roster(pages, spec["folder_id"], project, count, True)
    need(sig[:2] == other[:2], "ocr_disagreement")
    differences = [(a, b) for a, b in zip(sig[2], other[2]) if a != b]
    need(all("unknown" in pair for pair in differences), "conflicting_decisions")
    source = dict(refs, **{k: doc[k] for k in ("url", "sha256", "phase")})
    try:
        event = pdf.compile_pdf(entry, dict(spec, complete=True, bidders=items, pdf=source), anchor, directory)
    except ValueError as exc:
        raise ReviewRequired("source_or_winner_conflict") from exc
    event["pdf"]["corroboration"] = dict(method="native_ocr_v1", origin=doc["origin"],
        name_hint_differences=len(differences),
        package_sha256=receipt["package_sha256"], sha256_md=receipt["sha256_md"])
    return event


def provenance(directory, row, doc, prior):
    need(row["parser_version"] == bidders.PARSER_VERSION, "stale_report")
    need(row["lot_id"] is None and doc["phase"] == "award", "phase_needs_review")
    if prior is None:
        need(doc.get("origin") in ("download", "cached"), "no_acquisition_receipt")
        path = directory / (minutes.slot(row, doc["url"]) + ".json")
        meta = json.loads(pdf.read_file(path, 8192))
        need(meta["version_sha256"] == row["version_sha256"] and meta["url"] == doc["url"]
             and meta["sha256"] == doc["sha256"], "receipt_mismatch")
    else:
        # A previously reviewed URL/digest pair, never a pin inferred from the inbox.
        pins = json.loads(pdf.read_file(prior, ute.MAX_FILE))
        need(all(pins[k] == row[k] for k in ("dataset", "period", "archive_sha256"))
             and any(all(s[k] == row[k] for k in (*minutes.KEYS, "member", "ordinal"))
                     and all(s["pdf"][k] == doc[k] for k in ("phase", "url", "sha256"))
                     for s in pins["reviews"]), "not_previously_pinned")
        doc = dict(doc, origin="prior_review_pin")
    return doc


def admit(archive, output, directory, row, doc, pages, receipt, prior=None):
    doc = provenance(directory, row, doc, prior)
    spec = {k: row[k] for k in (*minutes.KEYS, "member", "ordinal")}
    batch = dict(dataset=row["dataset"], period=row["period"],
                 archive_sha256=row["archive_sha256"], reviews=[spec])
    events = ute.compile_package(archive, batch,
        lambda e, s, a: compile_event(e, s, a, doc, directory, pages, receipt),
        annual_preflight=row["dataset"] == "placsp_profiles" and len(row["period"]) == 4)
    need(row["received_tenders"] == len(events[0]["bidders"]), "report_count_mismatch")
    data = json.dumps(events, ensure_ascii=False).encode()
    minutes.publish(output, data)
    return dict(status="compiled", sha256=pdf.digest(data), rows=len(events[0]["bidders"]))
