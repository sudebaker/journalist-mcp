"""Operator-reviewed bindings, never supplied by the MCP caller or inferred from text."""
from calendar import monthrange
from datetime import date
import json
import os
from pathlib import Path
import re
import stat
import sys
from urllib.parse import urlsplit

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from procurement.analytics import corporate_number

CAPABILITIES = {
    "campaign-card-v1": ("card", "literal_period", ["campaign", "breakdown_on_detail"], "investment_and_cost"),
    "unit-quarter-v1": ("independent_views", "year_or_quarter", ["unit", "campaign_or_support"], "with_and_without_vat"),
    "socrata-net-v1": ("execution_row", "year", ["unit", "campaign", "awardee", "support_if_media"], "net_ex_vat_commission"),
    "annual-label-v1": ("department_label_type", "year", ["unit", "published_label", "medium"], "published_amount"),
}
ROLES = {"awardee": {"contractor"}, "support": {"operator", "publisher"},
         "published_label": {"operator", "publisher", "agency"}}
KEYS = {"catalog", "adapter", "sha256", "card_id", "field", "label", "role", "nif",
        "legal_name", "valid_from", "valid_to", "url", "locator", "scope", "reviewed_on"}
NOTE = ("Solo el rol revisado para la fila y el periodo citados. No acredita vigencia actual, "
        "propiedad, pago o irregularidad. No sumar publicidad, adjudicaciones ni concesiones. "
        "BORME sigue siendo nominal. No extrapolar a otras filas de la misma etiqueta.")


def capabilities(adapter):
    grain, period, dimensions, basis = CAPABILITIES[adapter]
    return dict(grain=grain, period=period, dimensions=dimensions, amount_basis=basis,
                fiscal_id_in_source=False, corporate_review=adapter != "campaign-card-v1")


def validate(entry):
    if (not isinstance(entry, dict) or set(entry) != KEYS
            or any(not isinstance(v, str) or not v.strip() or len(v) > 500 for v in entry.values())
            or not corporate_number(entry["nif"]) or len(entry["legal_name"]) > 200
            or entry["role"] not in ROLES.get(entry["field"], ())
            or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
        raise ValueError("invalid review")
    url = urlsplit(entry["url"])
    if (url.scheme != "https" or url.username is not None or url.port not in (None, 443)
            or not url.path.strip("/") or any(c.isspace() for c in entry["url"])
            or url.hostname not in {"contractaciopublica.cat", "analisi.transparenciacatalunya.cat",
                                    "contrataciondelestado.es", "www.boe.es", "bocyl.jcyl.es"}):
        raise ValueError("official citation required")
    for field in ("reviewed_on", "valid_from", "valid_to"):
        if date.fromisoformat(entry[field]).isoformat() != entry[field]:
            raise ValueError("invalid review date")
    if entry["valid_from"] > entry["valid_to"] or entry["reviewed_on"] > date.today().isoformat():
        raise ValueError("invalid review interval")


def reviews():
    path = os.getenv("ADS_REVIEW_FILE")
    if not path:
        return [], "not_configured"
    try:
        meta = Path(path).lstat()
        if (not stat.S_ISREG(meta.st_mode) or meta.st_mode & 0o022 or meta.st_size > 524288
                or meta.st_uid not in {0, os.getuid()}):
            raise ValueError
        entries = json.loads(Path(path).read_bytes())
        if not isinstance(entries, list) or len(entries) > 500:
            raise ValueError
        for item in entries:
            validate(item)
        return entries, "loaded"
    except (ValueError, OSError, TypeError, RecursionError):
        return [], "unavailable"


def resolve(catalog, source, row, entries):
    info = source["source"]
    if info["layout"] == "campaign-card-v1":
        return dict(status="literal_period_requires_review", links=[])
    year = row.get("year", info.get("year"))
    q = row.get("quarter")
    start = date(year, 3*q-2 if q else 1, 1)
    month = q*3 if q else 12
    end = date(year, month, monthrange(year, month)[1])
    links = []
    for field in ROLES:
        if not row.get(field):
            continue
        anchor = dict(catalog=catalog, adapter=info["layout"], sha256=source["sha256"],
                      card_id=row["id"], field=field, label=row[field])
        matches = [r for r in entries if all(r[k] == v for k, v in anchor.items())]
        link = dict(field=field, label=row[field], status="unknown")
        if matches:
            active = [r for r in matches if r["valid_from"] <= end.isoformat()
                      and r["valid_to"] >= start.isoformat()]
            status = "outside_period" if not active else "needs_review"
            if len(active) == 1:
                r = active[0]
                consistent = field != "published_label" or (row["medium"] == "Agencia") == (r["role"] == "agency")
                if consistent and r["valid_from"] <= start.isoformat() and r["valid_to"] >= end.isoformat():
                    status = "documented"
                    link["evidence"] = r
            if status != "documented":
                link["candidate_references"] = [dict(url=r["url"], locator=r["locator"]) for r in matches[:2]]
                link["candidate_count"] = len(matches)
            link["status"] = status
        links.append(link)
    return dict(start=start.isoformat(), end=end.isoformat(), links=links,
                status="reviewed_by_field" if links else "no_company_field")
