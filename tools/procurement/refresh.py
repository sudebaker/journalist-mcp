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
    batch_id: int


def lock_key(dataset, period):
    return f"procurement.refresh:{dataset.key}:{period}"


@contextmanager
def package_lock(conn, dataset, period):
    # Session lock spans the retrieval and the batch transaction. Fail fast.
    key = (lock_key(dataset, period),)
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
      SELECT b.archive_sha256,b.archive_size,c.strong_etag,c.checked_at,b.batch_id
      FROM procurement.batch b
      LEFT JOIN procurement.package_check c ON c.batch_id=b.batch_id
        AND (c.dataset_id,c.period,c.source_url)=(b.dataset_id,b.period,b.source_url)
      WHERE b.dataset_id=%s AND b.period=%s AND b.source_url=%s
        AND b.acquisition_mode='official' AND b.status='processed'
        AND NOT EXISTS (SELECT 1 FROM procurement.batch newer
                        WHERE newer.supersedes_batch_id=b.batch_id AND newer.status='processed')
      ORDER BY (b.supersedes_batch_id IS NOT NULL) DESC, c.check_id DESC NULLS LAST,
               b.observed_at DESC,b.batch_id DESC LIMIT 1
    """, (dataset.key, period, dataset.package(period)))
    row = cur.fetchone()
    if row and re.fullmatch("[0-9a-f]{64}", row[0]):
        return Previous(*row)
    return None


def check_package_continuity(cur, previous_id, candidate_id):
    """Compare distinct Atom versions before publishing a changed package.

    Member names, order and pagination can change. Match unchanged versions first,
    then pair replacements newest-first per Atom ID. An explicit tombstone has
    the same ID and a timestamp, so it can account for a missing entry.
    """
    cur.execute("""
        WITH baseline AS (
            SELECT source_id, content_sha256 FROM procurement.occurrence WHERE batch_id = %(old)s
        ), candidate AS (
            SELECT source_id, content_sha256 FROM procurement.occurrence WHERE batch_id = %(new)s
        ), removed AS (
            SELECT * FROM baseline EXCEPT SELECT * FROM candidate
        ), added AS (
            SELECT * FROM candidate EXCEPT SELECT * FROM baseline
        ), changes AS (
            SELECT d.source_id, d.side, v.source_updated_at,
                   row_number() OVER (PARTITION BY d.source_id, d.side
                                      ORDER BY v.source_updated_at DESC NULLS LAST) AS pos
            FROM (
                SELECT *, %(old)s AS side FROM removed
                UNION ALL
                SELECT *, %(new)s AS side FROM added
            ) d
            JOIN procurement.batch b ON b.batch_id = d.side
            JOIN procurement.record_version v
              ON (v.dataset_id, v.parser_version, v.source_id, v.content_sha256)
               = (b.dataset_id, b.parser_version, d.source_id, d.content_sha256)
        )
        SELECT EXISTS (
            SELECT 1 FROM changes old
            LEFT JOIN changes new ON new.side = %(new)s AND new.source_id = old.source_id
                                 AND new.pos = old.pos
            WHERE old.side = %(old)s AND (new.source_id IS NULL OR old.source_updated_at IS NULL
                  OR new.source_updated_at IS NULL OR new.source_updated_at < old.source_updated_at)
        ), EXISTS (
            -- Even with the same timestamp, a formerly superseded version
            -- must not be silently reinstated by a mixed or recycled ZIP.
            SELECT 1 FROM added a
            JOIN procurement.batch base ON base.batch_id = %(old)s
            JOIN procurement.batch history
              ON (history.dataset_id, history.period, history.source_url)
               = (base.dataset_id, base.period, base.source_url)
            JOIN procurement.occurrence o ON o.batch_id = history.batch_id
             AND (o.source_id, o.content_sha256) = (a.source_id, a.content_sha256)
            WHERE history.acquisition_mode = 'official' AND history.status = 'processed'
              AND history.batch_id <> base.batch_id
        )
    """, {"old": previous_id, "new": candidate_id})
    incomplete, reverted = cur.fetchone()
    if incomplete:
        raise AcquisitionError("PACKAGE_INCOMPLETE", "missing or regressed package observations")
    if reverted:
        raise AcquisitionError("PACKAGE_REVERTED", "superseded package observation reappeared")


def save_check(cur, dataset, period, outcome, batch_id=None, etag=None):
    cur.execute("""INSERT INTO procurement.package_check
        (dataset_id,period,source_url,outcome,batch_id,strong_etag)
        VALUES (%s,%s,%s,%s,%s,%s)""",
        (dataset.key, period, dataset.package(period), outcome, batch_id, etag))
