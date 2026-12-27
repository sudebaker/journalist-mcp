import json
from pathlib import Path
import sqlite3
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from local_accounts.main import query
from local_accounts.source import extract, release, read_zip, VERSION
from common.release_archive import digest, initialize


def records():
    inventory = [dict(id=str(n), idente=str(n), codbdgel=f"0100{n}AA000", codente=f"0100{n}AA000",
                      nombreppal=f"Río {n}", estado="C" if n < 4 else "E") for n in range(1, 5)]
    economic = dict(id="1", cdcta="2   ", tipreig="G", imported="300.01", importer="0",
                    importel="", importec="-2.5")
    return inventory, economic


def archive(path):
    inventory, row = records()
    payload = json.dumps(extract(inventory, [row]))
    db = sqlite3.connect(path)
    try:
        initialize(db)
        fields = ("2024", release("2024")["sha256"], VERSION)
        db.execute("INSERT INTO editions VALUES(?,?,?,?,?)", (*fields, payload, digest(payload.encode())))
        db.execute("INSERT INTO checks(scope,sha,parser,checked,status) VALUES(?,?,?,'2026-01-01','accepted')", fields)
        db.commit()
    finally:
        db.close()


def test_selection(tmp_path):
    path = tmp_path / "local"
    archive(path)
    args = dict(year="2024", name="rio")
    first = query(path, args)
    assert first["next_offset"] == 3 and first["local_matches"] == 4
    assert first["results"][0]["chapters"]["2"] == dict(final_appropriation="300.01",
        recognized_obligations="0.00", net_payments=None, closed_year_payments="-2.50")
    assert query(path, dict(args, offset=3))["results"][0]["status"] == "no_consolidated_data"
    assert query(path, dict(args, chapter="9"))["results"][0]["status"] == "chapter_not_reported"
    assert query(path, dict(args, name="otro"))["status"] == "not_in_inventory"
    for extra in [dict(year="2025"), dict(code="01001AA000"), dict(chapter="12"), dict(offset=True)]:
        with pytest.raises(ValueError):
            query(path, dict(args, **extra))


def test_avoid_subtotals_and_duplicates():
    inventory, row = records()
    dependent = dict(inventory[0], idente="99")
    result = extract([*inventory, dependent], [row, dict(row, cdcta="21"), dict(row, tipreig="I")])
    assert len(result) == 4 and list(result["1"]["chapters"]) == ["2"]
    for rows, data in [(inventory, [row, row]), (inventory * 2, [row]), (inventory, [dict(row, imported="1,2")])]:
        with pytest.raises(ValueError):
            extract(rows, data)


def test_integrity(tmp_path):
    path = tmp_path / "sample"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("../bad", b"fixture")
    meta = release("2024")
    with pytest.raises(ValueError, match="Original"):
        read_zip(path, meta)
    with pytest.raises(ValueError, match="ZIP"):
        read_zip(path, dict(meta, sha256=digest(path.read_bytes())))


def test_admission_reuse_and_rollback(tmp_path, monkeypatch):
    from local_accounts import ingest
    import local_accounts.source as source

    path = tmp_path / "fixture.zip"
    meta = release("2024")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(meta["member"], b"synthetic")
    meta.update(sha256=digest(path.read_bytes()), member_sha256=digest(b"synthetic"), principals=1, chapters=1)
    monkeypatch.setattr(ingest, "release", lambda _: meta)
    inv, row = records()
    monkeypatch.setattr(source, "export", lambda _, t, n: inv[:1] if t == "tb_inventario" else [row])
    db = sqlite3.connect(":memory:")
    try:
        assert ingest.admit(db, "2024", path) == "accepted 1"
        assert ingest.admit(db, "2024", tmp_path / "missing") == "reused"
        meta["sha256"] = "0" * 64
        with pytest.raises(ValueError):
            ingest.admit(db, "2024", path)
        assert db.execute("SELECT COUNT(*) FROM editions").fetchone() == (1,)
    finally:
        db.close()
