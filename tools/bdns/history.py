"""Operator-only BDNS daily samples. Never persist mixed raw responses."""
import argparse
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
from zoneinfo import ZoneInfo

from procurement.analytics import corporate_number

URL = "https://www.infosubvenciones.es/bdnstrans/api/concesiones/busqueda"
LEGAL = "https://www.infosubvenciones.es/bdnstrans/GE/es/avisolegal"
SIZE = 100
VERSION = 1


def today():
    return datetime.now(ZoneInfo("Europe/Madrid")).date()


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def project(row, day):
    if row["fechaConcesion"] != day.isoformat():
        raise ValueError("unexpected grant date")
    text = (row.get("beneficiario") or "").strip().upper()
    ids = re.findall(r"(?<![A-Z0-9])[A-Z0-9][0-9]{7}[A-Z0-9](?![A-Z0-9])", text)
    if len(ids) != 1 or not text.startswith(ids[0]) or not corporate_number(ids[0]):
        return None
    if not re.fullmatch(r"[A-Z0-9_-]{1,64}", row["codConcesion"]) or type(row["id"]) is not int:
        raise ValueError("missing stable reference")
    amount = row["importe"]
    if type(amount) not in (int, Decimal) or not Decimal(amount).is_finite():
        raise ValueError("invalid amount")
    if row.get("moneda", "EUR") != "EUR":
        raise ValueError("unexpected currency")
    item = {k: row.get(k) for k in (
        "id", "codConcesion", "fechaConcesion", "fechaAlta", "numeroConvocatoria",
        "idConvocatoria", "nivel1", "nivel2", "nivel3", "codigoInvente", "instrumento")}
    item.update(beneficiario=ids[0], importe=str(amount), currency="EUR")
    return item


def fetch(day, page, region=None):
    import requests
    from common.user_agent import OPERATOR_AGENT
    stamp = day.strftime("%d/%m/%Y")
    params = dict(fechaDesde=stamp, fechaHasta=stamp, page=page, pageSize=SIZE)
    if region is not None:
        params["regiones"] = region
    start = time.monotonic()
    with requests.get(URL, params=params, timeout=(4, 40), headers={"User-Agent": OPERATOR_AGENT}, stream=True, allow_redirects=False) as r:
        if r.status_code != 200 or "application/json" not in r.headers.get("Content-Type", ""):
            raise ValueError("invalid response")
        raw = bytearray()
        for chunk in r.iter_content(32768):
            raw.extend(chunk)
            if len(raw) > 2_000_000 or time.monotonic()-start > 45:
                raise ValueError("page budget")
        return bytes(raw), r.headers.get("Last-Modified")


def collect(day, pages, region=None):
    if not 1 <= pages <= 3:
        raise ValueError("page budget")
    meta = dict(version=VERSION, source=URL, terms=LEGAL, page_size=SIZE, pages=[])
    if region is not None:
        meta["impact_region_id"] = region
    seen, records = set(), {}
    state = "partial"
    for page in range(pages):
        if page:
            time.sleep(1)
        raw, modified = fetch(day, page, region)
        data = json.loads(raw, parse_float=Decimal)
        rows = data["content"]
        total = meta.setdefault("total_reported", data["totalElements"])
        if (type(total) is not int or total < 0 or total != data["totalElements"]
                or data["number"] != page or data["size"] != SIZE
                or data["totalPages"] != (total+SIZE-1)//SIZE
                or len(rows) != min(SIZE, total-page*SIZE)
                or data["numberOfElements"] != len(rows)):
            raise ValueError("unstable page")
        meta["pages"].append(dict(page=page, sha256=fingerprint(raw), bytes=len(raw),
                                  modified=modified, warning=data.get("advertencia")))
        for row in rows:
            item = project(row, day)
            if row["id"] in seen:
                raise ValueError("overlapping pages")
            seen.add(row["id"])
            if item:
                code = item["codConcesion"]
                if code in records:
                    raise ValueError("ambiguous grant")
                digest = fingerprint(json.dumps(item, sort_keys=True).encode())
                records[code] = (digest, item, page)
        if len(seen) == total:
            # Existing consumers interpret pages_read as unfiltered daily scope.
            if region is None:
                state = "pages_read"
            break
    meta.update(filter_pages_read=len(seen) == total, scanned=len(seen), retained=len(records))
    return state, meta, records


def discard_orphans(cur):
    cur.execute("""DELETE FROM bdns.revision r WHERE NOT EXISTS
        (SELECT FROM bdns.observation o WHERE (o.code,o.digest)=(r.code,r.digest))""")


def suppress(cur, code):
    if not re.fullmatch(r"[A-Z0-9_-]{1,64}", code):
        raise ValueError("invalid code")
    cur.execute("INSERT INTO bdns.suppression VALUES (%s) ON CONFLICT DO NOTHING",
                (fingerprint(code.encode()),))
    cur.execute("DELETE FROM bdns.observation WHERE code=%s", (code,))
    discard_orphans(cur)


