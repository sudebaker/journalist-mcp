"""Bounded MCP adapter for the operator dossier. No caller-selected URLs or commands."""
import argparse
import json
import os
from pathlib import Path
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from procurement import company_research as company
from procurement.query import CONTRACT_DATASETS, integer, string

REQUIRED = {"name", "identifier", "periods", "award_from", "award_to", "borme_from", "borme_to"}
OPTIONAL = {"scheme", "datasets", "execution_nuts", "limit"}
SOURCE_SECONDS = {"procurement_supplier_profile": 3, "bdns_search": 5, "borme_search": 9}
TOTAL_SECONDS = 23
SOURCE_BYTES = 24000
RESULT_BYTES = 256000


def arguments(raw):
    if not isinstance(raw, dict) or REQUIRED - raw.keys() or raw.keys() - REQUIRED - OPTIONAL:
        raise ValueError("use only the required and optional dossier fields")
    datasets = raw.get("datasets", list(CONTRACT_DATASETS))
    if (not isinstance(datasets, list) or not 1 <= len(datasets) <= 3
            or any(d not in CONTRACT_DATASETS for d in datasets) or len(set(datasets)) != len(datasets)):
        raise ValueError("datasets must select 1-3 distinct contract channels")
    scheme = raw.get("scheme", "NIF")
    if scheme not in ("NIF", "CIF"):
        raise ValueError("scheme must be NIF or CIF")
    values = {key: string(raw, key, True, 200) for key in REQUIRED - {"periods"}}
    nuts = string(raw, "execution_nuts", True, 5) if "execution_nuts" in raw else None
    args = argparse.Namespace(**values, scheme=scheme, periods=raw["periods"], dataset=datasets,
                              execution_nuts=nuts, limit=integer(raw, "limit", 3, 1, 5))
    company.validate(args)
    if len(set(args.periods)) != len(args.periods):
        raise ValueError("periods must be distinct")
    if (company.iso_day(args.borme_to) - company.iso_day(args.borme_from)).days >= 3:
        raise ValueError("BORME window must contain 1-3 days")
    return args


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def dossier(args):
    deadline = monotonic() + TOTAL_SECONDS

    def bounded(tool, params):
        remaining = deadline - monotonic()
        if remaining <= 0:
            return None, "deadline_exceeded"
        env = {"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        if tool == "procurement_supplier_profile":
            env["PROCUREMENT_READ_DATABASE_URL"] = os.environ["PROCUREMENT_READ_DATABASE_URL"]
            env["PGOPTIONS"] = "-c default_transaction_read_only=on"
        else:
            # Preserve configured TLS trust and egress proxies, never database credentials.
            for key in ("REQUESTS_CA_BUNDLE", "SSL_CERT_FILE", "HTTPS_PROXY", "https_proxy",
                        "NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy"):
                if key in os.environ:
                    env[key] = os.environ[key]
        data, error = company.call_tool(tool, params, timeout=min(remaining, SOURCE_SECONDS[tool]), env=env)
        if error:
            return None, error
        if len(encode(data).encode()) > SOURCE_BYTES:
            return None, "source_budget_exceeded"
        return data, None

    result = company.collect(args, bounded)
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
