"""Coordinate operator refreshes without holding transactions across HTTP."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import re

from .archive import AcquisitionError


@dataclass(frozen=True)
class Previous:
    sha: str
    size: int
    etag: str | None
    checked_at: datetime | None


@contextmanager
def package_lock(conn, dataset, period):
    # Session lock spans the retrieval and the batch transaction. Fail fast.
    key = (f"procurement.refresh:{dataset.key}:{period}",)
    with conn, conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))", key)
        if not cur.fetchone()[0]:
            raise AcquisitionError("PACKAGE_BUSY", "package refresh already running")
    try:
        yield
    finally:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", key)


def previous(conn, dataset, period):
    with conn, conn.cursor() as cur:
        return previous_row(cur, dataset, period)


def previous_row(cur, dataset, period):
    # Pre-migration official batches can be replayed but carry no validator.
    # A parser replay must never date an origin check at replay time.
    cur.execute("""
      SELECT b.archive_sha256,b.archive_size,c.strong_etag,c.checked_at
      FROM procurement.batch b
      LEFT JOIN procurement.package_check c ON c.batch_id=b.batch_id
        AND (c.dataset_id,c.period,c.source_url)=(b.dataset_id,b.period,b.source_url)
      WHERE b.dataset_id=%s AND b.period=%s AND b.source_url=%s
        AND b.acquisition_mode='official' AND b.status='processed'
      ORDER BY c.check_id DESC NULLS LAST,b.observed_at DESC,b.batch_id DESC LIMIT 1
    """, (dataset.key, period, dataset.package(period)))
    row = cur.fetchone()
    if row and re.fullmatch("[0-9a-f]{64}", row[0]):
        return Previous(*row)
    return None


def save_check(cur, dataset, period, outcome, batch_id=None, etag=None):
    cur.execute("""INSERT INTO procurement.package_check
        (dataset_id,period,source_url,outcome,batch_id,strong_etag)
        VALUES (%s,%s,%s,%s,%s,%s)""",
        (dataset.key, period, dataset.package(period), outcome, batch_id, etag))
