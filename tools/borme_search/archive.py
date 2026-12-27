"""Operator-only official BORME-A archive. Network access only on explicit writes."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg2
import requests
from borme_search.main import company_name_key, parse_province_xml
from borme_search.section_a_index import check_document, check_province, read_bounded
from common.user_agent import new_user_agent
from procurement.corporate_events import registration
from psycopg2 import sql
from psycopg2.extras import Json, execute_values

BOE = "https://www.boe.es"
VERSION = "section-a-1"
MAX = 8 << 20


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def edition(raw, day):
    page = raw.decode("utf-8")
    prefix = f"/borme/dias/{day:%Y/%m}/"
    require(prefix in page, "calendar_month")
    if prefix + f"{day.day:02}/" in page:
        return True
    # Some closed months leave the last Saturday's title empty. Require both
    # the calendar's explicit non-publication class and the weekday header.
    if day.weekday() == 5 and re.search(
        rf'<td headers="head6{day.month:02}" class="diaNOP" title="">{day.day}</td>',
        page,
    ):
        return False
    require(
        re.search(
            r'<td [^>]*class="dia(?:NOP|FES)"[^>]*title="[^"]*sin diario">\s*'
            + str(day.day)
            + r"</td>",
            page,
            re.IGNORECASE,
        ),
        "calendar_unknown",
    )
    return False


def many(x):
    return x if isinstance(x, list) else [x]


def documents(raw, day, province):
    response = json.loads(raw)
    summary = response["data"]["sumario"]
    meta = summary["metadatos"]
    require(
        str(response["status"]["code"]) == "200"
        and meta["publicacion"] == "BORME"
        and meta["fecha_publicacion"] == day.strftime("%Y%m%d"),
        "summary_identity",
    )
    found = {}
    issues = many(summary["diario"])
    require(issues, "empty_summary")
    for issue in issues:
        number = str(issue["numero"])
        require(
            re.fullmatch("[0-9]+", number)
            and issue["sumario_diario"]["identificador"]
            == f"BORME-S-{day.year}-{number}"
            and issue["seccion"],
            "issue_identity",
        )
        for section in many(issue["seccion"]):
            if section["codigo"] != "A":
                continue
            require(section["item"], "empty_section")
            for item in many(section["item"]):
                cve = item["identificador"]
                require(
                    re.fullmatch(rf"BORME-A-{day.year}-{number}-[0-9]{{2}}", cve),
                    "bad_cve",
                )
                if not cve.endswith("-" + province):
                    continue
                xml = BOE + "/diario_borme/xml.php?id=" + cve
                pdf = BOE + f"/borme/dias/{day:%Y/%m/%d}/pdfs/{cve}.pdf"
                require(
                    item["url_xml"] == xml and item["url_pdf"]["texto"] == pdf,
                    "bad_link",
                )
                found[cve] = {"cve": cve, "xml": xml, "pdf": pdf}
    return list(found.values())


def headings(raw, cve, day, province):
    check_document(cve, day, province)
    text = raw.decode("utf-8-sig")
    require("<!DOCTYPE" not in text, "doctype")
    root = ET.fromstring(text)
    require(
        root.findtext("./metadatos/identificador") == cve
        and root.findtext("./metadatos/fecha_publicacion") == day.strftime("%Y%m%d"),
        "xml_identity",
    )
    rows = []
    seen = set()
    for item in parse_province_xml(text):
        number, title = item["numero_anuncio"], item["name"]
        key = company_name_key(title)
        require(number and number not in seen and key and item["acts"], "bad_heading")
        seen.add(number)
        rows.append((number, title, key))
    require(rows, "empty_xml")
    return rows


class Archive:
    def __init__(self, db, folder, offline, refresh=False):
        self.refresh = refresh
        self.db = db
        self.folder = folder
        require(folder.is_absolute(), "absolute_archive_required")
        if not offline:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(
            not folder.is_symlink()
            and folder.stat().st_uid == os.getuid()
            and not folder.stat().st_mode & 0o077,
            "private_absolute_archive_required",
        )
        self.offline = offline
        self.requests = self.parsed = self.last = 0
        self.session = requests.Session()
        self.session.headers["User-Agent"] = new_user_agent()

    def download(self, url):
        require(not self.offline, "offline_cache_miss")
        for attempt in range(3):
            time.sleep(max(0, self.last + 0.75 - time.monotonic()))
            self.last = time.monotonic()
            self.requests += 1
            try:
                headers = {"Accept": "application/json"} if "/api/" in url else {}
                with self.session.get(
                    url,
                    headers=headers,
                    stream=True,
                    timeout=(5, 12),
                    allow_redirects=False,
                ) as r:
                    if r.status_code == 200:
                        data = bytearray()
                        for part in r.iter_content(65536):
                            data.extend(part)
                            require(
                                len(data) <= MAX and time.monotonic() - self.last < 30,
                                "budget",
                            )
                        return bytes(data)
                    require(
                        r.status_code in (429, 500, 502, 503, 504),
                        f"http_{r.status_code}",
                    )
            except requests.RequestException:
                pass
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
        raise ValueError("network_retries_exhausted")

    def verified(self, sha):
        require(re.fullmatch("[0-9a-f]{64}", sha), "bad_hash")
        path = self.folder / sha
        path.stat()  # A missing file may be reacquired; a damaged one requires review.
        require(
            not path.is_symlink()
            and path.is_file()
            and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077,
            "file",
        )
        raw = read_bounded(path, MAX)
        require(hashlib.sha256(raw).hexdigest() == sha, "hash_mismatch")
        return raw

    def get(self, url, *, calendar_day=None):
        with self.db, self.db.cursor() as cur:
            cur.execute(
                """SELECT sha FROM borme.files WHERE url=%s
                   AND ((retrieved AT TIME ZONE 'Europe/Madrid')::date > %s OR %s::date IS NULL)
                   ORDER BY retrieved DESC LIMIT 1""",
                (url, calendar_day, calendar_day),
            )
            row = cur.fetchone()
        if row and not self.refresh:
            try:
                return row[0], self.verified(row[0])
            except FileNotFoundError:
                if self.offline:
                    raise
        raw = self.download(url)
        sha = hashlib.sha256(raw).hexdigest()
        with tempfile.NamedTemporaryFile(dir=self.folder) as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
            try:
                (self.folder / sha).hardlink_to(tmp.name)
            except FileExistsError:
                self.verified(sha)
        with self.db, self.db.cursor() as cur:
            cur.execute(
                "INSERT INTO borme.files(url,sha,bytes) VALUES(%s,%s,%s) ON CONFLICT(url,sha) DO UPDATE SET retrieved=clock_timestamp()",
                (url, sha, len(raw)),
            )
        return sha, raw

    def process(self, day, province):
        params = (province, day, VERSION)
        manifest = {}
        try:
            with self.db, self.db.cursor() as cur:
                cur.execute(
                    """SELECT status,manifest FROM borme.days
                    WHERE province=%s AND day=%s AND parser=%s""",
                    params,
                )
                cached = cur.fetchone()
                if cached and cached[0] == "failed" and not self.refresh:
                    # An interrupted official revision must not silently fall
                    # back to a superseded file from the URL cache.
                    cur.execute(
                        """SELECT reason FROM borme.errors
                           WHERE province=%s AND day=%s AND parser=%s
                           ORDER BY occurred DESC LIMIT 1""",
                        params,
                    )
                    last = cur.fetchone()
                    if last and last[0].startswith("refresh:"):
                        print(day, "refresh_day_required", file=sys.stderr)
                        return "failed"
                    cached = None
            if cached and not self.refresh:
                status, manifest = cached
                for sha in manifest.values():
                    self.verified(sha)
                return status
            url = BOE + f"/diario_borme/index.php?m={day.month}&a={day.year}"
            # A snapshot taken before the close of this day cannot establish
            # its publication status, even when the URL is unchanged.
            manifest[url], page = self.get(url, calendar_day=day)
            status = "no_issue"
            if edition(page, day):
                url = BOE + f"/datosabiertos/api/borme/sumario/{day:%Y%m%d}"
                manifest[url], summary = self.get(url)
                status = "no_document"
                for doc in documents(summary, day, province):
                    xml, cve = doc["xml"], doc["cve"]
                    manifest[xml], raw = self.get(xml)
                    identity = (cve, manifest[xml], VERSION)
                    with self.db, self.db.cursor() as cur:
                        cur.execute(
                            "SELECT 1 FROM borme.documents WHERE cve=%s AND sha=%s AND parser=%s",
                            identity,
                        )
                        if not cur.fetchone():
                            rows = headings(raw, cve, day, province)
                            self.parsed += 1
                            cur.execute(
                                """INSERT INTO borme.documents
                                (cve,sha,parser,province,day,xml,pdf,summary_sha,notices)
                                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                                identity
                                + (
                                    province,
                                    day,
                                    xml,
                                    doc["pdf"],
                                    manifest[url],
                                    len(rows),
                                ),
                            )
                            execute_values(
                                cur,
                                "INSERT INTO borme.headings VALUES %s",
                                [identity + row for row in rows],
                            )
                    status = "indexed"
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            ET.ParseError,
            psycopg2.DataError,
            RecursionError,
        ) as exc:
            status = "failed"
            reason = str(exc) if type(exc) is ValueError else type(exc).__name__
            if self.refresh:
                reason = "refresh:" + reason
            with self.db, self.db.cursor() as cur:
                cur.execute(
                    "INSERT INTO borme.errors(province,day,parser,reason,manifest) VALUES(%s,%s,%s,%s,%s)",
                    params + (reason[:100], Json(manifest)),
                )
            print(day, reason[:100], flush=True, file=sys.stderr)
        with self.db, self.db.cursor() as cur:
            cur.execute(
                """INSERT INTO borme.previous_days
                SELECT * FROM borme.days WHERE province=%s AND day=%s AND parser=%s
                AND (status<>%s OR manifest<>%s)""",
                params + (status, Json(manifest)),
            )
            cur.execute(
                """INSERT INTO borme.days(province,day,parser,status,manifest) VALUES(%s,%s,%s,%s,%s)
                ON CONFLICT(province,day,parser) DO UPDATE SET status=excluded.status,
                manifest=excluded.manifest, updated=now()""",
                params + (status, Json(manifest)),
            )
        return status


