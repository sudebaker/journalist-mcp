"""Generalitat open data. One source row per ID in a bounded execution year."""
from collections import Counter
from decimal import Decimal
import json
import re
from urllib.parse import urlencode

if __package__:
    from .archive import CAT_API, CAT_LIMIT
else:
    from archive import CAT_API, CAT_LIMIT

VERSION = "socrata-net-v1"
KINDS = {"Mitjans de comunicació": "media", "Creativitat": "creative"}
ROW_ID = r"row-[A-Za-z0-9._~-]{1,80}"


def label(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValueError("invalid label")
    return value


def reference(row_id):
    if not re.fullmatch(ROW_ID, row_id):
        raise ValueError("invalid Socrata ID")
    return CAT_API + "?" + urlencode({"$select": "*,:id as row_id", "$where": f":id='{row_id}'"})


def extract(rows, year):
    if not isinstance(rows, list) or not 0 < len(rows) <= CAT_LIMIT:
        raise ValueError("empty or truncated year")
    seen = set()
    counts, totals, negative = Counter(), Counter(), Counter()
    items = []
    for index, src in enumerate(rows, 1):
        key = label(src["row_id"])
        if (key in seen or not re.fullmatch(ROW_ID, key)
                or src["per_ode_d_execuci"] != str(year)):
            raise ValueError("duplicate or invalid row")
        seen.add(key)
        kind = KINDS[src["tipus_despesa"]]
        amount = src["import_net"]
        if not re.fullmatch(r"-?\d{1,12}(?:,\d{1,2})?", amount):
            raise ValueError("unexpected net amount")
        cents = int(Decimal(amount.replace(",", ".")) * 100)
        medium = src.get("tipus_mitj_de_comunicaci")
        support = src.get("nom_mitj_de_comunicaci")
        if kind == "media":
            label(medium)
            label(support)
        elif medium is not None or support is not None:
            raise ValueError("unexpected creative breakdown")
        counts[kind] += 1
        totals[kind] += cents
        negative[kind] += int(cents < 0)
        items.append(dict(id=key, row=index, name=label(src["campanya_o_acci"]),
                          unit=label(src["rgan_o_unitat"]), awardee=label(src["adjudicatari"]),
                          expense=kind, medium=medium, support=support, net_cents=cents,
                          currency="EUR", vat_raw=src.get("iva"),
                          agency_commission_raw=src.get("comissi_d_ag_ncia"),
                          note=src.get("informaci_complement_ria")))
    return dict(coverage="published_execution_year_rows", parsed=len(rows),
                rows_by_expense=dict(counts), net_cents_by_expense=dict(totals),
                negative_rows_by_expense=dict(negative)), items


def read(path, year):
    import requests
    from common.user_agent import OPERATOR_AGENT
    stats, items = extract(json.loads(path.read_bytes()), year)
    # Independent server-side check before publishing a new snapshot.
    params = {"$select": "tipus_despesa,count(*) as n,sum(replace(import_net,',','.')::number) as net",
              "$where": f"per_ode_d_execuci='{year}'", "$group": "tipus_despesa", "$limit": 3}
    url = CAT_API + "?" + urlencode(params)
    with requests.get(url, timeout=(5, 15), allow_redirects=False, headers={"User-Agent": OPERATOR_AGENT}, stream=True) as response:
        if response.status_code != 200:
            raise ValueError("official control unavailable")
        body = bytearray()
        for block in response.iter_content(4096):
            body.extend(block)
            if len(body) > 16384:
                raise ValueError("unexpected aggregate size")
        control = json.loads(body)
    reconcile(stats, control)
    stats.update(control_url=url, control_rows=control, reconciled=len(items))
    return stats, items


def reconcile(stats, control):
    expected = stats["rows_by_expense"]
    if len(control) != len(expected) or {KINDS[r["tipus_despesa"]] for r in control} != set(expected):
        raise ValueError("inconsistent expense groups")
    for row in control:
        kind = KINDS[row["tipus_despesa"]]
        if (int(row["n"]) != expected[kind]
                or Decimal(row["net"]) * 100 != stats["net_cents_by_expense"][kind]):
            raise ValueError("official count or net amount differs")
