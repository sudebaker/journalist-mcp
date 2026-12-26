"""Operator-reviewed corporate mentions. Never resolve a party or complete a roster."""
import re
from datetime import date

from . import PARSER_VERSION
from .catalog import DATASETS
from .bidder_pdf import IDENTIFIER, MAX_PAGES, MAX_TEXT, TYPES, citation, official

KIND = "documented_participation"
LOT = re.compile(r"\b(?:lote|lot)\b[ .:º°-]*(?:n[.º° ]*)?([\w-]+)", re.I)
UTE = re.compile(r"^U\.?T\.?E\.? ", re.I)
FORM = re.compile(r"\bS\.? ?(?:A|L|C)\.?(?:[UP]\.?)?$", re.I)
STATES = {"listed", "ranked", "admitted", "excluded", "withdrawn"}


def require(ok):
    if not ok:
        raise ValueError("invalid documentary participation")


def check_label(label, kind):
    require(isinstance(label, str) and 4 <= len(label) <= 200 and label == label.strip()
            and label.isprintable() and not IDENTIFIER.search(label)
            and not re.search(r"[^\w .,&'’/()-]|\d{5}", label))
    # Corporate forms are an additional guard. A human must verify the whole label.
    require(FORM.search(label) and kind in ("company", "ute")
            and bool(UTE.match(label)) == (kind == "ute"))
    if kind == "company":
        require(not re.search(r"\bU\.?T\.?E\b", label, re.I) and "/" not in label)


def check_citation(ref):
    require(set(ref) == {"page", "offset", "length", "quote_sha256", "page_sha256"}
            and all(type(ref[k]) is int for k in ("page", "offset", "length"))
            and 1 <= ref["page"] <= MAX_PAGES
            and 0 <= ref["offset"] < ref["offset"] + ref["length"] <= MAX_TEXT
            and all(re.fullmatch("[a-f0-9]{64}", ref[k]) for k in ("page_sha256", "quote_sha256")))


def check(event):
    require(event["kind"] == KIND and event["complete"] is False
            and event["parser_version"] == PARSER_VERSION
            and event["catalog_url"] == DATASETS[event["dataset"]].package(event["period"])
            and set(event) == {"kind", "complete", "parser_version", "dataset", "period", "member",
                "ordinal", "catalog_url", "archive_sha256", "source_id", "version_sha256",
                "folder_id", "result_index", "lot_id", "reviewed_on", "pdf", "mentions"}
            and all(isinstance(event[k], str) and event[k] for k in (
                "dataset", "period", "member", "catalog_url", "source_id", "folder_id", "reviewed_on"))
            and all(type(event[k]) is int and event[k] >= 1 for k in ("ordinal", "result_index"))
            and all(re.fullmatch("[a-f0-9]{64}", event[k]) for k in ("archive_sha256", "version_sha256"))
            and re.fullmatch(r"[A-Za-z0-9_-]{1,40}", event["lot_id"]))
    pdf = event["pdf"]
    require(set(pdf) == {"url", "sha256", "phase", "document_type", "extractor", "scope_reference"}
            and official(pdf["url"]) and re.fullmatch("[a-f0-9]{64}", pdf["sha256"])
            and TYPES[pdf["phase"]][1] == pdf["document_type"]
            and re.fullmatch(r"pypdf-[0-9.]+", pdf["extractor"]))
    check_citation(pdf["scope_reference"])
    require(isinstance(event["mentions"], list) and 1 <= len(event["mentions"]) <= 32)
    seen = set()
    for item in event["mentions"]:
        require(set(item) == {"label", "entity_kind", "state", "reference", "offset"}
                and item["state"] in STATES and type(item["offset"]) is int)
        check_label(item["label"], item["entity_kind"])
        ref = item["reference"]
        check_citation(ref)
        require(ref["offset"] <= item["offset"] <= ref["offset"] + ref["length"] - len(item["label"])
                and item["label"] not in seen)
        seen.add(item["label"])


def compile_mentions(spec, anchor, code, version, pages):
    pdf = spec["pdf"]
    require(spec["complete"] is False and "bidders" not in spec and spec["lot_id"]
            and set(pdf) == {"phase", "url", "sha256", "scope_reference"}
            and 1 <= len(spec["mentions"]) <= 32)
    document = dict(phase=pdf["phase"], document_type=code, url=pdf["url"], sha256=pdf["sha256"],
                    extractor="pypdf-" + version, scope_reference=citation(pages, pdf["scope_reference"]))
    mentions = []
    for item in spec["mentions"]:
        require(set(item) == {"label", "entity_kind", "state", "reference"})
        label, ref = item["label"], item["reference"]
        check_label(label, item["entity_kind"])
        cite = citation(pages, ref)
        text = ref["quote"]
        page = pages[cite["page"] - 1]
        lots = list(LOT.finditer(text))
        require(lots and all(m[1].removesuffix("-") == spec["lot_id"] for m in lots)
                and not re.search(r"\b(?:lotes|lots)\b", text, re.I))
        # A clipped quotation must not turn a joint heading or lot 10 into lot 1.
        for match in lots:
            start = cite["offset"] + match.start()
            whole = LOT.match(page, start)
            require(whole and whole[1] == match[1] and not re.match(
                r"\s*(?:[.,/&+]|y\b|e\b|i\b)\s*\d", page[whole.end():], re.I))
        require(text.count(label) == 1)
        offset = cite["offset"] + text.index(label)
        if item["entity_kind"] == "company":
            require(not re.search(r"(?:\bU\.?T\.?E\.?|/)\s*$", page[:offset], re.I))
        require(not offset or not page[offset-1].isalnum())
        require(offset + len(label) == len(page) or not page[offset + len(label)].isalnum())
        mentions.append(dict(item, reference=cite, offset=offset))
    event = dict(anchor, kind=KIND, complete=False, reviewed_on=date.today().isoformat(),
                 pdf=document, mentions=mentions, **{k:spec[k] for k in
                 ("source_id", "version_sha256", "folder_id", "lot_id", "result_index")})
    check(event)
    return event
