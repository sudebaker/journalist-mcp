"""Regional audit page locators, no full text in the read index."""
import re
from datetime import datetime

from official_sources.main import norm
from . import reviewed
from .cyl import pdf, spanish, DATE
from .source import check, clean

VERSION = "ocex-1"
BODIES = {"navarra": "Cámara de Comptos de Navarra", "madrid": "Cámara de Cuentas de Madrid"}


TOPICAL = {
    "asturias": "Sindicatura de Cuentas del Principado de Asturias",
    "balears": "Sindicatura de Comptes de les Illes Balears",
    "cataluna": "Sindicatura de Comptes de Catalunya",
    "clm": "Cámara de Cuentas de Castilla-La Mancha",
    "euskadi": "Tribunal Vasco de Cuentas Públicas",
    "galicia": "Consello de Contas de Galicia",
    "andalucia": "Cámara de Cuentas de Andalucía",
    "aragon": "Cámara de Cuentas de Aragón",
    "canarias": "Audiencia de Cuentas de Canarias",
    "valencia": "Sindicatura de Comptes de la Comunitat Valenciana",
}
BODIES.update(TOPICAL)


def scoped_report(key, meta, pages):
    """Reviewed, hash-bound locators, including reports covering multiple years."""
    def verify(i, anchor):
        check(1 <= i <= len(pages) and norm(anchor) and norm(anchor) in norm(pages[i-1]),
              "Revisar página y referencia")
        if meta.get("url_kind") == "official_card":
            return dict(page=i, url=meta["url"], url_kind="official_card")
        return dict(page=i, url=meta["url"] + f"#page={i}")

    scope = verify(meta["scope_page"], meta["scope_anchor"])
    years = meta["years"]
    check(years and sorted(set(years)) == years and
          all(str(y) in meta["scope_anchor"] for y in years), "Ejercicios incompatibles")
    dates = dict(approved=None, signed=None, published=None)
    evidence = {k: meta[k] for k in ("scope_note", "url_kind", "card") if k in meta}
    for field, role in (("approval", "approved"), ("signature", "signed"), ("publication", "published")):
        if field not in meta:
            continue
        when, i, anchor = meta[field]
        evidence[field + "_reference"] = verify(i, anchor)
        match = re.search(DATE, anchor)
        if match:
            parsed = spanish(match[1])
        else:
            numeric = re.search(r"\b\d{2}([/-])\d{2}\1\d{4}\b", anchor)
            check(numeric, "Fecha ausente")
            parsed = datetime.strptime(numeric[0].replace("-", "/"), "%d/%m/%Y").date().isoformat()
        check(parsed == when, "Fecha incompatible")
        dates[role] = parsed
    check(any(dates.values()), "Sin fecha documentada")
    if meta.get("card_approval") and meta["card_approval"] != dates["approved"]:
        evidence["approval_conflict"] = dict(official_card=meta["card_approval"], pdf=dates["approved"],
                                             status="unresolved")
        dates["approved"] = None
    navigation = [dict(heading=h, **verify(j, h)) for j, h in meta["sections"].items()]
    check(0 < len(navigation) <= 10, "Revisar secciones")
    return dict(key=key, authority=key.split(":")[0], subject=meta["subject"], years=years,
                year=years[0] if len(years) == 1 else None, sha256=meta["sha256"], url=meta["url"],
                dates=dates, **evidence,
                period_reference=scope, navigation=navigation, resolution_status="not_verified")


def extract(key, meta, path, reader=pdf):
    authority, number = key.split(":")
    if authority in TOPICAL:
        pages = reader(path, meta["sha256"], 321)
        check(2 <= len(pages) <= 320, "Documento incompleto o excesivo")
        return scoped_report(key, meta, pages)
    pages = reader(path, meta["sha256"], 161)
    check(2 <= len(pages) <= 160, "Documento incompleto o excesivo")
    cover = norm(pages[0])
    check(str(meta["year"]) in cover, "Ejercicio incompatible")
    dates = dict(approved=None, signed=None, published=meta.get("published"))
    if authority == "navarra":
        check("camara de comptos de navarra" in norm(" ".join(pages[:6])) and "informe de fiscalizacion" in norm(pages[1]), "Portada incompatible")
        signature = re.search(r"Fecha Firma: (\d{2}/\d{2}/\d{4})", pages[0])
        check(signature, "Sin fecha de firma")
        dates["signed"] = datetime.strptime(signature[1], "%d/%m/%Y").date().isoformat()
        kind = "report"
    elif authority == "madrid":
        check("camara de cuentas" in cover and "madrid" in cover, "Portada incompatible")
        approved = re.search(r"Aprobado por Acuerdo del Consejo de la Cámara de Cuentas de " + DATE, clean(pages[1]))
        check(approved, "Sin fecha de aprobación")
        dates["approved"] = spanish(approved[1])
        kind = "news_card"
    else:
        raise ValueError("Órgano no admitido")
    hits = []
    for i, body in enumerate(pages, 1):
        for line in body.splitlines():
            match = re.fullmatch(r"[ivx]+\. (conclusiones|recomendaciones(?: mas relevantes)?|"
                                 r"opinion de cumplimiento(?: con salvedades)?)", norm(line))
            if match:
                hits.append(dict(heading=match[1], page=i, url=meta["url"] + f"#page={i}"))
    check(0 < len(hits) <= 10, "Revisar encabezados")
    return dict(meta, key=key, number=number, number_type=kind, authority=authority, dates=dates,
                navigation=hits, resolution_status="not_verified")


def query(path, args):
    authority = args["authority"]
    check(not set(args) - {"authority", "title", "number", "offset"}
          and ("title" in args) != ("number" in args), "Indica solo title o number")
    check(authority in BODIES and (authority not in TOPICAL or "title" in args),
          "Consulta este órgano por title")
    if "title" in args:
        t = args["title"]
        check(isinstance(t, str) and len(t) <= 120 and len(norm(t)) >= 3, "Tema inválido")
    else:
        pattern = r"\d{4}/\d{2}" if authority == "navarra" else r"[1-9]\d{0,5}"
        check(isinstance(args["number"], str) and re.fullmatch(pattern, args["number"]), "Número inválido")

    def selected(key, meta):
        body, number = key.split(":")
        return (body == authority and number == args.get("number", number)
                and norm(args.get("title", "")) in norm(meta["subject"]))

    result = dict(source=authority + ".fiscalizacion", publisher=BODIES[authority], filters=args, parser=VERSION,
                  scope="Muestra parcial. year o years indican ejercicios fiscalizados. Firma, aprobación y publicación son "
                        "fechas distintas. Localizadores de cabeceras en páginas físicas. Sin verificación de "
                        "tramitación parlamentaria, cumplimiento ni responsabilidades.")
    rows, status, missing = reviewed.read(path, "ocex", VERSION, selected,
                                          cover_authority=authority if "title" in args else None)
    if any(row.get("verification") == "cover_only" for row in rows):
        result["scope"] += " cover_only acredita solo identificación documental y ejercicio si consta. Comprueba el parser de cada fila."
        result["parser"] = rows[0]["parser"] if all("parser" in r for r in rows) else "mixed"
    return reviewed.page(result, rows, status, missing, args.get("offset", 0))
