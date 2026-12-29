"""Explicit, transactional DB import and optional restricted RustFS archive."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from . import PARSER_VERSION
from .refresh import check_package_continuity, lock_key, package_lock, previous_row, save_check
from .archive import AcquisitionError

def connect():
    import psycopg2
    dsn = os.environ.get("PROCUREMENT_DATABASE_URL")
    if not dsn:
        raise ValueError("PROCUREMENT_DATABASE_URL required; use a dedicated writer role")
    return psycopg2.connect(dsn, connect_timeout=10)

def migrate(conn):
    with conn:
        with conn.cursor() as cur:
            cur.execute(Path(__file__).with_name("schema.sql").read_text())

def archive_rustfs(path, sha, size, bucket):
    from minio import Minio
    from minio.error import S3Error
    endpoint = os.environ["PROCUREMENT_RUSTFS_ENDPOINT"]
    parsed = urlsplit(endpoint if "://" in endpoint else "https://" + endpoint)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.path not in ("", "/") or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("invalid RustFS endpoint")
    # Explicit HTTP permitted for isolated development deployments only.
    client = Minio(parsed.netloc, access_key=os.environ["PROCUREMENT_RUSTFS_ACCESS_KEY_ID"],
                   secret_key=os.environ["PROCUREMENT_RUSTFS_SECRET_ACCESS_KEY"],
                   secure=parsed.scheme == "https")
    key = f"sha256/{sha}"
    try:
        info = client.stat_object(bucket, key)
    except S3Error as exc:
        if exc.code not in ("NoSuchKey", "NotFound"):
            raise
        client.fput_object(bucket, key, str(path), metadata={"sha256": sha})
        info = client.stat_object(bucket, key)
    metadata = {k.lower(): v for k, v in (info.metadata or {}).items()}
    if info.size != size or metadata.get("x-amz-meta-sha256") != sha:
        raise ValueError("archived object metadata mismatch")
    return f"s3://{bucket}/{key}"

def protected_annual(dataset, period, mode):
    return (mode == "official" and len(period) == 4
            and dataset.key in ("placsp_profiles", "placsp_minor"))


def check_annual_history(cur, dataset, period, sha, *, allow_existing=True):
    cur.execute("""SELECT archive_sha256, parser_version FROM procurement.batch
                   WHERE dataset_id=%s AND period=%s
                     AND acquisition_mode='official' AND status='processed'""",
                (dataset.key, period))
    accepted = set(cur.fetchall())
    if any(digest != sha for digest, _ in accepted):
        # Older installations may already have conflicting batches. Reusing an
        # exact processed batch is a no-op, never an election of a new edition.
        if allow_existing and protected_annual(dataset, period, "official") and (sha, PARSER_VERSION) in accepted:
            return
        raise AcquisitionError("ANNUAL_CONFLICT", "conflicting annual history")


@contextmanager
def annual_admission(conn, dataset, period, sha, review=None):
    """Reject conflicts before storing bytes. Hold the lock through ingestion."""
    with package_lock(conn, dataset, period):
        with conn, conn.cursor() as cur:
            if review is None:
                check_annual_history(cur, dataset, period, sha)
            else:
                review.check(cur, dataset, period, sha)
        yield


def ingest(conn, dataset, period, sha, size, locator, url, mode, records, *, validation=None, review=None,
           annual_receipt=None):
    """Atomic per package. A failed parse rolls back records AND coverage success."""
    with conn:
        with conn.cursor() as cur:
            monthly = (mode == "official" and len(period) == 7
                       and dataset.key in ("placsp_profiles", "placsp_minor"))
            baseline = None
            annual = protected_annual(dataset, period, mode)
            parent_id = None
            if review is not None and (not annual or validation is not None or
                                       url != dataset.package(period) or annual_receipt != review.receipt):
                raise AcquisitionError("INVALID_REVIEW", "annual operator admission required")
            if monthly or annual:
                # The transaction also protects callers outside either CLI.
                cur.execute("SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0))",
                            (lock_key(dataset, period),))
                if not cur.fetchone()[0]:
                    raise AcquisitionError("PACKAGE_BUSY", "package refresh already running")
                if review is not None:
                    parent_id = review.check(cur, dataset, period, sha)
                elif annual:
                    check_annual_history(cur, dataset, period, sha, allow_existing=validation is None)
                else:
                    baseline = previous_row(cur, dataset, period)
            cur.execute("""INSERT INTO procurement.dataset VALUES (%s,%s,%s,%s)
                        ON CONFLICT(dataset_id) DO NOTHING""",
                        (dataset.key, dataset.kind, dataset.documentation, dataset.earliest))
            cur.execute("""INSERT INTO procurement.batch
                (dataset_id,period,source_url,archive_sha256,archive_size,archive_locator,parser_version,acquisition_mode,status)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'processing')
                ON CONFLICT(dataset_id,period,archive_sha256,parser_version,acquisition_mode) DO NOTHING""",
                (dataset.key, period, url, sha, size, locator, PARSER_VERSION, mode))
            cur.execute("""SELECT batch_id,status,rows_seen,rows_warned FROM procurement.batch
              WHERE dataset_id=%s AND period=%s AND archive_sha256=%s AND parser_version=%s AND acquisition_mode=%s FOR UPDATE""",
                        (dataset.key, period, sha, PARSER_VERSION, mode))
            batch_id, status, seen, warned = cur.fetchone()
            if status != "processed":
                seen = warned = 0
                for member, position, record in records:
                    cur.execute("""INSERT INTO procurement.record_version
                        (dataset_id,source_id,content_sha256,parser_version,source_updated_at,folder_id,status_code,payload)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
                        (dataset.key, record["source_id"], record["version_sha256"], PARSER_VERSION,
                         record.get("updated"), record.get("folder_id"), record.get("status"), json.dumps(record, ensure_ascii=False)))
                    cur.execute("""INSERT INTO procurement.occurrence VALUES (%s,%s,%s,%s,%s,%s,%s)
                                ON CONFLICT DO NOTHING""",
                                (batch_id, member, position, dataset.key, record["source_id"], record["version_sha256"], PARSER_VERSION))
                    seen += 1
                    warned += bool(record["warnings"])
            # This also runs for a previously processed ZIP returned by the
            # publisher. A cached parse is not permission to roll back.
            if monthly and validation is not None and not seen:
                raise AcquisitionError("PACKAGE_INCOMPLETE", "empty monthly package")
            if baseline and baseline.sha != sha:
                check_package_continuity(cur, baseline.batch_id, batch_id)
            if parent_id is not None:
                check_package_continuity(cur, parent_id, batch_id)
                cur.execute("""UPDATE procurement.batch SET supersedes_batch_id=%s,
                               review_sha256=%s,evidence_sha256=%s,
                               accepted_at=clock_timestamp() WHERE batch_id=%s""",
                            (parent_id, review.decision, review.evidence, batch_id))
            if validation is not None:
                if mode != "official" or url != dataset.package(period):
                    raise ValueError("validation requires the official source")
                save_check(cur, dataset, period, validation["outcome"], batch_id, validation.get("etag"))
            if status == "processed":
                return {"batch_id": batch_id, "status": "already_processed", "rows_seen": seen, "rows_warned": warned}
            cur.execute("""UPDATE procurement.batch SET status='processed',error_kind=NULL,rows_seen=%s,rows_warned=%s,
                        receipt_sha256=%s WHERE batch_id=%s""", (seen, warned, annual_receipt, batch_id))
            return {"batch_id": batch_id, "status": "processed", "rows_seen": seen, "rows_warned": warned}

def record_failure(conn, dataset, period, sha, size, locator, url, mode, kind):
    with conn:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO procurement.dataset VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                        (dataset.key, dataset.kind, dataset.documentation, dataset.earliest))
            cur.execute("""INSERT INTO procurement.batch
                (dataset_id,period,source_url,archive_sha256,archive_size,archive_locator,parser_version,acquisition_mode,status,error_kind)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'failed',%s)
                ON CONFLICT(dataset_id,period,archive_sha256,parser_version,acquisition_mode)
                DO UPDATE SET status='failed',error_kind=EXCLUDED.error_kind
                WHERE procurement.batch.status <> 'processed'""",
                (dataset.key, period, url, sha, size, locator, PARSER_VERSION, mode, kind))
