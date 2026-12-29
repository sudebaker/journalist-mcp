"""Operator-only monthly backfill and annual aggregate report, no MCP/network startup."""
import argparse
from collections import defaultdict
from datetime import date
from decimal import localcontext
import json
from pathlib import Path
import sys

from . import analytics
from .refresh import package_lock, previous, save_check
from .archive import AcquisitionError, Limits, acquisition_error, archive_local, observations, stage
from .catalog import DATASETS
from .storage import connect, ingest, record_failure


def periods_for(dataset, year, months=None):
    if dataset.kind != "atom_zip":
        raise ValueError("backfill requires a contract dataset")
    today = date.today()
    end = today.month if year == today.year else 12
    periods = [f"{year:04d}-{m:02d}" for m in sorted(set(months or range(1, end + 1)))]
    for period in periods:
        dataset.package(period)
    return periods


def _update(conn, dataset, period, directory, limits, mode, report):
    old = previous(conn, dataset, period)
    cached = None
    if old:
        report.update(previous_sha256=old.sha,
                      previous_checked_at=old.checked_at.isoformat() if old.checked_at else None)
        path = directory / old.sha
        if not path.is_symlink() and path.is_file() and path.stat().st_size == old.size <= limits.archive:
            cached = path
    replay = mode == "replay"
    if replay and not cached:
        raise AcquisitionError("NO_OFFICIAL_ARCHIVE", "no usable archived official batch")
    validation = None if replay else {"etag": old.etag if cached else None}
    with stage(dataset, period, cached if replay else None, limits, report["download"],
               validation=validation, cached=cached) as (path, sha, size, url):
        outcome = "local_replay" if replay else validation["outcome"]
        if outcome != "downloaded" and (sha, size) != (old.sha, old.size):
            raise AcquisitionError("ARCHIVE_INTEGRITY", "archived package digest mismatch")
        report.update(sha256=sha, archive_bytes=size, phase="archive_storage")
        # A local replay/304 has already verified a private staged copy.
        locator = (archive_local(path, sha, size, directory) if outcome == "downloaded"
                   else f"local:sha256:{sha}")
        report["phase"] = "parse_and_ingest"
        try:
            batch = ingest(conn, dataset, period, sha, size, locator, url, "official",
                           observations(path, dataset, sha, limits), validation=validation)
        except Exception as exc:
            kind = exc.code if isinstance(exc, AcquisitionError) else type(exc).__name__
            record_failure(conn, dataset, period, sha, size, locator, url, "official", kind)
            raise
        report.update(batch, outcome=outcome, freshness="not_checked" if replay else "verified",
                      content_changed=None if replay or not old else sha != old.sha)
        report.pop("phase")


def import_month(conn, dataset, period, archive_dir, limits, mode="refresh"):
    report = dict(dataset=dataset.key, period=period, download={}, mode=mode,
                  freshness="unknown", phase="acquisition")
    try:
        if mode not in ("refresh", "replay"):
            raise ValueError("invalid mode")
        with package_lock(conn, dataset, period):
            try:
                _update(conn, dataset, period, archive_dir, limits, mode, report)
            except Exception:
                if mode == "refresh":
                    with conn, conn.cursor() as cur:
                        save_check(cur, dataset, period, "failed")
                raise
    except Exception as exc:
        report.update(status="failed", freshness="unknown", error_kind=type(exc).__name__)
        if report.get("phase") == "acquisition" or isinstance(exc, AcquisitionError):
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
        "award_from": base["award_from"], "award_to": base["award_to"],
        "publication_year_in_progress": year == date.today().year,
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
                   help="retry selected months; report covers publication months through the current month")
    p.add_argument("--archive-dir", type=Path, required=True)
    p.add_argument("--mode", choices=("refresh", "replay"), default="refresh",
                   help="check origin (default) or reuse official archives offline")
    p.add_argument("--deadline", type=int, default=900, help="per-package acquisition seconds")
    p.add_argument("--execution-nuts", default="ES412")
    args = p.parse_args(argv)
    conn = None
    try:
        dataset = DATASETS[args.dataset]
        # Validate all inputs before downloads or writes.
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
            result = import_month(conn, dataset, period, args.archive_dir, Limits(seconds=args.deadline), args.mode)
            emit({"event": "month_result", **result})
            if result["status"] not in ("processed", "already_processed"):
                failures.append(period)
        summary = yearly_summary(conn, dataset, args.year, args.execution_nuts)
        missing_requested = sorted(set(periods) & set(summary["missing_periods"]))
        requested_complete = not failures and not missing_requested
        annual_complete = not summary.get("publication_year_in_progress") and not failures and not summary["missing_periods"]
        emit({"event": "annual_report", "mode": args.mode, **summary, "failed_attempt_periods": failures,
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
