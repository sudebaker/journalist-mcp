"""Scoped UTE evidence from reviewed CODICE TenderResult descriptions. No network."""
import argparse
from datetime import date
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from zipfile import ZipFile

from . import PARSER_VERSION
from .analytics import corporate_number
from .archive import Limits, validate_zip
from .catalog import DATASETS
from .parser import NS, nodes, parse_entry, read_atom, value

NOTE = ("Composición limitada a la versión, fase y resultado citados. Sin vigencia inferida. "
        "No sumar versiones, lotes ni miembros. Los importes de la adjudicación corresponden "
        "a la unión. Una participación no acredita pagos ni importes individuales. "
        "Sin revisión no se descartan otras UTE ni otros documentos.")
MAX_FILE = 1024 * 1024


def union_id(winner):
    ids = winner.get("identifiers", [])
    if len(ids) != 1:
        return None
    ident = ids[0]
    raw = ident.get("value", "")
    if ident.get("scheme") not in ("NIF", "CIF") or not re.fullmatch(r"U[0-9]{8}", raw):
        return None
    # Numeric check digit only. The published scheme and value are never rewritten.
    if raw[1:8] == "0000000":
        return None
    total = sum(sum(map(int, str(int(c) * (2 if i % 2 == 0 else 1)))) for i, c in enumerate(raw[1:8]))
    return ident if (-total) % 10 == int(raw[-1]) else None


def lot(result):
    projects = result["awarded_projects"]
    lots = {p["lot_id"] for p in projects if p["lot_id"] is not None}
    if result["lot_id"] is not None:
        lots.add(result["lot_id"])
    if len(lots) > 1 or len(projects) > 1:
        raise ValueError("ambiguous result scope")
    return next(iter(lots), None)


def literal(text, part):
    if not isinstance(part, str) or not part.strip() or len(part) > 350 or text.count(part) != 1:
        raise ValueError("expected one exact quote")
    return text.index(part)


def participants(description, members):
    if not isinstance(members, list) or not 1 <= len(members) <= 20:
        raise ValueError("expected 1-20 reviewed corporate mentions")
    spans, seen, items = [], set(), []
    total = Decimal(0)
    known = 0
    for item in members:
        if set(item) != {"name", "quote", "percentage", "nif", "role"}:
            raise ValueError("unexpected member fields")
        quote, name = item["quote"], item["name"]
        start = literal(description, quote)
        end = start + len(quote)
        if any(a < end and b > start for a, b in spans):
            raise ValueError("overlapping quotes")
        spans.append((start, end))
        literal(quote, name)
        if name.casefold() in seen:
            raise ValueError("duplicate or conflicting member")
        seen.add(name.casefold())
        nif = item["nif"]
        if nif is not None:
            if not corporate_number(nif) or nif in seen:
                raise ValueError("invalid or repeated corporate NIF")
            literal(quote, nif)
            seen.add(nif)
        if item["role"] is not None:
            literal(quote, item["role"])
        pct = item["percentage"]
        if pct is not None:
            if not re.fullmatch(r"[0-9]{1,3}(?:[.,][0-9]{1,6})? ?%", pct):
                raise ValueError("expected published percentage including percent sign")
            pos = literal(quote, pct)
            if (pos and quote[pos-1] in "0123456789.,-") or quote.count("%") != 1:
                raise ValueError("ambiguous percentage")
            share = Decimal(pct[:-1].strip().replace(",", "."))
            if share > 100:
                raise ValueError("invalid share")
            total += share
            known += 1
        items.append(dict(item, start=start, end=end,
                          identity="published_corporate_nif" if nif else "name_only"))
    if total > 100:
        status = "conflict"
    elif known == 0:
        status = "unknown"
    elif total != 100 or known < len(items):
        status = "incomplete"
    else:
        status = "arithmetic_match"
    return dict(members=items, percentage_status=status,
                published_percentage_sum=str(total) if known else None)


