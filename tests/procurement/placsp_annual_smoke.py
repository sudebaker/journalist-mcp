"""Annual PLACSP conflict audit on an empty test DB, loopback HTTP and MCP."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import psycopg2

from dossier_mcp_smoke import ROOT, server
from test_acquisition import DATASETS, entry, feed
from test_annual import AnnualTests
from test_refresh import RefreshTests
from procurement import __main__ as cli, annual, refresh
from procurement.archive import AcquisitionError


def edition(fixture, dataset, revision, amount):
    root = fixture.root
    fixture.ds = dataset
    fixture.file = root / f"{revision}.zip"
    fixture.log = root / f"{revision}.jsonl"
    row = entry(identifier=f"fixture:{dataset.key}", amount=amount)
    row = row.replace("2025-01-02", f"2024-12-{20 + revision}")
    with ZipFile(fixture.file, "w", ZIP_DEFLATED) as z:
        # Fixed member metadata makes the synthetic archive fingerprints reproducible.
        member = ZipInfo("first.atom", (2025, 1, revision, 0, 0, 0))
        z.writestr(member, feed(row), compress_type=ZIP_DEFLATED)
    fixture.record()
    events = [json.loads(line) for line in fixture.log.read_text().splitlines()]
    for event in events:
        event["time"] = f"2025-01-{revision:02d}T00:00:00+00:00"
    events[1]["validation"]["etag"] = f'"v{revision}"'
    fixture.log.write_text("\n".join(map(json.dumps, events)))
    pin = hashlib.sha256(fixture.log.read_bytes()).hexdigest()
    proof = annual.receipt(dataset, "2024", fixture.log, pin)
    assert annual.preflight(fixture.file)[0] == 1
    (_, _, record), = annual.observations(fixture.file, dataset, proof["sha256"], annual.ANNUAL)
    return fixture.file, fixture.log, pin, proof["sha256"], record["version_sha256"]


def check(fixture, http, dataset, call, prior_check):
    original = edition(fixture, dataset, 1, "100.10")
    revision = edition(fixture, dataset, 2, "110.00")
    archive = fixture.root / dataset.key
    conn = http.conn

    def admit(item):
        return annual.admit(conn, dataset, "2024", *item[:3], archive)

    def evidence(item, period="2024"):
        args = dict(dataset=dataset.key, period=period, limit=1,
                    source_id=f"fixture:{dataset.key}", version_sha256=item[4])
        reply = call(args, "procurement_evidence")
        assert not reply.get("isError"), reply
        return json.loads(reply["content"][0]["text"])["rows"]

    first = admit(original)
    assert first["status"] == "processed" and first["rows_seen"] == 1
    # Model both states in the 2024 evidence without claiming a fresh remote check.
    if prior_check:
        with conn, conn.cursor() as cur:
            refresh.save_check(cur, dataset, "2024", "downloaded", first["batch_id"], '"v1"')
    baseline = refresh.previous(conn, dataset, "2024")
    assert baseline.batch_id == first["batch_id"]
    assert (baseline.checked_at is not None) == prior_check
    stored = archive / original[3]
    data = original[0].read_bytes()
    # Replay must work with just the archived ZIP and separately retained receipt.
    original[0].unlink()
    replay = (stored, *original[1:])
    row, = evidence(original)
    assert (row["archive_sha256"], row["member"], row["ordinal"]) == (original[3], "first.atom", 1)
    assert not evidence(original, "2024-01")

    def verify_original():
        assert stored.read_bytes() == data
        assert hashlib.sha256(stored.read_bytes()).hexdigest() == original[3]
        assert hashlib.sha256(original[1].read_bytes()).hexdigest() == original[2]
        assert evidence(original) == [row]

    for _ in range(2):
        with fixture.assertRaises(AcquisitionError) as rejected:
            admit(revision)
        assert rejected.exception.code == "ANNUAL_CONFLICT"
        assert not (archive / revision[3]).exists()
        assert refresh.previous(conn, dataset, "2024") == baseline
        assert not evidence(revision)
    verify_original()
    again = admit(replay)
    assert again["status"] == "already_processed" and again["batch_id"] == baseline.batch_id
    verify_original()
    print(dataset.key, "receipt conflict, original, replay and MCP evidence OK")

    # Compare the other public operator entry point against the same accepted year.
    http.origin.body, http.origin.tag = revision[0].read_bytes(), '"v2"'
    errors = io.StringIO()
    with contextlib.redirect_stderr(errors):
        rc = cli.main(["ingest", dataset.key, "2024", "--download", "--archive-dir", str(archive)])
    assert len(http.origin.requests) == 1
    assert rc == 1 and json.loads(errors.getvalue())["error_code"] == "ANNUAL_CONFLICT"
    assert not (archive / revision[3]).exists()
    assert not evidence(revision)
    assert refresh.previous(conn, dataset, "2024") == baseline
    verify_original()
    with conn, conn.cursor() as cur:
        cur.execute("""SELECT count(*) FROM procurement.package_check
                       WHERE dataset_id = %s AND period = '2024'""", (dataset.key,))
        assert cur.fetchone() == (int(prior_check),)
        cur.execute("""SELECT batch_id, status FROM procurement.batch
                       WHERE dataset_id = %s AND period = '2024'""", (dataset.key,))
        assert cur.fetchall() == [(baseline.batch_id, "processed")]
    retry = admit(replay)
    assert retry["status"] == "already_processed" and retry["batch_id"] == baseline.batch_id
    assert refresh.previous(conn, dataset, "2024") == baseline
    verify_original()
    print(dataset.key, "previous check", prior_check, "direct conflict, original replay and MCP evidence OK")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("--prior-check", action="store_true")
    args = parser.parse_args()
    with psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"]) as db, db.cursor() as cur:
        if not db.info.dbname.endswith("_test"):
            raise SystemExit("requires a disposable _test database")
        cur.execute("SELECT EXISTS (SELECT 1 FROM procurement.batch)")
        if cur.fetchone()[0]:
            raise SystemExit("requires a fresh database")
    with server(args.binary.resolve(), ROOT / "tools", os.environ["PROCUREMENT_READ_DATABASE_URL"]) as call:
        for key in ("placsp_profiles", "placsp_minor"):
            fixture, http = AnnualTests(), RefreshTests()
            try:
                http.setUp()
                fixture.setUp()
                check(fixture, http, DATASETS[key], call, args.prior_check)
            finally:
                fixture.doCleanups()
                http.doCleanups()
