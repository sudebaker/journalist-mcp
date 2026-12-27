"""Regional audit page locators, no full text in the read index."""
import re
from datetime import datetime

from official_sources.main import norm
from . import reviewed
from .cyl import pdf, spanish, DATE
from .source import check, clean

VERSION = "ocex-1"
BODIES = {"navarra": "Cámara de Comptos de Navarra", "madrid": "Cámara de Cuentas de Madrid"}


def extract(key, meta, path, reader=pdf):
    authority, number = key.split(":")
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
                  scope="Muestra parcial. year es ejercicio fiscalizado. Firma, aprobación y publicación son "
                        "fechas distintas. Localizadores de cabeceras en páginas físicas. Sin verificación de "
                        "tramitación parlamentaria, cumplimiento ni responsabilidades.")
    return reviewed.page(result, *reviewed.read(path, "ocex", VERSION, selected), args.get("offset", 0))
