"""Read-only BDNS capture monitoring. No beneficiary data or upstream calls."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import date, timedelta
import json
import os
import sys
from zoneinfo import ZoneInfo

from .history import LEGAL, URL, today


def read_days(cur, first, last, hours=24):
    # Share the database clock and visibility boundary with bdns.public_grants.
    cur.execute("""SELECT day,id,captured,state,manifest->>'scanned',manifest->>'total_reported',
                          captured < now()-interval '7 days',manifest->'impact_region_id',
                          manifest->'filter_pages_read',manifest->'mixed',
                          captured < (now()+%s*interval '1 hour')-interval '7 days'
                   FROM bdns.latest WHERE day BETWEEN %s AND %s ORDER BY day""",
                (hours, first, last))
    days, due = {}, set()
    for day, sid, timestamp, state, scanned, total, expired, region, read, mixed, soon in cur.fetchall():
        key = day.isoformat()
        days[key] = dict(snapshot=sid, captured=timestamp.isoformat(),
                         state="expired" if expired else state,
                         impact_region_id=region, filter_pages_read=read, mixed=bool(mixed),
                         scanned=int(scanned) if scanned else None,
                         reported=int(total) if total else None)
        if soon and not expired and state != "failed":
            due.add(key)
    return days, due


def classify(row):
    if row is None:
        return "missing"
    if row["state"] in ("expired", "failed"):
        return row["state"]
    if row.get("mixed"):
        return "mixed"
    if row.get("impact_region_id") is not None:
        return "filtered_pages_read" if row.get("filter_pages_read") is True else "partial"
    return "pages_read" if row["state"] == "pages_read" else "partial"


def ranges(keys):
    spans = []
    for key in sorted(keys):
        day = date.fromisoformat(key)
        if spans and (day - spans[-1][1]).days == 1:
            spans[-1][1] = day
        else:
            spans.append([day, day])
    return [dict(start=str(a), end=str(b)) for a, b in spans]


def summarize(first, last, days, due, *, check_scope=False, region=None, hours=24, limit=3, horizon_year=None):
    counts = Counter()
    groups = {}
    for offset in range((last - first).days + 1):
        key = str(first + timedelta(days=offset))
        row = days.get(key)
        state = classify(row)
        if row and check_scope and row.get("impact_region_id") != region:
            state = "scope_conflict"
        counts[state] += 1
        if horizon_year and int(key[:4]) < horizon_year - 4:
            action = "leaving_window"
        elif state not in ("pages_read", "filtered_pages_read"):
            action = state
        elif key in due:
            action = "expiring"
        else:
            continue
        groups.setdefault(action, []).append(key)
    alerts = {}
    for action, keys in sorted(groups.items()):
        spans = ranges(keys)
        alerts[action] = dict(days=len(keys), ranges=spans[:limit], omitted_ranges=max(0, len(spans)-limit))
    return dict(date_basis="grant_date", requested_days=sum(counts.values()),
                day_counts=dict(counts), warning_hours=hours, alerts=alerts,
                attention_days=sum(map(len, groups.values())), remote_checked=False)


def audit(first, last, region, hours):
    import psycopg2
    now = today()
    if not (date(now.year-4, 1, 1) <= first <= last <= now and
            (last-first).days < 366 and 1 <= hours <= 168 and
            (region is None or 1 <= region <= 2147483647)):
        raise ValueError("invalid scope")
    with closing(psycopg2.connect(os.environ["BDNS_READ_DSN"], connect_timeout=2)) as db:
        db.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with db, db.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout='2s'")
            cur.execute("SELECT now()")
            checked = cur.fetchone()[0]
            days, due = read_days(cur, first, last, hours)
    summary = summarize(first, last, days, due, check_scope=True, region=region,
                        hours=hours, limit=366,
                        horizon_year=(checked + timedelta(hours=hours)).astimezone(
                            ZoneInfo("Europe/Madrid")).year)
    return dict(summary, source=URL, terms=LEGAL, checked_at=checked.isoformat(),
                date_from=str(first), date_to=str(last), impact_region_id=region,
                status="attention" if summary["attention_days"] else "ok",
                scope_note="Solo capturas y páginas del ámbito solicitado. No acredita un censo ni pagos.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=date.fromisoformat)
    parser.add_argument("--end", required=True, type=date.fromisoformat)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--impact-region", type=int)
    scope.add_argument("--unfiltered", action="store_true")
    parser.add_argument("--warning-hours", type=int, default=24)
    args = parser.parse_args()
    try:
        result = audit(args.start, args.end, args.impact_region, args.warning_hours)
    except Exception as exc:
        print(json.dumps(dict(status="unavailable", error=type(exc).__name__)))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return int(result["status"] != "ok")


if __name__ == "__main__":
    sys.exit(main())
