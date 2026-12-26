"""Offline admission of reviewed PLACSP PDFs. Never fetch a URL or accept MCP file arguments."""
import argparse
from collections import Counter
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from . import ute
from .parser import nodes, value

MAX_PDF = 6_000_000
MAX_PAGES = 30
MAX_TEXT = 32000
TYPES = {"award": ("AdditionalPublicationDocumentReference", "ACTA_ADJ"),
         "opening": ("GeneralDocumentDocumentReference", "1")}
# Reject extra identifiers in the reviewed section, including DNI/NIE and unsupported forms.
IDENTIFIER = re.compile(r"\b(?:[A-Z]\d{7}[A-Z0-9]|\d{8}[A-Z])\b", re.I | re.ASCII)


def digest(data):
    return sha256(data).hexdigest()


def read_file(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        meta = os.fstat(fd)
        if not stat.S_ISREG(meta.st_mode) or not 0 < meta.st_size <= limit:
            raise ValueError("invalid input size or type")
        data = f.read(limit + 1)
        if len(data) != meta.st_size:
            raise ValueError("input changed")
        return data


def extract(pdf, *, count_only=False):
    # Restricted child process. No inherited service settings or document paths.
    script = """
import io, json, resource, sys
resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
resource.setrlimit(resource.RLIMIT_CPU, (8, 8))
resource.setrlimit(resource.RLIMIT_FSIZE, (4000000, 4000000))
from pypdf import PdfReader, __version__
doc = PdfReader(io.BytesIO(sys.stdin.buffer.read()), strict=True)
if doc.is_encrypted or not 1 <= len(doc.pages) <= int(sys.argv[1]):
    sys.exit(1)
if sys.argv[3] == "count":
    print(len(doc.pages))
    sys.exit(0)
pages = []
for page in doc.pages:
    text = " ".join(page.extract_text().split())
    if len(text) > int(sys.argv[2]):
        sys.exit(1)
    pages.append(text)
json.dump([__version__, pages], sys.stdout, ensure_ascii=False)
"""
    with tempfile.TemporaryFile() as output:
        try:
            subprocess.run([sys.executable, "-I", "-c", script, str(MAX_PAGES), str(MAX_TEXT),
                            "count" if count_only else "text"],
                           input=pdf, stdout=output, stderr=subprocess.DEVNULL, env={},
                           timeout=12, check=True)
            output.seek(0)
            return json.load(output)
        except (ValueError, subprocess.SubprocessError):
            raise ValueError("invalid, protected or over-budget PDF or missing pypdf") from None


def official(url):
    u = urlsplit(url)
    return (u.scheme == "https" and u.netloc == "contrataciondelestado.es" and not u.fragment
            and u.path in ("/FileSystem/servlet/GetDocumentByIdServlet",
                           "/wps/wcm/connect/PLACE_es/Site/area/docAccCmpnt")
            and 0 < len(u.query) <= 2500 and not any(c.isspace() for c in url))


def citation(pages, spec):
    page, quote = spec["page"], spec["quote"]
    if type(page) is not int or not 1 <= page <= len(pages):
        raise ValueError("invalid page")
    text = pages[page-1]
    if not isinstance(quote, str) or not 8 <= len(quote.strip()) <= 12000 or text.count(quote) != 1:
        raise ValueError("missing or ambiguous PDF quotation")
    return dict(page=page, offset=text.index(quote), length=len(quote),
                quote_sha256=digest(quote.encode()), page_sha256=digest(text.encode()))


def scoped_result(entry, record, spec):
    # checked_record already resolves the lot of this exact TenderResult.
    lot = spec["lot_id"]
    if lot is not None:
        # Normalization reads the first value. Reject duplicate XML keys before
        # attaching a list to a result, even if the first value matches.
        folder = nodes(entry, "ext:ContractFolderStatus")[0]
        if any(len(nodes(n, "cbc:ID")) != 1 for n in nodes(folder, ".//cac:ProcurementProjectLot")):
            raise ValueError("ambiguous lot declaration")
        for result in nodes(folder, "cac:TenderResult"):
            fields = nodes(result, "cbc:ProcurementProjectLotID")
            project_fields = nodes(result, "cac:AwardedTenderedProject/cbc:ProcurementProjectLotID")
            if (len(fields) > 1 or len(project_fields) > 1
                    or any(not (f.text or "").strip() for f in fields + project_fields)):
                raise ValueError("ambiguous XML lot key")
        selected = nodes(folder, "cac:TenderResult")[spec["result_index"] - 1]
        if len(nodes(selected, "cbc:ReceivedTenderQuantity")) != 1:
            raise ValueError("ambiguous XML offer count")
        declared = Counter(item["lot_id"] for item in record["lots"])
        results = [ute.lot(item) for item in record["results"]]
        if (not isinstance(lot, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", lot)
                or declared[lot] != 1 or results.count(lot) != 1
                or any(not item or declared[item] != 1 for item in results)):
            raise ValueError("ambiguous lot or result")
    return record["results"][spec["result_index"] - 1]


def lot_heading(lot, sections, refs, pages):
    # Only one self-contained roster. Do not assign shared tables by proximity.
    if len(sections) != 1:
        raise ValueError("one self-contained section per lot required")
    text = sections[0]["quote"]
    heading = re.match(r"(?ai:lote?) " + re.escape(lot) + r":(?= )", text)
    if not heading or re.search(r"(?i)\b(?:lotes?|lots?)\b", text[heading.end():]):
        raise ValueError("expected an explicit single lot heading")
    section = refs[0]
    if section["offset"] and not pages[section["page"]-1][section["offset"]-1].isspace():
        raise ValueError("heading inside another token")
    return dict(label=heading.group(), page=section["page"], page_sha256=section["page_sha256"],
                offset=section["offset"], length=heading.end(),
                quote_sha256=digest(heading.group().encode()))


def within(section, ref):
    return (ref["page"] == section["page"] and ref["page_sha256"] == section["page_sha256"]
            and section["offset"] <= ref["offset"]
            and ref["offset"] + ref["length"] <= section["offset"] + section["length"])


def compile_pdf(entry, spec, anchor, directory):
    from .bidders import checked_record, check, valid

    if "mentions" in spec and "kind" not in spec:
        raise ValueError("explicit documentary review required")
    record = checked_record(entry, spec)
    result = scoped_result(entry, record, spec)
    pdf = spec["pdf"]
    tag, code = TYPES[pdf["phase"]]
    url, pin = pdf["url"], pdf["sha256"]
    refs = nodes(entry, "ext:ContractFolderStatus//ext:" + tag)
    if not official(url) or sum(value(n, "cbc:DocumentTypeCode") == code and
                                [v.text for v in nodes(n, ".//cbc:URI")] == [url] for n in refs) != 1:
        raise ValueError("document not uniquely linked to this version and phase")
    if not re.fullmatch("[a-f0-9]{64}", pin):
        raise ValueError("invalid digest")
    raw = read_file(directory / (pin + ".pdf"), MAX_PDF)
    if not raw.startswith(b"%PDF-") or digest(raw) != pin:
        raise ValueError("wrong PDF bytes")
    if "kind" in spec:
        from .bidder_mentions import KIND, compile_mentions
        if spec["kind"] != KIND:
            raise ValueError("unknown review kind")
        if spec["lot_id"] is None:
            # Missing or conflicting XML lot keys can both normalize to None.
            folders = nodes(entry, "ext:ContractFolderStatus")
            if (len(folders) != 1 or len(nodes(folders[0], "cac:TenderResult")) != 1
                    or nodes(folders[0], ".//cac:ProcurementProjectLot")
                    or nodes(folders[0], ".//cbc:ProcurementProjectLotID")
                    or len(nodes(folders[0], "cbc:ContractFolderID")) != 1):
                raise ValueError("ambiguous single result")
        return compile_mentions(spec, anchor, code, *extract(raw), project=record["project"].get("name"))
    count = pdf["submitted_count"]
    if (spec["complete"] is not True or type(count) is not int or not 1 <= count <= 32
            or count != result["received_tenders"] or count != len(spec["bidders"])):
        raise ValueError("incomplete or inconsistent submission count")
    version, pages = extract(raw)
    sections = pdf["sections"]
    if not 1 <= len(sections) <= MAX_PAGES:
        raise ValueError("missing or excessive sections")
    citations = [citation(pages, s) for s in sections]
    if [c["page"] for c in citations] != list(range(citations[0]["page"], citations[0]["page"] + len(sections))):
        raise ValueError("expected contiguous pages")
    positions = {}
    for section, cite in zip(sections, citations):
        for match in IDENTIFIER.finditer(section["quote"]):
            nif = match.group()
            if nif in positions or not valid(nif):
                raise ValueError("duplicate or unsupported identifier in list")
            positions[nif] = dict(page=cite["page"], offset=cite["offset"] + match.start())
    if len(positions) != count or positions.keys() != {b["nif"] for b in spec["bidders"]}:
        raise ValueError("list does not match reviewed identifiers")
    if len(result["winners"]) != 1:
        raise ValueError("expected one winner")
    identifiers = result["winners"][0]["identifiers"]
    numbers = {v["value"] for v in identifiers if v["scheme"] in ("NIF", "CIF", "VAT")}
    if len(numbers) != 1 or not any(v["scheme"] in ("NIF", "CIF") for v in identifiers):
        raise ValueError("unresolved winner")
    winner = next(iter(numbers))
    bidders = []
    for b in spec["bidders"]:
        state = b["state"]
        item = dict(nif=b["nif"], state=state, **positions[b["nif"]])
        if state != "submitted":
            item["state_reference"] = citation(pages, b["state_reference"])
        bidders.append(item)
    if not any(b["nif"] == winner and b["state"] in ("submitted", "admitted") for b in bidders):
        raise ValueError("inconsistent winner")
    document = dict(phase=pdf["phase"], document_type=code, url=url, sha256=pin,
                    extractor="pypdf-" + version, sections=citations, submitted_count=count,
                    scope_reference=citation(pages, pdf["scope_reference"]),
                    count_reference=citation(pages, pdf["count_reference"]))
    if spec["lot_id"] is not None:
        document["lot_reference"] = lot_heading(spec["lot_id"], sections, citations, pages)
    event = dict(anchor, source_id=record["source_id"], version_sha256=record["version_sha256"],
                 folder_id=record["folder_id"], result_index=spec["result_index"], lot_id=spec["lot_id"], complete=True,
                 reviewed_on=date.today().isoformat(), bidders=bidders, pdf=document)
    check(event)
    return event


def check_pdf(event):
    pdf = event["pdf"]
    if (not official(pdf["url"]) or TYPES[pdf["phase"]][1] != pdf["document_type"]
            or not re.fullmatch("[a-f0-9]{64}", pdf["sha256"])
            or pdf["submitted_count"] != len(event["bidders"]) or not event["complete"]
            or type(event["result_index"]) is not int or event["result_index"] < 1
            or type(pdf["submitted_count"]) is not int
            or not 1 <= len(pdf["sections"]) <= MAX_PAGES):
        raise ValueError("invalid PDF evidence")
    refs = [pdf["scope_reference"], pdf["count_reference"], *pdf["sections"]]
    lot = event["lot_id"]
    if lot is None:
        if event["result_index"] != 1 or "lot_reference" in pdf:
            raise ValueError("unexpected lot reference")
    else:
        section = pdf["sections"][0]
        heading = pdf["lot_reference"]
        if (not isinstance(lot, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", lot)
                or not re.fullmatch(r"(?ai:lote?) " + re.escape(lot) + ":", heading["label"])
                or heading["length"] != len(heading["label"])
                or heading["quote_sha256"] != digest(heading["label"].encode())
                or len(pdf["sections"]) != 1 or not within(section, heading)
                or heading["offset"] != section["offset"]
                or not within(section, pdf["count_reference"])):
            raise ValueError("invalid lot scope")
        refs.append(heading)
    for b in event["bidders"]:
        if not any(b["page"] == s["page"] and s["offset"] <= b["offset"]
                   and b["offset"]+9 <= s["offset"]+s["length"] for s in pdf["sections"]):
            raise ValueError("invalid bidder position")
        if b["state"] != "submitted":
            decision = b["state_reference"]
            if lot is not None and (not within(section, decision)
                                    or not decision["offset"] <= b["offset"]
                                    <= decision["offset"] + decision["length"] - 9):
                raise ValueError("decision must cite this bidder within the lot")
            refs.append(decision)
    for c in refs:
        if (type(c["page"]) is not int or not 1 <= c["page"] <= MAX_PAGES
                or not 0 <= c["offset"] < c["offset"]+c["length"] <= MAX_TEXT
                or not all(re.fullmatch("[a-f0-9]{64}", c[k]) for k in ("quote_sha256", "page_sha256"))):
            raise ValueError("invalid PDF citation")


def main():
    from .bidders import check
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "review", "directory", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--annual-preflight", action="store_true")
    parser.add_argument("--base", type=Path)
    parser.add_argument("--base-sha256")
    args = parser.parse_args()
    events = []
    if args.base is not None or args.base_sha256 is not None:
        if not args.base or not args.base_sha256:
            parser.error("base requires a pinned digest")
        body = read_file(args.base, ute.MAX_FILE)
        if digest(body) != args.base_sha256:
            parser.error("base digest mismatch")
        events = json.loads(body)
        if not isinstance(events, list) or not 1 <= len(events) <= 100:
            parser.error("invalid base")
        for event in events:
            check(event)
    batch = json.loads(read_file(args.review, ute.MAX_FILE))
    if not 1 <= len(batch["reviews"]) <= 12 or args.directory.is_symlink():
        parser.error("review budget or directory")
    for event in ute.compile_package(args.archive, batch,
                                     lambda e, s, a: compile_pdf(e, s, a, args.directory),
                                     annual_preflight=args.annual_preflight):
        if not any({k:v for k,v in old.items() if k != "reviewed_on"} ==
                   {k:v for k,v in event.items() if k != "reviewed_on"} for old in events):
            events.append(event)
    body = json.dumps(events, ensure_ascii=False).encode()
    if len(events) > 100 or len(body) > ute.MAX_FILE:
        parser.error("output budget")
    with open(args.output, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(body)
    print(digest(body))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError):
        sys.exit("Review rejected. Check official anchors, PDF, counts, pages and identifiers.")
