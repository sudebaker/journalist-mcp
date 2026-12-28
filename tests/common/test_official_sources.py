import json
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from official_sources.main import REGISTRY, select
from official_sources.inspect_metadata import check, endpoint, MAX_BYTES

CAT = yaml.safe_load(REGISTRY.read_text())
ROWS = {r["id"]: r for r in CAT["entries"]}


def query(**kwargs):
    return select(kwargs, CAT)


def test_integrity():
    assert len(ROWS) == len(CAT["entries"])
    for row in ROWS.values():
        assert row["url"].startswith("https://")
        assert row["status"] in {"muestra", "selector", "rechazada"}
        assert all(row[k] for k in ("topic", "territory", "measures", "limitation",
                                    "unit", "date_basis", "publisher", "format"))
        if row.get("adapter"):
            assert endpoint(row).startswith("https://")
            assert row["metadata_version"] and row["license"]


def test_exact_scope():
    result = query(topic="PRESUPUESTOS", territory="Navarra", measure="pagos", period="2026")
    assert [r["format"] for r in result["results"]] == ["CSV", "XLSX"]
    assert not query(territory="Canarias", measure="pagos", period="2023")["results"]
    assert not query(measure="convenios colectivos")["results"]
    assert not query(territory="Ayuntamiento de Madrid", topic="convenios")["results"]
    assert query(territory="Comunitat Valenciana", topic="convenios")["excluded_count"] == 1
    assert not query(id="valencia.convenios.2018")["results"]
    assert query(territory="Cataluña", topic="convenios", period="1982")["results"][0]["format"] == "JSON"
    assert query(territory="Cataluña", topic="convenios", period="2024")["period_unverified_count"] == 1
    assert not query(territory="Navarra", measure="pagos", period="2025")["results"]
    assert not query(territory="Ceuta", topic="presupuestos")["results"]
    assert query(territory="Aragon", topic="presupuestos")["results"][0]["gaps"] == ["selector_autonomico"]
    assert not query(territory="Aragón", topic="presupuestos", period="2009")["results"]
    assert query(territory="Aragón", facets=True)["facets"]["territory"] == ["Aragón"]
    assert "Aragón" in query(facets=True)["facets"]["territory"]


def test_pages():
    ids = []
    offset = 0
    while offset is not None:
        page = query(limit=3, offset=offset)
        ids.extend(r["id"] for r in page["results"])
        offset = page["next_offset"]
        assert len(ids) <= len(ROWS)
    assert len(ids) == len(set(ids)) == page["total_sources"]
    assert query(offset=100)["status"] == "empty_page"


@pytest.mark.parametrize("args", [{"limit": 11}, {"offset": -1}, {"limit": True},
                                  {"period": 2025}, {"url": "https://example.org"}, {"id": ""}])
def test_bad_request(args):
    with pytest.raises(ValueError):
        select(args, CAT)


def mock_http(payload, code=200):
    session = MagicMock()
    resp = session.get.return_value.__enter__.return_value
    resp.status_code = code
    resp.iter_content.return_value = [json.dumps(payload).encode()]
    return session


def test_metadata_adapters():
    row = ROWS["navarra.gastos.2026"]
    resource = dict(id=row["resource"], format="CSV", url=row["url"])
    data = dict(name=row["dataset"], state="active", resources=[resource],
                metadata_modified=row["metadata_version"], license_id=row["license"])
    payload = dict(success=True, result=data)
    http = mock_http(payload)
    assert check(row, http)["status"] == "metadata_match"
    assert http.get.call_args.kwargs["allow_redirects"] is False
    data["resources"].append(resource)
    with pytest.raises(ValueError):
        check(row, mock_http(payload))
    row = ROWS["cataluna.convenios"]
    changed = dict(id=row["dataset"], columns=[{}], rowsUpdatedAt=1, licenseId=row["license"])
    assert check(row, mock_http(changed))["status"] == "review_required"
    for session in (mock_http({}, 302), mock_http("x" * MAX_BYTES)):
        with pytest.raises(ValueError):
            check(row, session)
    with pytest.raises(ValueError):
        endpoint(dict(row, url="https://example.org/"))


def test_regional_sources_have_document_queries():
    for topic, expected in (("fiscalización", 14), ("recursos contractuales", 11)):
        result = query(topic=topic, limit=10)
        assert result["total_sources"] == expected
        rows = result["results"] + query(topic=topic, offset=result["next_offset"])["results"]
        assert len({r["id"] for r in rows}) == expected
        for row in rows:
            assert row["status"] == "muestra"
            assert row["related_tools"] and "directorio" not in row["measures"]
            if "directory" in row:
                assert row["example_query"] and row["url"] != row["directory"]


def test_multi_year_report_not_indexed_by_signature():
    for year in ("2023", "2024"):
        hit = query(id="clm.fiscalizacion", period=year)["results"]
        assert len(hit) == 1 and not hit[0]["gaps"]
    assert not query(id="clm.fiscalizacion", period="2026")["results"]
