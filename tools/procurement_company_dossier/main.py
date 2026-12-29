"""Bounded MCP adapter for the operator dossier. No caller-selected URLs or commands."""
import argparse
import json
import os
import re
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from procurement import company_research as company, bdns_scope, provinces, temporal, institutional
from procurement.borme_scope import route
from procurement.query import CONTRACT_DATASETS, integer, string

REQUIRED = {"name", "identifier", "periods", "award_from", "award_to"}
WINDOW = {"borme_from", "borme_to"}
ADS = {"ads_catalog", "ads_card_id", "ads_sha256"}
OPTIONAL = ADS | {"include_group", "bdns_mode", "scheme", "datasets", "execution_nuts", "limit", "borme_province", "borme_mode"}
SOURCE_SECONDS = {"procurement_supplier_profile": 3, "bdns_search": 5, "borme_search": 9}
TOTAL_SECONDS = 23
SOURCE_BYTES = 24000
RESULT_BYTES = 256000


def arguments(raw):
    if not isinstance(raw, dict) or REQUIRED - raw.keys() or raw.keys() - REQUIRED - OPTIONAL - WINDOW - temporal.FIELDS - institutional.FIELDS:
        raise ValueError("use only the required and optional dossier fields")
    datasets = raw.get("datasets", list(CONTRACT_DATASETS))
    if (not isinstance(datasets, list) or not 1 <= len(datasets) <= 3
            or any(d not in CONTRACT_DATASETS for d in datasets) or len(set(datasets)) != len(datasets)):
        raise ValueError("datasets must select 1-3 distinct contract channels")
    scheme = raw.get("scheme", "NIF")
    if scheme not in ("NIF", "CIF"):
        raise ValueError("scheme must be NIF or CIF")
    values = {key: string(raw, key, True, 200) for key in REQUIRED - {"periods"}}
    if WINDOW & raw.keys() and not WINDOW <= raw.keys():
        raise ValueError("provide both BORME publication dates or omit both")
    for key in WINDOW:
        values[key] = string(raw, key, True, 10) if key in raw else None
    nuts = string(raw, "execution_nuts", True, 5) if "execution_nuts" in raw else None
    try:
        limit = integer(raw, "limit", 3, 1, 5)
    except ValueError:
        raise ValueError("limit debe ser un entero de 1 a 5. Omítelo para usar 3 y conserva los demás filtros.") from None
    args = argparse.Namespace(**values, scheme=scheme, periods=raw["periods"], dataset=datasets,
                              execution_nuts=nuts, limit=limit)
    args.include_group = raw.get("include_group", False)
    if type(args.include_group) is not bool:
        raise ValueError("include_group debe ser booleano")
    args.ads = None
    if ADS & raw.keys():
        if (not ADS <= raw.keys() or not company.analytics.corporate_number(args.identifier)
                or not re.fullmatch("[0-9a-f]{64}", string(raw, "ads_sha256", True, 64))):
            raise ValueError("Publicidad requiere los tres campos ads y NIF de SA/SL válido")
        args.ads = dict(catalog=string(raw, "ads_catalog", True, 60),
                        card_id=string(raw, "ads_card_id", True, 85), sha256=raw["ads_sha256"])
    args.requested_scheme = raw.get("scheme")
    args.bdns_mode = bdns_scope.route(raw)
    args.temporal = temporal.options(raw)
    args.calendar = institutional.options(raw, "dossier")
    args.borme_scope = route(raw, args.borme_from, args.borme_to)
    company.validate(args)
    if len(set(args.periods)) != len(args.periods):
        raise ValueError("periods must be distinct")
    if not args.borme_scope and args.borme_from and (company.iso_day(args.borme_to) - company.iso_day(args.borme_from)).days >= 3:
        raise ValueError("BORME window must contain 1-3 days")
    return args


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def source_summary(section):
    data = section["data"] or {}
    error = section.get("error_code")
    summary = {"source": section.get("dataset", section["tool"]), "status": section["status"]}
    params = section["arguments"]
    if section["tool"] == "borme_search" and params.get("borme_mode") == "archive":
        requested = params.get("borme_province")
        observed = data.get("province")
        conflict = error == "registry_province_conflict" or (observed is not None and requested != observed)
        summary["registry_province"] = dict(requested=requested, returned=observed,
                                            name=None if conflict else provinces.NAMES.get(observed),
                                            conflict=conflict, source=provinces.SOURCE)
    if "dataset" in section:
        summary["strict_filter"] = {"scheme": params["supplier_scheme"], "value": params["supplier_identifier"]}
    if not error and section["tool"] == "bdns_search" and params.get("mode") == "local":
        return dict(summary, **{k: v for k, v in data.items() if k != "results"},
                    shown=len(data.get("results", [])), outcome=section["outcome"])
    if section["status"] == "not_queried" or error == "deadline_exceeded":
        return dict(summary, outcome="not_queried")
    if error and section["arguments"].get("borme_mode") == "archive":
        return dict(summary, outcome="unavailable", mode="archive", error_code=error,
                    province=section["arguments"]["borme_province"])
    if error:
        return dict(summary, outcome="failed", error_code=error)
    if section["tool"] == "bdns_search" and data.get("coverage_status") == "partial":
        return dict(summary, coverage_status="partial", shown=len(data.get("results", [])),
                    pages_verified=data.get("pages_verified"), interruption=data.get("interruption"),
                    outcome=section["outcome"])
    if data.get("mode") == "archive":
        return dict(summary, **{k: data.get(k) for k in (
            "mode", "province", "section", "start", "end", "days", "coverage", "outcome", "truncated", "count")})
    if "dataset" in section:
        count = data.get("eligible_award_observations")
        summary.update(publication_packages_imported=data.get("imported_periods"),
                       publication_packages_missing=data.get("missing_periods"),
                       eligible_observations=count, sample_truncated=section.get("sample_truncated"))
        if not data.get("analysis_available") or count is None:
            return dict(summary, outcome="unavailable")
        if count:
            summary["eligible_published_id"] = summary["strict_filter"]
        shown = len(data["metric"]["observations"])
        review = data.get("scheme_review")
        if review and review["status"] != "none_eligible":
            summary["scheme_review"] = {key: review[key] for key in (
                "status", "searched_scheme", "identifier", "candidate_count", "warning")}
            summary["scheme_review"].update(
                excluded_from_timeline=True, conflicts=review.get("conflicts", 0),
                strict_conflicts=review.get("strict_conflicts", 0))
            return dict(summary, shown=shown, outcome="found_with_review" if count else "needs_review")
        if not count and data.get("missing_periods"):
            return dict(summary, shown=shown, outcome="inconclusive")
    else:
        shown = count = len(data["results"])
        summary["limit_reached"] = section["result_limit_reached"]
    return dict(summary, shown=shown, outcome="found" if count else "not_found_in_scope")


