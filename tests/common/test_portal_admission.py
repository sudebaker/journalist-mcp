from contextlib import closing
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from audit_reports import admission, balears, discover, ocex
from procurement_appeals import bibliography, main

CARD = "https://www.sindicaturaib.org/transparencia/informes?search=987654"
TITLE = "Informe 812/2025 de las cuentas del Instituto de Pruebas en el periodo 2022-2024"
LINK = "https://www.hacienda.gob.es/TACRC/Resoluciones/Año 2025/Recurso 0812-2024 MU 5-2024 (Res 963) 28-02-2025.pdf"
PDF = b"%PDF-1.6\nsynthetic\n%%EOF"
HEAD = ("Recurso nº 812/2024 C.A. Región de Murcia 5/2024 Resolución nº 963/2025 Sección 2ª "
        "RESOLUCIÓN DEL TRIBUNAL ADMINISTRATIVO CENTRAL DE RECURSOS CONTRACTUALES "
        "En Madrid, a 28 de febrero de 2025. VISTO el recurso")
END = ("ESTE TRIBUNAL, en sesión celebrada el día de la fecha ACUERDA:\n"
       "Primero. Estimar parcialmente el recurso interpuesto. Segundo. Notificar.")


def never(*args, **kwargs):
    pytest.fail("unexpected network or extraction")


def card():
    return dict(url=CARD, title=TITLE, fields=["Fecha aprobación: 15/01/2025",
                                              "Ejercicio Inicial: 2022", "Ejercicio Final: 2024"])


def test_card_requires_explicit_browser_and_keeps_scope(tmp_path, monkeypatch):
    with closing(sqlite3.connect(":memory:")) as q, closing(sqlite3.connect(tmp_path/"o")) as db:
        item = discover.discover(q, "balears", never, 1, reference=CARD)["sample"][0]
        assert item["origin"] == "operator_reference"
        key = item["candidate"]
        assert discover.discover(q, "balears", never, 1, reference=CARD)["reference_candidate"] == key
        with pytest.raises(ValueError, match="browser_required"):
            discover.stage(q, "balears", key, tmp_path, never)
        monkeypatch.setattr(balears, "download", lambda url: (balears.metadata(url, card()), PDF))
        staged = discover.stage(q, "balears", key, tmp_path, never, browser=True)
        row, = admission.candidates(q, "balears", 0, 1)
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: [TITLE.replace("812", "813")])
        with pytest.raises(ValueError, match="cover_mismatch"):
            admission.process("balears", row, tmp_path, db)
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: [TITLE])
        assert admission.process("balears", row, tmp_path, db)["status"] == "accepted"
        result = ocex.query(tmp_path/"o", dict(authority="balears", title="instituto de pruebas"))
        hit, = result["results"]
        assert hit["years"] == [2022, 2023, 2024] and hit["year"] is None
        assert hit["citation"] == CARD and hit["dates"]["approved"] is None
        assert hit["card_approval"] == "2025-01-15"
        monkeypatch.setattr(admission.cyl, "pdf", never)
        monkeypatch.setattr(balears, "download", never)
        assert not discover.stage(q, "balears", key, tmp_path, never, browser=True)["bytes"]
        assert admission.process("balears", row, tmp_path, db)["status"] == "reused"
        (tmp_path/(staged["card_sha256"]+".card")).write_bytes(b"corrupt")
        with pytest.raises(ValueError, match="changed_card"):
            admission.process("balears", row, tmp_path, db)


def test_card_language_and_ambiguity(tmp_path):
    title = "Informe 22/2025 del Compte general de l’Ajuntament de Prova corresponent a l’exercici 2024"
    raw = dict(url=CARD, title=title, fields=["Data aprovació: 10/01/2025",
                                             "Exercici Inicial: 2024", "Exercici Final: 2024"])
    key = balears.bind(tmp_path, CARD, "a"*64, balears.metadata(CARD, raw))
    assert balears.identify(tmp_path, CARD, "a"*64, key, title.replace("’", "'"))["year"] == 2024
    with pytest.raises(ValueError, match="wrong_card"):
        balears.receipt(tmp_path, CARD, "b"*64, key)
    with pytest.raises(ValueError):
        balears.metadata(CARD+"1", raw)
    raw["fields"].append("Exercici Final: 2023")
    with pytest.raises(ValueError, match="ambiguous_card"):
        balears.metadata(CARD, raw)


@pytest.mark.parametrize("reference", [LINK.replace("www.hacienda.gob.es", "example.invalid"),
                                       LINK+"?redirect=x", LINK.replace("0812", "%2F812"),
                                       CARD+"#report"])
def test_disallowed_references(reference):
    with closing(sqlite3.connect(":memory:")) as q:
        source = "balears" if reference.startswith(CARD) else "tacrc"
        assert discover.discover(q, source, never, 1, reference=reference)["status"] == "failed"
        assert not admission.candidates(q, source, 0, 1)


def test_tacrc_snapshot_is_only_a_pointer(tmp_path, monkeypatch):
    path = tmp_path/"list.html"
    path.write_text(f'<html><a href="{LINK}">otro número</a></html>')
    with closing(sqlite3.connect(":memory:")) as q, closing(sqlite3.connect(tmp_path/"a")) as db:
        item = discover.discover(q, "tacrc", never, 1, snapshot=path)["sample"][0]
        assert not admission.candidates(q, "tacrc", 0, 1)
        discover.stage(q, "tacrc", item["candidate"], tmp_path, lambda *_: (PDF, None))
        row, = admission.candidates(q, "tacrc", 0, 1)
        monkeypatch.setattr(admission.cyl, "pdf", lambda *_: [HEAD, END])
        admission.process("tacrc", row, tmp_path, db, review_orders=True)
        data = main.query(tmp_path/"a", dict(tribunal="tacrc", resolution="963/2025"))
        hit, = data["results"]
        assert hit["discovery_origin"] == "local_snapshot" and hit["acquisition"] == "official_pdf"
        assert hit["appeal"] == "812/2024" and hit["decided"] == "2025-02-28"
        assert data["document_reviews"][0]["finding"] == "partially_upheld"
        assert hit["outcome"] is None


@pytest.mark.parametrize("old,new", [("963", "964"), ("812", "811"), ("5/2024", "6/2024"),
                                     ("28 de", "27 de"), ("CENTRAL", "REGIONAL")])
def test_tacrc_disagreement(old, new):
    with pytest.raises(ValueError):
        bibliography.identify("tacrc", LINK, HEAD.replace(old, new))


def test_exact_candidate_does_not_skip_to_later_document(tmp_path, monkeypatch, capsys):
    queue = tmp_path/"q.db"
    with closing(sqlite3.connect(queue)) as db:
        item = discover.discover(db, "tacrc", never, 1, reference=LINK)["sample"][0]
        discover.discover(db, "tacrc", never, 1, reference=LINK.replace("963", "964"))
        discover.stage(db, "tacrc", item["candidate"]+1, tmp_path, lambda *_: (PDF, None))
    monkeypatch.setattr(admission, "process", never)
    monkeypatch.setattr(sys, "argv", ["admission", "tacrc", str(queue), str(tmp_path),
                                      "--candidate", str(item["candidate"])])
    assert admission.main() == 1
    assert "no_staged_candidate" in capsys.readouterr().out