def read_notice(db, cur, args):
    cur.execute(
        """SELECT day,province,title,xml,pdf,summary_sha FROM borme.documents
        JOIN borme.headings USING(cve,sha,parser)
        WHERE cve=%s AND number=%s AND sha=%s AND parser=%s""",
        (args.cve, args.number, args.sha, VERSION),
    )
    row = cur.fetchone()
    require(row, "unknown notice version")
    day, province, title, xml, pdf, summary_sha = row
    archive = Archive(db, Path(os.environ["BORME_ARCHIVE"]), True)
    raw = archive.verified(args.sha)
    summary = archive.verified(summary_sha)
    require(
        {"cve": args.cve, "xml": xml, "pdf": pdf} in documents(summary, day, province),
        "summary_mismatch",
    )
    records = [
        item
        for item in parse_province_xml(raw.decode("utf-8-sig"))
        if item["numero_anuncio"] == args.number and item["name"] == title
    ]
    require(len(records) == 1, "notice_mismatch")
    # Each BORME paragraph can have its own registration, possibly in a
    # different year. Keep the raw acts and never infer an agreement date.
    registrations = []
    for index, act in enumerate(records[0]["acts"]):
        raw = " ".join(act.split()).partition("Datos registrales.")[2]
        entry = registration(raw, day.isoformat())
        registrations.append(dict(
            act_index=index,
            sheet=entry["sheet"] if entry else None,
            inscription_number=entry["entry"] if entry else None,
            registration_date=entry["registration_date"] if entry else None,
        ))
    return dict(
        registrations=registrations,
        publication=day,
        province=province,
        cve=args.cve,
        xml=xml,
        pdf=pdf,
        sha256=args.sha,
        parser=VERSION,
        identity="name_candidate",
        current_status="unverified",
        **records[0],
    )


