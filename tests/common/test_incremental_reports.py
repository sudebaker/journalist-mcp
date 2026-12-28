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


def test_public_ids_and_snapshot(archive, tmp_path):
    html = b"""<html><a href="javascript:Abrirobjeto('MLKOB=77')" title="Acuerdo completo"></a>
        <a href="javascript:Abrirobjeto('MLKOB=99&extra')" title="Acuerdo completo"></a></html>"""
    result = discover.discover(archive, "tacpa", lambda *_: (html, None), 2)
    assert result["links"] == 1 and result["sample"][0]["url"].endswith("&MLKOB=77")
    page = tmp_path / "snapshot"
    page.write_text('<html><a href="?search=900001"></a><a href="?search=900002"></a></html>')
    result = discover.discover(archive, "balears", never, 1, page)
    assert result["status"] == result["sample"][0]["origin"] == "local_snapshot"
    after = result["sample"][0]["candidate"]
    assert discover.pending(archive, "balears", 1, after)["sample"][0]["url"].endswith("900002")
    with pytest.raises(ValueError):
        discover.stage(archive, "balears", after, tmp_path, never)


def test_oarc_single_attachment_and_no_mixed_listing(archive, tmp_path):
    import json
    host = "https://www.contratacion.euskadi.eus"
    path = "/es/contenidos/resolucion_oarc/999_2026/es_def/"
    card = host + "/w32-kpeoarc" + path + "index.shtml"
    pdf = host + "/webkpe00-kpeoarc" + path + "adjuntos/test.pdf"

    def scan(*urls):
        data = json.dumps([dict(urlFichaResolucion=u) for u in urls]).encode()
        return discover.discover(archive, "oarc", lambda *_: (data, None), 1)

    assert scan(card, "https://other.invalid/")["pending"] == 0
    result = scan(card, card)
    assert result["new"] == result["links"] == 1
    key = result["sample"][0]["candidate"]
    calls = []

    canonical = card.replace("/w32-kpeoarc/", "/webkpe00-kpeoarc/")

    def fetch(url, *_):
        calls.append(url)
        if url == canonical:
            return ("".join(f'<a href="{u}">link</a>' for u in urls) + "</html>").encode(), None
        assert url == pdf
        return PDF, None

    urls = [pdf, pdf.replace("test", "another")]
    with pytest.raises(ValueError):
        discover.stage(archive, "oarc", key, tmp_path, fetch)
    assert calls == [canonical]
    urls = [pdf, pdf.replace("999_", "888_"), pdf.replace("test", "%2e%2e%2fother")]
    assert discover.stage(archive, "oarc", key, tmp_path, fetch)["url"] == pdf
    assert discover.stage(archive, "oarc", key, tmp_path, never)["bytes"] == 0
    assert discover.pending(archive, "oarc", 1)["sample"][0]["staged_sha256"] == digest(PDF)


def test_tacgal_only_single_complete_pdf(archive, tmp_path):
    html = b'<a id="999111" class="descargaDocumento" href="#"></a></html>'
    key = discover.discover(archive, "tacgal", lambda *_: (html, None), 1)["sample"][0]["candidate"]
    boundary = b"--synthetic-test"
    body = (boundary + b'\r\nContent-Disposition: form-data; name="file"; filename="test.pdf"\r\n'
            b'Content-Type: application/pdf\r\n\r\n' + PDF + b'\r\n' + boundary + b'--\r\n')
    for bad in (body[:-4], body + body):
        with pytest.raises(ValueError):
            discover.stage(archive, "tacgal", key, tmp_path, lambda *_: (bad, None))
    result = discover.stage(archive, "tacgal", key, tmp_path, lambda *_: (body, None))
    assert result["wire_sha256"] == digest(body) and result["sha256"] == digest(PDF)
    assert (tmp_path / (digest(body) + ".multipart")).read_bytes() == body


