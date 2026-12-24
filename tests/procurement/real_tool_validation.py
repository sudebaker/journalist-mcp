"""Live annual validation against frozen official package hashes; aggregate-only output."""
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from procurement import PARSER_VERSION, analytics

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = Path(__file__).with_name("fixtures") / "burgos-2025-minor-sha256.json"
BASE = {"dataset": "placsp_minor", "periods": [f"2025-{m:02d}" for m in range(1, 13)],
        "award_from": "2025-01-01", "award_to": "2025-12-31", "execution_nuts": "ES412"}
THRESHOLD = Decimal("10000")


def emit(obj):
    print(json.dumps(obj, sort_keys=True), flush=True)


def call(tool, args):
    started = time.monotonic()
    proc = subprocess.run([sys.executable, "main.py"], cwd=ROOT / "tools" / ("procurement_" + tool),
                          input=json.dumps({"request_id": "annual-validation", "arguments": args}),
                          capture_output=True, text=True, timeout=30, check=True)
    data = json.loads(proc.stdout)
    if not data.get("success") or data.get("request_id") != "annual-validation":
        # Do not publish arbitrary tool output or party identifiers.
        raise RuntimeError("tool unsuccessful")
    return data["structured_content"], round(time.monotonic() - started, 3)


def verify_manifest(conn, manifest):
    with conn, conn.cursor() as cur:
        cur.execute("""SELECT period,archive_sha256 FROM procurement.batch
          WHERE dataset_id=%s AND parser_version=%s AND status='processed' AND acquisition_mode='official'
          AND period=ANY(%s)""", (BASE["dataset"], PARSER_VERSION, BASE["periods"]))
        actual = set(cur.fetchall())
        cur.execute("""SELECT has_table_privilege(current_user,'procurement.record_version','INSERT'),
         has_table_privilege(current_user,'procurement.record_version','UPDATE'),
         has_table_privilege(current_user,'procurement.record_version','DELETE'),
         has_schema_privilege(current_user,'procurement','CREATE')""")
        if any(cur.fetchone()):
            raise RuntimeError("reader has write access")
    if actual != set(manifest.items()):
        raise RuntimeError("annual archive digests differ or periods missing")


def scope_selection(rows, awards):
    suppliers = defaultdict(set)
    price_groups = defaultdict(set)
    buyers = defaultdict(set)
    payloads = {sid: rec for sid, _, _, rec in rows}
    for a in awards:
        sid = a["source_id"]
        suppliers[a["supplier"]].add(sid)
        cpv = a["cpv"]
        comparable = len(cpv) == 1 and re.fullmatch(r"[0-9]{8}(?:-[0-9])?", cpv[0]) and a["contract_type"]
        if comparable:
            price_groups[(cpv[0], a["contract_type"])].add(sid)
            if a["single_result"] and a["lot_id"] is None and 0 < a["amount"] < THRESHOLD:
                for ident in (payloads[sid].get("buyer") or {}).get("identifiers", []):
                    if ident.get("scheme") in ("ID_OC_PLAT", "ID_PLATAFORMA") and ident.get("value"):
                        buyers[(ident["scheme"], ident["value"])].add(sid)
    def largest(groups, minimum=1):
        choices = [(len(ids), key) for key, ids in groups.items() if len(ids) >= minimum]
        return sorted(choices, key=lambda x: (-x[0], x[1]))[0][1] if choices else None
    return largest(suppliers), largest(price_groups, 5), largest(buyers)


def verified(refs, manifest):
    # At most two samples per tool; references never leave the runner.
    checked = 0
    for ref in refs[:2]:
        proof, _ = call("evidence", {"dataset": BASE["dataset"], "source_id": ref["source_id"],
                                     "version_sha256": ref["version_sha256"], "limit": 5})
        if not any(r["acquisition_mode"] == "official" and manifest.get(r["period"]) == r["archive_sha256"]
                   and r["member"] and r["ordinal"] > 0 for r in proof["rows"]):
            raise RuntimeError("unverified evidence")
        checked += 1
    return checked


