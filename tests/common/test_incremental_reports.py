from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import discover, reviewed, sync
from common.release_archive import digest

PDF = b"%PDF-1.6\nreviewed\n%%EOF"
META = dict(url="https://example.org/report.pdf", sha256=digest(PDF))


def never(*args, **kwargs):
    pytest.fail("unexpected network or extraction")


@pytest.fixture
def archive(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / "index.db")) as db:
        sync.setup(db)
        monkeypatch.setattr(reviewed, "catalog", lambda _: {"demo": META})
        yield db


def extract(key, meta, path):
    assert digest(path.read_bytes()) == meta["sha256"]
    return dict(key=key, sha256=meta["sha256"])


def test_refresh_preserves_accepted_edition_and_versions(archive, tmp_path):
    adapter = SimpleNamespace(VERSION="v1", extract=extract)

    def run(get, mode="refresh"):
        return sync.run_one(archive, tmp_path, "ocex", "demo", META, adapter, mode, get)

    def status():
        return reviewed.read(tmp_path / "index.db", "ocex", "v1", lambda *_: True)[0][0]

    def original(url, tag):
        assert tag is None
        return PDF, '"v1"'

    def unchanged(url, tag):
        assert tag == '"v1"'
        return None, tag

    assert run(original, "fill")["status"] == "accepted"
    accepted = status()["accepted_at"]
    adapter.extract = never
    assert run(never, "fill")["requests"] == 0
    assert run(unchanged)["bytes"] == 0
    assert status()["accepted_at"] == accepted
    assert run(lambda *_: (PDF[:-5], None))["status"] == "failed"
    assert status()["source_status"] == "failed"
    changed = PDF.replace(b"reviewed", b"modified")
    assert run(lambda *_: (changed, '"v2"'))["status"] == "review_required"
    assert sync.cached(tmp_path, digest(changed)).read_bytes() == changed
    assert run(never, "fill")["status"] == "reused"
    assert status()["source_status"] == "review_required"
    assert status()["accepted_at"] == accepted
    assert run(lambda *_: (PDF, None))["bytes"] == len(PDF)
    assert status()["source_status"] == "verified"
    adapter.VERSION, adapter.extract = "v2", extract
    assert run(never, "fill")["status"] == "accepted"
    assert archive.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 2
    sync.cached(tmp_path, digest(PDF)).write_bytes(b"bad")
    assert run(never, "fill")["status"] == "failed"


def test_compound_report_and_manual_card(archive, tmp_path):
    adapter = SimpleNamespace(VERSION="v1", extract=never)
    meta = dict(report=META, erratum=dict(META, sha256="d"*64))
    result = sync.run_one(archive, tmp_path, "cyl", "1", meta, adapter, "fill", lambda *_: (PDF, None))
    assert result["status"] == "review_required"
    assert archive.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 0
    result = sync.run_one(archive, tmp_path, "ocex", "demo", dict(META, url_kind="official_card"),
                          adapter, "refresh", never)
    assert result["status"] == "manual"


def test_unstable_listing_is_append_only(archive):
    def scan(ids, suffix=b"</html>"):
        body = "".join(f'<a href="/informe/2025-{n}/">card</a>' for n in ids)
        body += '<a href="https://other.invalid/informe/2025-1/">foreign</a>'
        return discover.discover(archive, "asturias", lambda *_: (body.encode() + suffix, None), 2)

    assert scan([1, 2, 2])["new"] == 2
    assert scan([2, 3])["new"] == 1
    assert scan([4], b"")["status"] == "failed"
    assert scan([])["new"] is None
    r = scan([2])
    assert (r["pending"], r["new"], len(r["sample"])) == (3, 0, 2)


def test_transport_rejects_weak_304_and_partial_200(monkeypatch):
    @contextmanager
    def response(url, **kw):
        assert not kw["allow_redirects"]
        yield fake

    monkeypatch.setattr(sync, "sleep", lambda _: None)
    fake = SimpleNamespace(status_code=304, headers={"ETag": 'W/"one"'}, iter_content=lambda _: [PDF])
    with sync.requests.Session() as session:
        monkeypatch.setattr(session, "get", response)
        get = sync.fetcher(session)
        with pytest.raises(ValueError):
            get(META["url"], '"one"')
        fake.headers = {"ETag": '"one"'}
        assert get(META["url"], '"one"') == (None, '"one"')
        fake.status_code = 200
        fake.headers = {"Content-Length": str(len(PDF)+1)}
        with pytest.raises(ValueError):
            get(META["url"], None)
        fake.headers = {}
        with pytest.raises(ValueError):
            get(META["url"], None, 4)
        assert get(META["url"], None) == (PDF, None)


def test_stage_one_unreviewed_candidate_is_private(archive, tmp_path):
    link = ("https://www.gobiernodecanarias.org/cmsgob1/export/sites/hacienda/contratacion/tacp/"
            "TACP_2024/synthetic.pdf")
    html = f'<html><a href="{link}">test</a></html>'.encode()
    candidate = discover.discover(archive, "tacpc", lambda *_: (html, None), 1)["sample"][0]["candidate"]
    first = discover.stage(archive, "tacpc", candidate, tmp_path, lambda *_: (PDF, None))
    assert first["status"] == "review_required" and first["bytes"] == len(PDF)
    assert discover.stage(archive, "tacpc", candidate, tmp_path, never)["bytes"] == 0
    assert not archive.execute("SELECT 1 FROM editions").fetchone()
    with pytest.raises(ValueError):
        discover.stage(archive, "tacpc", candidate + 1, tmp_path, never)
