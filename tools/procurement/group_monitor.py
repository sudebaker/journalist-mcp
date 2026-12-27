"""Private, bounded BORME C acquisition. Never writes the served group catalog."""
from collections import Counter
from datetime import date, datetime, timedelta
import json
import os
import re
import time

import requests

from lxml import etree

from borme_search.archive import BOE, edition, many
from common.user_agent import OPERATOR_AGENT
from . import company_groups as groups
from .bidder_pdf import read_file
from .minutes import publish

MAX = 2 << 20
SECTION = "FUSIONES Y ABSORCIONES DE EMPRESAS"
REVISION = re.compile(r"rectificación|corrección de errores|deja[n]? sin efecto|anula y sustituye|fe de erratas", re.I)


def check(ok):
    if not ok:
        raise ValueError("invalid group monitoring input")


def save(folder, body, suffix):
    pin = groups.digest(body)
    path = folder / (pin + suffix)
    try:
        publish(path, body)
    except FileExistsError:
        check(read_file(path, MAX) == body)
    return pin


def load(folder, pin, suffix):
    check(re.fullmatch("[a-f0-9]{64}", pin))
    raw = read_file(folder / (pin + suffix), MAX)
    check(groups.digest(raw) == pin)
    return raw


def download(url, limit):
    headers = {"User-Agent": OPERATOR_AGENT, "Accept-Encoding": "identity"}
    if "/api/" in url:
        headers["Accept"] = "application/json"
    start = time.monotonic()
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url, headers=headers, allow_redirects=False, stream=True, timeout=(4, 10)) as r:
            check(r.status_code == 200 and r.headers.get("Content-Encoding", "identity") == "identity")
            raw = bytearray()
            for chunk in r.iter_content(32768):
                raw.extend(chunk)
                check(len(raw) <= limit and time.monotonic() - start <= 20)
            check(raw and int(r.headers.get("Content-Length", len(raw))) == len(raw))
            return bytes(raw)


def manifest(raw, day):
    response = json.loads(raw)
    summary = response["data"]["sumario"]
    meta = summary["metadatos"]
    check(str(response["status"]["code"]) == "200" and meta["publicacion"] == "BORME"
          and meta["fecha_publicacion"] == day.strftime("%Y%m%d") and summary["diario"])
    found, issues = {}, set()
    for issue in many(summary["diario"]):
        number = int(issue["numero"])
        check(number > 0 and number not in issues and issue["seccion"]
              and issue["sumario_diario"]["identificador"] == f"BORME-S-{day.year}-{number}")
        issues.add(number)
        sections = [s for s in many(issue["seccion"]) if s["codigo"] == "C"]
        check(len(sections) <= 1)
        for section in sections:
            check(section["apartado"])
            for part in many(section["apartado"]):
                if part["codigo"] != "003" and part["nombre"] != SECTION:
                    continue
                check(part["codigo"] == "003" and part["nombre"] == SECTION)
                check(("item" in part) != ("texto" in part))
                items = part.get("texto", part)["item"]
                check(items)
                for item in many(items):
                    cve = item["identificador"]
                    check(re.fullmatch(rf"BORME-C-{day.year}-[0-9]{{1,7}}", cve)
                          and cve not in found and len(found) < 80
                          and item["url_xml"] == BOE + "/diario_borme/xml.php?id=" + cve
                          and item["url_pdf"]["texto"] == BOE + f"/borme/dias/{day:%Y/%m/%d}/pdfs/{cve}.pdf")
                    found[cve] = number
    return found


def classify(folder, review, parsed, targets, anchors):
    _, title, lines, _ = parsed
    text = " ".join([title, *lines])
    if REVISION.search(text):
        links = []
        for original, prior in anchors:
            try:
                match = groups.replacement(folder, prior, review)
            except ValueError:
                continue
            links.append(dict(original, superseded_by=review, paragraph=match["paragraph"]))
        return dict(status="replacement_candidate" if links else "revision_review", links=links)
    if not re.search(r"\b[AB]-?[0-9]{8}\b", text, re.I):
        return dict(status="no_supported_identifier")
    try:
        record = groups.ownership(*parsed)
    except ValueError:
        hits = sorted({a+b for a, b in groups.TAX.findall(text)} & targets)
        return dict(status="unresolved_identifier_match" if hits else "unsupported", matched=hits)
    parties = record["companies"] + ([record["owner"]] if record["owner"] else [])
    hits = sorted({p["nif"] for p in parties} & targets)
    return dict(status="ownership_candidate" if hits else "outside_watch", matched=hits,
                kind=record["kind"], paragraphs=record["paragraphs"])