def verify_annual_coverage(manifest):
    # The fixture contains monthly archives only; a single year query must expose
    # all of them even with a deliberately tiny page of batch details.
    result,_=call("coverage",{"dataset":BASE["dataset"],"periods":["2025"],"limit":1})
    summary=result["coverage_summary"]
    if result["coverage_status"]!="unknown" or summary["recommended_analysis_periods"]!=BASE["periods"]:
        raise RuntimeError("annual coverage scope mismatch")
    expected=sorted(manifest)
    if summary["official_processed_periods"]!=expected:
        raise RuntimeError("annual coverage available periods mismatch")
    if summary["recommended_missing_periods"]!=sorted(set(BASE["periods"])-set(expected)):
        raise RuntimeError("annual coverage missing periods mismatch")
    if manifest and (summary["archive_import_status"]!="all_requested_packages_processed" or not result["has_more"]):
        raise RuntimeError("annual coverage inconsistent with paginated batch details")
    if not manifest and summary["archive_import_status"]!="none":
        raise RuntimeError("annual coverage empty preflight mismatch")


def verify_reference(tool, args, result, manifest):
    reference = result["analysis_reference"]
    scope = analytics.applied_filters(analytics.shape(tool, args))
    if result["applied_filters"] != scope:
        raise RuntimeError("analytical scope mismatch")
    if reference["replay"] != {"tool": "procurement_" + tool,
                               "arguments": {k: v for k, v in scope.items() if v is not None}}:
        raise RuntimeError("reference replay mismatch")
    packages = {(p["period"], p["archive_sha256"]) for p in reference["official_archives"]}
    if packages != set(manifest.items()):
        raise RuntimeError("reference archive manifest mismatch")
    if reference["result_sha256"] != analytics.canonical_sha256(
            {k: v for k, v in result.items() if k != "analysis_reference"}):
        raise RuntimeError("reference result hash mismatch")
    if reference["reference_id"] != "sha256:" + analytics.canonical_sha256(
            {k: v for k, v in reference.items() if k != "reference_id"}):
        raise RuntimeError("reference identifier mismatch")
    if reference["schema_version"]!="procurement-analysis-reference-v2":
        raise RuntimeError("unexpected analysis reference version")
    if result["analysis_available"]!=bool(manifest):
        raise RuntimeError("analysis availability mismatch")
    if reference["eligible_observations_count"] != result["eligible_award_observations"]:
        raise RuntimeError("reference observation count mismatch")
    if not manifest:
        if result["analysis_status"]!="no_imported_period" or result["archive_import_status"]!="none":
            raise RuntimeError("unavailable status mismatch")
        if any(result[k] is not None for k in ("metric","latest_source_ids","eligible_award_observations",
                                              "distinct_eligible_source_ids","exclusions")):
            raise RuntimeError("unavailable analysis returned a metric or count")
        if any(reference[k] is not None for k in ("candidate_versions_count","eligible_observations_count",
                                                 "candidate_versions_sha256","eligible_observations_sha256")):
            raise RuntimeError("unavailable analysis returned population evidence")
        if result["next_step"]!={"tool":"procurement_coverage","arguments":{"dataset":scope["dataset"],"periods":scope["periods"]}}:
            raise RuntimeError("unavailable recovery guidance mismatch")
    elif not all(re.fullmatch(r"[a-f0-9]{64}", reference[k])
                 for k in ("candidate_versions_sha256", "eligible_observations_sha256")):
        raise RuntimeError("invalid population hash")


def compact(tool, result, duration, manifest):
    if result["imported_periods"] != BASE["periods"] or result["missing_periods"]:
        raise RuntimeError("missing annual coverage")
    metric = result["metric"]
    refs = []
    if tool == "supplier_profile":
        data = {"net_eur": metric["net_eur"]}
        refs = metric["observations"]
    elif tool == "concentration":
        data = {k: metric[k] for k in ("eligible_net_eur", "supplier_identifier_groups", "hhi_0_10000")}
        # Show cumulative shares, not supplier identities or individual contract amounts.
        top = metric["top_suppliers"]
        data["top_1_share_pct"] = top[0]["share_pct"] if top else None
        data["top_5_share_pct_rounded"] = str(sum((Decimal(x["share_pct"]) for x in top[:5]
                                                  if x["share_pct"] is not None), Decimal(0)))
        refs = [r for s in top[:2] for r in s["evidence_sample"][:1]]
    elif tool == "split_detection":
        data = {k: metric[k] for k in ("threshold_eur", "window_days", "candidate_windows", "windows_may_overlap")}
        refs = [r for s in metric["signals"][:1] for r in s["evidence_sample"]]
    elif tool == "price_comparison":
        data = {k: metric.get(k) for k in ("status", "min_eur", "q1_eur", "median_eur", "q3_eur", "max_eur")}
        refs = metric.get("evidence_sample", [])
    elif tool == "anomalies":
        data = metric["indicators"]
        refs = metric["single_offer_sample"][:1] + metric["above_reported_budget_sample"][:1]
    else:
        raise ValueError("unknown tool")
    return {"tool": tool, "status": "executed", "elapsed_seconds": duration,
            "eligible_award_observations": result["eligible_award_observations"],
            "distinct_eligible_source_ids": result["distinct_eligible_source_ids"],
            "analysis_status": result["analysis_status"], "exclusions": result["exclusions"],
            "metrics": data, "evidence_samples_verified": verified(refs, manifest)}


