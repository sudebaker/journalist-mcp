"""Operator CLI; deliberately not registered in tools/list."""
import argparse
import json
from pathlib import Path
import sys
from .archive import Limits, archive_local, observations, stage
from .catalog import DATASETS
from .storage import archive_rustfs, connect, ingest, migrate, record_failure

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "inspect", "ingest"):
        sub = subs.add_parser(command)
        sub.add_argument("dataset", choices=DATASETS)
        sub.add_argument("period", help="YYYY, YYYY-MM or snapshot for buyers")
        if command != "plan":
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
    try:
        if args.command == "init-db":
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
                    raise ValueError("archive/deadline limits out of range")
                limits = Limits(archive=args.max_archive_mib * 1024**2, seconds=args.deadline)
                mode = "local_unverified" if args.file is not None else "official"
                with stage(dataset, args.period, args.file, limits) as (path, sha, size, url):
                    records = observations(path, dataset, sha, limits)
                    if args.command == "inspect":
                        seen = warned = 0
                        for _, _, record in records:
                            seen += 1
                            warned += bool(record["warnings"])
                        result = {"status": "inspected", "rows_seen": seen, "rows_warned": warned}
                    else:
                        conn = connect()
                        try:
                            locator = (archive_local(path, sha, size, args.archive_dir)
                                       if args.archive_dir else archive_rustfs(path, sha, size, args.bucket))
                            try:
                                result = ingest(conn, dataset, args.period, sha, size, locator, url, mode, records)
                            except Exception as exc:
                                record_failure(conn, dataset, args.period, sha, size, locator, url, mode, type(exc).__name__)
                                raise
                        finally:
                            conn.close()
                    result.update(dataset=dataset.key, period=args.period, sha256=sha, archive_bytes=size,
                                  acquisition_mode=mode, coverage_status="unknown",
                                  coverage_note="Package processing does not prove completeness of published contracts")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        # Never echo database credentials, paths, or raw source content.
        print(json.dumps({"status": "failed", "error_kind": type(exc).__name__,
                          "coverage_status": "unavailable"}), file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