def test_stage_next_one_per_run(archive, tmp_path, monkeypatch, capsys):
    import json
    html = b'<a href="/informe/demo/"></a></html>'
    assert discover.discover(archive, "clm", lambda *_: (html, None), 1)["sample"][0]["manual"]
    prefix = "/sites/default/files/assets/files/informes/Informe"
    page = ("".join(f'<a href="{prefix}{n}.pdf"></a>' for n in (701, 702)) + "</html>").encode()
    discover.discover(archive, "navarra", lambda *_: (page, None), 1)
    monkeypatch.setattr(sys, "argv", ["discover", "navarra", str(tmp_path / "index.db"),
                                     "--stage-next", "--root", str(tmp_path)])
    calls = []

    def fetch(url, *_):
        calls.append(url)
        return PDF, None

    monkeypatch.setattr(discover, "fetcher", lambda _: fetch)
    for expected in ("review_required", "review_required", "no_unstaged_candidate"):
        assert discover.main() == 0
        assert json.loads(capsys.readouterr().out)["status"] == expected
    assert len(calls) == 2 and calls[0] != calls[1]


def test_tacrc_snapshot_accepts_reviewed_url_but_not_external_links(archive, tmp_path):
    reviewed_url = next(v["url"] for k, v in discover.catalog("appeals").items() if k.startswith("tacrc:"))
    page = tmp_path / "public.html"
    page.write_text(f'<a href="{reviewed_url}"></a><a href="https://other.invalid/file.pdf"></a></html>')
    result = discover.discover(archive, "tacrc", never, 1, page)
    assert result["links"] == 1 and result["new"] == result["pending"] == 0


def test_oarc_history_rejects_mixed_years_without_losing_queue(archive, tmp_path):
    import json

    def scan(year, *keys):
        prefix = "https://www.contratacion.euskadi.eus/w32-kpeoarc/es/contenidos/resolucion_oarc/"
        data = json.dumps([dict(urlFichaResolucion=f"{prefix}8_{key}/es_def/index.shtml",
                                numResolucion=f"008/{year}") for key in keys]).encode()
        return discover.discover(archive, "oarc", lambda *_: (data, None), 2, year=year)

    first = scan(2023, 2023)
    assert first["new"] == scan(2024, 2024)["pending"] == 1
    assert scan(2023, 2023)["new"] == 0
    failed = scan(2023, 2023, 2024)
    assert failed["new"] is None and failed["pending"] == 1
    assert discover.pending(archive, "oarc", 5)["pending"] == 2
    with pytest.raises(ValueError):
        discover.stage(archive, "oarc", first["sample"][0]["candidate"], tmp_path, never, year=2024)
    with pytest.raises(ValueError):
        discover.discover(archive, "oarc", never, 1, year=2050)


def test_tarccyl_follows_only_published_next_and_checks_page(archive):
    from audit_reports.listings import listing
    base = listing("tarccyl", 2024)[0]
    link = base + "/resolucion-7-2024.ficheros/1-Resolucion7.pdf"
    body = (f'<span class="cmNavPage">1</span><a href="{link}">PDF</a>'
            f'<a href="{base}.nodos,10,10">2</a></html>').encode()
    calls = []

    def get(url, *_):
        calls.append(url)
        return body, None

    page = discover.discover(archive, "tarccyl", get, 1, year=2024)
    assert page["next_page"] == 2 and page["new"] == 1
    retry = discover.discover(archive, "tarccyl", get, 1, year=2024, page=2)
    assert retry["status"] == "failed" and retry["pending"] == 1
    assert calls == [base, base + ".nodos,10,10"]
    assert archive.execute("SELECT year,page,next_page FROM scan_views ORDER BY checked").fetchall() == [
        (2024, 1, 2), (2024, 2, None)]


def test_tacrc_public_capture_normalizes_text_without_admitting_external(archive, tmp_path):
    from urllib.parse import unquote
    page = tmp_path / "list.html"
    raw = "/TACRC/Resoluciones/Año 2024/Recurso 0001-2024 (Res 1) 01-01-2024.pdf"
    page.write_text(f'<a href="{raw}"></a><a href="https://example.org{raw}"></a></html>')
    result = discover.discover(archive, "tacrc", never, 1, page)
    assert result["status"] == "local_snapshot" and result["links"] == 1
    assert unquote(result["sample"][0]["url"]) == "https://www.hacienda.gob.es" + raw