def reading_guide(args, result):
    grants = []
    for event in result["timeline_sample"]:
        if event["type"] != "grant":
            continue
        record, ref = event["record"], event["reference"]
        meta = record.get("metadata") or {}
        grants.append({
            "beneficiary_id_conflict": ref.get("beneficiary_id_conflict", False),
            "observed_beneficiary_id": args.identifier if event["identity_match"] == "explicit_fiscal_id_in_record" else None,
            "grantor": meta.get("nivel3"), "grantor_area": meta.get("nivel2"),
            "codConcesion": ref["codConcesion"], "fecha_concesion": event["date"],
            "beneficiario": record.get("title") if meta.get("title_source") == "beneficiario" else None,
            "identity_match": event["identity_match"], "importe": meta.get("importe"),
            "consulta_registro_BDNS": ref["record_lookup_url"] or None,
            "bases_reguladoras_solo_contexto": ref["url"] if ref["url_kind"] == "regulatory_basis" else None,
        })
    return {
        "fiscal_filter": dict(identifier=args.identifier, requested_scheme=args.requested_scheme,
                              effective_scheme=args.scheme, defaulted=args.requested_scheme is None),
        "distinciones": ("Esquema recibido por MCP, no inferido del número. PLACSP solo incorpora el par exacto. "
                         "scheme_review queda fuera de la cronología y del cálculo. BDNS consulta nifCif sin distinguir "
                         "etiqueta. El territorio del concedente no determina la provincia registral BORME. "
                         "Cita su código y nombre de registry_province. BORME A solo por nombre, sin enlace fiscal."),
        "uso": ("Muestra ya consultada. Repite solo por cambio de alcance o fallo recuperable. "
                "Los paquetes ausentes no se recuperan repitiendo. No sumes canales. "
                "Cita ID y versión del contrato, código y URL íntegra de consulta BDNS, documento y anuncio BORME. "
                "Las bases no acreditan la concesión individual. Pago y vigencia sin verificar."),
        "limite_por_fuente": args.limit,
        "PLACSP_paquetes_publicacion_solicitados": args.periods,
        "PLACSP_adjudicacion": [args.award_from, args.award_to],
        "PLACSP_ejecucion_NUTS": args.execution_nuts,
        "PLACSP_ambito": "ejecución filtrada" if args.execution_nuts else "nacional, sin filtro territorial",
        "BDNS_modo": args.bdns_mode,
        "BDNS_fecha_concesion": [args.award_from, args.award_to],
        "BDNS_concesion_nacional": [args.award_from, args.award_to] if args.bdns_mode == "online" else None,
        "BORME_publicacion_nacional_solo_nombre": [args.borme_from, args.borme_to] if args.borme_from and args.borme_scope.get("borme_mode") != "archive" else None,
        "cobertura": [source_summary(section) for section in result["sources"]],
        "registros_BDNS": grants,
    }


