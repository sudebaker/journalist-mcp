"""Operator CLI; deliberately not registered in tools/list."""
import argparse
from contextlib import ExitStack, closing
import json
from pathlib import Path
import sys
from .archive import AcquisitionError, Limits, acquisition_error, archive_local, observations, stage
from .catalog import DATASETS
from .storage import (annual_admission, archive_rustfs, connect, ingest, migrate,
                      protected_annual, record_failure)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "inspect", "ingest"):
        sub = subs.add_parser(command)
        sub.add_argument("dataset", choices=DATASETS)
        sub.add_argument("period", help="YYYY, YYYY-MM or snapshot for buyers")
        if command == "plan":
            sub.add_argument("--through", help="inclusive final YYYY-MM for read-only inventory (1-24 months)")
            sub.add_argument("--also", choices=DATASETS, action="append", default=[])
            sub.add_argument("--archive-dir", type=Path)
            sub.add_argument("--catalogue", action="store_true", help="read only official HTML listings")
            sub.add_argument("--human", action="store_true")
        else:
            src = sub.add_mutually_exclusive_group(required=True)
            src.add_argument("--file", type=Path, help="Local package (unverified origin)")
            src.add_argument("--download", action="store_true", help="Explicit official package download")
            sub.add_argument("--max-archive-mib", type=int, default=2048)
            sub.add_argument("--deadline", type=int, default=300)
        if command == "ingest":
            dest = sub.add_mutually_exclusive_group(required=True)
            dest.add_argument("--archive-dir", type=Path)
            dest.add_argument("--bucket", help="Existing dedicated RustFS bucket; no auto-create")
    subs.add_parser("init-db", help="Apply idempotent procurement schema explicitly")
    args = parser.parse_args(argv)
    diagnostics = {}
    phase = "configuration"
    try:
        if args.command == "plan" and (args.through or args.also or args.archive_dir or args.catalogue or args.human):
            from .inventory import inventory, human
            if not args.through or not args.archive_dir:
                parser.error("inventory requires --through and --archive-dir")
            phase = "inventory"
            result = inventory([args.dataset, *args.also], args.period, args.through,
                               args.archive_dir, args.catalogue)
            if args.human:
                print(human(result))
                return 0
        elif args.command == "init-db":
            phase = "database"
            conn = connect()
            try:
                migrate(conn)
            finally:
                conn.close()
            result = {"status": "schema_initialized"}
        else:
            dataset = DATASETS[args.dataset]
            url = dataset.package(args.period)
            if args.command == "plan":
                result = {"dataset": dataset.key, "period": args.period, "url": url,
                          "documentation": dataset.documentation, "kind": dataset.kind, "status": "planned_only"}
            else:
                if not 1 <= args.max_archive_mib <= 8192 or not 1 <= args.deadline <= 3600:
                    raise AcquisitionError("INVALID_LIMITS", "archive limit must be 1–8192 MiB and deadline 1–3600 seconds")
                limits = Limits(archive=args.max_archive_mib * 1024**2, seconds=args.deadline)
                mode = "local_unverified" if args.file is not None else "official"
                phase = "acquisition"
                with stage(dataset, args.period, args.file, limits, diagnostics) as (path, sha, size, url):
                    phase = "archive_validation"
                    records = observations(path, dataset, sha, limits)
                    if args.command == "inspect":
                        seen = warned = 0
                        for _, _, record in records:
                            seen += 1
                            warned += bool(record["warnings"])
                        result = {"status": "inspected", "rows_seen": seen, "rows_warned": warned}
                    else:
                        phase = "database"
                        with closing(connect()) as conn, ExitStack() as locks:
                            if protected_annual(dataset, args.period, mode):
                                phase = "annual_admission"
                                locks.enter_context(annual_admission(conn, dataset, args.period, sha))
                            phase = "archive_storage"
                            locator = (archive_local(path, sha, size, args.archive_dir)
                                       if args.archive_dir else archive_rustfs(path, sha, size, args.bucket))
                            try:
                                phase = "parse_and_ingest"
                                result = ingest(conn, dataset, args.period, sha, size, locator, url, mode, records)
                            except Exception as exc:
                                record_failure(conn, dataset, args.period, sha, size, locator, url, mode, type(exc).__name__)
                                raise
                    result.update(dataset=dataset.key, period=args.period, sha256=sha, archive_bytes=size,
                                  acquisition_mode=mode, coverage_status="unknown",
                                  coverage_note="Package processing does not prove completeness of published contracts")
                    if diagnostics:
                        result["download"] = diagnostics
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Never echo database credentials, paths, or raw source content.
        failure = {"status": "failed", "phase": phase, "error_kind": type(exc).__name__,
                   "coverage_status": "unavailable"}
        if hasattr(args, "dataset"):
            failure.update(dataset=args.dataset, period=args.period)
        if phase == "acquisition" or isinstance(exc, AcquisitionError):
            failure.update(acquisition_error(exc))
        if diagnostics:
            failure["download"] = diagnostics
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