def run(job, folder, first, last, previous, apply, now):
    check(folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077
          and (last-first).days < 31)
    targets = set(job["nifs"])
    check(isinstance(job["nifs"], list) and len(targets) == len(job["nifs"]) <= 40
          and all(groups.corporate_number(n) for n in targets))
    check(isinstance(job["watch"], list) and len(job["watch"]) <= 12 and (targets or job["watch"]))
    anchors = []
    for item in job["watch"]:
        check(set(item) == {"cve", "sha256"})
        anchors.append((item, groups.read_notice(folder, item)))
    check(len({r["cve"] for r, _ in anchors}) == len(anchors))

    ledger = json.loads(load(folder, previous["ledger"], ".json")) if "ledger" in previous else {}
    for snapshot in ledger.values():
        load(folder, snapshot["calendar"], ".html")
        if "summary" in snapshot:
            load(folder, snapshot["summary"], ".summary")
        for item in snapshot["documents"].values():
            load(folder, item["sha256"], ".xml")
    days = [(first + timedelta(days=i)).isoformat() for i in range((last - first).days + 1)]
    check(ledger.keys() <= set(days))
    age = timedelta(hours=job["max_age_hours"])

    def due(key):
        return (key not in ledger or ledger[key].get("parser") != groups.VERSION
                or now - datetime.fromisoformat(ledger[key]["verified_at"]) >= age)

    # A pending revision never replaces the last complete inventory.
    pending = json.loads(load(folder, previous["pending_pin"], ".json")) if previous.get("pending_pin") else {}
    queue = sorted((k for k in days if due(k)), key=lambda k: ledger.get(k, {}).get("verified_at", ""))
    events, requests_made = [], 0
    alerts = {}
    detail = dict(from_date=days[0], to_date=days[-1], scope="BORME-C-003",
                  coverage="selected_publications_only", current_ownership="unverified")

    def get(url, limit=MAX):
        nonlocal requests_made
        if requests_made:
            time.sleep(1)
        requests_made += 1
        return download(url, limit)

    if apply and (queue or pending):
        key = pending["day"] if pending else queue[0]
        day = date.fromisoformat(key)
        check(key in days)
        old = ledger.get(key, {})
        staged = dict(pending.get("documents", {}))
        pending.update(day=key, documents=staged)
        try:
            url = BOE + f"/diario_borme/index.php?m={day.month}&a={day.year}"
            calendar = get(url)
            snapshot = dict(calendar=save(folder, calendar, ".html"), documents=staged,
                            parser=groups.VERSION,
                            verified_at=now.isoformat(), status="no_issue")
            expected = {}
            if edition(calendar, day):
                url = BOE + f"/datosabiertos/api/borme/sumario/{day:%Y%m%d}"
                raw = get(url)
                snapshot["summary"] = save(folder, raw, ".summary")
                expected = manifest(raw, day)
                snapshot["status"] = "observed" if expected else "no_notices"
            if pending.get("summary"):
                previous_set = manifest(load(folder, pending["summary"], ".summary"), day)
                check(previous_set.keys() <= expected.keys())
            if pending.get("summary") != snapshot.get("summary") or pending.get("parser") != groups.VERSION:
                staged.clear()
            pending.update(summary=snapshot.get("summary"), calendar=snapshot["calendar"], parser=groups.VERSION)
            check(old.get("status", "no_issue") == "no_issue" or "summary" in snapshot)
            check(old.get("documents", {}).keys() <= expected.keys())
            check(all(expected[cve] == doc["issue"] for cve, doc in old.get("documents", {}).items()))
            check(not any(set(expected).intersection(v["documents"]) for k, v in ledger.items() if k != key))
            tracked = {item["cve"] for item, _ in anchors}
            for prior_day in sorted(ledger):
                if prior_day >= key:
                    break
                for item in ledger[prior_day]["documents"].values():
                    if item["status"] == "ownership_candidate" and item["cve"] not in tracked:
                        review = dict(cve=item["cve"], sha256=item["sha256"])
                        if len(anchors) < groups.MAX_DOCS:
                            anchors.append((review, groups.read_notice(folder, review)))
                        else:
                            snapshot["watch_truncated"] = True
            for cve, number in expected.items():
                if cve in staged:
                    load(folder, staged[cve]["sha256"], ".xml")
                    continue
                if requests_made >= 6:
                    break
                raw = get(BOE + "/diario_borme/xml.php?id=" + cve, groups.LIMIT)
                pin = groups.digest(raw)
                parsed = groups.parse_notice(raw, cve, pin)
                check(parsed[0] == number and parsed[3]["publication_date"] == key)
                save(folder, raw, ".xml")
                review = dict(cve=cve, sha256=pin)
                staged[cve] = dict(review, issue=number, **classify(folder, review, parsed, targets, anchors))
            if staged.keys() == expected.keys():
                for cve, item in staged.items():
                    prior = old.get("documents", {}).get(cve)
                    if prior != item and (prior or item["status"] not in (
                            "unsupported", "outside_watch", "no_supported_identifier")):
                        events.append(dict(code="borme_groups", event="version_observed" if prior else item["status"],
                                           day=key, cve=cve, sha256=item["sha256"],
                                           previous_sha256=prior["sha256"] if prior else None))
                if old:
                    snapshot["previous_ledger"] = previous["ledger"]
                ledger[key] = snapshot
                pending = {}
        except (ValueError, KeyError, TypeError, OSError, requests.RequestException, etree.XMLSyntaxError):
            pending["failed"] = True
    if pending and pending.get("failed"):
        alerts["incomplete_revision"] = 1
    outstanding = sum(due(k) for k in days)
    if outstanding:
        alerts["pending_days"] = outstanding
    if apply:
        body = json.dumps(ledger, sort_keys=True).encode()
        check(len(body) <= MAX)
        detail["ledger"] = save(folder, body, ".json")
    elif "ledger" in previous:
        detail["ledger"] = previous["ledger"]
    docs = [doc for k in sorted(ledger) for doc in ledger[k]["documents"].values()]
    detail["classification"] = dict(Counter(d["status"] for d in docs))
    detail["day_status"] = dict(Counter(v["status"] for v in ledger.values()))
    detail["verified_at_by_day"] = {k: v["verified_at"] for k, v in ledger.items()}
    if any(v.get("watch_truncated") for v in ledger.values()):
        alerts["watch_truncated"] = 1
    excluded = {link["cve"] for d in docs for link in d.get("links", [])}
    drafts = []
    for doc in docs:
        if doc["status"] == "ownership_candidate" and doc["cve"] not in excluded:
            drafts.append({k: doc[k] for k in ("cve", "sha256")})
        for link in doc.get("links", []):
            drafts.append({k: link[k] for k in ("cve", "sha256", "superseded_by")})
    detail["proposal_count"] = len(drafts)
    versions = {d["cve"]: d["sha256"] for d in docs}
    if any(versions.get(d["cve"], d["sha256"]) != d["sha256"] for d in drafts):
        alerts["ambiguous_proposal"] = 1
    elif drafts:
        try:
            groups.build(folder, drafts)
        except ValueError:
            alerts["ambiguous_proposal"] = 1
        else:
            body = json.dumps(drafts, sort_keys=True).encode()
            detail["proposal_sha256"] = save(folder, body, ".review.json") if apply else groups.digest(body)
    detail.update(requests=requests_made, days=len(days), inventoried=len(ledger), due=outstanding,
                  documents=sum(len(v["documents"]) for v in ledger.values()),
                  staged=len(pending.get("documents", {})), next_day=pending.get("day") or next(
                      (k for k in days if due(k)), None))
    if pending:
        detail["pending_pin"] = (save(folder, json.dumps(pending, sort_keys=True).encode(), ".json")
                                 if apply else previous["pending_pin"])
    return detail, alerts, events
