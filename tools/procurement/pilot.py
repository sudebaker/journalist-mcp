"""Read-only Burgos 2025 field validation. No database or live MCP calls."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from .archive import Limits, observations, stage, validate_zip
from .catalog import DATASETS
from .parser import NS, first, nodes, parse_entry, read_atom, value

def loc_evidence(entry):
    folder = first(entry, "ext:ContractFolderStatus")
    execution = nodes(folder, "cac:ProcurementProject/cac:RealizedLocation")
    for lot in nodes(folder, "cac:ProcurementProjectLot") + nodes(folder, "cac:ProcurementProject/cac:ProcurementProjectLot"):
        execution += nodes(lot, "cac:ProcurementProject/cac:RealizedLocation") + nodes(lot, "cac:RealizedLocation")
    codes = {value(loc, path) for loc in execution for path in
             ("cbc:CountrySubentityCode", "cac:Address/cbc:CountrySubentityCode")}
    names = {value(loc, path) for loc in execution for path in
             ("cbc:CountrySubentity", "cac:Address/cbc:CountrySubentity")}
    buyer = first(folder, "ext:LocatedContractingParty/cac:Party")
    address = first(buyer, "cac:PostalAddress")
    buyer_code = value(address, "cbc:CountrySubentityCode")
    buyer_name = value(address, "cbc:CountrySubentity")
    buyer_postal = value(address, "cbc:PostalZone") or ""
    return {
        "execution_nuts": "ES412" in codes,
        "execution_name": "burgos" in {n.casefold() for n in names if n},
        "buyer_nuts": buyer_code == "ES412",
        "buyer_name": (buyer_name or "").casefold() == "burgos",
        "buyer_postal_candidate": bool(re.fullmatch(r"09[0-9]{3}", buyer_postal)),
        "execution_location_reported": bool(execution),
    }

def summarize(path, dataset, sha, limits):
    totals, warnings, signals, selected, failures = (Counter() for _ in range(5))
    ids, versions = set(), set()
    samples = []
    if dataset.kind == "xlsx":
        for _, _, row in observations(path, dataset, sha, limits):
            totals["workbook_nonempty_rows"] += 1
        return {"counts": dict(totals), "mapping_status": "unverified_snapshot_not_2025"}
    with ZipFile(path) as zf:
        members = sorted((i for i in validate_zip(zf, limits)
                          if not i.is_dir() and i.filename.lower().endswith(".atom")), key=lambda m: m.filename)
        if not members:
            raise ValueError("no Atom members")
        for member in members:
            with zf.open(member) as stream:
                root = read_atom(stream)
                totals["atom_members"] += 1
                totals["non_entry_children"] += sum(1 for x in root if x.tag not in
                    {f"{{{NS['a']}}}{tag}" for tag in ("entry","id","title","updated","link","author","generator","subtitle","rights","category","icon","logo","contributor")})
                for ordinal, entry in enumerate(root.findall("a:entry", NS), 1):
                    totals["source_entries"] += 1
                    try:
                        record = parse_entry(entry)
                    except (ValueError, TypeError) as exc:
                        failures[type(exc).__name__] += 1
                        continue
                    totals["parsed_entries"] += 1
                    geo = loc_evidence(entry)
                    totals["execution_location_reported"] += geo.pop("execution_location_reported")
                    if not any(geo.values()):
                        continue
                    signals.update(k for k, v in geo.items() if v)
                    totals["burgos_candidate_observations"] += 1
                    normalized_nuts = any(loc.get("country_subentity_code") == "ES412"
                                          for project in [record["project"], *record["lots"]]
                                          for loc in project["execution_locations"])
                    totals["raw_execution_nuts_missing_normalized"] += geo["execution_nuts"] and not normalized_nuts
                    ids.add(record["source_id"])
                    key = (record["source_id"], record["version_sha256"])
                    if key in versions:
                        totals["exact_duplicate_candidate_versions"] += 1
                        continue
                    versions.add(key)
                    warnings.update(record["warnings"])
                    buyer = record["buyer"] or {}
                    winners = [w for result in record["results"] for w in result["winners"] if w]
                    selected["buyer_identifier_present"] += bool(buyer.get("identifiers"))
                    selected["winner_present"] += bool(winners)
                    selected["all_winners_identified_when_present"] += bool(winners) and all(w["identifiers"] for w in winners)
                    selected["award_amount_present"] += any(p["amounts"] for r in record["results"] for p in r["awarded_projects"])
                    selected["award_date_2025_present"] += any((r["award_date"] or "").startswith("2025-") for r in record["results"])
                    selected["updated_2025"] += (record["updated"] or "").startswith("2025-")
                    selected["source_link_present"] += bool(record["url"])
                    if len(samples) < 3 and geo["execution_nuts"]:
                        samples.append({"member": member.filename, "ordinal": ordinal,
                                        "version_sha256": record["version_sha256"]})
    return {"counts": dict(totals), "geography_signals_observations_overlap": dict(signals),
            "candidate_distinct_source_ids": len(ids), "candidate_distinct_versions": len(versions),
            "quality_per_distinct_candidate_version": dict(selected),
            "warnings": dict(warnings), "parse_failures": dict(failures), "evidence_samples": samples}

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=DATASETS)
    p.add_argument("--file", type=Path)
    p.add_argument("--period", choices=["2025", *[f"2025-{m:02}" for m in range(1,13)]], default="2025")
    p.add_argument("--deadline", type=int, default=180)
    args = p.parse_args(argv)
    dataset = DATASETS[args.dataset]
    period = "snapshot" if dataset.kind == "xlsx" else args.period
    output = {"dataset": dataset.key, "period": period, "source_url": dataset.package(period),
              "coverage": "unknown", "acquisition_mode": "local_unverified" if args.file else "official"}
    try:
        if not 1 <= args.deadline <= 600:
            raise ValueError("invalid deadline")
        limits = Limits(seconds=args.deadline)
        with stage(dataset, period, args.file, limits) as (path, sha, size, _):
            output.update(sha256=sha, archive_bytes=size)
            output.update(summarize(path, dataset, sha, limits))
            output["status"] = "partial_parse" if output.get("parse_failures") else "inspected"
    except Exception as exc:
        output.update(status="failed", error_kind=type(exc).__name__)
        # Only safe numeric HTTP status, never print credentials or raw response.
        if isinstance(getattr(exc, "code", None), int):
            output["http_status"] = exc.code
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0 if output["status"] == "inspected" else 1

if __name__ == "__main__":
    sys.exit(main())
