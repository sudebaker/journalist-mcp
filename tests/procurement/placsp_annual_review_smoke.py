"""Verify two independent annual admissions. No promotion or production writes."""
import argparse
from contextlib import ExitStack, closing
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from unittest.mock import patch

import psycopg2

from dossier_mcp_smoke import ROOT, server
from placsp_annual_smoke import edition
from test_annual import AnnualTests
from procurement import annual, refresh
from procurement.archive import AcquisitionError
from procurement.catalog import DATASETS


def check(fixture, dataset, databases, readers):
    original = edition(fixture, dataset, 1, "100.10")
    candidate = edition(fixture, dataset, 2, "110.00")
    archive = fixture.root / "archive"

    def admit(db, item):
        return annual.admit(db, dataset, "2024", *item[:3], archive)

    def locate(reader, version):
        args = dict(dataset=dataset.key, period="2024", source_id=f"fixture:{dataset.key}",
                    version_sha256=version, limit=1)
        reply = reader(args, "procurement_evidence")
        assert not reply.get("isError"), reply
        return json.loads(reply["content"][0]["text"])["rows"]

    first = admit(databases[0], original)
    baseline = refresh.previous(databases[0], dataset, "2024")
    before, = locate(readers[0], original[4])
    with fixture.assertRaises(AcquisitionError) as conflict:
        admit(databases[0], candidate)
    assert conflict.exception.code == "ANNUAL_CONFLICT"

    # Simulated review criteria, not evidence of an actual publisher decision.
    # No other field, row, currency or tax basis may change in this fixture.
    records = []
    for path, log, pin, digest, version in (original, candidate):
        proof = annual.receipt(dataset, "2024", log, pin)
        assert proof["sha256"] == digest == sha256(path.read_bytes()).hexdigest()
        assert annual.preflight(path)[0] == 1
        (member, ordinal, record), = annual.observations(path, dataset, digest, annual.ANNUAL)
        assert (member, ordinal, record["version_sha256"]) == ("first.atom", 1, version)
        records.append(record)
    expected = deepcopy(records[0])
    assert expected["source_id"] == f"fixture:{dataset.key}"
    project = expected["results"][0]["awarded_projects"][0]
    assert project["lot_id"] == "1"
    amount, = project["amounts"]
    assert amount == dict(kind="award", value="100.10", currency="EUR", tax="excluded")
    amount["value"] = "110.00"
    assert expected["updated"] == "2024-12-21T00:00:00+00:00"
    assert records[1]["updated"] == "2024-12-22T00:00:00+00:00"
    for field in ("version_sha256", "updated", "updated_raw"):
        expected[field] = records[1][field]
    assert records[1] == expected and original[4] != candidate[4]

    # Crossed receipts or a wrong trust pin must leave the review index empty.
    with fixture.assertRaises(ValueError):
        admit(databases[1], (candidate[0], original[1], original[2]))
    with fixture.assertRaises(ValueError):
        admit(databases[1], (candidate[0], candidate[1], "0" * 64))
    assert refresh.previous(databases[1], dataset, "2024") is None
    assert not (archive / candidate[3]).exists()
    second = admit(databases[1], candidate)
    assert first["acquired_at"] < second["acquired_at"]

    # Reopen each version using only archived bytes and its retained receipt.
    trace = dict(synthetic=True, dataset=dataset.key, period="2024",
                 source_id=expected["source_id"], decision="isolated_review_only",
                 change=dict(lot="1", kind="award", tax="excluded", currency="EUR",
                             previous="100.10", corrected="110.00"))
    for idx, (name, item, result) in enumerate((
        ("original", original, first), ("candidate", candidate, second)
    )):
        path, log, pin, digest, version = item
        stored = archive / digest
        assert stored.read_bytes() == path.read_bytes()
        path.unlink()
        assert sha256(stored.read_bytes()).hexdigest() == digest
        assert sha256(log.read_bytes()).hexdigest() == result["log_sha256"] == pin
        assert result["status"] == "processed" and result["freshness"] == "not_checked"
        retry = admit(databases[idx], (stored, log, pin))
        assert retry["status"] == "already_processed" and retry["batch_id"] == result["batch_id"]
        row, = locate(readers[idx], version)
        assert not locate(readers[1 - idx], version)
        assert row["source_url"] == dataset.package("2024")
        assert (row["archive_sha256"], row["member"], row["ordinal"]) == (digest, "first.atom", 1)
        trace[name] = dict(zip_sha256=digest, receipt_sha256=pin, version_sha256=version,
                           acquired_at=result["acquired_at"], updated=records[idx]["updated"],
                           url=row["source_url"], member=row["member"], ordinal=row["ordinal"],
                           parser=row["parser_version"])
    assert refresh.previous(databases[0], dataset, "2024") == baseline
    assert locate(readers[0], original[4]) == [before]
    return trace


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--report", type=Path, help="write synthetic evidence to a new file")
    args = parser.parse_args()
    with ExitStack() as stack:
        databases, readers = [], []
        for scope in ("PROCUREMENT", "REVIEW"):
            db = stack.enter_context(closing(psycopg2.connect(os.environ[scope + "_TEST_DATABASE_URL"])))
            if not db.info.dbname.endswith("_test") or any(d.info.dbname == db.info.dbname for d in databases):
                raise SystemExit("use two distinct disposable _test databases")
            with db, db.cursor() as cur:
                cur.execute("SELECT EXISTS (SELECT 1 FROM procurement.batch)")
                if cur.fetchone()[0]:
                    raise SystemExit("requires fresh databases")
            databases.append(db)
            readers.append(stack.enter_context(server(args.binary.resolve(), ROOT / "tools",
                                                      os.environ[scope + "_READ_DATABASE_URL"])))
        stack.enter_context(patch("procurement.archive.download", side_effect=AssertionError))
        traces = []
        for key in ("placsp_profiles", "placsp_minor"):
            fixture = AnnualTests()
            try:
                fixture.setUp()
                traces.append(check(fixture, DATASETS[key], databases, readers))
            finally:
                fixture.doCleanups()
    report = json.dumps(traces, indent=2, sort_keys=True)
    if args.report:
        with args.report.open("x", encoding="utf-8") as out:
            print(report, file=out)
    else:
        print(report)
