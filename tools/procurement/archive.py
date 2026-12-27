"""Bounded acquisition and archive inspection; never extract ZIP members to disk."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import http.client
import re
import socket
from urllib.error import HTTPError, URLError
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import time
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zipfile import ZipFile

from common.user_agent import OPERATOR_AGENT
from .catalog import Dataset
from .parser import NS, read_atom, parse_entry, parse_tombstone
from .buyers import header_map, buyer_row

CHUNK = 256 * 1024

@dataclass(frozen=True)
class Limits:
    archive: int = 2 * 1024**3
    expanded: int = 8 * 1024**3
    member: int = 64 * 1024**2
    members: int = 50000
    seconds: int = 300
    attempts: int = 3
    socket_seconds: int = 45

class AcquisitionError(ValueError):
    """Fixed, client-safe acquisition error; never contains a URL, header or path."""
    def __init__(self, code, message, *, retryable=False, http_status=None):
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.http_status = http_status


def acquisition_error(exc):
    """Only trusted, fixed messages are suitable for operator JSON reports."""
    if isinstance(exc, AcquisitionError):
        return {"error_kind": type(exc).__name__, "error_code": exc.code,
                "error_message": str(exc)}
    if isinstance(exc, HTTPError):
        return {"error_kind": type(exc).__name__, "error_code": "SOURCE_HTTP",
                "error_message": "official source returned an HTTP error"}
    if isinstance(exc, TimeoutError):
        return {"error_kind": type(exc).__name__, "error_code": "DEADLINE_OR_TIMEOUT",
                "error_message": "acquisition deadline or socket timeout reached"}
    if isinstance(exc, (http.client.IncompleteRead, http.client.BadStatusLine,
                        ConnectionError, URLError)):
        return {"error_kind": type(exc).__name__, "error_code": "SOURCE_TRANSPORT",
                "error_message": "official source transport interrupted or malformed"}
    return {"error_kind": type(exc).__name__, "error_code": "ACQUISITION_FAILED",
            "error_message": "acquisition failed; see recorded stage and attempt diagnostics"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise AcquisitionError("SOURCE_REDIRECT", "unexpected redirect from official source")

def copy_bounded(src, dst, limit, deadline=None, progress=None):
    digest = hashlib.sha256()
    size = 0
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("acquisition deadline reached")
        try:
            data = (getattr(src, "read1", src.read))(CHUNK)
        except ValueError as exc:
            if progress is None:
                raise
            # A ValueError at the network body-read boundary (e.g. a closed
            # stream) is distinct from archive/size validation. Discard and retry.
            raise AcquisitionError("SOURCE_READ_FAILED", "official source body read failed",
                                   retryable=True) from exc
        if not data:
            break
        size += len(data)
        if progress is not None:
            progress["bytes_received"] = size
        if size > limit:
            raise AcquisitionError("ARCHIVE_LIMIT", "archive byte limit exceeded")
        digest.update(data)
        dst.write(data)
    return digest.hexdigest(), size

def strong_etag(headers):
    # If-None-Match uses weak comparison. Require strong tags on BOTH responses.
    if hasattr(headers, "get_all") and len(headers.get_all("ETag", [])) != 1:
        return None
    tag = headers.get("ETag")
    return tag if tag and re.fullmatch(r'"[!#-~]{0,510}"', tag) else None


def download(url, path, limits, diagnostics=None, *, validation=None):
    """Retry transient acquisition failures from scratch, within one time budget."""
    diagnostics = diagnostics if diagnostics is not None else {}
    deadline = time.monotonic() + limits.seconds
    failures = diagnostics.setdefault("attempt_failures", [])
    opener = build_opener(NoRedirect())
    headers = {"User-Agent": OPERATOR_AGENT, "Accept-Encoding": "identity"}
    if validation is not None:
        headers["Cache-Control"] = "no-cache"
        if strong_etag({"ETag": validation.get("etag")}):
            headers["If-None-Match"] = validation["etag"]
    for attempt in range(1, limits.attempts + 1):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("acquisition deadline reached")
        diagnostics["attempts"] = attempt
        for key in ("http_status", "expected_bytes", "bytes_received", "phase"):
            diagnostics.pop(key, None)
        progress = {"bytes_received": 0, "phase": "connect"}
        try:
            with opener.open(Request(url, headers=headers),
                             timeout=min(limits.socket_seconds, left)) as source, path.open("wb") as target:
                progress.update(phase="headers", http_status=source.status)
                if source.status != 200:
                    raise AcquisitionError("SOURCE_HTTP", "unexpected HTTP status from official source",
                                           retryable=source.status in (408, 429, 500, 502, 503, 504),
                                           http_status=source.status)
                length = source.headers.get("Content-Length")
                if length is not None and (not length.isascii() or not length.isdigit()):
                    raise AcquisitionError("INVALID_CONTENT_LENGTH", "invalid Content-Length")
                expected = int(length) if length is not None else None
                if expected is not None and expected > limits.archive:
                    raise AcquisitionError("ARCHIVE_LIMIT", "archive byte limit exceeded")
                if source.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise AcquisitionError("SOURCE_ENCODING", "unexpected content encoding", retryable=True)
                progress.update(expected_bytes=expected, phase="body")
                sha, size = copy_bounded(source, target, limits.archive, deadline, progress)
                if expected is not None and expected != size:
                    raise http.client.IncompleteRead(b"", expected-size)
                if not size:
                    raise http.client.IncompleteRead(b"")
                diagnostics.update(progress, phase="complete")
                if validation is not None:
                    validation.update(outcome="downloaded", etag=strong_etag(source.headers))
                return sha, size
        except (HTTPError, URLError, TimeoutError, ConnectionError, http.client.IncompleteRead,
                http.client.BadStatusLine, ValueError) as exc:
            code = exc.http_status if isinstance(exc, AcquisitionError) else getattr(exc, "code", None)
            if isinstance(exc, HTTPError) and code == 304 and "If-None-Match" in headers:
                exc.close()
                if strong_etag(exc.headers) == headers.pop("If-None-Match"):
                    diagnostics.update(progress, phase="complete", http_status=304)
                    validation["outcome"] = "revalidated"
                    return None
                # Ambiguous 304: spend a remaining attempt on an unconditional GET.
                if attempt < limits.attempts:
                    failures.append(dict(progress, http_status=304, error_code="AMBIGUOUS_VALIDATOR"))
                    continue
            reason = getattr(exc, "reason", None)
            transient = ((isinstance(exc, HTTPError) and code in (408, 429, 500, 502, 503, 504))
                         or isinstance(exc, (TimeoutError, ConnectionError, http.client.IncompleteRead,
                                             http.client.BadStatusLine))
                         or (isinstance(exc, AcquisitionError) and exc.retryable)
                         or isinstance(reason, (TimeoutError, ConnectionError, socket.gaierror)))
            failure = {**progress, **acquisition_error(exc), "kind": type(exc).__name__,
                       "retryable": transient, **({"http_status": code} if isinstance(code, int) else {})}
            failures.append(failure)
            diagnostics.update(progress)
            if isinstance(code, int):
                diagnostics["http_status"] = code
            path.unlink(missing_ok=True)
            retry_after = None
            if isinstance(exc, HTTPError):
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                exc.close()
            if not transient or attempt >= limits.attempts or deadline <= time.monotonic():
                raise
            delay = min(2 ** attempt, 8)
            # Honor numeric Retry-After within the total time budget; otherwise stop.
            if retry_after:
                if not retry_after.isascii() or not retry_after.isdigit():
                    raise
                delay = max(delay, int(retry_after))
            if delay >= deadline - time.monotonic():
                raise
            time.sleep(delay)
    raise RuntimeError("no acquisition attempts configured")

@contextmanager
def stage(dataset: Dataset, period: str, file: Path | None, limits=Limits(), diagnostics=None, *, validation=None, cached=None):
    """Stage local fixture or official package, with no arbitrary URL argument."""
    url = dataset.package(period)
    with tempfile.TemporaryDirectory(prefix="procurement-") as tmp:
        path = Path(tmp) / "package"
        result = None
        if file is None:
            result = download(url, path, limits, diagnostics, validation=validation)
        if result is None:
            with path.open("wb") as target, (file or cached).open("rb") as source:
                result = copy_bounded(source, target, limits.archive)
        sha, size = result
        yield path, sha, size, url

def validate_zip(zf, limits):
    items = zf.infolist()
    if not items or len(items) > limits.members:
        raise ValueError("empty ZIP or entry count exceeds limit")
    names = set()
    expanded = 0
    for item in items:
        path = PurePosixPath(item.filename)
        if (path.is_absolute() or ".." in path.parts or "\\" in item.filename
                or item.filename in names or stat.S_ISLNK(item.external_attr >> 16)
                or item.flag_bits & 1):
            raise ValueError("unsafe or duplicate ZIP entry")
        names.add(item.filename)
        expanded += item.file_size
        if item.file_size > limits.member or expanded > limits.expanded:
            raise ValueError("archive expansion limit exceeded")
    return items

def observations(path, dataset, sha, limits=Limits()):
    """Yield (member, position, record) across all included pages, without network."""
    with ZipFile(path) as zf:
        items = validate_zip(zf, limits)
        if dataset.kind == "xlsx":
            # Preserve generic rows until real column mapping has been verified.
            # Import optional dependency only for workbook snapshots.
            from openpyxl import load_workbook
            with path.open("rb") as wb_file:
                wb = load_workbook(wb_file, read_only=True, data_only=True, keep_links=False)
                try:
                    for sheet in wb:
                        if sheet.max_row is not None and sheet.max_row > 100000 or sheet.max_column is not None and sheet.max_column > 256:
                            raise ValueError("workbook dimensions exceed limit")
                        mapping = {}
                        for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
                            if i > 100000 or len(row) > 256:
                                raise ValueError("workbook row/column limit exceeded")
                            if not any(v is not None for v in row):
                                continue
                            values = [str(v) if v is not None else None for v in row]
                            if not mapping and i <= 10:
                                mapping = header_map(row)
                                if mapping:
                                    yield sheet.title, i, {"source_id": f"{sha}:{sheet.title}:{i}", "version_sha256": sha,
                                        "updated": None, "record_kind": "catalog_header", "catalog_fields": sorted(mapping),
                                        "catalog_values": values, "warnings": []}
                                    continue
                            data = buyer_row(values, mapping) if mapping else None
                            yield sheet.title, i, {
                                "source_id": f"{sha}:{sheet.title}:{i}", "version_sha256": sha,
                                "updated": None, "record_kind": "catalog_row", "catalog_values": values,
                                "buyer_catalog": data if data and data["platform_id"] and data["name"] else None,
                                "warnings": [] if data and data["platform_id"] and data["name"] else ["catalog_mapping_unverified"],
                            }
                finally:
                    wb.close()
            return
        members = sorted((i for i in items if not i.is_dir() and i.filename.lower().endswith(".atom")), key=lambda i: i.filename)
        if not members:
            raise ValueError("no Atom members in ZIP")
        for item in members:
            with zf.open(item) as source:
                root = read_atom(source)
                events = (el for el in root if el.tag in (f"{{{NS['a']}}}entry", f"{{{NS['at']}}}deleted-entry"))
                for i, event in enumerate(events, 1):
                    yield item.filename, i, parse_entry(event) if event.tag == f"{{{NS['a']}}}entry" else parse_tombstone(event)

def archive_local(path, sha, size, directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = directory / sha
    if destination.is_symlink():
        raise ValueError("unexpected symlink in archive")
    if destination.exists():
        with destination.open("rb") as source:
            existing = hashlib.file_digest(source, "sha256").hexdigest()
        if existing != sha or destination.stat().st_size != size:
            raise ValueError("existing archived object does not match hash")
    else:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as target:
            name = Path(target.name)
            try:
                with path.open("rb") as src:
                    shutil.copyfileobj(src, target, CHUNK)
                target.flush()
                import os
                os.fsync(target.fileno())
                # Atomic immutable creation, never overwrite another writer.
                try:
                    os.link(name, destination)
                except FileExistsError:
                    with destination.open("rb") as existing:
                        if hashlib.file_digest(existing, "sha256").hexdigest() != sha:
                            raise ValueError("concurrent archived object does not match hash")
            finally:
                name.unlink(missing_ok=True)
    return f"local:sha256:{sha}"