def update(conn, day, pages, refresh=False, region=None, *, require_complete=False):
    if region is not None and (type(region) is not int or not 1 <= region <= 2147483647):
        raise ValueError("invalid impact region")
    if not date(today().year-4, 1, 1) <= day <= today():
        raise ValueError("outside publication window")
    with conn, conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_xact_lock(hashtext('bdns.history'))")
        if not cur.fetchone()[0]:
            raise ValueError("busy")
        cur.execute("""SELECT state,manifest,captured >= now()-interval '7 days'
                       FROM bdns.latest WHERE day=%s""", (day,))
        previous = cur.fetchone()
        if previous and previous[1].get("impact_region_id") != region:
            raise ValueError("different scope already indexed for day")
        if previous and previous[2] and not refresh and previous[0] != "failed" and (
                previous[0] == "pages_read" or previous[1].get("filter_pages_read") or len(previous[1]["pages"]) >= pages):
            return dict(state=previous[0], reused=True, transferred=0)
        try:
            state, meta, grants = collect(day, pages, region)
        except Exception as exc:
            state, meta, grants = "failed", {"error": type(exc).__name__, "impact_region_id": region}, {}
        # Automatic renewal cannot shrink coverage to the first N pages
        # or make a failed capture supersede the previous one.
        if require_complete:
            revisions = {p.get("modified") for p in meta.get("pages", [])}
            if not meta.get("filter_pages_read") or len(revisions) != 1 or meta.get("mixed"):
                raise ValueError("incomplete automatic refresh")
            # A consistent page count alone cannot authorize disappearance,
            # reassignment to another beneficiary or moving across day scopes.
            cur.execute("""SELECT DISTINCT s.day,o.code,o.nif FROM bdns.observation o
                JOIN bdns.snapshot s ON s.id=o.snapshot
                WHERE s.day=%s OR o.code=ANY(%s::text[])""", (day, list(grants)))
            for old_day, code, nif in cur.fetchall():
                if old_day != day or code not in grants or grants[code][1]["beneficiario"] != nif:
                    raise ValueError("review changed scope or missing grants")
        if grants:
            keys = {fingerprint(c.encode()): c for c in grants}
            cur.execute("SELECT code_hash FROM bdns.suppression WHERE code_hash=ANY(%s)", (list(keys),))
            for (key,) in cur.fetchall():
                del grants[keys[key]]
            meta["retained"] = len(grants)
        cur.execute("""INSERT INTO bdns.snapshot(day,state,manifest)
                       VALUES (%s,%s,%s) RETURNING id,captured""", (day, state, json.dumps(meta)))
        snapshot, captured = cur.fetchone()
        if state != "failed":
            # Missing from the new sample means hide, never infer revocation.
            cur.execute("""DELETE FROM bdns.observation o USING bdns.snapshot s
                WHERE o.snapshot=s.id AND s.day=%s AND NOT (o.code=ANY(%s::text[]))""",
                        (day, list(grants)))
            for code, (digest, item, page) in grants.items():
                cur.execute("""DELETE FROM bdns.observation o USING bdns.snapshot s
                    WHERE o.snapshot=s.id AND o.code=%s AND (s.day<>%s OR o.nif<>%s)""",
                            (code, day, item["beneficiario"]))
                cur.execute("INSERT INTO bdns.revision VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                            (code, digest, json.dumps(item)))
                cur.execute("INSERT INTO bdns.observation VALUES (%s,%s,%s,%s,%s)",
                            (snapshot, code, digest, item["beneficiario"], page))
            discard_orphans(cur)
        return dict(state=state, impact_region_id=region, reported=meta.get("total_reported"),
                    filter_pages_read=meta.get("filter_pages_read"), snapshot=snapshot, captured=captured.isoformat(),
                    scanned=meta.get("scanned"), retained=meta.get("retained"),
                    transferred=sum(p["bytes"] for p in meta.get("pages", [])) if state != "failed" else None,
                    error=meta.get("error"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["init", "sync", "purge", "withdraw"])
    p.add_argument("--code", help="official grant code for withdraw")
    p.add_argument("--day", type=date.fromisoformat)
    p.add_argument("--pages", type=int, choices=(1, 2, 3), default=1)
    p.add_argument("--impact-region", type=int, help="ID from /regiones (impact, not domicile)")
    p.add_argument("--refresh", action="store_true")
    args = p.parse_args()
    import psycopg2
    with closing(psycopg2.connect(os.environ["BDNS_WRITE_DSN"], connect_timeout=5)) as conn:
        if args.action == "sync":
            result = update(conn, args.day, args.pages, args.refresh, args.impact_region)
            print(json.dumps(result))
            return int(result["state"] == "failed")
        with conn, conn.cursor() as cur:
            if args.action == "init":
                cur.execute(Path(__file__).with_suffix(".sql").read_text())
            else:
                cur.execute("SELECT pg_advisory_xact_lock(hashtext('bdns.history'))")
                if args.action == "withdraw":
                    suppress(cur, args.code)
                    return 0
                cur.execute("DELETE FROM bdns.snapshot WHERE day < %s OR captured < now()-interval '7 days'",
                            (date(today().year-4, 1, 1),))
                discard_orphans(cur)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(json.dumps(dict(state="failed", error=type(exc).__name__)))
        sys.exit(1)
