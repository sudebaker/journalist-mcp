"""Operator-only monthly backfill and annual aggregate report, no MCP/network startup."""
import argparse
from collections import defaultdict
from decimal import localcontext
import json
from pathlib import Path
import sys

from . import analytics
from .archive import Limits, acquisition_error, archive_local, observations, stage
from .catalog import DATASETS
from .storage import connect, ingest, record_failure


def periods_for(dataset, year, months=None):
    if dataset.kind != "atom_zip":
        raise ValueError("backfill requires a contract dataset")
    periods = [f"{year:04d}-{m:02d}" for m in sorted(set(months or range(1, 13)))]
    for period in periods:
        dataset.package(period)
    return periods


def import_month(conn, dataset, period, archive_dir, limits):
    report = {"dataset": dataset.key, "period": period, "download": {}}
    phase = "acquisition"
    try:
        with stage(dataset, period, None, limits, report["download"]) as (path, sha, size, url):
            report.update(sha256=sha, archive_bytes=size)
            phase = "archive_storage"
            locator = archive_local(path, sha, size, archive_dir)
            try:
                phase = "parse_and_ingest"
                batch = ingest(conn, dataset, period, sha, size, locator, url, "official",
                               observations(path, dataset, sha, limits))
            except Exception as exc:
                record_failure(conn, dataset, period, sha, size, locator, url, "official", type(exc).__name__)
                raise
            report.update(batch)
    except Exception as exc:
        report.update(status="failed", phase=phase, error_kind=type(exc).__name__)
        if phase == "acquisition":
            report.update(acquisition_error(exc))
        if isinstance(getattr(exc, "code", None), int):
            report["http_status"] = exc.code
    return report


def yearly_summary(conn, dataset, year, nuts):
    # All months in one query/database: never add separate monthly latest-version totals.
    periods = periods_for(dataset, year)
    base = dict(dataset=dataset.key, periods=periods, award_from=f"{year}-01-01",
                award_to=f"{year}-12-31", execution_nuts=nuts)
    q = analytics.shape("concentration", base)
    rows, imported = analytics.fetch(conn, q)
    awards, exclusions, latest = analytics.observations(rows, q)
    groups = defaultdict(list)
    for a in awards:
        if len(a["cpv"]) == 1 and a["contract_type"]:
            groups[(a["cpv"][0], a["contract_type"])].append(a)
    comparable = [g for g in groups.values() if len({a["source_id"] for a in g}) >= 5]
    with localcontext() as ctx:
        ctx.prec = 160
        concentration = analytics.calculate("concentration", awards, q)
        anomalies = analytics.calculate("anomalies", awards, q)
    return {
        "dataset": dataset.key, "year": year, "execution_nuts": nuts,
        "requested_periods": periods, "imported_periods": imported,
        "missing_periods": sorted(set(periods) - set(imported)),
        "coverage_status": "unknown", "latest_candidate_ids": latest,
        "eligible_award_observations": len(awards),
        "distinct_eligible_source_ids": len({a["source_id"] for a in awards}),
        "exclusions": exclusions,
        # No identities, individual award amounts, evidence samples or suspected parties in CI.
        "eligible_net_eur": concentration["eligible_net_eur"],
        "supplier_identifier_groups": concentration["supplier_identifier_groups"],
        "hhi_0_10000": concentration["hhi_0_10000"],
        "anomaly_indicator_counts": anomalies["indicators"],
        "comparable_cpv_type_groups": len(comparable),
        "largest_comparable_group_distinct_sources": max(
            (len({a["source_id"] for a in g}) for g in comparable), default=0),
        "note": analytics.NOTE,
    }


def emit(event):
    print(json.dumps(event, sort_keys=True, ensure_ascii=False), flush=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=[k for k, v in DATASETS.items() if v.kind == "atom_zip"])
    p.add_argument("year", type=int)
    p.add_argument("--month", type=int, choices=range(1, 13), action="append",
                   help="retry selected months; annual report still covers all 12")
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--deadline", type=int, default=900, help="per-package acquisition seconds")
    p.add_argument("--execution-nuts", default="ES412")
    args = p.parse_args(argv)
    conn = None
    try:
        dataset = DATASETS[args.dataset]
        # Validate all inputs before downloads or writes.
        periods_for(dataset, args.year)
        periods = periods_for(dataset, args.year, args.month)
        analytics.shape("concentration", dict(dataset=dataset.key, periods=periods,
            award_from=f"{args.year}-01-01", award_to=f"{args.year}-12-31",
            execution_nuts=args.execution_nuts))
        if not 1 <= args.deadline <= 3600:
            raise ValueError("invalid deadline")
        conn = connect()
        failures = []
        for period in periods:
            emit({"event": "month_started", "dataset": dataset.key, "period": period})
            result = import_month(conn, dataset, period, args.archive_dir, Limits(seconds=args.deadline))
            emit({"event": "month_result", **result})
            if result["status"] not in ("processed", "already_processed"):
                failures.append(period)
        summary = yearly_summary(conn, dataset, args.year, args.execution_nuts)
        missing_requested = sorted(set(periods) & set(summary["missing_periods"]))
        requested_complete = not failures and not missing_requested
        annual_complete = not failures and not summary["missing_periods"]
        emit({"event": "annual_report", **summary, "failed_attempt_periods": failures,
              "attempted_periods": periods, "missing_attempted_periods": missing_requested,
              "attempted_status": "complete" if requested_complete else "partial",
              "status": "all_requested_months_imported" if annual_complete else "partial"})
        # A successful explicitly selected month is not a failure just because
        # other months were not requested. Full-year runs still require all 12.
        return 0 if requested_complete else 1
    except Exception as exc:
        emit({"event": "failed", "error_kind": type(exc).__name__})
        return 1
    finally:
        if conn:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
