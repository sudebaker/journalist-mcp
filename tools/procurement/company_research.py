"""Company dossier shared by the operator CLI and the bounded research MCP adapter."""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import sys

from . import analytics, corporate_events, documented_relations
from .query import CONTRACT_DATASETS

TOOLS_DIR = Path(__file__).resolve().parents[1]
TIMEOUTS = {"institutional_ads": 3, "procurement_supplier_profile": 30, "bdns_search": 120, "borme_search": 300}
COMPANY_ID = re.compile(r"[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J]")
NOTE = ("Published observations, not a census or evidence of wrongdoing. "
        "Contract totals are per dataset and must not be added across datasets or to grants. "
        "BDNS results are a bounded fiscal-ID query, not a grant total. Regulatory bases do not establish an individual award. "
        "BORME names are candidates only; acts require documentary verification. "
        "The timeline is a sample, not the complete history or identity of related persons.")


def iso_day(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError()
        return parsed
    except (ValueError, TypeError):
        raise ValueError("use ISO dates YYYY-MM-DD") from None


def validate(args):
    if not COMPANY_ID.fullmatch(args.identifier):
        raise ValueError("provide a published Spanish legal-entity NIF/CIF (exact uppercase 9 characters)")
    if not args.name.strip() or len(args.name) > 200 or "\x00" in args.name:
        raise ValueError("provide the published company name (max 200 characters)")
    start, end = iso_day(args.award_from), iso_day(args.award_to)
    if start > end or (end-start).days > 366:
        raise ValueError("award window must contain 1-367 days")
    if args.borme_from is not None or args.borme_to is not None:
        bs, be = iso_day(args.borme_from), iso_day(args.borme_to)
        if getattr(args, "borme_scope", {}).get("borme_mode") == "archive":
            if not 0 <= (be-bs).days < 366:
                raise ValueError("archive window must contain 1-366 days")
        elif bs > be or (be-bs).days >= 90:
            raise ValueError("BORME window must contain 1-90 days; begin with a short interval")
    if not 1 <= args.limit <= 20:
        raise ValueError("limit must be 1-20 per source")
    for dataset in args.dataset:
        analytics.shape("supplier_profile", profile_args(args, dataset))


def profile_args(args, dataset):
    result = {"dataset": dataset, "periods": args.periods,
              "award_from": args.award_from, "award_to": args.award_to,
              "supplier_scheme": args.scheme, "supplier_identifier": args.identifier,
              "limit": args.limit}
    if args.execution_nuts:
        result["execution_nuts"] = args.execution_nuts
    return result


def call_tool(tool, arguments, *, timeout=None, env=None):
    """Fixed allowlist, JSON stdin and bounded subprocess time. No shell or raw errors."""
    if tool not in TIMEOUTS:
        raise ValueError("unsupported dossier tool")
    try:
        proc = subprocess.run([sys.executable, str(TOOLS_DIR / tool / "main.py")],
                              input=json.dumps({"request_id": "company_dossier", "arguments": arguments}),
                              text=True, capture_output=True, timeout=TIMEOUTS[tool] if timeout is None else min(timeout, TIMEOUTS[tool]),
                              env=env, check=False)
        if proc.returncode:
            return None, "tool_exit"
        reply = json.loads(proc.stdout)
        if not isinstance(reply, dict) or reply.get("success") is not True:
            code = (reply.get("error") or {}).get("code") if isinstance(reply,dict) else None
            return None, code if code in ("NOT_CONFIGURED","INVALID_ARGUMENTS","QUERY_FAILED",
                                         "SEARCH_FAILED","EXECUTION_FAILED") else "tool_failed"
        payload = reply.get("structured_content")
        return (payload, None) if isinstance(payload, dict) else (None, "invalid_tool_response")
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except (OSError, ValueError, UnicodeError):
        return None, "tool_unavailable"


def collect(args, call=call_tool):
    """Keep independent source responses and replay arguments even when one fails."""
    validate(args)
    sections = []
    timeline = []
    def query_source(tool, arguments, dataset=None):
        data, error = call(tool, arguments)
        section = {"tool": tool, "arguments": arguments,
                   "status": "unavailable" if error or data is None else "observed",
                   "data": data}
        if dataset:
            section["dataset"] = dataset
        if error:
            section["error_code"] = error
        sections.append(section)
        return section

    for dataset in dict.fromkeys(args.dataset):
        section = query_source("procurement_supplier_profile", profile_args(args,dataset), dataset)
        data = section["data"]
        if data is None:
            continue
        if data.get("analysis_available") is not True:
            section["status"] = "unavailable"
            continue
        if data.get("missing_periods") or data.get("scheme_review", {}).get("status") not in (None, "none_eligible"):
            section["status"] = "partial"
        metric = data.get("metric") or {}
        section["sample_truncated"] = bool(metric.get("truncated"))
        for ref in metric.get("observations", []):
            evidence_args = {"dataset": dataset, "periods": args.periods,
                             "source_id": ref["source_id"], "version_sha256": ref["version_sha256"]}
            timeline.append({"date": ref.get("award_date"), "type": "contract_award",
                             "dataset": dataset, "identity_match": "exact_published_identifier",
                             "net_eur": ref["net_eur"], "reference": ref,
                             "evidence_replay": {"tool": "procurement_evidence", "arguments": evidence_args}})

    grant_args = {"target": args.identifier, "target_type": args.scheme.lower(),
                                       "date_from": args.award_from, "date_to": args.award_to, "count": args.limit}
    if getattr(args, "bdns_mode", "online") == "local":
        grant_args["mode"] = "local"
    bdns = query_source("bdns_search", grant_args)
    scope = getattr(args, "borme_scope", {})
    if scope:
        params = dict(scope, target=args.name, target_type="name", count=args.limit)
        if args.borme_from:
            params.update(date_from=args.borme_from, date_to=args.borme_to)
        borme = query_source("borme_search", params)
    elif args.borme_from is None:
        borme = {"tool": "borme_search", "status": "not_queried", "arguments": {},
                 "data": None, "reason": "no_publication_window"}
        sections.append(borme)
    else:
        borme = query_source("borme_search", {"target": args.name, "target_type": "name",
                                             "date_from": args.borme_from, "date_to": args.borme_to,
                                             "count": args.limit})
    for section, kind in ((bdns,"grant"), (borme,"corporate_publication")):
        data = section["data"]
        if data is None:
            continue
        results = data.get("results")
        if not isinstance(results,list):
            section.update(status="unavailable",error_code="invalid_tool_response",data=None)
            continue
        section["result_limit_reached"] = len(results) >= args.limit
        section["coverage_status"] = "unknown"
        if kind == "grant" and data.get("mode") != "local" and data.get("coverage_status") == "partial":
            section.update(status="partial", coverage_status="partial",
                           outcome="found" if results else "inconclusive")
        if kind == "grant" and data.get("mode") == "local":
            status = data["coverage"]
            section["coverage_status"] = status
            section["result_limit_reached"] = data["truncated"]
            section["outcome"] = ("found" if results else "no_match_in_sample" if status == "pages_read"
                                  else "inconclusive" if status == "partial" else status)
            if status != "pages_read" or data["truncated"]:
                section["status"] = status if status in ("not_queried", "unavailable") else "partial"
        if kind == "corporate_publication" and data.get("mode") == "archive":
            section["coverage_status"] = data["coverage"]
            section["result_limit_reached"] = data.get("truncated", False)
            if data["coverage"] != "requested_days_accounted":
                section["status"] = "partial"
        seen_notices = set()
        for record in results:
            if not isinstance(record,dict):
                continue
            metadata = record.get("metadata") or {}
            reference = {key: record.get(key) for key in ("id", "url", "source")}
            if kind == "grant":
                # A call title can replace a missing beneficiary in BDNS.
                title = record.get("title")
                ids = set()
                if metadata.get("title_source") == "beneficiario" and isinstance(title, str):
                    ids = set(re.findall(r"(?<![A-Z0-9])[ABCDEFGHJNPQRSUVW][0-9]{7}[0-9A-J](?![A-Z0-9])",
                                         title.upper()))
                identity = "explicit_fiscal_id_in_record" if ids == {args.identifier} else "fiscal_id_query_only"
                if ids and ids != {args.identifier}:
                    reference["beneficiary_id_conflict"] = True
                    section["status"] = "partial"
                if data.get("mode") == "local":
                    reference.update({k: metadata[k] for k in ("snapshot", "captured_at", "version_sha256", "page_sha256")})
                reference.update(bdns_id=metadata.get("bdns_id"),
                                 codConcesion=metadata.get("codConcesion"),
                                 record_lookup_url=metadata.get("record_lookup_url"),
                                 url_kind=metadata.get("url_kind", "unknown"))
            else:
                identity = "name_candidate"
                for key in ("xml_sha256", "url_xml", "url_pdf", "parser", "provincia"):
                    if key in metadata:
                        reference[key] = metadata[key]
                reference.update(identificador=metadata.get("identificador"),
                                 seccion=metadata.get("seccion"),
                                 numero_anuncio=metadata.get("numero_anuncio"))
            event = {"date": record.get("date"), "type": kind, "identity_match": identity,
                     "reference": reference, "record": record}
            if kind == "corporate_publication":
                notice = (reference["identificador"], reference["numero_anuncio"])
                if all(isinstance(part, str) and part for part in notice):
                    # Same documented notice only. Never group by name or generated evidence ID.
                    if notice in seen_notices:
                        continue
                    seen_notices.add(notice)
                details = corporate_events.extract(record)
                if details is not None:
                    event["corporate_events"] = details
            timeline.append(event)
    timeline.sort(key=lambda event: (str(event.get("date") or ""), event["type"]))
    return {"schema_version": "company-research-dossier-v1",
            "status": "partial" if any(s["status"]!="observed" for s in sections) else "observed_sample",
            "company": {"published_identifier": args.identifier, "scheme": args.scheme,
                        "user_supplied_name": args.name},
            "documented_relations": documented_relations.project(timeline, args.scheme, args.identifier),
            "sources": sections, "timeline_sample": timeline, "interpretation": NOTE,
            "coverage_status": "unknown"}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--identifier", required=True)
    p.add_argument("--scheme", choices=("NIF","CIF"), default="NIF")
    p.add_argument("--name", required=True, help="published company name for BORME candidate search")
    p.add_argument("--dataset", choices=CONTRACT_DATASETS, action="append",
                   help="repeat to select multiple datasets (default: all three, separately)")
    p.add_argument("--periods", nargs="+", required=True, help="exact archive periods, up to 12")
    for key in ("award-from","award-to","borme-from","borme-to"):
        p.add_argument("--"+key, required=True)
    p.add_argument("--execution-nuts", help="optional geographic scope for contracts only")
    p.add_argument("--limit", type=int, default=10)
    args = p.parse_args(argv)
    args.dataset = args.dataset or list(CONTRACT_DATASETS)
    try:
        dossier = collect(args)
    except ValueError as exc:
        # Validation errors originate from the fixed input validators above.
        print(json.dumps({"status":"invalid_arguments","message":str(exc)},ensure_ascii=False),file=sys.stderr)
        return 2
    print(json.dumps(dossier,ensure_ascii=False,default=str))
    return 0 if dossier["status"]=="observed_sample" else 1


if __name__ == "__main__":
    sys.exit(main())