def test_publication_filter_tracks_actual_view_not_file_name(archive, tmp_path):
    link = "/sites/default/files/assets/files/informes/informeDemo2021.pdf"
    html = f"""<input name="field_fecha_publicacion_value" value="2024">
        <a href="?field_fecha_publicacion_value=2024&amp;page=0" aria-current="page">1</a>
        <a href="?field_fecha_publicacion_value=2024&amp;page=1">2</a>
        <time datetime="2024-06-02"></time><a href="{link}">PDF</a></html>""".encode()
    get = lambda *_: (html, None)
    result = discover.discover(archive, "navarra", get, 1, year=2024)
    assert result["year_basis"] == "publication" and result["next_page"] == 2
    assert discover.discover(archive, "navarra", get, 1, year=2024)["new"] == 0
    assert discover.discover(archive, "navarra", get, 1, year=2025)["status"] == "failed"
    assert discover.discover(archive, "navarra", get, 1, year=2024, page=2)["status"] == "failed"
    assert discover.pending(archive, "navarra", 1, year=2024)["pending"] == 1
    assert discover.pending(archive, "navarra", 1, year=2025)["pending"] == 0
    with pytest.raises(ValueError):
        discover.stage(archive, "navarra", result["sample"][0]["candidate"], tmp_path, never, year=2025)


def test_discrepant_title_is_not_automatically_selected(archive):
    body = b"""<input name="field_res_num_fecha_fecha_value" value="2023-01-01">
        <input name="field_res_num_fecha_fecha_value_1" value="2023-12-31">
        <li class="page-item simp-el active"><span class="page-link">1</span></li>
        <a href="/sites/default/files/2026-03/ResolucionDemo.pdf">Demo 999/2024</a>
        <time datetime="2023-12-12"></time></html>"""
    result = discover.discover(archive, "tarc_an", lambda *_: (body, None), 1, year=2023)
    assert result["title_year_conflicts"] == 1
    assert result["sample"][0]["title_year_conflict"] == 2024
    assert discover.pending(archive, "tarc_an", 1, unstaged=True)["sample"][0]["manual"]
    mixed = body.replace(b"2023-12-12", b"2024-01-03")
    assert discover.discover(archive, "tarc_an", lambda *_: (mixed, None), 1, year=2023)["new"] is None


def test_historical_capture_no_claim_of_portal_query(archive, tmp_path):
    path = tmp_path / "list.html"
    path.write_text('<a href="/admin/uploads/if-demo.pdf"></a></html>')
    result = discover.discover(archive, "madrid", never, 1, path)
    assert result["listing"] is None and result["status"] == "local_snapshot"
    assert result["sample"][0]["origin"] == "local_snapshot"
    assert "year" not in result and "page" not in result


@pytest.mark.parametrize("source,page,marker,link", [
    ("tacgal", 46, '<li class="active page-item"><span class="page-link">46<', '<a class="descargaDocumento" id="999111"></a>'),
    ("tacpn", 20, 'title="Página 20 de 50"', '<a href="/documents/880958/1690342/Acuerdo+demo.pdf/' + "a"*36 + '"></a>'),
    ("galicia", 2, '<li class="pager-current">2</li>', '<a href="/sites/consello_de_contas/files/contents/documents/2024/Demo.pdf"></a>'),
    ("cyl", 2, '<span class="cmNavPage">2</span>', '<a href="/es/informes/informes/demo"></a>'),
])
def test_archive_pagination_rejects_repeated_view(archive, source, page, marker, link):
    def get(*_):
        return (f'<html>{marker} {link}</html>'.encode(), None)

    assert discover.discover(archive, source, get, 1, page=page)["new"] == 1
    result = discover.discover(archive, source, get, 1, page=page+1)
    assert result["status"] == "failed" and result["pending"] == 1


