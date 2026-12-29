"""R2: monthly freshness, Atom withdrawals and historical evidence on loopback."""
import argparse
from datetime import timedelta
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import psycopg2

from dossier_mcp_smoke import ROOT, server
from test_acquisition import DATASETS, NS, entry, feed
from test_refresh import RefreshTests
import maintenance
from procurement import analytics, backfill, refresh
from procurement.archive import observations


def package(*events):
    body = BytesIO()
    with ZipFile(body, "w") as archive:
        archive.writestr("events.atom", feed(*events))
    return body.getvalue()


def check(http, dataset, call):
    period = "2025-01"
    sid = "fixture:" + dataset.key
    conn, root, origin = http.conn, http.root, http.origin
    job = dict(source=dataset.key, start=period, end=period, max_age_hours=24,
               archive=str(root), min_free_mib=1)
    state = {}

    def audit(now, issue=None):
        nonlocal state
        state, report = maintenance.evaluate(job, state, False, now)
        assert report["alerts"] == ({issue: 1} if issue else {}), report
        return report["events"]

    def current():
        return refresh.previous(conn, dataset, period)

    def update(mode="refresh"):
        return backfill.import_month(conn, dataset, period, root, backfill.Limits(), mode=mode)

    def read(tool, **kwargs):
        args = dict(dataset=dataset.key, source_id=sid, period=period, limit=3)
        reply = call({**args, **kwargs}, "procurement_" + tool)
        assert not reply.get("isError"), reply
        return json.loads(reply["content"][0]["text"])["rows"]

    def verify(body, digest, kind):
        path = root / digest
        assert path.read_bytes() == body and hashlib.sha256(body).hexdigest() == digest
        (member, ordinal, record), = observations(path, dataset, digest)
        assert record["record_kind"] == kind and record["source_id"] == sid
        version = record["version_sha256"]
        row, = read("evidence", version_sha256=version)
        assert (row["archive_sha256"], row["member"], row["ordinal"]) == (digest, member, ordinal)
        assert not read("evidence", version_sha256=version, period="2025-02")
        return version, row

    def awards():
        query = analytics.shape("concentration", dict(dataset=dataset.key, period=period,
                                buyer_scheme="NIF", buyer_identifier="Q123",
                                award_from="2025-01-01", award_to="2025-01-31"))
        rows, imported = analytics.fetch(conn, query)
        assert imported == [period]
        return analytics.observations(rows, query)

    # A single eligible award makes the effect of withdrawal measurable.
    row = entry(sid).replace(
        "<cac:WinningParty><cac:PartyName><cbc:Name>Winner 1</cbc:Name></cac:PartyName></cac:WinningParty>",
        "<cbc:AwardDate>2025-01-01</cbc:AwardDate>")
    original = origin.body = package(row)
    first = update()
    assert first["status"] == "processed"
    old = current()
    citation = verify(original, old.sha, "contract")
    assert len(awards()[0]) == 1
    deadline = old.checked_at + timedelta(hours=24)
    assert not audit(deadline - timedelta(microseconds=1))
    assert audit(deadline, "refresh_due") == [dict(code="refresh_due", event="opened")]
    requests = len(origin.requests)
    assert update("replay")["status"] == "already_processed"
    assert not audit(deadline, "refresh_due")
    assert len(origin.requests) == requests and current() == old
    assert verify(original, old.sha, "contract") == citation
    assert update()["outcome"] == "revalidated"
    baseline = current()
    assert baseline.sha == old.sha and baseline.checked_at > old.checked_at
    assert audit(deadline) == [dict(code="refresh_due", event="resolved")]

    origin.error = 404
    assert update()["status"] == "failed"
    origin.error = None
    audit(deadline, "refresh_failed")
    origin.body, origin.tag = package(entry("other")), '"missing"'
    assert update()["error_code"] == "PACKAGE_INCOMPLETE"
    tombstone = f'<at:deleted-entry xmlns:at="{NS["at"]}" ref="{sid}" when="2025-01-03T00:00:00Z"/>'
    origin.body, origin.tag = package(tombstone.replace("01-03", "01-01")), '"older"'
    assert update()["error_code"] == "PACKAGE_INCOMPLETE"
    assert current() == baseline and not audit(deadline, "refresh_failed")
    assert [r["record_kind"] for r in read("contract")] == ["contract"]
    assert len(awards()[0]) == 1
    print(dataset.key, "expiry, replay, 304, 404, omission and stale withdrawal OK")

    withdrawn = origin.body = package(tombstone)
    origin.tag = '"withdrawn"'
    assert update()["status"] == "processed"
    latest = current()
    assert latest.sha != old.sha
    assert dict(code="refresh_failed", event="resolved") in audit(deadline)
    assert state["versions"][period] == latest.sha
    removal = verify(withdrawn, latest.sha, "withdrawal")
    assert verify(original, old.sha, "contract") == citation
    assert [(r["record_kind"], r["version_sha256"]) for r in read("contract")] == [
        ("withdrawal", removal[0]), ("contract", citation[0])]
    assert awards() == ([], {"withdrawn_latest_source": 1}, 1)
    origin.body, origin.tag = original, '"recycled"'
    rejected = update()
    assert rejected["status"] == "failed" and rejected["error_code"] in (
        "PACKAGE_INCOMPLETE", "PACKAGE_REVERTED"), rejected
    assert current() == latest and not awards()[0]
    audit(deadline, "refresh_failed")
    assert update("replay")["sha256"] == latest.sha and current() == latest
    assert not audit(deadline, "refresh_failed")
    origin.body, origin.tag = withdrawn, latest.etag
    assert update()["outcome"] == "revalidated"
    assert dict(code="refresh_failed", event="resolved") in audit(deadline)
    latest = current()
    assert latest.sha == removal[1]["archive_sha256"]
    print(dataset.key, "withdrawal, analytical exclusion, two original ZIPs and MCP citations OK")

    # A missing original is not an Atom withdrawal or an authorized disposal.
    requests = len(origin.requests)
    for digest, reference, prefix in [(old.sha, citation, "historical_"), (latest.sha, removal, "archive_")]:
        path = root / digest
        held = path.rename(root / "held")
        try:
            missing, corrupt = prefix + "missing", prefix + "corrupt"
            assert audit(deadline, missing) == [dict(code=missing, event="opened")]
            assert not audit(deadline, missing)
            assert read("evidence", version_sha256=reference[0]) == [reference[1]]
            assert current() == latest and not awards()[0]
            if digest == latest.sha:
                assert update("replay")["error_code"] == "NO_OFFICIAL_ARCHIVE"
            else:
                assert update("replay")["sha256"] == latest.sha
                assert not audit(deadline, missing)
                # Independent job with a synthetic disposal declaration.
                decision = dict(period=period, sha256=digest, decision_sha256="a"*64)
                declared = dict(job, historical_removals=[decision])
                maintenance.validate(declared)
                _, report = maintenance.evaluate(declared, {}, False, deadline)
                assert not report["alerts"]
                item, = report["details"]["packages"][0]["historical_archives"]
                assert item == dict(sha256=digest, archive="declared_removed", decision_sha256="a"*64)

            # Same length, wrong content. Keep the intact ZIP aside for restoration.
            body = held.read_bytes()
            path.write_bytes(bytes([body[0] ^ 1]) + body[1:])
            events = audit(deadline, corrupt)
            assert dict(code=missing, event="resolved") in events
            assert dict(code=corrupt, event="opened") in events
            assert read("evidence", version_sha256=reference[0]) == [reference[1]]
            assert current() == latest and not awards()[0]
            if digest == latest.sha:
                assert update("replay")["error_code"] == "ARCHIVE_INTEGRITY"
            else:
                _, report = maintenance.evaluate(declared, {}, False, deadline)
                assert report["alerts"] == {"historical_removal_mismatch": 1, corrupt: 1}
        finally:
            held.rename(path)
        assert audit(deadline) == [dict(code=corrupt, event="resolved")]
        assert state["versions"][period] == latest.sha and current() == latest
        assert awards() == ([], {"withdrawn_latest_source": 1}, 1)
        assert verify(original, old.sha, "contract") == citation
        assert verify(withdrawn, latest.sha, "withdrawal") == removal
    assert len(origin.requests) == requests
    print(dataset.key, "current and historical integrity, offline restoration and withdrawal preserved")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    args = parser.parse_args()
    with psycopg2.connect(os.environ["PROCUREMENT_TEST_DATABASE_URL"]) as db, db.cursor() as cur:
        if not db.info.dbname.endswith("_test"):
            raise SystemExit("requires a disposable _test database")
        cur.execute("SELECT EXISTS (SELECT 1 FROM procurement.batch)")
        if cur.fetchone()[0]:
            raise SystemExit("requires an empty index")
    with server(args.binary.resolve(), ROOT / "tools", os.environ["PROCUREMENT_READ_DATABASE_URL"]) as reader:
        for key in ("placsp_profiles", "placsp_minor"):
            fixture = RefreshTests()
            try:
                fixture.setUp()
                with patch("procurement.inventory.catalogue", side_effect=AssertionError):
                    check(fixture, DATASETS[key], reader)
            finally:
                fixture.doCleanups()