def advertising(args, deadline):
    ref = args.ads
    out = dict(request=ref, status="unavailable", linked=False,
               note="Solo la fila y el rol documentados. No sumar publicidad, contratos y concesiones. "
                    "No acredita pago, propiedad, vigencia actual ni irregularidad. BORME A sigue siendo nominal.")
    keys = ("ADS_READ_DSN", "ADS_REVIEW_FILE")
    if not all(os.getenv(key) for key in keys):
        return dict(out, status="not_configured")
    remaining = deadline - monotonic()
    if remaining <= 0:
        return dict(out, status="deadline_exceeded")
    env = {k: os.environ[k] for k in keys}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    data, error = company.call_tool("institutional_ads", {k: ref[k] for k in ("catalog", "card_id")},
                                    timeout=min(3, remaining), env=env)
    if error or not data:
        return dict(out, error_code=error)
    if data.get("status") == "unavailable":
        return out
    if data.get("source", {}).get("sha256") != ref["sha256"]:
        return dict(out, status="snapshot_changed")
    if len(data.get("results", [])) != 1:
        return dict(out, status="row_not_found")
    row = data["results"][0]
    review = row.get("corporate_review", {})
    out.update(reference=row.get("reference"), review_status=data.get("review_status"),
               interpretation=data.get("interpretation"), adapter=data.get("adapter"))
    if data.get("review_status") != "loaded" or row.get("id") != ref["card_id"]:
        return out
    out["field_status"] = {link["field"]: link["status"] for link in review.get("links", [])}
    matches = [link["evidence"] for link in review.get("links", [])
               if link["status"] == "documented" and link["evidence"]["nif"] == args.identifier]
    if not matches:
        return dict(out, status="no_verified_link",
                    reason=review.get("status", "no_matching_review"))
    if any(r["legal_name"] != args.name for r in matches):
        return dict(out, status="name_conflict")
    if not (args.award_from <= review["start"] <= review["end"] <= args.award_to):
        return dict(out, status="outside_or_partial_period")
    out.update(status="documented", linked=True, evidence=matches, start=review["start"], end=review["end"],
               published_row={k: v for k, v in row.items() if k not in ("corporate_review", "distribution")})
    return out


