import sqlite3
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from budget_execution import extract, store
from budget_execution.main import query
from official_sources.main import REGISTRY, select


def fixture():
    rows = [[None] * 9 for _ in range(10)]
    rows[2][0] = "Comunidad Autónoma de Andalucía"
    rows[4][0] = "Ejercicio 2025: Enero (Datos acumulados)"
    rows[6][0] = "Unidad: miles de euros y porcentajes"
    rows[9] = ["", "Créditos iniciales", "Modificaciones de crédito", "Créditos totales", "",
               "Compromisos de gasto", "Obligaciones reconocidas", "Pagos ejercicio corriente", "Cerrados"]
    rows += [[f"{i}. Categoría", 10, -1, 9, 0, 7, 6, 5, 800] for i in range(1, 10)]
    rows.append(["TOTAL GASTOS", 90, -9, 81, 0, 63, 54, 45, 7200])
    return rows, dict(territory="Andalucía", source="hacienda.cimca", period="2025-01",
                      url="https://serviciostelematicosext.hacienda.gob.es/test?comunidad=01&ejercicio=2025&periodo=Enero")


def test_chapters():
    rows, release = fixture()
    table = extract.parse_rows(rows, release)
    assert table["rows"]["total"]["values"]["pagos"] == "45"
    assert table["rows"]["1"]["values"]["modificaciones"] == "-1"
    rows[10][7] = "-"
    assert extract.parse_rows(rows, release)["chapter_sum_minus_total"]["pagos"] is None


@pytest.mark.parametrize("index,col,value", [(10, 0, "2. Otro"), (10, 2, None), (6, 0, "EUR"),
                                            (2, 0, "Otra"), (4, 0, "Enero"), (9, 7, "Cerrados"),
                                            (19, 7, 46), (10, 2, "=SUM(B2)")])
def test_bad_publication(index, col, value):
    rows, release = fixture()
    rows[index][col] = value
    with pytest.raises(ValueError):
        extract.parse_rows(rows, release)


def test_archive_recovery(tmp_path, monkeypatch):
    path = tmp_path / "cuts.db"
    db = sqlite3.connect(path)
    rows, release = fixture()
    args = dict(territory="Andalucía", period="2025-01")
    release["sha256"] = store.digest(b"v1")
    monkeypatch.setattr("budget_execution.main.releases", lambda: [release])
    fake = Mock(return_value=dict(sheet="Test", **extract.parse_rows(rows, release)))
    monkeypatch.setattr(extract, "extract", fake)
    fetch = Mock(return_value=b"v1")
    assert store.admit(db, release, fetch) == "accepted"
    assert store.admit(db, release, fetch) == "reused"
    fetch.assert_called_once()
    fake.assert_called_once()
    with pytest.raises(ValueError):
        store.admit(db, release, lambda: b"v2", True)
    previous = query(path, args)
    assert previous["status"] == "last_good" and previous["values"]["pagos"] == "45"
    assert store.admit(db, release, fetch, True) == "refreshed"
    assert query(path, args)["status"] == "available"
    new = dict(release, sha256=store.digest(b"v2"))
    monkeypatch.setattr("budget_execution.main.releases", lambda: [new])
    assert query(path, args)["status"] == "last_good"
    assert query(path, args)["sha256"] == release["sha256"]
    store.admit(db, new, lambda: b"v2")
    assert query(path, args)["sha256"] == new["sha256"]
    assert db.execute("SELECT COUNT(*) FROM originals").fetchone()[0] == 2
    db.execute("UPDATE originals SET body=x'00'")
    db.commit()
    assert query(path, args)["status"] == "unavailable"
    db.close()


def test_catalog_cut_links():
    catalog = yaml.safe_load(REGISTRY.read_text())
    for row in store.releases():
        args = dict(territory=row["territory"], period=row["period"], measure="pagos")
        result = select(args, catalog)
        assert any(r["id"] == row["source"] and r["reviewed_cuts"] for r in result["results"])


