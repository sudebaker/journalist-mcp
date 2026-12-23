"""Bounded acquisition and archive inspection; never extract ZIP members to disk."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path, PurePosixPath
import shutil
import stat
import tempfile
import time
from urllib.request import build_opener, HTTPRedirectHandler, Request
from zipfile import ZipFile

from .catalog import Dataset
from .parser import NS, read_atom, parse_entry

CHUNK = 256 * 1024

@dataclass(frozen=True)
class Limits:
    archive: int = 2 * 1024**3
    expanded: int = 8 * 1024**3
    member: int = 64 * 1024**2
    members: int = 50000
    seconds: int = 300

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("unexpected redirect from official source")

def copy_bounded(src, dst, limit, deadline=None):
    digest = hashlib.sha256()
    size = 0
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("acquisition deadline reached")
        data = (getattr(src, "read1", src.read))(CHUNK)
        if not data:
            break
        size += len(data)
        if size > limit:
            raise ValueError("archive byte limit exceeded")
        digest.update(data)
        dst.write(data)
    return digest.hexdigest(), size

@contextmanager
def stage(dataset: Dataset, period: str, file: Path | None, limits=Limits()):
    """Stage local fixture or official package, with no arbitrary URL argument."""
    url = dataset.package(period)
    with tempfile.TemporaryDirectory(prefix="procurement-") as tmp:
        path = Path(tmp) / "package"
        with path.open("wb") as target:
            if file is not None:
                with file.open("rb") as source:
                    sha, size = copy_bounded(source, target, limits.archive)
            else:
                deadline = time.monotonic() + limits.seconds
                opener = build_opener(NoRedirect())
                with opener.open(Request(url, headers={"User-Agent": "journalist-mcp-procurement/1.0"}), timeout=min(20, limits.seconds)) as source:
                    if source.status != 200:
                        raise ValueError(f"source HTTP {source.status}")
                    sha, size = copy_bounded(source, target, limits.archive, deadline)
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
                        for i, row in enumerate(sheet.iter_rows(values_only=True), 1):
                            if i > 100000 or len(row) > 256:
                                raise ValueError("workbook row/column limit exceeded")
                            if not any(v is not None for v in row):
                                continue
                            values = [str(v) if v is not None else None for v in row]
                            yield sheet.title, i, {
                                "source_id": f"{sha}:{sheet.title}:{i}", "version_sha256": sha,
                                "updated": None, "catalog_values": values, "warnings": ["catalog_mapping_unverified"],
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
                for i, entry in enumerate(root.findall("a:entry", NS), 1):
                    yield item.filename, i, parse_entry(entry)

def archive_local(path, sha, size, directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination = directory / sha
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
