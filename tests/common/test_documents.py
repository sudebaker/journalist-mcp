from pathlib import Path
import sys
import pytest
import yaml

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))
from common.documents import envelope, project

A, B = "a"*64, "b"*64
URL = "https://example.org/item"


def report(**extra):
    row = dict(key="region:1", url=URL, sha256=A, verification="cover_only", page=1)
    row.update(extra)
    return envelope("audit_reports", dict(results=[row], status="partial"))["items"][0]


def test_document_version_and_withdrawal():
    original = report()
    assert original["digest"]["applies_to_get"] and original["verification"] == "cover_only"
    changed = report(sha256=B)
    assert changed["id"] == original["id"] and changed["version"] != original["version"]
    stale = report(source_status="review_required")
    assert stale["state"] == "last_good" and stale["version"] == A
    withdrawn = report(source_status="withdrawn")
    assert withdrawn["url"] is None and not withdrawn["digest"]["applies_to_get"]
    assert withdrawn["original_unavailable_reason"] == "withdrawn"
    assert report(url="https://x@example.org/file")["url"] is None


def test_indirect_and_missing():
    card = report(url_kind="official_card")
    assert card["kind"] == "card" and not card["digest"]["applies_to_get"]
    assert card["digest"]["of"] == "report"
    row = dict(number="2024/9/1", sha256=A, documents={"descarrega_annex_1": URL}, version="v1")
    registry, agreement, annex = envelope("administrative_agreements", dict(
        results=[row], status="partial"))["items"]
    assert registry["version"] == A and registry["record_version"] == "v1"
    assert agreement["original_unavailable_reason"] == "not_published_in_record"
    assert annex["kind"] == "annex" and annex["digest"] is agreement["digest"] is None


def test_budget_reference_is_not_a_loaded_cut():
    row = dict(source="x", period="2024-01", territory="Test", url=URL, sha256=A)
    entry = envelope("budget_execution", dict(row, status="not_imported"))["items"][0]
    assert entry["state"] == "manifest_only"
    d = envelope("budget_execution", dict(row, status="available", sheet="A", cells={"x": "B7"}))
    assert d["items"][0]["locator"] == dict(sheet="A", cells={"x": "B7"})
    assert envelope("budget_execution", dict(status="outside_reviewed_scope"))["items"] == []


def test_catalog_kinds_and_opt_in():
    registry = yaml.safe_load((TOOLS / "official_sources/registry.yaml").read_text())
    for row in registry["entries"]:
        if row["status"] != "rechazada":
            assert row["link_kind"] in ("original", "directory", "card")
    with pytest.raises(ValueError):
        project("official_sources", lambda a: pytest.fail(), dict(include_documents="true"))
    assert project("official_sources", dict, dict(include_documents=False, limit=1)) == {"limit": 1}


def test_review_does_not_replace_decision():
    row = dict(key="court:1", issuer="court", sha256=A, url=URL, decision_page=3)
    note = dict(key="court:2", issuer="court", sha256=B, url=URL+"2", page=1)
    first, second = envelope("procurement_appeals", dict(
        results=[row], document_reviews=[note], status="partial"))["items"]
    assert first["role"] == "decision" and second["role"] == "review"
    assert second["record"] == "/document_reviews/0" and second["version"] == B