def dossier(args):
    deadline = monotonic() + TOTAL_SECONDS

    def bounded(tool, params):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return None, "deadline_exceeded"
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if tool == "bdns_search" and params.get("mode") == "local":
            scope, batch = bdns_scope.batch([params["target"]], params["date_from"], params["date_to"],
                                             params["count"], deadline)
            data = dict(scope, **batch.get(params["target"], dict(results=[], truncated=False)))
            if len(encode(data).encode()) > SOURCE_BYTES:
                return None, "source_budget_exceeded"
            return data, None
        if tool == "procurement_supplier_profile":
            env["PROCUREMENT_READ_DATABASE_URL"] = os.environ["PROCUREMENT_READ_DATABASE_URL"]
            env["PGOPTIONS"] = "-c default_transaction_read_only=on"
        elif tool == "borme_search" and params.get("borme_mode") == "archive":
            for key in ("BORME_READ_DSN", "BORME_ARCHIVE"):
                if key in os.environ:
                    env[key] = os.environ[key]
        else:
            # Preserve configured TLS trust and egress proxies, never database credentials.
            for key in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE", "HTTPS_PROXY", "https_proxy",
                        "NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy"):
                if key in os.environ:
                    env[key] = os.environ[key]
        data, error = company.call_tool(tool, params, timeout=min(remaining, SOURCE_SECONDS[tool]), env=env)
        if error:
            return None, error
        if (tool == "borme_search" and params.get("borme_mode") == "archive"
                and data.get("province") not in (None, params["borme_province"])):
            return None, "registry_province_conflict"
        if len(encode(data).encode()) > SOURCE_BYTES:
            return None, "source_budget_exceeded"
        return data, None

    result = company.collect(args, bounded)
    institutional.attach(result, getattr(args, "calendar", None))
    if args.temporal:
        comparison = temporal.compare(result, args.temporal)
        result["temporal_comparison"] = comparison
        if comparison["status"] == "partial":
            result["status"] = "partial"
        if len(encode(result).encode()) > RESULT_BYTES:
            result["temporal_comparison"] = dict(status="partial", reason="result_budget_exceeded",
                                                 truncated=True, pairs=[])
            result["status"] = "partial"
    if getattr(args, "ads", None):
        ad = advertising(args, deadline)
        result["advertising"] = ad
        if len(encode(result).encode()) > RESULT_BYTES:
            result["advertising"] = dict(status="result_budget_exceeded", linked=False)
        if not result["advertising"]["linked"]:
            result["status"] = "partial"
    if getattr(args, "include_group", False):
        from procurement import company_groups
        if args.scheme != "NIF":
            group = dict(status="requires_nif_scheme", notices=[], interpretation=company_groups.NOTE)
        elif monotonic() >= deadline:
            group = dict(status="deadline_exceeded", notices=[])
        else:
            group = company_groups.lookup(args.identifier)
        result["corporate_group"] = group
        if len(encode(result).encode()) > RESULT_BYTES:
            group = result["corporate_group"] = dict(status="result_budget_exceeded", notices=[])
        if group["status"] != "observed" or group.get("truncated"):
            result["status"] = "partial"
    # Keep the original evidence if long grant URLs leave no room for the guide.
    # Text-only clients consume the serialized envelope in order.
    guided = {"reading_guide": reading_guide(args, result)}
    if "corporate_group" in result:
        guided["corporate_group"] = result["corporate_group"]
    if "temporal_comparison" in result:
        guided["temporal_comparison"] = result["temporal_comparison"]
    guided.update(result)
    if len(encode(guided).encode()) <= RESULT_BYTES:
        return guided
    # Drop only derived statements first. Their evidence pointers must never dangle.
    if len(encode(result).encode()) > RESULT_BYTES:
        result["documented_relations"].update(items=[], truncated=True, reason="result_budget_exceeded")
        result["status"] = "partial"
    # Preserve all original source data and references if derived mentions overflow.
    if len(encode(result).encode()) > RESULT_BYTES:
        for event in result["timeline_sample"]:
            details = event.get("corporate_events")
            if details:
                details.update(events=[], truncated=True, reason="result_budget_exceeded")
        result["status"] = "partial"
    return result


def respond(request):
    try:
        args = arguments(request.get("arguments") if isinstance(request, dict) else None)
    except ValueError as exc:
        return {"success": False, "error": {"code": "INVALID_ARGUMENTS", "message": str(exc)}}
    if not os.environ.get("PROCUREMENT_READ_DATABASE_URL"):
        return {"success": False, "error": {"code": "NOT_CONFIGURED", "message": "Reader required"}}
    result = dossier(args)
    text = encode(result)
    if len(text.encode()) > RESULT_BYTES:
        return {"success": False, "error": {"code": "INVALID_ARGUMENTS",
                "message": "Reduce limit, periods or datasets to fit the response budget"}}
    return {"success": True, "content": [{"type": "text", "text": text}], "structured_content": result}


def main():
    request_id = ""
    try:
        request = json.loads(sys.stdin.buffer.read(16385))
        if isinstance(request, dict):
            request_id = request.get("request_id", "")
        response = respond(request)
    except json.JSONDecodeError:
        response = {"success": False, "error": {"code": "INVALID_ARGUMENTS", "message": "Invalid dossier request"}}
    except Exception:
        response = {"success": False, "error": {"code": "QUERY_FAILED", "message": "Dossier unavailable"}}
    print(encode(dict(response, request_id=request_id)))


if __name__ == "__main__":
    main()
