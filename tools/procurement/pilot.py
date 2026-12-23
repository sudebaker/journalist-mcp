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
from .parser import NS, first, nodes, parse_entry, parse_tombstone, read_atom, value, location
from .buyers import BuyerIndex, burgos, normalized

def matches(location_data):
    country = (location_data.get("country_code") or "").upper()
    code = (location_data.get("country_subentity_code") or "").strip().upper()
    return {"nuts": code == "ES412",
            "name": country in ("", "ES") and normalized(location_data.get("country_subentity")) == "burgos",
            "city": country in ("", "ES") and normalized(location_data.get("city")) == "burgos",
            "postal_candidate": country in ("", "ES") and bool(re.fullmatch(r"09[0-9]{3}", location_data.get("postal_zone") or ""))}

def loc_evidence(entry, record=None):
    record = record if record is not None else parse_entry(entry)
    locations = [loc for project in [record["project"], *record["lots"]] for loc in project["execution_locations"]]
    result = {"execution_location_reported": bool(locations)}
    for kind in ("nuts", "name", "city", "postal_candidate"):
        result["execution_"+kind] = any(matches(loc)[kind] for loc in locations)
        result["buyer_"+kind] = matches((record["buyer"] or {}).get("location") or {})[kind]
    result["buyer_parent_candidate"] = any(normalized(n) == "burgos" for n in (record["buyer"] or {}).get("parent_names", []))
    return result

def summarize(path, dataset, sha, limits, buyer_index=None):
    totals, warnings, signals, selected, failures = (Counter() for _ in range(5))
    ids, versions = set(), set()
    samples = []
    other_tags, geo_codes, geo_paths, catalog_fields = (Counter() for _ in range(4))
    if dataset.kind == "xlsx":
        rows = []
        for _, _, row in observations(path, dataset, sha, limits):
            totals["workbook_nonempty_rows"] += 1
            if row.get("record_kind") == "catalog_header":
                catalog_fields.update(row["catalog_fields"])
            if row.get("buyer_catalog"):
                rows.append(row)
                totals["mapped_rows"] += 1
                totals["burgos_current_candidates"] += burgos(row["buyer_catalog"])
        index = BuyerIndex(rows)
        totals["distinct_platform_ids"] = len(index.by_id)
        totals["ambiguous_platform_ids"] = sum(len(r) > 1 for r in index.by_id.values())
        totals["ambiguous_dir3"] = sum(len(r) > 1 for r in index.by_dir3.values())
        return {"counts": dict(totals), "catalog_fields": dict(catalog_fields),
                "mapping_status": "mapped_current_snapshot_not_2025" if rows else "unverified_snapshot_not_2025"}
    with ZipFile(path) as zf:
        members = sorted((i for i in validate_zip(zf, limits)
                          if not i.is_dir() and i.filename.lower().endswith(".atom")), key=lambda m: m.filename)
        if not members:
            raise ValueError("no Atom members")
        for member in members:
            with zf.open(member) as stream:
                root = read_atom(stream)
                totals["atom_members"] += 1
                known = {f"{{{NS['a']}}}{tag}" for tag in ("entry","id","title","updated","link","author","generator","subtitle","rights","category","icon","logo","contributor")}
                for child in root:
                    if child.tag not in known and isinstance(child.tag, str):
                        other_tags[child.tag] += 1
                events = (el for el in root if el.tag in (f"{{{NS['a']}}}entry", f"{{{NS['at']}}}deleted-entry"))
                for ordinal, entry in enumerate(events, 1):
                    if entry.tag == f"{{{NS['at']}}}deleted-entry":
                        totals["withdrawal_events"] += 1
                        try:
                            parse_tombstone(entry)
                            totals["valid_withdrawal_events"] += 1
                        except ValueError:
                            failures["invalid_withdrawal"] += 1
                        continue
                    totals["source_entries"] += 1
                    try:
                        record = parse_entry(entry)
                    except (ValueError, TypeError) as exc:
                        failures[type(exc).__name__] += 1
                        continue
                    totals["parsed_entries"] += 1
                    geo = loc_evidence(entry, record)
                    folder = first(entry, "ext:ContractFolderStatus")
                    # Count actual structural paths, never dump names or source IDs.
                    for loc in folder.findall(".//cac:RealizedLocation", NS):
                        for child in loc.iterdescendants():
                            if not isinstance(child.tag, str):
                                continue
                            if child.tag == f"{{{NS['cbc']}}}CountrySubentityCode":
                                token = (child.text or "").strip().upper()
                                if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{0,3}", token):
                                    geo_codes[token] += 1
                                geo_paths["nuts_below_" + str(child.getparent().tag)] += 1
                    if buyer_index is not None:
                        match = buyer_index.candidates(record["buyer"], dataset.key)
                        totals["catalog_unique_identity_matches"] += bool(match)
                        geo["buyer_snapshot_candidate"] = bool(match and burgos(match))
                    totals["execution_location_reported"] += geo.pop("execution_location_reported")
                    raw_nuts = any((el.text or "").strip().upper() == "ES412" for loc in folder.findall(".//cac:RealizedLocation", NS)
                                   for el in loc.findall(".//cbc:CountrySubentityCode", NS))
                    totals["raw_execution_nuts_missing_normalized"] += raw_nuts and not geo["execution_nuts"]
                    if not any(geo.values()):
                        continue
                    signals.update(k for k, v in geo.items() if v)
                    totals["burgos_candidate_observations"] += 1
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
    totals["non_entry_children"] = sum(other_tags.values())
    return {"counts": dict(totals), "other_feed_tags": dict(other_tags), "observed_nuts_codes": dict(geo_codes),
            "geo_paths": dict(geo_paths), "geography_signals_observations_overlap": dict(signals),
            "candidate_distinct_source_ids": len(ids), "candidate_distinct_versions": len(versions),
            "quality_per_distinct_candidate_version": dict(selected),
            "warnings": dict(warnings), "parse_failures": dict(failures), "evidence_samples": samples}

