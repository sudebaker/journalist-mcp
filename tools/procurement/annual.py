"""Operator-only admission of preserved annual downloads from a trusted acquisition log."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct
import sys
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

from . import annual_review
from .archive import AcquisitionError, Limits, archive_local, observations, stage, strong_etag, validate_zip
from .catalog import DATASETS
from .storage import annual_admission, connect, ingest, protected_annual

ANNUAL = Limits(expanded=20 * 1024**3, members=4096)


def receipt(dataset, period, path, pin):
    if dataset.kind != "atom_zip" or len(period) != 4:
        raise ValueError("annual Atom only")
    url = dataset.package(period)
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid log")
    with path.open("rb") as f:
        raw = f.read(1024**2 + 1)
    if len(raw) > 1024**2 or hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError("untrusted log")
    events = [json.loads(line) for line in raw.splitlines()]
    events = [e for e in events if e["dataset"] == dataset.key and e["event"] in ("started", "received")]
    start, end = events
    if (start["event"] != "started" or start["url"] != url or end["event"] != "received"
            or end["validation"]["outcome"] != "downloaded"
            or not strong_etag({"ETag": end["validation"]["etag"]})
            or not datetime.fromisoformat(start["time"]) <= datetime.fromisoformat(end["time"]) <= datetime.now(timezone.utc)
            or not 0 < end["size"] <= ANNUAL.archive):
        raise ValueError("invalid acquisition")
    return end


def verify_stream(src, item, budget):
    # ZipExtFile truncates output to the declared size. Check raw DEFLATE too.
    src.seek(item.header_offset)
    sig, _, flags, method, _, _, crc, packed, size, name, extra = struct.unpack(
        "<4s5H3I2H", src.read(30))
    if (sig != b"PK\x03\x04" or flags & ~0x800 or flags != item.flag_bits
            or method != ZIP_DEFLATED or method != item.compress_type
            or (crc, packed, size) != (item.CRC, item.compress_size, item.file_size)
            or not 0 < size <= min(budget, packed * 64)):
        raise ValueError("unsafe annual member")
    src.seek(name + extra, 1)
    decoder = zlib.decompressobj(-15)
    actual = checksum = 0
    while packed:
        chunk = src.read(min(packed, 65536))
        if not chunk:
            raise ValueError("truncated member")
        packed -= len(chunk)
        while chunk:
            block = decoder.decompress(chunk, min(262144, size - actual + 1))
            actual += len(block)
            if actual > size or decoder.unused_data:
                raise ValueError("unexpected expansion")
            checksum = zlib.crc32(block, checksum)
            chunk = decoder.unconsumed_tail
    if not decoder.eof or actual != size or checksum != crc:
        raise ValueError("invalid stream")
    return actual


def preflight(path):
    with ZipFile(path) as z, path.open("rb") as src:
        items = validate_zip(z, ANNUAL)
        total = 0
        for item in items:
            if not item.filename.lower().endswith(".atom") or item.orig_filename != item.filename:
                raise ValueError("annual Atom members required")
            with z.open(item):
                pass  # zipfile checks local names and overlapping entries
            total += verify_stream(src, item, min(ANNUAL.member, ANNUAL.expanded - total))
    return len(items), total


def progress(records):
    members = seen = 0
    last = None
    for row in records:
        if last != row[0]:
            last = row[0]
            members += 1
        seen += 1
        if seen % 25000 == 0:
            print(json.dumps(dict(event="uncommitted", members_with_rows=members, observations=seen)), flush=True)
        yield row
    if not seen:
        raise ValueError("empty package")


def admit(conn, ds, period, file, log, pin, directory, *, decision=None, decision_pin=None,
          evidence=None):
    proof = receipt(ds, period, log, pin)
    if file.is_symlink() or not file.is_file() or file.stat().st_size != proof["size"]:
        raise ValueError("invalid original")
    with stage(ds, period, file, ANNUAL) as (path, sha, size, url):
        if (sha, size) != (proof["sha256"], proof["size"]):
            raise ValueError("acquisition mismatch")
        review = None
        if any(v is not None for v in (decision, decision_pin, evidence)):
            review = annual_review.load(ds, period, sha, proof, log, pin, decision, decision_pin,
                                        evidence)
        with annual_admission(conn, ds, period, sha, review):
            if review:
                annual_review.verify_file(directory / review.previous, review.previous, ANNUAL.archive)
            members, expanded = preflight(path)
            locator = archive_local(path, sha, size, directory)
            with (directory / sha).open("rb") as stored:
                if hashlib.file_digest(stored, "sha256").hexdigest() != sha:
                    raise ValueError("archive mismatch")
            receipt_pin = pin if protected_annual(ds, period, "official") else None
            if receipt_pin:
                annual_review.preserve(directory, log, receipt_pin)
            if review:
                annual_review.preserve(directory, evidence, review.evidence)
                annual_review.preserve(directory, decision, review.decision)
            # No remote request, so no new package_check. Preserve the original receipt.
            result = ingest(conn, ds, period, sha, size, locator, url, "official",
                            progress(observations(path, ds, sha, ANNUAL)), review=review,
                            annual_receipt=receipt_pin)
            if review:
                result.update(previous_sha256=review.previous, review_sha256=review.decision,
                              evidence_sha256=review.evidence)
            return dict(result, dataset=ds.key, period=period, sha256=sha, archive_bytes=size,
                        log_sha256=pin, acquired_at=proof["time"], freshness="not_checked",
                        members=members, expanded=expanded, coverage_status="unknown")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", choices=[k for k, d in DATASETS.items() if d.kind == "atom_zip"])
    p.add_argument("year")
    for arg in ("original", "log", "archive-dir"):
        p.add_argument("--" + arg, type=Path, required=True)
    p.add_argument("--trusted-log-sha256", required=True)
    p.add_argument("--accept-correction", type=Path, help="reviewed annual decision JSON")
    p.add_argument("--trusted-review-sha256")
    p.add_argument("--publisher-evidence", type=Path)
    a = p.parse_args(argv)
    try:
        with closing(connect()) as conn:
            print(json.dumps(admit(conn, DATASETS[a.dataset], a.year, a.original, a.log,
                                   a.trusted_log_sha256, a.archive_dir, decision=a.accept_correction,
                                   decision_pin=a.trusted_review_sha256, evidence=a.publisher_evidence)))
        return 0
    except Exception as exc:
        failure = dict(status="failed", error_kind=type(exc).__name__)
        if isinstance(exc, AcquisitionError):
            failure["error_code"] = exc.code
        print(json.dumps(failure), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