def main():
    import psycopg2
    preflight = sys.argv[1:] == ["--preflight"]
    if sys.argv[1:] and not preflight:
        raise ValueError("invalid arguments")
    manifest = {} if preflight else json.loads(MANIFEST.read_text())
    # closing does not start a transaction: verify_manifest and analytics.fetch
    # each manage their own non-nested transaction on this connection.
    with closing(psycopg2.connect(os.environ["PROCUREMENT_READ_DATABASE_URL"], connect_timeout=5)) as conn:
        verify_manifest(conn, manifest)
        rows, periods = analytics.fetch(conn, analytics.shape("concentration", BASE))
        awards, _, _ = analytics.observations(rows, analytics.shape("concentration", BASE))
        if not preflight and (periods != BASE["periods"] or not awards):
            raise RuntimeError("empty annual scope")
        supplier, price, buyer = scope_selection(rows, awards)
    verify_annual_coverage(manifest)
    if preflight:
        if periods or rows or awards:
            raise RuntimeError("preflight requires empty disposable DB")
        scopes = {
            "concentration": {}, "anomalies": {},
            "supplier_profile": {"supplier_scheme": "NIF", "supplier_identifier": "TEST-FIXTURE"},
            "price_comparison": {"cpv": "12345678", "contract_type": "2"},
            "split_detection": {"buyer_scheme": "ID_PLATAFORMA", "buyer_identifier": "TEST-FIXTURE",
                                "threshold_eur": str(THRESHOLD), "window_days": 30},
        }
        for tool, scope in scopes.items():
            result, _ = call(tool, {**BASE, **scope})
            verify_reference(tool, {**BASE, **scope}, result, manifest)
            if result["analysis_status"] != "no_imported_period":
                raise RuntimeError("unexpected preflight status")
        emit({"event": "preflight_passed", "tools_executed": len(scopes), "dedicated_read_only_role": True})
        return 0
    # Reproduce the actual pilot failure: annual package absent, monthly packages present.
    # An empty annual scope must not emit zero-valued analytics or silently widen the query.
    annual_args={**BASE,"periods":["2025"]}
    unavailable,_=call("concentration",annual_args)
    verify_reference("concentration",annual_args,unavailable,{})
    emit({"event":"unimported_annual_package_verified","analysis_available":False})
    emit({"event": "validated_input", "periods": periods, "eligible_award_observations": len(awards),
          "same_archive_hashes": True, "dedicated_read_only_role": True,"annual_coverage_verified":True})
    specs = [("concentration", {}, True), ("anomalies", {}, True),
             ("supplier_profile", {"supplier_scheme": supplier[0], "supplier_identifier": supplier[1]} if supplier else {}, bool(supplier)),
             ("price_comparison", {"cpv": price[0], "contract_type": price[1]} if price else {}, bool(price)),
             ("split_detection", {"buyer_scheme": buyer[0], "buyer_identifier": buyer[1],
                                  "threshold_eur": str(THRESHOLD), "window_days": 30} if buyer else {}, bool(buyer))]
    failures = 0
    for tool, scope, available in specs:
        if not available:
            emit({"tool": tool, "status": "no_eligible_scope"})
            failures += 1
            continue
        try:
            result, duration = call(tool, {**BASE, **scope})
            verify_reference(tool, {**BASE, **scope}, result, manifest)
            report = compact(tool, result, duration, manifest)
            report["structured_reference_verified"] = True
            if tool == "price_comparison":
                report["comparison_scope"] = scope
            if tool == "supplier_profile":
                report["selection"] = "supplier identifier with most distinct eligible source IDs"
            if tool == "split_detection":
                report["selection"] = "buyer platform identifier with most eligible single non-lot awards below chosen threshold"
            emit(report)
        except Exception as exc:
            failures += 1
            emit({"tool": tool, "status": "failed", "error_kind": type(exc).__name__})
    emit({"event": "final", "tools_executed": 5-failures, "tools_failed_or_unavailable": failures})
    return 1 if failures else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        emit({"event": "failed", "error_kind": type(exc).__name__, "sqlstate": getattr(exc, "pgcode", None)})
        sys.exit(1)
