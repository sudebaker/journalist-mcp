"""Annual PLACSP conflict audit on an empty test DB, loopback HTTP and MCP."""
import argparse
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path

import psycopg2

from dossier_mcp_smoke import ROOT, server
from test_acquisition import DATASETS
from annual_fixtures import approval, edition, write_decision
from test_annual import AnnualTests
from test_refresh import RefreshTests
from procurement import __main__ as cli, annual, refresh
from procurement.archive import AcquisitionError


def check_integrity(http, dataset, archive, original, corrected, batch_ids, check_citations):
    """Distinguish ability to replay a batch from integrity of the full chain."""
    conn = http.conn
    reference = refresh.previous(conn, dataset, "2024")
    requests = len(http.origin.requests)
    objects = {
        "original": original["archive_sha256"],
        "original_receipt": original["receipt_sha256"],
        "correction": corrected["archive_sha256"],
        "correction_receipt": corrected["receipt_sha256"],
        "decision": corrected["review_sha256"],
        "evidence": corrected["evidence_sha256"],
    }
    assert len(set(objects.values())) == 6

    def damaged():
        return {name for name, digest in objects.items()
                if not (archive / digest).is_file()
                or hashlib.sha256((archive / digest).read_bytes()).hexdigest() != digest}

    def replay(mode):
        row = original if mode == "original" else corrected
        review = {}
        if mode == "reviewed":
            review = dict(decision=archive / objects["decision"], decision_pin=objects["decision"],
                          evidence=archive / objects["evidence"])
        result = annual.admit(conn, dataset, "2024", archive / row["archive_sha256"],
                              archive / row["receipt_sha256"], row["receipt_sha256"], archive, **review)
        assert result["status"] == "already_processed"
        assert result["batch_id"] == batch_ids[row["archive_sha256"]]
        assert result["freshness"] == "not_checked"

    # A plain replay of the already accepted correction does not invoke review.
    # A reviewed replay checks the previous ZIP, but not its acquisition receipt.
    dependencies = {
        "original": {"original", "original_receipt"},
        "plain": {"correction", "correction_receipt"},
        "reviewed": set(objects) - {"original_receipt"},
    }

    def unchanged():
        assert refresh.previous(conn, dataset, "2024") == reference
        assert len(http.origin.requests) == requests
        check_citations()

    assert not damaged()
    for name, digest in objects.items():
        path = archive / digest
        for fault in ("missing", "corrupt"):
            held = path.rename(archive.parent / "held")
            try:
                if fault == "corrupt":
                    body = held.read_bytes()
                    path.write_bytes(bytes([body[0] ^ 1]) + body[1:])
                assert damaged() == {name}
                for mode, required in dependencies.items():
                    try:
                        replay(mode)
                    except ValueError as exc:
                        assert name in required, (name, fault, mode, exc)
                        if name.endswith("_receipt"):
                            assert str(exc) == ("invalid log" if fault == "missing" else "untrusted log")
                        elif name in ("original", "correction") and not (name == "original" and mode == "reviewed"):
                            assert str(exc) == ("invalid original" if fault == "missing" else "acquisition mismatch")
                        else:
                            assert isinstance(exc, AcquisitionError) and exc.code == "INVALID_REVIEW"
                    else:
                        assert name not in required, (name, fault, mode)
                assert damaged() == {name}
                unchanged()
            finally:
                held.replace(path)
            assert not damaged()
            replay("original")
            replay("reviewed")
            unchanged()
    print(dataset.key, "six annual objects, 12 isolated faults and restorations, replay scope and citations OK")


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

    # Review the exact same candidate explicitly, without changing either
    # the MCP reader or the database used for the rejection tests.
    evidence_file = fixture.root / "publisher.txt"
    evidence_file.write_text(f"Synthetic correction {dataset.key} 2024, lot 1: 100.10 -> 110.00 EUR")
    decision = fixture.root / "decision.json"
    document = approval(dataset, original, revision, evidence_file)
    def reviewed(item, doc):
        pin = write_decision(decision, doc)
        return annual.admit(conn, dataset, "2024", *item[:3], archive, decision=decision,
                            decision_pin=pin, evidence=evidence_file)

    # Even a pinned review cannot admit a replacement that drops the known ID.
    incomplete = edition(fixture, dataset, 3, "120.00", identifier="fixture:other")
    with fixture.assertRaises(AcquisitionError) as partial:
        reviewed(incomplete, approval(dataset, original, incomplete, evidence_file))
    assert partial.exception.code == "PACKAGE_INCOMPLETE"
    assert refresh.previous(conn, dataset, "2024") == baseline
    with conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM procurement.record_version WHERE dataset_id=%s", (dataset.key,))
        assert cur.fetchone() == (1,)
    verify_original()

    pin = write_decision(decision, document)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = annual.main([dataset.key, "2024", "--original", str(revision[0]),
                          "--log", str(revision[1]), "--trusted-log-sha256", revision[2],
                          "--archive-dir", str(archive), "--accept-correction", str(decision),
                          "--trusted-review-sha256", pin, "--publisher-evidence", str(evidence_file)])
    assert rc == 0
    accepted = json.loads(out.getvalue())
    assert accepted["status"] == "processed" and accepted["freshness"] == "not_checked"
    current = refresh.previous(conn, dataset, "2024")
    assert current.sha == revision[3] and current.checked_at is None and current.etag is None
    assert row["receipt_sha256"] == original[2]
    corrected, = evidence(revision)
    assert corrected["archive_sha256"] == revision[3]
    assert corrected["previous_archive_sha256"] == original[3]
    assert corrected["receipt_sha256"] == revision[2] and corrected["review_sha256"] == pin
    assert corrected["evidence_sha256"] == document["evidence_sha256"] and corrected["accepted_at"]
    assert not evidence(revision, "2024-01")
    response = call(dict(dataset=dataset.key, period="2024", limit=2), "procurement_coverage")
    coverage = json.loads(response["content"][0]["text"])
    versions = {r["archive_sha256"]: r for r in coverage["rows"]}
    assert set(versions) == {original[3], revision[3]} and not coverage["has_more"]
    assert versions[original[3]]["superseded_by_sha256"] == revision[3]
    assert versions[revision[3]]["previous_archive_sha256"] == original[3]
    assert versions[revision[3]]["superseded_by_sha256"] is None
    assert coverage["coverage_summary"]["recommended_imported_periods"] == ["2024"]
    verify_original()

    # A decision issued against v1 cannot replace v2. A second decision
    # for the same bytes must not rewrite the recorded reason or reviewer.
    later = edition(fixture, dataset, 4, "130.00")
    stale_file = fixture.root / "stale.json"
    stale = approval(dataset, original, later, evidence_file)
    with fixture.assertRaises(AcquisitionError) as obsolete:
        annual.admit(conn, dataset, "2024", *later[:3], archive, decision=stale_file,
                     decision_pin=write_decision(stale_file, stale), evidence=evidence_file)
    assert obsolete.exception.code == "STALE_REVIEW"
    with fixture.assertRaises(AcquisitionError):
        reviewed(revision, dict(document, reason="different reason"))
    assert not (archive / later[3]).exists()
    assert evidence(revision) == [corrected]

    # Retain both receipts and all supporting bytes by digest, independent of input files.
    for path in (revision[0], revision[1], evidence_file, decision):
        path.unlink()
    for digest in (original[2], original[3], revision[2], revision[3], pin, document["evidence_sha256"]):
        assert hashlib.sha256((archive / digest).read_bytes()).hexdigest() == digest
    repeat = annual.admit(conn, dataset, "2024", archive / revision[3], archive / revision[2],
                          revision[2], archive, decision=archive / pin, decision_pin=pin,
                          evidence=archive / document["evidence_sha256"])
    assert repeat["status"] == "already_processed" and repeat["batch_id"] == current.batch_id
    assert admit(replay)["batch_id"] == baseline.batch_id
    assert refresh.previous(conn, dataset, "2024") == current
    assert evidence(revision) == [corrected]
    verify_original()

    def check_citations():
        assert evidence(original) == [row]
        assert evidence(revision) == [corrected]

    original[1].unlink()  # All six objects must now come from the private archive.
    check_integrity(http, dataset, archive, row, corrected,
                    {original[3]: baseline.batch_id, revision[3]: current.batch_id}, check_citations)
    with conn, conn.cursor() as cur:
        cur.execute("""SELECT count(*) FROM procurement.batch WHERE dataset_id=%s
                       AND period='2024' AND status='processed'""", (dataset.key,))
        assert cur.fetchone() == (2,)
        cur.execute("SELECT count(*) FROM procurement.package_check WHERE dataset_id=%s", (dataset.key,))
        assert cur.fetchone() == (int(prior_check),)
    print(dataset.key, "explicit approval, two MCP citations and idempotent replay OK")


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
