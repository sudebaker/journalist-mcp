"""Bounded offline projection of CODICE ContractModification from retained Atom ZIPs."""
import argparse
from collections import defaultdict
from hashlib import sha256, file_digest
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from zipfile import ZipFile

from . import PARSER_VERSION
from .annual import ANNUAL, preflight
from .archive import Limits, validate_zip
from .catalog import DATASETS
from .parser import NS, nodes, parse_entry, read_atom

VERSION = "codice-modifications-1"
MAX_BUCKET = 8 * 1024**2
MAX_PLAN = 2 * 1024**2
MAX_ROWS = 150000
ATOM = "{%s}entry" % NS["a"]
REMOVED = "{%s}deleted-entry" % NS["at"]


def bucket(source):
    return sha256(source.encode()).hexdigest()[:2]


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def check_pin(pin):
    if not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("invalid digest")
    return pin


def read(path, pin, maximum):
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_size > maximum or meta.st_uid not in (os.getuid(), 0)
            or meta.st_mode & 0o022):
        raise ValueError("unsafe index")
    raw = path.read_bytes()
    if digest(raw) != check_pin(pin):
        raise ValueError("index checksum mismatch")
    return json.loads(raw)


def publish(path, raw, maximum):
    if len(raw) > maximum:
        raise ValueError("index size limit")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(raw)
        tmp.flush()
        os.fsync(tmp.fileno())
    try:
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            if path.is_symlink() or path.stat().st_size != len(raw) or path.read_bytes() != raw:
                raise ValueError("index conflict")
    finally:
        Path(tmp.name).unlink()
    return digest(raw)


def scan(path, dataset, period, pin, expected, directory, progress=None):
    from .execution import project
    ds = DATASETS[dataset]
    if ds.kind != "atom_zip":
        raise ValueError("Atom only")
    url = ds.package(period)
    annual = len(period) == 4
    limits = ANNUAL if annual else Limits()
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limits.archive:
        raise ValueError("invalid ZIP")
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o077:
        raise ValueError("private output directory required")
    with path.open("rb") as src:
        if file_digest(src, "sha256").hexdigest() != check_pin(pin):
            raise ValueError("archive checksum mismatch")
        if annual:
            preflight(path)
        src.seek(0)
        groups = defaultdict(list)
        counts = dict(observations=0, withdrawals=0, hits=0, nodes=0)
        size = 0
        with ZipFile(src) as z:
            members = [x for x in validate_zip(z, limits) if not x.is_dir() and x.filename.lower().endswith(".atom")]
            for index, info in enumerate(members, 1):
                with z.open(info) as stream:
                    root = read_atom(stream)
                records = (x for x in root if x.tag in (ATOM, REMOVED))
                for ordinal, entry in enumerate(records, 1):
                    counts["observations"] += 1
                    if entry.tag == REMOVED:
                        counts["withdrawals"] += 1
                        continue
                    if not nodes(entry, "ext:ContractFolderStatus/cac:ContractModification"):
                        continue
                    row = parse_entry(entry)
                    anchor = dict(dataset=dataset, period=period, archive_sha256=pin, member=info.filename,
                                  ordinal=ordinal, parser_version=PARSER_VERSION, catalog_url=url)
                    record = project(entry, row, anchor)
                    if not row["folder_id"]:
                        raise ValueError("missing folder on modification")
                    raw = encode(record)
                    size += len(raw)
                    counts["hits"] += 1
                    counts["nodes"] += len(record["events"])
                    if size > 256 * 1024**2 or counts["hits"] > MAX_ROWS:
                        raise ValueError("projection budget")
                    groups[bucket(row["source_id"])].append(raw)
                if progress and index % 100 == 0:
                    progress(index, len(members), counts)
        if not members or not expected or counts["observations"] != expected:
            raise ValueError("observation count mismatch")
    shards = {}
    for key, rows in groups.items():
        raw = b"[" + b",".join(rows) + b"]"
        shards[key] = publish(directory / digest(raw), raw, MAX_BUCKET)
    return dict(adapter=VERSION, dataset=dataset, period=period, parser_version=PARSER_VERSION,
                archive_sha256=pin, members=len(members), counts=counts, shards=shards)


def records(directory, item):
    from .execution import validate
    for key, pin in sorted(item["shards"].items()):
        for row in read(directory / check_pin(pin), pin, MAX_BUCKET):
            validate(row)
            if bucket(row["source_id"]) != key or any(
                    row[k] != item[k] for k in ("dataset", "period", "archive_sha256")):
                raise ValueError("unbound occurrence")
            yield row


def finalize(directory, item):
    versions = {}
    hits = total = 0
    for row in records(directory, item):
        versions.setdefault(check_pin(row["version_sha256"]),
                            dict(sha=row["version_sha256"], member=row["member"], ordinal=row["ordinal"]))
        hits += 1
        total += len(row["events"])
    if hits != item["counts"]["hits"] or total != item["counts"]["nodes"]:
        raise ValueError("index count mismatch")
    raw = encode([versions[k] for k in sorted(versions)])
    return dict(item, versions=publish(directory / digest(raw), raw, MAX_BUCKET))


