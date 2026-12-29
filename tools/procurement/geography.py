"""Spain, NUTS 2024. Keys 01–52 follow INE province order, not NUTS order."""
import re

_CODES = """211 421 521 611 411 431 531/532/533 511 412 432 612 522 422
613 111 423 512 614 424 212 615 241 616 413 513 230 112 300 617 620
220 113 120 414 704/705/708 114 415 703/706/707/709 130 416 618 417 514
242 425 523 418 213 419 243 630 640""".split()
PROVINCES = {f"{i:02}": ["ES"+code for code in codes.split("/")]
             for i, codes in enumerate(_CODES, 1)}
REGIONS = {codes[0][:4] for codes in PROVINCES.values()}


def validate(q, error):
    if q["geo_role"] not in ("buyer", "execution") or q["geo_area"] not in (REGIONS | PROVINCES.keys()):
        raise error("geo_role and a Spanish province or region are required")
    if q.get("geo_city") and q["geo_area"] not in PROVINCES:
        raise error("select the province for a municipality")
    if q.get("nuts") or q.get("modifications_only") or len(q["periods"]) != 1:
        raise error("geographic search needs a single package without execution_nuts or modifications_only")


def scoped(sql, params, q):
    area = q["geo_area"]
    if q["geo_role"] == "buyer":
        locations = "SELECT 'buyer' AS origin, NULL::text AS lot_id, v.buyer->'location' AS loc"
        test = """loc->>'country_code'='ES' AND loc->>'postal_zone' ~ '^[0-9]{5}$'
                  AND left(loc->>'postal_zone',2)=ANY(%s)"""
        params.append([p for p, codes in PROVINCES.items() if p == area or codes[0][:4] == area])
    else:
        locations = """SELECT 'project' AS origin, NULL::text AS lot_id, loc
          FROM jsonb_array_elements(v.project->'execution_locations') AS loc
          UNION ALL
          SELECT 'lot', lot->>'lot_id', loc FROM jsonb_array_elements(v.lots) AS lot
          CROSS JOIN LATERAL jsonb_array_elements(lot->'execution_locations') AS loc"""
        test = """coalesce(loc->>'country_code','ES')='ES'
                  AND loc->>'country_subentity_code'=ANY(%s)"""
        params.append(PROVINCES.get(area) or [area] + [n for c in PROVINCES.values()
                                                       for n in c if n.startswith(area)])
    if q.get("geo_city"):
        normalized = "translate(lower(regexp_replace(trim({}), '[[:space:]]+', ' ', 'g')), 'áéíóúü', 'aeiouu')"
        test += " AND "+normalized.format("loc->>'city'")+"="+normalized.format("%s::text")
        params.append(q["geo_city"])
    return f"""SELECT v.*, hits.matched_locations
    FROM ({sql} OFFSET 0) v CROSS JOIN LATERAL (
      SELECT jsonb_agg(jsonb_build_object('origin',origin,'lot_id',lot_id,'location',loc)
                       ORDER BY origin,lot_id,loc) AS matched_locations
      FROM ({locations}) places WHERE {test}
    ) hits WHERE hits.matched_locations IS NOT NULL"""


# A place on one lot cannot establish the location of another winner.
WINNER_SCOPE = """AND EXISTS (
    SELECT 1 FROM jsonb_array_elements(v.matched_locations) m
    WHERE m->>'origin' IN ('buyer','project')
       OR (nullif(m->>'lot_id','') = outcome->>'lot_id'
           AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(outcome->'awarded_projects') p
                           WHERE p->>'lot_id' IS DISTINCT FROM outcome->>'lot_id'))
)"""
