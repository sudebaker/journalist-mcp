"""Bounded discovery by exact company NIF and municipal buyer NIF."""
from collections import defaultdict
import os
import re
import time

from . import analytics as a, bdns_scope
from .company_research import call_tool
from .query import CONTRACT_DATASETS, RecoverableQueryError, integer, string

REQUIRED = {"datasets", "periods", "buyer_postal_province", "execution_nuts", "date_from", "date_to"}
GRANT_LIMIT = 5


def parse(args):
    if not isinstance(args, dict) or REQUIRED - args.keys() or args.keys() - REQUIRED - {"min_authorities", "limit", "cursor", "bdns_mode"}:
        raise RecoverableQueryError("use the documented discovery fields")
    datasets = args["datasets"]
    if (not isinstance(datasets, list) or not 1 <= len(datasets) <= 3
            or any(x not in CONTRACT_DATASETS for x in datasets) or len(set(datasets)) != len(datasets)):
        raise RecoverableQueryError("select distinct PLACSP contract datasets")
    province = string(args, "buyer_postal_province", True, 2)
    nuts = string(args, "execution_nuts", True, 5)
    if not re.fullmatch("0[1-9]|[1-4][0-9]|5[0-2]", province) or not re.fullmatch("ES[A-Z0-9]{3}", nuts):
        raise RecoverableQueryError("provide Spanish buyer postal province and execution NUTS 3 independently")
    queries = [a.shape("concentration", dict(dataset=ds, periods=args["periods"], execution_nuts=nuts,
                                             award_from=args["date_from"], award_to=args["date_to"]))
               for ds in sorted(datasets)]
    scope = dict(datasets=sorted(datasets), periods=queries[0]["periods"], execution_nuts=nuts,
                 buyer_postal_province=province, date_from=args["date_from"], date_to=args["date_to"],
                 min_authorities=integer(args, "min_authorities", 2, 2, 10))
    scope["bdns_mode"] = bdns_scope.route(args)
    return scope, queries, integer(args, "limit", 3, 1, 5), string(args, "cursor", maxlen=80)


def municipality(buyer, province):
    loc = buyer.get("location") or {}
    postal = loc.get("postal_zone") or ""
    # The PLACSP hierarchy also contains subordinate local entities.
    parents = buyer.get("parent_names") or []
    name = buyer.get("name") or ""
    if ("Ayuntamientos" not in parents or loc.get("country_code") != "ES"
            or not re.search(r"\bAyuntamiento\b", name, re.I)
            or re.search(r"entidad local menor|junta vecinal", " ".join([name, *parents]), re.I)
            or not re.fullmatch(province + "[0-9]{3}", postal)):
        return None
    ids = {(i.get("scheme"), i.get("value")) for i in buyer.get("identifiers", [])
           if i.get("scheme") in ("NIF", "CIF", "VAT")}
    if len(ids) != 1:
        return None
    scheme, value = ids.pop()
    if scheme == "NIF" and re.fullmatch(r"P[0-9]{7}[A-J]", value or ""):
        return value


def add_channel(groups, rows, q, province):
    records = {(sid, sha): rec for sid, sha, _, rec in rows}
    awards, exclusions, _ = a.observations(rows, q)
    for award in awards:
        buyer = award["buyer"] or {}
        authority = municipality(buyer, province)
        scheme, number = award["supplier"]
        rec = records[award["source_id"], award["version_sha256"]]
        winner = rec["results"][award["result_index"] - 1]["winners"][0]
        ids = {(i.get("scheme"), i.get("value")) for i in winner["identifiers"]}
        if not authority or scheme != "NIF" or not a.corporate_number(number) or ids != {("NIF", number)}:
            exclusions["outside_municipal_or_fiscal_scope"] = exclusions.get("outside_municipal_or_fiscal_scope", 0) + 1
            continue
        # A buyer may have several contracting offices, channels and lots.
        by_channel = groups[number][authority]
        evidence = dict(a.ref(award), dataset=q["dataset"], buyer_nif=authority,
                        buyer_name=buyer.get("name"), postal_zone=buyer["location"]["postal_zone"],
                        supplier_name=winner.get("name"))
        by_channel.setdefault(q["dataset"], evidence)
    return exclusions


