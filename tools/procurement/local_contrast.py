"""One-way evidence bridge, from published buyer NIF to BDGEL to CONPREL."""
from collections import Counter
import os
import re

from .query import RecoverableQueryError

FIELDS = {"accounts_province", "accounts_year", "accounts_chapter"}


def validate(tool, args, q):
    if not FIELDS.intersection(args):
        return
    if (tool != "party" or q.get("role") != "buyer" or q.get("scheme") != "NIF"
            or q["include_local_unverified"] or args.get("accounts_province") not in ("09", "47")
            or args.get("accounts_year") != "2024"
            or args.get("accounts_chapter") not in tuple("123456789")):
        raise RecoverableQueryError("Contraste local: buyer, NIF, paquetes oficiales, accounts_province 09/47, "
                                    "accounts_year 2024 y accounts_chapter 1–9 en texto")
    value = q["identifier"]
    if not re.fullmatch(r"P[0-9]{7}[A-J]", value) or value[1:8] == "0000000":
        raise RecoverableQueryError("El contraste requiere NIF de corporación local tipo P")
    products = [int(x) * (1 if i % 2 else 2) for i, x in enumerate(value[1:8])]
    control = -sum(v//10 + v%10 for v in products) % 10
    if value[-1] != "JABCDEFGHI"[control]:
        raise RecoverableQueryError("Control de NIF local incorrecto")
    q.update({k: args[k] for k in FIELDS})


def compare(q, rows):
    from local_accounts import registry_query, main
    from .analytics import day as award_day

    year, chapter = q["accounts_year"], q["accounts_chapter"]
    number, province = q["identifier"], q["accounts_province"]
    counts = Counter(examined=0, in_year=0, excluded_versions=0)
    usable = []
    out = dict(status="no_eligible_observation", coverage="partial", page_versions=len(rows),
               source_ids=len({r["source_id"] for r in rows}), result_counts=counts,
               filters=dict(province=province, nif=number, year=year, chapter=chapter),
               registry=dict(status="not_queried"), accounts=dict(status="not_queried"),
               scope="Solo versiones de esta página. Las posiciones de rows y results empiezan en cero. "
                     "Paquete de publicación y fecha de adjudicación son distintos. La provincia selecciona "
                     "el registro, no la ejecución. El NIF identifica la entidad fiscal, no la unidad compradora. "
                     "CONPREL es el capítulo de toda la entidad consolidada. No acredita imputación, "
                     "pago del contrato, vigencia histórica ni irregularidad. No sumar versiones o lotes.")
    for i, row in enumerate(rows):
        ids = {(v.get("scheme"), v.get("value")) for v in (row.get("buyer") or {}).get("identifiers", [])
               if v.get("scheme") in ("NIF", "CIF", "VAT")}
        if row.get("record_kind") != "contract" or ids != {("NIF", number)}:
            counts["excluded_versions"] += 1
            continue
        for j, r in enumerate(row.get("results") or []):
            counts["examined"] += 1
            if not r.get("winners"):
                counts["no_winner"] += 1
                continue
            day = award_day(r.get("award_date"))
            if day is None:
                counts["unknown_date"] += 1
                continue
            if str(day.year) != year:
                counts["other_year"] += 1
                continue
            counts["in_year"] += 1
            usable.append((i, j, day.isoformat()))
    if not usable:
        return out
    # Do not query accounts for ambiguous tax IDs, adjacent companies or disambiguation by name.
    reg = registry_query.query(os.getenv("BDGEL_ARCHIVE"), dict(view="registry", province=province, cif=number),
                               lambda _: dict(status="not_queried", results=[]))
    out["registry"] = {k: reg[k] for k in ("status", "observed", "parser", "local_matches", "checked_at")
                       if k in reg}
    out["registry"]["reference"] = reg["references"]["inventory"]
    candidates = reg["results"]
    out["registry"]["sample"] = [{k: r[k] for k in ("code", "cif", "name", "inventory_index",
                                                     "registered", "dissolved")} for r in candidates]
    if reg["status"] != "available" or reg.get("local_matches") != 1 or len(candidates) != 1:
        return dict(out, status="ambiguous_registry" if reg.get("local_matches", 0) > 1 else "unresolved_registry")
    entity = candidates[0]
    if entity["cif"] != number or not entity["code"].startswith(province):
        return dict(out, status="identifier_conflict")
    links = []
    for i, j, day in usable:
        if ((entity["registered"] and day < entity["registered"]) or
                (entity["dissolved"] and day >= entity["dissolved"])):
            counts["date_conflict"] += 1
            continue
        if len(links) < 20:
            links.append(dict(row=i, result=j, award_date=day,
                              pointer=f"/rows/{i}/results/{j}",
                              same_label=rows[i]["buyer"].get("name") == entity["name"]))
    counts["compatible"] = counts["in_year"] - counts["date_conflict"]
    out.update(evidence=links, truncated=len(links) < counts["compatible"])
    if not links:
        return dict(out, status="date_conflict")
    response = main.query(os.getenv("LOCAL_ACCOUNTS_ARCHIVE"), dict(code=entity["code"], year=year, chapter=chapter))
    out["accounts"] = {k: response[k] for k in ("status", "reference", "admitted_at", "parser", "currency",
                                                "local_matches") if k in response}
    if response["status"] != "available" or response.get("local_matches") != 1:
        return dict(out, status="registry_only")
    item, = response["results"]
    if item["code"] != entity["code"]:
        return dict(out, status="identifier_conflict")
    out["accounts"].update(entity=item, same_registry_label=entity["name"] == item["name"])
    return dict(out, status="linked_context" if item["status"] == "reported" else "linked_without_chapter",
                basis=["PLACSP.buyer.NIF = BDGEL.cif", "BDGEL.code = CONPREL.code"])