def compile_event(entry, spec, anchor):
    record = parse_entry(entry)
    idx = spec["result_index"]
    if (type(idx) is not int or not 1 <= idx <= len(record["results"])
            or record["version_sha256"] != spec["version_sha256"]
            or record["source_id"] != spec["source_id"] or not record["folder_id"]
            or record["folder_id"] != spec["folder_id"]):
        raise ValueError("wrong source/version/result")
    result = record["results"][idx-1]
    if (len(result["winners"]) != 1 or lot(result) != spec["lot_id"]
            or (record["lots"] and spec["lot_id"] is None)
            or result["winners"][0]["name"] != spec["union_name"] or not spec["union_name"]):
        raise ValueError("ambiguous winner or lot")
    tr = nodes(entry, "ext:ContractFolderStatus/cac:TenderResult")[idx-1]
    descriptions = nodes(tr, "cbc:Description")
    if len(descriptions) != 1 or len(descriptions[0]) or not descriptions[0].text:
        raise ValueError("requires one literal TenderResult description")
    text = descriptions[0].text
    if len(text) > 8192 or spec["phase"] not in ("offer", "award", "formalization", "modification"):
        raise ValueError("unsupported description or phase")
    context = spec["composition_quote"]
    if not isinstance(context, str) or not context.strip() or len(context) > 2000 or text.count(context) != 1:
        raise ValueError("unverified composition quote")
    evidence = participants(context, spec["members"])
    return dict(anchor, source_id=spec["source_id"], version_sha256=spec["version_sha256"],
                folder_id=record["folder_id"], result_index=idx, lot_id=spec["lot_id"],
                union_name=spec["union_name"], phase=spec["phase"], composition_quote=context,
                description_offset=text.index(context), description_sha256=hashlib.sha256(text.encode()).hexdigest(),
                path=f"cac:TenderResult[{idx}]/cbc:Description", award_date=result["award_date"],
                contract_issue_date=value(tr, "cac:Contract/cbc:IssueDate"),
                reviewed_on=date.today().isoformat(), **evidence)


def compile_package(path, batch, compiler=compile_event, *, annual_preflight=False):
    dataset, period = batch["dataset"], batch["period"]
    if DATASETS[dataset].kind != "atom_zip":
        raise ValueError("requires Atom")
    url = DATASETS[dataset].package(period)
    limits = Limits()
    if path.stat().st_size > limits.archive or not 1 <= len(batch["reviews"]) <= 100:
        raise ValueError("review budget")
    events = []
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
        if digest != batch["archive_sha256"]:
            raise ValueError("archive mismatch")
        if annual_preflight:
            from .annual import ANNUAL, preflight
            if dataset != "placsp_profiles" or not re.fullmatch(r"[0-9]{4}", period) or path.is_symlink():
                raise ValueError("annual profiles only")
            preflight(path)
            limits = ANNUAL
        src.seek(0)
        with ZipFile(src) as archive:
            validate_zip(archive, limits)
            for name in sorted({s["member"] for s in batch["reviews"]}):
                if not name.endswith(".atom"):
                    raise ValueError("Atom member required")
                with archive.open(name) as stream:
                    root = read_atom(stream)
                tags = {f"{{{NS['a']}}}entry", f"{{{NS['at']}}}deleted-entry"}
                records = [e for e in root if e.tag in tags]
                for s in batch["reviews"]:
                    if s["member"] != name:
                        continue
                    i = s["ordinal"]
                    if type(i) is not int or not 1 <= i <= len(records):
                        raise ValueError("invalid ordinal")
                    anchor = dict(dataset=dataset, period=period, archive_sha256=digest, member=name,
                                  ordinal=i, parser_version=PARSER_VERSION, catalog_url=url)
                    events.append(compiler(records[i-1], s, anchor))
    return events


