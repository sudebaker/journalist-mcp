"""Offline selection. The registry describes evidence, never runtime permissions."""
import json
from pathlib import Path
import sys
import unicodedata

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project

REGISTRY = Path(__file__).with_name("registry.yaml")
FILTERS = {"topic", "territory", "period", "measure", "id"}
COMMUNITIES = (
    "Andalucía", "Aragón", "Asturias", "Illes Balears", "Canarias", "Cantabria",
    "Castilla y León", "Castilla-La Mancha", "Cataluña", "Comunitat Valenciana",
    "Extremadura", "Galicia", "Comunidad de Madrid", "Región de Murcia", "Navarra",
    "Euskadi", "La Rioja",
)


def norm(text):
    text = unicodedata.normalize("NFD", text.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def validate(args):
    if not isinstance(args, dict) or args.keys() - FILTERS - {"limit", "offset", "facets"}:
        raise ValueError("Filtros desconocidos. Consulta el esquema de official_sources.")
    for key in FILTERS & args.keys():
        value = args[key]
        if not isinstance(value, str) or not norm(value) or len(value) > 80:
            raise ValueError(f"{key} requiere texto de 1 a 80 caracteres.")
    for key, low, high in (("limit", 1, 10), ("offset", 0, 10000)):
        if key in args and (type(args[key]) is not int or not low <= args[key] <= high):
            raise ValueError(f"{key} requiere un entero entre {low} y {high}.")
    if type(args.get("facets", False)) is not bool:
        raise ValueError("facets requiere un booleano.")


def select(args, catalog):
    validate(args)
    filters = {k: norm(v) for k, v in args.items() if k in FILTERS}
    areas = {norm(x) for x in COMMUNITIES}
    records = []
    rejected = []
    for row in catalog["entries"]:
        if any(norm(row[k]) != filters[k] for k in ("topic", "id") if k in filters):
            continue
        if "measure" in filters and filters["measure"] not in map(norm, row["measures"]):
            continue
        territory = filters.get("territory")
        shared = row["territory"] == "CCAA" and territory in areas
        if territory and norm(row["territory"]) != territory and not shared:
            continue
        cuts = [c for c in row.get("reviewed_cuts", [])
                if not territory or norm(c["territory"]) == territory or territory == "ccaa"]
        period = filters.get("period")
        relevant = [c for c in cuts if not period or period in (c["period"], c["period"][:4])]
        restricted = row.get("cut_measures", [])
        if filters.get("measure") in map(norm, restricted) and not relevant:
            continue
        reviewed = [c for c in relevant if c["period"] == period]
        mismatch = bool(period and not reviewed and period != norm(row["period"] or ""))
        if mismatch and "period_range" in row:
            first, last = row["period_range"]
            if not (len(filters["period"]) == 4 and filters["period"].isascii()
                    and filters["period"].isdigit() and first <= filters["period"] <= last):
                continue
        if mismatch and row["period"] and not row.get("multi_period"):
            continue
        if row["status"] == "rechazada":
            rejected.append({"id": row["id"], "reason": row["limitation"]})
            continue
        gaps = []
        if shared:
            gaps.append("selector_autonomico")
        if mismatch:
            gaps.append("periodo_sin_verificar")
        item = {**catalog["defaults"], **row, "gaps": gaps}
        item.pop("link_kind", None)
        if "reviewed_cuts" in row:
            item["reviewed_cuts"] = relevant
            if not relevant:
                item["measures"] = [m for m in row["measures"] if m not in restricted]
        records.append(item)

    records.sort(key=lambda r: (bool(r["gaps"]), r["status"] != "muestra", r["id"]))
    output = {
        "catalog_version": catalog["version"], "checked": catalog["checked"],
        "filters": {k: args[k] for k in sorted(filters)},
        "scope": "Catálogo parcial. period es la referencia revisada. gaps señala límites. Usar related_tools solo si tools/list las autoriza.",
        "period_unverified_count": sum("periodo_sin_verificar" in r["gaps"] for r in records),
        "total_sources": len(records), "excluded_count": len(rejected),
        "excluded_sample": rejected[:3], "next_offset": None,
    }
    if args.get("facets"):
        facets = {k: sorted({r[k] for r in records if r[k]}) for k in ("topic", "period", "territory")}
        if "territory" in filters and records:
            facets["territory"] = [args["territory"]]
        elif "CCAA" in facets["territory"]:
            facets["territory"] = sorted(set(facets["territory"]).union(COMMUNITIES))
        facets["measure"] = sorted({m for r in records for m in r["measures"]})
        return dict(output, facets=facets)
    offset = args.get("offset", 0)
    end = offset + args.get("limit", 5)
    page = records[offset:end]
    if end < len(records):
        output["next_offset"] = end
    status = "partial" if page else ("empty_page" if records else "no_catalog_match")
    if not records:
        output["hint"] = "Revisa facets sin filtros y prueba el ámbito España o Estado. Sin coincidencia en este catálogo parcial."
    return dict(output, status=status, results=page, offset=offset)


def main():
    request = json.load(sys.stdin)
    response = {"request_id": request.get("request_id", "")}
    try:
        catalog = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
        kinds = {r["id"]: r.get("link_kind", "directory") for r in catalog["entries"]}
        result = project("official_sources", lambda a: select(a, catalog), request.get("arguments", {}), kinds)
        response.update(success=True, content=[{"type": "text", "text": json.dumps(result, ensure_ascii=False)}])
    except ValueError as exc:
        response.update(success=False, error={"code": "INVALID_ARGUMENT", "message": str(exc)})
    print(json.dumps(response, ensure_ascii=False))


if __name__ == "__main__":
    main()
