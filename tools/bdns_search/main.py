#!/usr/bin/env python3
"""BDNS (Base de Datos Nacional de Subvenciones) search tool.

Realiza búsquedas de concesiones/suvenciones en la API REST pública del SNPSAP
del Ministerio de Hacienda.

Descubrimiento en runtime (ver README del proyecto): el stub original apuntaba a
  https://www.pap.hacienda.gob.es/bdnstrans/api/consulta-beneficiarios
que devuelve HTTP 404 (ruta inexistente). El endpoint real es:

  GET https://www.pap.hacienda.gob.es/bdnstrans/api/concesiones/busqueda

Parámetros reales verificados en runtime:
  - nifCif        -> filtra por NIF/CIF del beneficiario (target_type nif/cif)
  - descripcion   -> búsqueda libre de texto en la convocatoria/ayuda (target_type name)
  - fechaDesde    -> fecha de concesión mínima, formato dd/MM/yyyy
  - fechaHasta    -> fecha de concesión máxima, formato dd/MM/yyyy
  - page          -> página (0-based)
  - pageSize      -> tamaño de página

Los hípicitos del stub (nifBeneficiario / nombreBeneficiario) son SILENCIOSAMENTE
ignorados por la API (devuelven el catálogo base). El param 'numeroIdentificacion'
que aparece en algunos ejemplos públicos también es ignorado.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from common.http import REQUESTS_AVAILABLE
from common.source_read import SourceError, deadline, interrupted, read
from common.user_agent import new_user_agent
from common.evidence import build_evidence
from common.entity_normalizer import normalize_for_match
from common.structured_logging import get_logger

logger = get_logger(__name__, "bdns_search")

BDNS_API = "https://www.pap.hacienda.gob.es/bdnstrans/api"
BDNS_URL = f"{BDNS_API}/concesiones/busqueda"

MAX_PAGES = 20  # anti-infinite-loop
PAGE_SIZE_CAP = 100
DEFAULT_COUNT = 10
# El plazo compartido incluye paginación y esperas entre intentos.
PAGE_TIMEOUT = 15


def _fmt_bdns_date(date_str: str) -> str | None:
    """Convierte YYYY-MM-DD -> dd/MM/yyyy para la API BDNS. None si está vacío o es inválido."""
    if not date_str:
        return None
    try:
        d = datetime.strptime(date_str.strip(), "%Y-%m-%d")
    except ValueError:
        logger.warning(
            "Formato de fecha invalido (se ignora filtro)",
            extra_data={"date_str": str(date_str)},
        )
        return None
    return d.strftime("%d/%m/%Y")


def _default_window(date_from: str, date_to: str) -> tuple[str, str]:
    """Rellena fechas por defecto (~5 años atrás -> hoy). Devuelve (from, to) en YYYY-MM-DD."""
    now = datetime.now(timezone.utc)
    end = date_to or now.strftime("%Y-%m-%d")
    start = date_from or (now - timedelta(days=365 * 5)).strftime("%Y-%m-%d")
    return start, end


def _build_params(target: str, target_type: str, date_from: str, date_to: str) -> dict[str, Any]:
    """Construye los query params verificados en runtime para la API BDNS."""
    df, dt = _default_window(date_from, date_to)
    params: dict[str, Any] = {
        "fechaDesde": _fmt_bdns_date(df),
        "fechaHasta": _fmt_bdns_date(dt),
    }
    # target_type nif/cif -> nifCif (verificado: filtra por NIF/CIF exacto)
    # target_type name    -> descripcion (verificado: busqueda libre de texto)
    if target_type in ("nif", "cif"):
        params["nifCif"] = target
    else:
        params["descripcion"] = target
    return {k: v for k, v in params.items() if v is not None}


def _item_to_evidence(item: dict, query: str, norm_target: str, target_type: str) -> dict:
    """Mapea un ítem JSON de la API BDNS a un Evidence estructurado."""
    beneficiario = (item.get("beneficiario") or "").strip()
    convocatoria = (item.get("convocatoria") or "").strip()
    fecha = (item.get("fechaConcesion") or "").strip()
    url_br = (item.get("urlBR") or "").strip()
    cod_concesion = (item.get("codConcesion") or "").strip()
    bdns_id = item.get("id")

    if beneficiario:
        title = beneficiario
    elif convocatoria:
        title = convocatoria
    else:
        title = f"Concesión BDNS {cod_concesion or bdns_id or ''}".strip()

    # Keep the published URL for existing evidence IDs. The separate query
    # retrieves the grant by code and day, without embedding a beneficiary.
    lookup = ""
    if cod_concesion and fecha:
        try:
            day = datetime.strptime(fecha, "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            pass
        else:
            lookup = BDNS_URL + "?" + urlencode({
                "codConcesion": cod_concesion, "fechaDesde": day, "fechaHasta": day,
                "page": 0, "pageSize": 5,
            })
    canonical_url = url_br or lookup

    metadata = {
        "record_lookup_url": lookup,
        "title_source": "beneficiario" if beneficiario else "convocatoria" if convocatoria else "generated",
        "url_kind": "regulatory_basis" if url_br else "record_lookup" if canonical_url else "unavailable",
        "codConcesion": cod_concesion,
        "numeroConvocatoria": item.get("numeroConvocatoria"),
        "idConvocatoria": item.get("idConvocatoria"),
        "instrumento": item.get("instrumento"),
        "importe": item.get("importe"),
        "ayudaEquivalente": item.get("ayudaEquivalente"),
        "nivel1": item.get("nivel1"),
        "nivel2": item.get("nivel2"),
        "nivel3": item.get("nivel3"),
        "idPersona": item.get("idPersona"),
        "fechaAlta": item.get("fechaAlta"),
        "urlBR": url_br,
        "bdns_id": bdns_id,
        "identity_match": "fiscal_id_query" if target_type in ("nif", "cif") else "text_query_candidate",
    }

    # Uso genuíno de normalize_for_match: para búsquedas por nombre, marcar en
    # metadata si el beneficiario devuelto coincide (normalizado) con el nombre
    # buscado. En búsquedas por nombre, el beneficiario de personas físicas viene
    # enmascarado (***0461** NOMBRE), por lo que el match puede ser partial.
    if target_type == "name":
        norm_benef = normalize_for_match(beneficiario)
        metadata["beneficiary_name_match"] = bool(norm_target) and (norm_target in (norm_benef or ""))
        metadata["normalized_query"] = norm_target

    return build_evidence(
        source="BDNS",
        official=True,
        confidence=1.0,
        title=title,
        date=fecha,
        url=canonical_url,
        metadata=metadata,
        query=query,
    )


def search_bdns(
    target: str,
    target_type: str,
    date_from: str,
    date_to: str,
    count: int,
    coverage: dict | None = None,
) -> tuple[list[dict] | None, str | None]:
    """Busca concesiones en BDNS.

    Devuelve (results, error). Si error es None, results es una lista de Evidence.
    """
    if not REQUESTS_AVAILABLE:
        return None, "la librería 'requests' no está disponible"
    if not target:
        return None, "el parámetro 'target' es obligatorio"
    if count is None or count <= 0:
        count = DEFAULT_COUNT

    df, dt = _default_window(date_from, date_to)
    params = _build_params(target, target_type, date_from, date_to)

    query_label = f"{target_type}:{target}"
    norm_target = normalize_for_match(target)

    page_size = min(max(count, 1), PAGE_SIZE_CAP)
    results: list[dict] = []
    page = 0
    pages_fetched = 0

    end = deadline()
    profile = new_user_agent()
    seen = set()
    expected = None
    while pages_fetched < MAX_PAGES:
        params.update(page=page, pageSize=page_size)
        try:
            raw = read(BDNS_URL, end, 2 * 1024 * 1024, params=params, timeout=PAGE_TIMEOUT, profile=profile)
            data = json.loads(raw)
            rows = data["content"]
            total = data["totalElements"]
            if expected is None:
                expected = total
            if (not isinstance(rows, list) or type(total) is not int or total < 0 or total != expected
                    or data["number"] != page or data["size"] != page_size
                    or data["totalPages"] != (total+page_size-1)//page_size
                    or data["numberOfElements"] != len(rows)
                    or len(rows) != min(page_size, total-page*page_size)
                    or data["last"] is not (page+1 >= data["totalPages"])):
                raise SourceError("inconsistent_page")
            if any(not df <= datetime.strptime(row["fechaConcesion"], "%Y-%m-%d").date().isoformat() <= dt
                   for row in rows):
                raise SourceError("date_outside_scope")
            ids = [str(row["id"]) for row in rows]
            if (not all(x.isascii() and x.isdigit() for x in ids) or len(set(ids)) != len(rows)
                    or seen.intersection(ids)):
                raise SourceError("ambiguous_records")
            batch = [_item_to_evidence(item, query_label, norm_target, target_type) for item in rows]
        except SourceError as exc:
            return interrupted(coverage, results, pages_fetched, str(exc))
        except (KeyError, TypeError, ValueError, AttributeError):
            return interrupted(coverage, results, pages_fetched, "invalid_page")
        seen.update(ids)
        results.extend(batch[:count-len(results)])
        pages_fetched += 1
        if coverage is not None:
            coverage.update(pages_verified=pages_fetched, coverage_status="partial" if (
                len(results) < total or pages_fetched > 1) else "complete")
        if len(results) >= count or data["last"]:
            return results, None
        page += 1
    return interrupted(coverage, results, pages_fetched, "page_limit")


def write_response(data: dict[str, Any]) -> None:
    print(json.dumps(data, default=str), flush=True)


def main() -> None:
    request: dict = {}
    try:
        request = json.loads(sys.stdin.read())
        request_id = request.get("request_id", "")
        args = request.get("arguments", {})
        target = str(args.get("target", "")).strip()
        if not target:
            write_response({
                "success": False,
                "request_id": request_id,
                "error": {"code": "MISSING_TARGET", "message": "el parámetro 'target' es obligatorio"},
            })
            return
        target_type = args.get("target_type", "nif")
        if target_type not in ("nif", "cif", "name"):
            target_type = "nif"
        date_from = args.get("date_from", "")
        date_to = args.get("date_to", "")
        count = args.get("count", DEFAULT_COUNT)
        try:
            count = int(count)
        except (TypeError, ValueError):
            count = DEFAULT_COUNT

        if args.get("mode", "online") != "online":
            try:
                from bdns.local import lookup
                if args["mode"] != "local" or args.get("target_type", "nif") not in ("nif", "cif"):
                    raise ValueError("invalid local query")
                result = lookup(target, date_from, date_to, count, _item_to_evidence)
                write_response(dict(request_id=request_id, success=True, **result))
            except Exception:
                write_response(dict(request_id=request_id, success=False, error=dict(
                    code="LOCAL_UNAVAILABLE", message="Consulta local inválida o índice BDNS no disponible. Sin consulta remota.")))
            return

        coverage = {}
        results, error = search_bdns(target, target_type, date_from, date_to, count, coverage)
        if error:
            if error.startswith("Fuente no verificable"):
                error += " Con NIF de SA o SL e índice autorizado, consulta mode=local con fechas explícitas y revisa la cobertura."
            write_response({
                "success": False,
                "request_id": request_id,
                "error": {"code": "SEARCH_FAILED", "message": error},
            })
            return

        retrieved_at = datetime.now(timezone.utc).isoformat()
        df, dt = _default_window(date_from, date_to)

        lines = [
            f"**BDNS — Concesiones para \"{target}\" ({target_type})**\n",
            f"Rango de fecha de concesión: {df} a {dt}.\n",
            "Consulta por identificador fiscal; comprueba el registro oficial." if target_type in ("nif", "cif")
            else "Consulta por texto libre: puede coincidir con la descripción de la ayuda, no necesariamente con el beneficiario. Identidad fiscal no confirmada.",
            f"Resultados devueltos: {len(results)} (límite solicitado: {count}); no es un censo ni un total de ayudas.",
        ]
        if coverage.get("coverage_status") == "partial":
            lines.append("Cobertura parcial: " + coverage.get("coverage_warning", "Muestra limitada o sin revisión común entre páginas."))
        if not results:
            lines.append("No se encontraron concesiones que coincidan con los criterios.\n")
        else:
            for r in results:
                ev = r
                m = ev.get("metadata", {})
                lines.append(f"- Fecha: {ev.get('date') or 'N/D'}")
                lines.append(f"  **{ev.get('title')}**")
                if m.get("importe") is not None:
                    lines.append(f"  Importe: {m['importe']} €")
                if m.get("instrumento"):
                    lines.append(f"  Instrumento: {m['instrumento'].strip()}")
                lines.append(f"  Concesión: {m.get('codConcesion') or 'N/D'}")
                if m.get("bdns_id") is not None:
                    lines.append(f"  ID registro BDNS: {m['bdns_id']}")
                if ev.get("id"):
                    lines.append(f"  Referencia: {ev['id']}")
                if m.get("record_lookup_url"):
                    lines.append(f"  Consulta del registro BDNS por código y fecha: {m['record_lookup_url']}")
                if m.get("urlBR"):
                    lines.append(f"  Bases reguladoras (no acreditan la concesión individual ni el pago): {m['urlBR']}")
                lines.append("")

        write_response({
            "success": True,
            "request_id": request_id,
            "content": [{"type": "text", "text": "\n".join(lines)}],
            "structured_content": {
                **coverage,
                "source": "BDNS",
                "target": target,
                "official": True,
                "confidence": 1.0,
                "evidence_type": "official_record",
                "results": results,
                "count": len(results),
                "date_from": df,
                "date_to": dt,
                "retrieved_at": retrieved_at,
                "query": f"{target_type}:{target}",
                "endpoint": BDNS_URL,
            },
        })
    except json.JSONDecodeError:
        write_response({
            "success": False,
            "request_id": "",
            "error": {"code": "INVALID_JSON", "message": "No se pudo analizar el JSON de entrada"},
        })
    except Exception as exc:
        logger.error("Excepción no gestionada", extra_data={"error": str(exc)})
        write_response({
            "success": False,
            "request_id": request.get("request_id", ""),
            "error": {"code": "EXECUTION_FAILED", "message": str(exc)},
        })


if __name__ == "__main__":
    main()