def lookup(db, args):
    count = (args.end - args.start).days + 1
    params = (VERSION, args.province, args.start, args.end)
    with db.cursor() as cur:
        cur.execute(
            """SELECT day,status FROM borme.days WHERE parser=%s AND province=%s
                       AND day BETWEEN %s AND %s ORDER BY day""",
            params,
        )
        ledger = dict(cur.fetchall())
        states = Counter(ledger.values())
        states["pending"] = count - len(ledger)
        result = {
            "source": "BOE",
            "section": "A",
            "date_basis": "publication",
            "parser": VERSION,
            "province": args.province,
            "start": args.start,
            "end": args.end,
            "days": states,
            "failed": [day for day in ledger if ledger[day] == "failed"],
            "coverage": "unknown"
            if not ledger
            else "partial"
            if states["pending"] or states["failed"]
            else "requested_days_accounted",
        }
        if args.action in ("plan", "update"):
            work = []
            for offset in range(count):
                day = args.start + timedelta(days=offset)
                state = ledger.get(day, "pending")
                if state in ("pending", "failed"):
                    work.append(dict(day=day, state=state))
            result.update(reusable_days=count - len(work),
                          work_days=len(work), selected=work[:args.max_days],
                          deferred=len(work[args.max_days:]))
        base = """ FROM borme.documents d JOIN borme.days l USING(parser,day,province)
                   WHERE d.parser=%s AND d.province=%s AND d.day BETWEEN %s AND %s
                   AND l.status='indexed' AND l.manifest->>d.xml=d.sha"""
        cur.execute("SELECT count(*),coalesce(sum(notices),0)" + base, params)
        result["documents"], result["notices"] = cur.fetchone()
        if args.action == "find":
            key = company_name_key(args.name)
            require(key and len(args.name) <= 200, "company name required")
            cur.execute(
                """SELECT day,h.title,h.cve,h.number,d.xml,d.pdf,h.sha FROM
                (SELECT d.*"""
                + base
                + """) d JOIN borme.headings h USING(cve,sha,parser)
                WHERE normalized=%s ORDER BY day,h.cve,h.number LIMIT 21""",
                params + (key,),
            )
            rows = cur.fetchall()
            result.update(
                current_status="unverified",
                truncated=len(rows) > 20,
                outcome="name_candidate"
                if rows
                else "not_found_in_scope"
                if result["coverage"] == "requested_days_accounted"
                else "inconclusive",
                results=[
                    dict(
                        zip(
                            (
                                "publication",
                                "title",
                                "cve",
                                "notice",
                                "xml",
                                "pdf",
                                "sha256",
                            ),
                            row,
                        )
                    )
                    for row in rows[:20]
                ],
            )
        return result


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("migrate").add_argument("reader")
    notice = commands.add_parser("notice")
    notice.add_argument("cve")
    notice.add_argument("number")
    notice.add_argument("sha")
    for name in ("backfill", "coverage", "find", "plan", "update"):
        action = commands.add_parser(name)
        action.add_argument("province")
        action.add_argument("start", type=date.fromisoformat)
        action.add_argument("end", type=date.fromisoformat)
        if name in ("plan", "update"):
            action.add_argument("--max-days", type=int, default=31,
                                help="first 1-366 pending or failed publication dates (default 31)")
        if name == "update":
            action.add_argument("--offline", action="store_true")
        if name == "backfill":
            flags = action.add_mutually_exclusive_group()
            flags.add_argument("--offline", action="store_true")
            flags.add_argument("--refresh-day", action="store_true")
        if name == "find":
            action.add_argument("name")
    args = parser.parse_args()
    writer = args.action in ("migrate", "backfill", "update")
    if args.action in ("plan", "update") and not 1 <= args.max_days <= 366:
        parser.error("--max-days must be 1-366")
    db = psycopg2.connect(
        os.environ["BORME_WRITE_DSN" if writer else "BORME_READ_DSN"],
        connect_timeout=5,
        options="-c statement_timeout=15000",
    )
    db.set_session(
        readonly=not writer,
        isolation_level="READ COMMITTED" if writer else "REPEATABLE READ",
    )
    with db, db.cursor() as cur:
        if writer:
            cur.execute("SELECT pg_try_advisory_lock(hashtext('borme.archive.writer'))")
            require(cur.fetchone()[0], "another writer active")
        if args.action == "migrate":
            cur.execute(Path(__file__).with_suffix(".sql").read_text())
            cur.execute(
                "SELECT current_user,rolsuper,rolcreaterole,rolcreatedb FROM pg_roles WHERE rolname=%s",
                (args.reader,),
            )
            role = cur.fetchone()
            require(
                role and role[0] != args.reader and not any(role[1:]),
                "separate limited reader required",
            )
            reader = sql.Identifier(args.reader)
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA borme TO {}").format(reader))
            cur.execute(
                sql.SQL(
                    "GRANT SELECT ON borme.documents,borme.headings,borme.days,borme.files TO {}"
                ).format(reader)
            )
            return
        if args.action == "notice":
            print(
                json.dumps(read_notice(db, cur, args), default=str, ensure_ascii=False)
            )
            return
        check_province(args.province)
        count = (args.end - args.start).days + 1
        today = datetime.now(ZoneInfo("Europe/Madrid")).date()
        require(1 <= count <= 366 and args.end < today, "require 1-366 past days")
        if not writer:
            print(json.dumps(lookup(db, args), default=str, ensure_ascii=False))
            return
        if args.action == "update":
            plan = lookup(db, args)
    if args.action == "update":
        folder = Path(os.environ["BORME_ARCHIVE"])
        require(not args.offline or folder.is_dir(), "offline archive directory required")
        archive = Archive(db, folder, args.offline)
        processed = []
        for item in plan["selected"]:
            day = item["day"]
            processed.append(dict(day=day, previous=item["state"],
                                  status=archive.process(day, args.province)))
        with db:
            remaining = lookup(db, args)
        print(json.dumps(dict(processed=processed, requests=archive.requests,
                              parsed=archive.parsed, remaining=remaining), default=str))
        if remaining["failed"]:
            raise SystemExit(2)
        if remaining["work_days"]:
            raise SystemExit(3)
        return
    if args.action == "backfill":
        require(not args.refresh_day or count == 1, "refresh one day only")
        archive = Archive(
            db, Path(os.environ["BORME_ARCHIVE"]), args.offline, args.refresh_day
        )
        counts = Counter()
        for offset in range(count):
            day = args.start + timedelta(days=offset)
            counts[archive.process(day, args.province)] += 1
            if (offset + 1) % 15 == 0 or offset + 1 == count:
                print(
                    day,
                    dict(counts),
                    "requests",
                    archive.requests,
                    "parsed",
                    archive.parsed,
                    flush=True,
                )
        if counts["failed"]:
            raise SystemExit(2)
        return


if __name__ == "__main__":
    main()