def manifest(directory, items):
    if not 1 <= len(items) <= 120:
        raise ValueError("select 1-120 packages")
    keys = [(x["dataset"], x["period"]) for x in items]
    if len(set(keys)) != len(keys):
        raise ValueError("one archive per dataset and period per snapshot")
    data = encode([finalize(directory, item) for item in items])
    return publish(directory / digest(data), data, MAX_PLAN)


def snapshot():
    path = os.getenv("EXECUTION_INDEX_FILE")
    pin = os.getenv("EXECUTION_INDEX_SHA256")
    if not path and not pin:
        return None
    if not path or not pin:
        raise ValueError("incomplete configuration")
    items = read(Path(path), pin, MAX_PLAN)
    if not isinstance(items, list) or not 1 <= len(items) <= 120:
        raise ValueError("invalid index")
    keys = set()
    for x in items:
        key = (x["dataset"], x["period"])
        if x["adapter"] != VERSION or x["parser_version"] != PARSER_VERSION or key in keys:
            raise ValueError("incompatible snapshot")
        keys.add(key)
    return Path(path).parent, items, pin


def lookup(query):
    from .execution import validate
    index = snapshot()
    if not index:
        return [], None
    directory, items, pin = index
    key = bucket(query["source_id"])
    periods = query["periods"]
    found, scanned = [], []
    budget = 32 * 1024**2
    for item in items:
        if item["dataset"] != query["dataset"] or (periods and item["period"] not in periods):
            continue
        scanned.append(item["period"])
        if key not in item["shards"]:
            continue
        part = check_pin(item["shards"][key])
        path = directory / part
        budget -= path.lstat().st_size
        if budget < 0:
            raise ValueError("narrow periods")
        for row in read(path, part, MAX_BUCKET):
            if row["source_id"] == query["source_id"]:
                validate(row)
                if any(row[k] != item[k] for k in ("dataset", "period", "archive_sha256")):
                    raise ValueError("unbound occurrence")
                found.append(row)
    return found, dict(snapshot=pin, periods=sorted(scanned),
                       missing_periods=sorted(set(periods) - set(scanned)) if periods else None,
                       coverage="indexed_archives_only")


def candidates(query):
    directory, items, _ = snapshot()
    item, = [x for x in items if x["dataset"] == query["dataset"] and x["period"] == query["period"]]
    pin = check_pin(item["versions"])
    versions = read(directory / pin, pin, MAX_BUCKET)
    if not isinstance(versions, list) or bool(versions) != bool(item["counts"]["hits"]):
        raise ValueError("invalid version index")
    for version in versions:
        check_pin(version["sha"])
    return item, versions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("selection", type=Path, help="JSON array from processed official inventory")
    args = parser.parse_args()
    if args.selection.stat().st_size > MAX_PLAN:
        parser.error("inventory size limit")
    args.directory.mkdir(mode=0o700, exist_ok=True)
    if (args.directory.is_symlink() or args.directory.stat().st_uid != os.getuid()
            or args.directory.stat().st_mode & 0o077):
        parser.error("private output directory required")
    packages = json.loads(args.selection.read_bytes())
    if not isinstance(packages, list) or not 1 <= len(packages) <= 120:
        parser.error("select 1-120 packages")
    items = []
    for package in packages:
        if (package["acquisition_mode"] != "official" or package["status"] != "processed"
                or package["parser_version"] != PARSER_VERSION):
            parser.error("processed official packages with current parser required")
        pin = check_pin(package["archive_sha256"])
        path = args.archive / pin
        ds, period = package["dataset_id"], package["period"]
        key = digest(encode([VERSION, PARSER_VERSION, ds, period, pin, package["rows_seen"]]))
        receipt = args.directory / (key + ".receipt")
        reused = receipt.exists()
        if reused:
            if (receipt.is_symlink() or receipt.stat().st_size != 64 or path.is_symlink()
                    or not path.is_file() or path.stat().st_size > Limits().archive):
                parser.error("invalid receipt or ZIP")
            saved = check_pin(receipt.read_text())
            item = read(args.directory / saved, saved, MAX_PLAN)
            if (item["archive_sha256"] != pin or item["period"] != period or item["dataset"] != ds
                    or item["counts"]["observations"] != package["rows_seen"]
                    or item["parser_version"] != PARSER_VERSION or item["adapter"] != VERSION):
                raise ValueError("wrong receipt")
            with path.open("rb") as src:
                if file_digest(src, "sha256").hexdigest() != pin:
                    raise ValueError("archive checksum mismatch")
        else:
            item = scan(path, ds, period, pin, package["rows_seen"], args.directory)
            raw = encode(item)
            saved = publish(args.directory / digest(raw), raw, MAX_PLAN)
            publish(receipt, saved.encode(), 64)
        items.append(item)
        print(json.dumps(dict(dataset=ds, period=period, reused=reused, **item["counts"])), flush=True)
    print(json.dumps(dict(snapshot=manifest(args.directory, items))))


if __name__ == "__main__":
    main()