def grants(number, scope, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0.2:
        return {"status": "not_queried", "reason": "deadline"}
    args = dict(target=number, target_type="nif", date_from=scope["date_from"],
                date_to=scope["date_to"], count=GRANT_LIMIT)
    env = {key: os.environ[key] for key in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE", "HTTPS_PROXY",
           "https_proxy", "NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy") if key in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    data, error = call_tool("bdns_search", args, timeout=min(4, remaining), env=env)
    return check_grants(number, scope, data, error)


def check_grants(number, scope, data, error=None):
    records = (data or {}).get("results")
    if error or not isinstance(records, list):
        return dict(status="unavailable", reason=error or "invalid_response")
    matches = {}
    disputed = set()
    rejected = 0
    for row in records[:GRANT_LIMIT]:
        if not isinstance(row, dict) or not isinstance(row.get("metadata"), dict):
            rejected += 1
            continue
        meta = row["metadata"]
        title = row.get("title") or ""
        code = meta.get("codConcesion")
        day = row.get("date")
        identifiers = re.findall(r"(?<![A-Z0-9])[A-Z][0-9]{7}[0-9A-Z](?![A-Z0-9])", title.upper())
        if (row.get("official") is not True or row.get("source") != "BDNS"
                or meta.get("title_source") != "beneficiario" or identifiers != [number]
                or not title.upper().startswith(number)
                or not code or not meta.get("record_lookup_url") or not a.day(day)
                or not scope["date_from"] <= day <= scope["date_to"]):
            rejected += 1
            continue
        grant = dict(codConcesion=code, beneficiary=title, date=day, amount=meta.get("importe"),
                     grantor=meta.get("nivel3"), record_lookup_url=meta["record_lookup_url"])
        if scope.get("bdns_mode") == "local":
            grant.update({key: meta.get(key) for key in ("snapshot", "captured_at", "version_sha256",
                         "page_sha256", "numeroConvocatoria", "fechaAlta", "currency", "bdns_id", "last_modified", "impact_region_id")})
        if matches.setdefault(code, grant) != grant:
            disputed.add(code)
    for code in disputed:
        del matches[code]
    return dict(status="explicit_fiscal_match" if matches else "unconfirmed" if records else "no_match_in_sample",
                limit_reached=len(records) >= GRANT_LIMIT, rejected=rejected, conflicting_codes=len(disputed),
                retrieved_at=data.get("retrieved_at"), grants=list(matches.values()))


def sample(buyers):
    # Same version/result in multiple channels is one observation with several origins.
    unique = {}
    for key in sorted(buyers)[:10]:
        for dataset, item in buyers[key].items():
            identity = (item["source_id"], item["version_sha256"], item["result_index"])
            if identity not in unique:
                unique[identity] = {k: v for k, v in item.items() if k != "dataset"}
                unique[identity]["datasets"] = []
            unique[identity]["datasets"].append(dataset)
    return list(unique.values())


def discover(conn, request, deadline):
    scope, queries, limit, cursor = request
    groups = defaultdict(lambda: defaultdict(dict))
    coverage = []
    for q in queries:
        channel = dict(dataset=q["dataset"], status="unavailable")
        coverage.append(channel)
        if time.monotonic() + 5 > deadline:
            channel.update(status="not_queried", reason="deadline")
            continue
        try:
            rows, imported, packages = a.fetch(conn, q, with_manifest=True, municipal=True)
        except RecoverableQueryError:
            channel["reason"] = "scope_too_large"
            continue
        except Exception:
            channel["reason"] = "read_failed_or_timeout"
            continue
        missing = sorted(set(q["periods"]) - set(imported))
        channel.update(imported=imported, missing=missing, manifest_sha256=a.canonical_sha256(packages))
        if not imported:
            channel["reason"] = "no_imported_packages"
            continue
        channel.update(status="partial" if missing else "requested_packages_processed",
                       exclusions=add_channel(groups, rows, q, scope["buyer_postal_province"]))
    ranked = sorted((n for n in groups if len(groups[n]) >= scope["min_authorities"]),
                    key=lambda n: (-len(groups[n]), n))
    start = 0
    if cursor:
        if not re.fullmatch(r"[a-f0-9]{64}:[1-9][0-9]{0,5}", cursor):
            raise RecoverableQueryError("invalid cursor")
        start = int(cursor.split(":")[1])
        if start >= len(ranked):
            raise RecoverableQueryError("cursor outside selection")
    page = []
    selected = ranked[start:start + limit]
    local = scope["bdns_mode"] == "local"
    key = [scope, coverage, [(n, groups[n]) for n in ranked]]
    if local:
        grant_scope, local_data = bdns_scope.batch(ranked, scope["date_from"], scope["date_to"],
                                                   GRANT_LIMIT, deadline, page=(start, limit))
        if "matched_companies" in grant_scope:
            selected = list(local_data)
        key.append([grant_scope.get(k) for k in ("coverage", "days_sha256", "matches_sha256")])
    else:
        grant_scope = dict(mode="online", coverage="unknown")
    fingerprint = a.canonical_sha256(key)
    if cursor and cursor.split(":")[0] != fingerprint:
        raise RecoverableQueryError("selection or archives changed, restart without cursor")
    for number in selected:
        buyers = groups[number]
        evidence = sample(buyers)
        if local:
            coverage_state = grant_scope["coverage"]
            if coverage_state in ("not_queried", "unavailable"):
                check = dict(status=coverage_state)
            else:
                check = check_grants(number, scope, local_data[number])
                check["limit_reached"] = local_data[number]["truncated"]
                if coverage_state == "partial" and check["status"] == "no_match_in_sample":
                    check["status"] = "inconclusive"
            check.update(mode="local", coverage=coverage_state)
        else:
            check = grants(number, scope, deadline)
        page.append(dict(scheme="NIF", identifier=number, distinct_municipalities=len(buyers),
                         authority_sample_truncated=len(buyers) > 10, evidence=evidence,
                         bdns=check))
    end = start + len(page)
    available = any(c.get("imported") for c in coverage)
    return dict(scope=scope, candidate_count=len(ranked), bdns_scope=grant_scope, coverage=coverage, coverage_status="unknown",
                outcome="sample" if page else "inconclusive" if available else "unavailable",
                candidates=page, next_cursor=f"{fingerprint}:{end}" if end < len(ranked) else None,
                interpretation="En local, matched_companies y matched_grants son totales observados antes de paginar. "
                "Primero las coincidencias. remaining_matches cuenta las pendientes tras esta página. "
                "Sin esos totales el cruce global no está disponible. Online solo se cruza la página. "
                "Los totales abarcan el índice consultado, incluidos días con muestras mixtas. El impacto no acredita domicilio. "
                "Muestra de SA y SL, una evidencia por ayuntamiento y canal. Las fuentes pueden solaparse. "
                "No sumar. Sede postal y ejecución son filtros independientes. Sin censo, prueba de pago ni indicio de irregularidad.")