def test_igae_skips_articles_and_uses_published_total():
    rows = [[None] * 9 for _ in range(3)]
    rows[0][8] = "Miles de euros"
    rows[1][0] = "Presupuesto de gastos\nEstado de ejecución. Por artículos\nHasta el 28 de febrero"
    rows[1][4:7] = ["Gastos comprometidos (4)", "Obligaciones reconocidas netas (5)", "Pagos realizados (6)"]
    rows[2][1:4] = ["Iniciales (1)", "Modificaciones (2)", "Definitivos (3)"]
    rows += [[f"{i}. Categoría", 10, -1, 9, 7, 6, 5, 1, 3] for i in range(1, 10)]
    rows.append(["11. Artículo", 10, -1, 9, 7, 6, 5, 1, 3])
    rows.append(["TOTALES", 90, -9, 81, 63, 54, 46, 8, 27])
    release = dict(source="igae.estado.2025", territory="Estado", period="2025-02")
    result = extract.parse_rows(rows, release)
    assert result["rows"]["total"]["values"]["pagos"] == "46"
    assert result["chapter_sum_minus_total"]["pagos"] == "-1"
    with pytest.raises(ValueError):
        extract.parse_rows(rows, dict(release, period="2025-03"))


def test_replay_without_network(tmp_path, monkeypatch):
    db = sqlite3.connect(tmp_path / "replay.db")
    _, release = fixture()
    release["sha256"] = store.digest(b"original")
    monkeypatch.setattr(extract, "extract", lambda *_: {"sheet": "synthetic"})
    store.admit(db, release, lambda: b"original")
    monkeypatch.setattr(store, "VERSION", "changed")
    assert store.admit(db, release, lambda: pytest.fail("unexpected download")) == "replayed"
    assert db.execute("SELECT COUNT(*) FROM editions").fetchone()[0] == 2
    db.close()


def test_region_identity_and_footnotes():
    rows, release = fixture()
    rows[9][5] = "Compromisos de gasto (*) (B)"
    assert extract.parse_rows(rows, release)["published_labels"]["compromisos"].endswith("(*) (B)")
    for url in (release["url"].replace("01", "00"), release["url"] + "&comunidad=01",
                release["url"].replace("Enero", "Abril"), release["url"].replace("01", "02")):
        with pytest.raises(ValueError):
            extract.parse_rows(rows, dict(release, url=url))
    rows[9][5] = "Compromisos de gasto (ejercicio cerrado)"
    with pytest.raises(ValueError):
        extract.parse_rows(rows, release)


def test_all_communities_match_catalog_and_tool():
    from official_sources.main import COMMUNITIES
    from budget_execution.regions import REGIONS, region_title
    assert {region[0] for region in REGIONS.values()} == set(COMMUNITIES)
    tool = yaml.safe_load((Path(store.__file__).parent / "tool.yaml").read_text())
    assert set(tool["input_schema"]["properties"]["territory"]["enum"]) == set(COMMUNITIES) | {"Estado"}
    catalog = yaml.safe_load(REGISTRY.read_text())
    item = next(x for x in catalog["entries"] if x["id"] == "hacienda.cimca")
    releases = [r for r in store.releases() if r["source"] == item["id"]]
    keys = {(r["territory"], r["period"]) for r in releases}
    assert len(keys) == len(releases) == len({r["sha256"] for r in releases})
    assert keys == {(c["territory"], c["period"]) for c in item["reviewed_cuts"]}
    assert {(a, m) for a in COMMUNITIES for m in ("2026-09", "2026-10")} <= keys
    for release in releases:
        region_title(release, extract.MONTHS[int(release["period"][-2:]) - 1])


def test_unresolved_notes_do_not_explain_themselves():
    from budget_execution.main import missing_markers
    report = {"published_labels": {"inicial": "Créditos (*) (B)"},
              "notes": {"Ejecución Gastos!A24": "(*) Ver notas", "Notas Aclaratorias!A10": "(B) Estimación"}}
    assert missing_markers(report) == ["(*)"]
    report["notes"]["Notas Aclaratorias!A11"] = "(*) Prórroga"
    assert not missing_markers(report)
