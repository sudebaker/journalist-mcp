"""Pinned operator decision for a single annual PLACSP replacement."""
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import re
from urllib.parse import urlsplit

from . import PARSER_VERSION
from .archive import AcquisitionError, archive_local
from .refresh import previous_row


def _require(ok):
    if not ok:
        raise AcquisitionError("INVALID_REVIEW", "invalid annual correction review")


def _unique(items):
    _require(len(dict(items)) == len(items))
    return dict(items)


def verify_file(path, digest, limit):
    _require(not path.is_symlink() and path.is_file() and 0 < path.stat().st_size <= limit)
    with path.open("rb") as src:
        _require(hashlib.file_digest(src, "sha256").hexdigest() == digest)


@dataclass(frozen=True)
class Review:
    dataset: str
    period: str
    previous: str
    candidate: str
    decision: str
    receipt: str
    evidence: str

    def check(self, cur, dataset, period, sha):
        """Recheck the pinned parent under the same lock as the batch write."""
        _require((self.dataset, self.period, self.candidate) == (dataset.key, period, sha))
        current = previous_row(cur, dataset, period)
        if current is None or current.sha not in (self.previous, sha):
            raise AcquisitionError("STALE_REVIEW", "annual reference changed or missing")
        cur.execute("""SELECT b.batch_id, b.archive_sha256, b.review_sha256,
                              p.archive_sha256, b.parser_version
                       FROM procurement.batch b
                       LEFT JOIN procurement.batch p ON p.batch_id=b.supersedes_batch_id
                       WHERE b.dataset_id=%s AND b.period=%s
                         AND b.acquisition_mode='official' AND b.status='processed'""",
                    (dataset.key, period))
        rows = cur.fetchall()
        # Do not silently settle pre-existing conflicts from legacy importers.
        _require(len({r[1] for r in rows if r[3] is None}) == 1)
        if current.sha == sha:
            _require((current.batch_id, sha, self.decision, self.previous, PARSER_VERSION) in rows)
            return None  # exact idempotent retry
        _require(all(r[1] != sha for r in rows))
        return current.batch_id


def load(dataset, period, sha, proof, log, receipt_pin, decision, decision_pin, evidence):
    _require(dataset.key in ("placsp_profiles", "placsp_minor") and len(period) == 4)
    _require(decision and decision_pin and evidence)
    _require(not decision.is_symlink() and decision.is_file())
    with decision.open("rb") as src:
        raw = src.read(65537)
    _require(len(raw) <= 65536 and hashlib.sha256(raw).hexdigest() == decision_pin)
    doc = json.loads(raw, object_pairs_hook=_unique)
    expected = dict(action="accept_annual_correction", dataset=dataset.key, period=period,
                    candidate_sha256=sha, receipt_sha256=receipt_pin, parser_version=PARSER_VERSION)
    _require(isinstance(doc, dict) and set(doc) == set(expected) | {
        "previous_sha256", "evidence_sha256", "evidence_url", "reviewer", "reason", "reviewed_at"})
    _require(all(doc[k] == v for k, v in expected.items()))
    _require(all(isinstance(v, str) and 0 < len(v.strip()) <= 2048 for v in doc.values()))
    prior, proof_hash = doc["previous_sha256"], doc["evidence_sha256"]
    _require(all(re.fullmatch("[0-9a-f]{64}", s) for s in (prior, proof_hash)))
    _require(len({prior, sha, proof_hash, receipt_pin, decision_pin}) == 5)
    _require(not any(c.isspace() or ord(c) < 32 for c in doc["evidence_url"]))
    url = urlsplit(doc["evidence_url"])
    _require(url.scheme == "https" and url.netloc in {
        "contrataciondelsectorpublico.gob.es", "contrataciondelestado.es", "www.hacienda.gob.es"
    } and url.path.strip("/"))
    reviewed = datetime.fromisoformat(doc["reviewed_at"])
    acquired = datetime.fromisoformat(proof["time"])
    _require(reviewed.tzinfo and acquired.tzinfo and acquired <= reviewed <= datetime.now(timezone.utc))
    verify_file(evidence, proof_hash, 64 * 1024**2)
    verify_file(log, receipt_pin, 1024**2)
    return Review(dataset.key, period, prior, sha, decision_pin, receipt_pin, proof_hash)


def preserve(directory, path, digest):
    size = path.stat().st_size
    archive_local(path, digest, size, directory)
    verify_file(directory / digest, digest, size)