def check_queries(path, dataset, sha, size, url, period, limits):
    """Run on a disposable explicitly configured test DB; never use writer DSN."""
    import os
    import psycopg2
    from .storage import migrate, ingest
    from .query import query, shape
    dsn = os.environ.get("PROCUREMENT_TEST_DATABASE_URL")
    if not dsn:
        raise ValueError("disposable test database required")
    conn = psycopg2.connect(dsn, connect_timeout=5)
    try:
        migrate(conn)
        batch = ingest(conn,dataset,period,sha,size,"local:pilot-test-only",url,"official",observations(path,dataset,sha,limits))
        def call(tool, **kw):
            return query(conn,tool,shape(tool,{"dataset":dataset.key,"period":period,**kw}))
        coverage = call("coverage")
        # Page through exact NUTS candidates, never infer award year.
        rows = []
        offset = 0
        while True:
            result = call("search",execution_nuts="ES412",limit=50,offset=offset)
            rows.extend(result["rows"])
            if not result["has_more"]:
                break
            offset = result["next_offset"]
        if not rows:
            raise ValueError("no exact Burgos test observations")
        first_row=rows[0]
        history=call("contract",source_id=first_row["source_id"])
        evidence=call("evidence",source_id=first_row["source_id"],version_sha256=first_row["version_sha256"])
        identifier=next(i for i in first_row["buyer"]["identifiers"] if i.get("scheme") and i.get("value"))
        party_result=call("party",scheme=identifier["scheme"],identifier=identifier["value"],role="buyer")
        if not (coverage["count"] and history["count"] and evidence["count"] and party_result["count"]):
            raise ValueError("missing required query results")
        if not any(r["archive_sha256"]==sha for r in evidence["rows"]):
            raise ValueError("archive evidence mismatch")
        # Real-data analytical smoke: no supplier identities or suspicion metrics in CI logs.
        from .analytics import run as analyse, shape as ashape, fetch as afetch, observations as aobservations
        base={"dataset":dataset.key,"periods":[period],"award_from":"2025-01-01","award_to":"2025-12-31","execution_nuts":"ES412"}
        cq=ashape("concentration",base)
        candidates,_=afetch(conn,cq)
        eligible,_,_=aobservations(candidates,cq)
        if not eligible:
            raise ValueError("no eligible 2025 analytics observations")
        k=eligible[0]["supplier"]
        profile=analyse(conn,"supplier_profile",ashape("supplier_profile",{**base,"supplier_scheme":k[0],"supplier_identifier":k[1]}))
        concentration=analyse(conn,"concentration",cq)
        anomaly=analyse(conn,"anomalies",ashape("anomalies",base))
        comparable=next((x for x in eligible if len(x["cpv"])==1 and x["contract_type"]),None)
        if comparable:
            price=analyse(conn,"price_comparison",ashape("price_comparison",{**base,"cpv":comparable["cpv"][0],"contract_type":comparable["contract_type"]}))
            price_status=price["metric"].get("status","calculated")
        else:
            price_status="no_comparable_scope"
        buyer_id=next((i for r in rows for i in (r["buyer"] or {}).get("identifiers",[]) if i.get("scheme") in ("ID_OC_PLAT","ID_PLATAFORMA") and i.get("value")),None)
        if buyer_id:
            split=analyse(conn,"split_detection",ashape("split_detection",{**base,"buyer_scheme":buyer_id["scheme"],"buyer_identifier":buyer_id["value"],"threshold_eur":"10000"}))
            split_status="executed"
        else:
            split_status="no_exact_buyer_identifier"
        return {"imported_events":batch["rows_seen"],"exact_burgos_versions":len(rows),
                "coverage_batch_present":True,"history_present":True,"evidence_verified":True,"party_present":True,
                "analytics":{"eligible_2025_awards":concentration["eligible_award_observations"],
                  "supplier_profile_executed":profile["eligible_award_observations"]>0,
                  "concentration_executed":True,"anomalies_executed":True,
                  "price_comparison_status":price_status,"split_screen_status":split_status}}
    finally:
        conn.close()

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=DATASETS)
    p.add_argument("--file", type=Path)
    p.add_argument("--period", choices=["2025", *[f"2025-{m:02}" for m in range(1,13)]], default="2025")
    p.add_argument("--deadline", type=int, default=420)
    p.add_argument("--with-buyers", action="store_true")
    p.add_argument("--check-test-db", action="store_true",help="Real-data query integration on disposable test DB only")
    args = p.parse_args(argv)
    dataset = DATASETS[args.dataset]
    period = "snapshot" if dataset.kind == "xlsx" else args.period
    output = {"dataset": dataset.key, "period": period, "source_url": dataset.package(period),
              "coverage": "unknown", "acquisition_mode": "local_unverified" if args.file else "official"}
    try:
        if not 1 <= args.deadline <= 1200:
            raise ValueError("invalid deadline")
        limits = Limits(seconds=args.deadline)
        index = None
        if args.with_buyers and dataset.kind != "xlsx":
            buyer_diag = {}
            output["buyer_catalog_acquisition"] = buyer_diag
            try:
                buyers = DATASETS["placsp_buyers"]
                with stage(buyers, "snapshot", None, Limits(seconds=min(args.deadline,90)), buyer_diag) as (bp,bsha,bsz,_):
                    index = BuyerIndex(row for _,_,row in observations(bp,buyers,bsha,limits))
                    buyer_diag.update(status="inspected",sha256=bsha, distinct_platform_ids=len(index.by_id))
            except Exception as exc:
                buyer_diag.update(status="failed",error_kind=type(exc).__name__)
        output["download"] = {}
        with stage(dataset, period, args.file, limits, output["download"]) as (path, sha, size, _):
            output.update(sha256=sha, archive_bytes=size)
            output.update(summarize(path, dataset, sha, limits, index))
            if args.check_test_db:
                if args.file or dataset.key != "placsp_minor":
                    raise ValueError("test DB check requires official minor package")
                output["query_integration"] = check_queries(path,dataset,sha,size,output["source_url"],period,limits)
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