def main(compiler=compile_event):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.review.stat().st_size > MAX_FILE:
        raise ValueError("review budget")
    events = compile_package(args.archive, json.loads(args.review.read_bytes()), compiler)
    body = json.dumps(events, ensure_ascii=False).encode()
    if len(body) > MAX_FILE:
        raise ValueError("output budget")
    with open(args.output, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as f:
        f.write(body)
    print(hashlib.sha256(body).hexdigest())


def load_events(prefix="UTE", validator=None):
    path = os.getenv(prefix + "_REVIEW_FILE")
    expected = os.getenv(prefix + "_REVIEW_SHA256")
    if not path and not expected:
        return [], "not_configured"
    try:
        p = Path(path)
        meta = p.lstat()
        if (not stat.S_ISREG(meta.st_mode) or meta.st_size > MAX_FILE
                or meta.st_uid not in (os.getuid(), 0) or meta.st_mode & 0o022):
            raise ValueError
        body = p.read_bytes()
        if hashlib.sha256(body).hexdigest() != expected:
            raise ValueError
        events = json.loads(body)
        if not isinstance(events, list) or not 1 <= len(events) <= 100:
            raise ValueError
        for e in events:
            if validator:
                validator(e)
                continue
            if (not isinstance(e, dict) or e["parser_version"] != PARSER_VERSION
                    or e["catalog_url"] != DATASETS[e["dataset"]].package(e["period"])
                    or not all(isinstance(e[k], str) for k in ("version_sha256", "source_id", "folder_id",
                                                               "archive_sha256", "member", "union_name"))
                    or type(e["result_index"]) is not int or type(e["ordinal"]) is not int):
                raise ValueError
            checked = participants(e["composition_quote"], [
                {k: m[k] for k in ("name", "quote", "nif", "role", "percentage")} for m in e["members"]])
            if any(e[k] != v for k, v in checked.items()):
                raise ValueError
        return events, "loaded"
    except (ValueError, TypeError, KeyError, OSError, RecursionError, AttributeError):
        return [], "unavailable"


def verified_events(cur, q, rows, review=None):
    events, status = load_events() if review is None else review
    versions = {r["version_sha256"] for r in rows}
    selected = [e for e in events if e["dataset"] == q["dataset"] and e["source_id"] == q["source_id"]
                and e["version_sha256"] in versions and (not q["periods"] or e["period"] in q["periods"])]
    if not selected:
        return [], status
    # No membership publication based on a local-only batch. The matched occurrence
    # must be the same official ZIP, parser, record version, member and ordinal.
    cur.execute("""SELECT DISTINCT o.content_sha256,b.archive_sha256,b.period,o.member,o.ordinal
        FROM procurement.occurrence o JOIN procurement.batch b ON o.batch_id=b.batch_id
        WHERE o.dataset_id=%s AND b.dataset_id=o.dataset_id AND o.source_id=%s
          AND o.parser_version=%s AND b.parser_version=o.parser_version
          AND b.status='processed' AND b.acquisition_mode='official'
          AND b.archive_sha256=ANY(%s) AND o.content_sha256=ANY(%s) LIMIT 501""",
                (q["dataset"], q["source_id"], PARSER_VERSION,
                 [e["archive_sha256"] for e in selected], list(versions)))
    found = set(cur.fetchall())
    if len(found) > 500:
        return [], "occurrence_limit"
    matched = [e for e in selected if (e["version_sha256"], e["archive_sha256"], e["period"],
                                       e["member"], e["ordinal"]) in found]
    return matched, status if len(matched) == len(selected) else "unverified_occurrence"


def annotate(row, events, status):
    if row.get("record_kind") != "contract":
        return
    relevant = [e for e in events if e["version_sha256"] == row["version_sha256"]
                and e["source_id"] == row["source_id"] and e["folder_id"] == row["folder_id"]]
    items = []
    for idx, result in enumerate(row["results"], 1):
        winners = result["winners"]
        matches = [e for e in relevant if e["result_index"] == idx]
        signals = [dict(winner_index=i, identifier=marker) for i, w in enumerate(winners, 1)
                   if (marker := union_id(w))]
        if not matches and not signals:
            continue
        item = dict(result_index=idx, fiscal_markers=signals, composition="unknown")
        try:
            item["lot_id"] = lot(result)
            if len(matches) > 1:
                item["composition"] = "conflicting_reviews"
            elif matches:
                event = matches[0]
                if (len(winners) != 1 or event["union_name"] != winners[0]["name"]
                        or event["lot_id"] != item["lot_id"]):
                    raise ValueError
                item.update(composition="reviewed_mentions", evidence=event)
        except ValueError:
            item["composition"] = "ambiguous_scope"
        items.append(item)
    row["ute"] = dict(review_status=status, items=items, note=NOTE,
                      coverage="selected_descriptions_only", current_membership_verified=False)


if __name__ == "__main__":
    main()
