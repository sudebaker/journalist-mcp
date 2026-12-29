"""Deterministic synthetic PLACSP packages, receipts and human review fixtures."""
import hashlib
import json
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from test_acquisition import entry, feed
from procurement import PARSER_VERSION, annual


def edition(fixture, dataset, revision, amount, *, identifier=None):
    root = fixture.root
    fixture.ds = dataset
    fixture.file = root / f"{revision}.zip"
    fixture.log = root / f"{revision}.jsonl"
    row = entry(identifier=identifier or f"fixture:{dataset.key}", amount=amount)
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


def approval(dataset, original, candidate, evidence):
    return dict(action="accept_annual_correction", period="2024", dataset=dataset.key,
                parser_version=PARSER_VERSION, previous_sha256=original[3],
                candidate_sha256=candidate[3], receipt_sha256=candidate[2],
                evidence_url="https://www.hacienda.gob.es/fixture",
                evidence_sha256=hashlib.sha256(evidence.read_bytes()).hexdigest(),
                reviewer="test-reviewer", reason="Synthetic correction of lot 1",
                reviewed_at="2025-02-01T00:00:00+00:00")


def write_decision(path, document):
    path.write_text(json.dumps(document, sort_keys=True))
    return hashlib.sha256(path.read_bytes()).hexdigest()
