"""Offline operator index. No MCP registration, network or automatic date selection."""
import argparse
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
import tempfile
import xml.etree.ElementTree as ET

from borme_search.main import company_name_key, parse_province_xml


def read_bounded(path, maximum):
    with path.open("rb") as source:
        data = source.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("file exceeds local budget")
    return data


def check_province(province):
    if not re.fullmatch(r"0[1-9]|[1-4][0-9]|5[0-2]", province):
        raise ValueError("expected two-digit province code")


def check_document(cve, day, province):
    check_province(province)
    if not re.fullmatch(rf"BORME-A-{day.year}-[0-9]+-{province}", cve):
        raise ValueError("inconsistent section A reference")


def add(directory, xml):
    raw = read_bounded(xml, 8 << 20)
    text = raw.decode("utf-8-sig")
    if "<!DOCTYPE" in text:
        raise ValueError("unexpected DTD")
    root = ET.fromstring(text)
    cve = root.findtext("./metadatos/identificador") or ""
    stamp = root.findtext("./metadatos/fecha_publicacion") or ""
    if not re.fullmatch("[0-9]{8}", stamp):
        raise ValueError("invalid publication date")
    day = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:]))
    province = cve.split("-")[-1]
    check_document(cve, day, province)
    entries = {}
    seen = set()
    for item in parse_province_xml(text):
        number = item["numero_anuncio"]
        name = item["name"]
        key = company_name_key(name)
        if not number or number in seen or not key or not item["acts"]:
            raise ValueError("incomplete or duplicate notice")
        seen.add(number)
        entries.setdefault(key, []).append([number, name])
    if not entries:
        raise ValueError("no usable headings")
    index = dict(cve=cve, publication=day.isoformat(), xml_sha256=hashlib.sha256(raw).hexdigest(),
                 headings=entries)
    data = json.dumps(index, ensure_ascii=False, sort_keys=True).encode()
    if len(data) > 1 << 20:
        raise ValueError("index exceeds daily budget")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / f"{day}-{province}.json"
    with tempfile.NamedTemporaryFile(dir=directory) as tmp:
        tmp.write(data)
        tmp.flush()
        try:
            target.hardlink_to(tmp.name)
        except FileExistsError:
            if read_bounded(target, 1 << 20) != data:
                raise ValueError("conflicting file, review manually") from None
    return {"cve": cve, "notices": len(seen), "publication": day.isoformat()}


def find(directory, name, province, start, end):
    key = company_name_key(name)
    days = (end - start).days + 1
    if not key or len(name) > 200 or not 1 <= days <= 31:
        raise ValueError("provide a company name and 1-31 publication days")
    check_province(province)
    indexed, missing, failed, hits = [], [], [], []
    for offset in range(days):
        day = start + timedelta(days=offset)
        stamp = day.isoformat()
        try:
            entry = json.loads(read_bounded(directory / f"{stamp}-{province}.json", 1 << 20))
            cve = entry["cve"]
            check_document(cve, day, province)
            if entry["publication"] != stamp or not re.fullmatch("[a-f0-9]{64}", entry["xml_sha256"]):
                raise ValueError("invalid provenance")
            rows = entry["headings"].get(key, [])
            if not isinstance(rows, list):
                raise ValueError("invalid rows")
            batch = []
            for number, title in rows[:6]:
                if not re.fullmatch("[0-9]+", number) or company_name_key(title) != key:
                    raise ValueError("invalid heading")
                batch.append(dict(publication=stamp, cve=cve, numero_anuncio=number, title=title,
                                  xml_sha256=entry["xml_sha256"],
                                  url=f"https://www.boe.es/diario_borme/txt.php?id={cve}"))
        except FileNotFoundError:
            missing.append(stamp)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
            failed.append(stamp)
        else:
            indexed.append(stamp)
            hits.extend(batch)
    return dict(province=province, indexed=indexed, missing=missing, failed=failed,
                provenance="local_unverified", coverage="unknown", current_status="unverified",
                outcome="name_candidate" if hits else "not_found_in_index" if indexed else "unavailable",
                results=hits[:5], truncated=len(hits) > 5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("add").add_argument("xml", type=Path)
    search = actions.add_parser("find")
    search.add_argument("name")
    search.add_argument("province")
    search.add_argument("start", type=date.fromisoformat)
    search.add_argument("end", type=date.fromisoformat)
    args = vars(parser.parse_args())
    action = args.pop("action")
    print(json.dumps((add if action == "add" else find)(**args), ensure_ascii=False))