def test_directory_scope_dedup_empty_and_mismatched_selector(archive, tmp_path):
    link = "https://camaradecuentasclm.es/wp-content/uploads/2026/04/synthetic.pdf"

    def scan(selected, total, body):
        html = (f'<select name="ocex"><option selected value="{selected}">A</option></select>'
                '<select name="ano"><option selected value="2024">2024</option></select>'
                f'Total Informes: {total}</h3>{body}</html>').encode()
        return discover.discover(archive, "clm", lambda *_: (html, None), 2, year=2024)

    entries = f'<a href="{link}">pdf</a>' * 2 + '<a href="https://other.invalid/doc.pdf">external</a>'
    assert scan(12, 1, entries)["status"] == "failed"
    result = scan(22, 2, entries)
    assert (result["year_basis"], result["links"], result["directory_reports"]) == ("asocex_listing", 1, 2)
    assert not result["sample"][0]["manual"]
    assert scan(22, 2, entries)["new"] == 0
    assert scan(22, 0, entries)["status"] == "failed"
    empty = scan(22, 0, "")
    assert empty["status"] == "empty_directory_view" and empty["pending"] == 1
    assert discover.stage(archive, "clm", result["sample"][0]["candidate"], tmp_path,
                          lambda *_: (PDF, None), year=2024)["url"] == link


def test_euskadi_only_report_column(archive):
    base = "https://hkee-tvcp.eus/wp-content/uploads/"
    html = (f'<div id="00000-2024"><table><th>Informes publicados en 2024</th><th>Informe</th>'
            f'<tr><td>Texto</td><td><a href="{base}report.pdf">pdf</a></td>'
            f'<td><a href="{base}other.pdf">otro</a></td></tr></table></html>').encode()
    result = discover.discover(archive, "euskadi", lambda *_: (html, None), 1, year=2024)
    assert result["links"] == 1 and result["sample"][0]["url"] == base + "report.pdf"


def test_public_search_form_fixed_scope_and_page(archive):
    def get(url, tag, limit, *, form):
        assert form == {"anioDesde": 2024, "anioHasta": 2024}
        assert url.endswith("?page=2")
        return (b'<input name="anioDesde" value="2024"/><input name="anioHasta" value="2024"/>'
                b'<div data-paginaactual="2" data-totalpaginas="3">'
                b'<a href="/export/sites/portal/repositorio2/INFORME/2024/I90000.pdf"></a></html>', None)

    result = discover.discover(archive, "estado", get, 1, year=2024, page=2)
    assert result["next_page"] == 3 and result["new"] == 1
    with pytest.raises(ValueError):
        discover.discover(archive, "estado", never, 1, page=2)


def test_cjex_rejects_foreign_form_and_discards_session(archive):
    from audit_reports.archives import PREFIX
    calls = []

    def get(url, *args, **kwargs):
        calls.append(url)
        return f'<form action="https://other.invalid/"><input name="{PREFIX}numResolucionRecursos"></form>'.encode(), None

    get.clear_session = lambda: calls.append("closed")
    result = discover.discover(archive, "cjex", get, 1, year=2024)
    assert result["status"] == "failed" and calls == [discover.LISTINGS["cjex"][0], "closed"]


def test_tacpa_page_requires_matching_block(archive):
    body = (b'Documentos 101 a 200 de 220 <a href="?docs=201-300&x=1">Next</a>'
            b"""<a href="javascript:Abrirobjeto('MLKOB=77')" title="Acuerdo completo"></a></html>""")
    result = discover.discover(archive, "tacpa", lambda *_: (body, None), 1, page=2)
    assert result["next_page"] == 3 and result["listed_total"] == 220
    assert discover.discover(archive, "tacpa", lambda *_: (body, None), 1, page=3)["status"] == "failed"


def test_tacpc_mixed_dates_do_not_admit(archive):
    def get(url, tag, limit, *, form):
        assert form["chpae_resolucion_fecharesolucion_es_dt_d"] == "01/01/2024"
        return (b'<a href="/cmsgob1/export/sites/hacienda/contratacion/tacp/TACP_2024/demo.pdf"></a>'
                b'<span class="doc-date">01-02-2024</span><span class="doc-date">03-01-2025</span></html>', None)

    assert discover.discover(archive, "tacpc", get, 1, year=2024)["new"] is None
