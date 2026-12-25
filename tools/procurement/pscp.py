"""Reviewed PSCP snapshots. No network, no implicit joins to PLACSP."""
import argparse
from datetime import datetime
from decimal import Decimal, localcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .archive import archive_local
from .execution import NOTE
from .ute import load_events, MAX_FILE

ROOT = "https://contractaciopublica.cat/portal-api/documents-publicacio/"
CAT = "https://analisi.transparenciacatalunya.cat/resource/"
VERSION = "pscp-1"
FIELDS = {
    "modificacions": ("modification", "incrementPreu", ("dataModificacio",)),
    "prorrogues": ("extension", "importProrroga",
                   ("dataResolucio", "dataIniciProrroga", "dataFiProrroga")),
    "extincions": ("extinction", "preuFinal",
                   ("dataLiquidacio", "dataRecepcio", "dataResolucio")),
    "altresActuacionsExecucio": ("other", None, ()),
}


def day(raw):
    if not raw:
        return None
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("timestamp without offset")
    return dt.astimezone(ZoneInfo("Europe/Madrid")).date().isoformat()


def number(value):
    if value is None:
        return None
    if not re.fullmatch(r"-?[0-9]{1,16}(?:\.[0-9]{1,24})?", str(value)):
        raise ValueError("unsupported amount")
    return Decimal(str(value))


def scope(doc, phase):
    p = doc["publicacio"]
    key = (str(doc["organ"]["organContractacioId"]), doc["idExpedient"], doc["codiExpedient"])
    if (p["fase"]["ca"] != phase or key[1] != p["expedientId"] or not key[0].isdigit()
            or not all(isinstance(x, str) and x.strip() for x in key) or type(p["teLots"]) != bool):
        raise ValueError("unverified phase or scope")
    lots = {}
    for i, lot in enumerate(p["dadesPublicacioLot"]):
        n = str(lot.get("numeroLot", "0"))
        if not n.isdigit() or (n != "0") != p["teLots"] or n in lots:
            raise ValueError("ambiguous lot")
        lots[n] = (i, lot)
    ids = {str(l["publicacioExpedientId"]) for _, l in lots.values()}
    if len(ids) != 1 or not re.fullmatch("[0-9]{1,14}", next(iter(ids))):
        raise ValueError("ambiguous publication")
    return key, lots, ids.pop()


def reference(doc, digest, url):
    return dict(url=url, sha256=digest, published=doc["dataPublicacioReal"],
                schema=doc["versio"], phase=doc["publicacio"]["fase"]["ca"])


def original(doc, key, lot_id, lot, award, catalogue, currency):
    if not award:
        return None
    a, digest = award
    other, lots, pid = scope(a, "Adjudicació")
    if other != key or lot_id not in lots:
        raise ValueError("award scope mismatch")
    i, row = lots[lot_id]
    date = day(row.get("dataAdjudicacio"))
    net = number(row.get("importAdjudicacio"))
    gross = number(row.get("importAdjudicacioIva"))
    links = [r for r in catalogue if str(r["codi_organ"]) == key[0] and r["codi_expedient"] == key[2]
             and str(r.get("numero_lot") or "0") == lot_id]
    if len(links) != 1:
        raise ValueError("ambiguous award link")
    url = links[0]["url_json_adjudicacio"]["url"]
    if not (url == ROOT + "json/" + pid or url.startswith(ROOT + "json-xifrat/" + pid + "/")):
        raise ValueError("award publication mismatch")
    if (not date or date != day(lot.get("dataAdjudicacio"))
            or not day(a["dataPublicacioReal"]) or not day(doc["dataPublicacioReal"])
            or not date <= day(a["dataPublicacioReal"]) <= day(doc["dataPublicacioReal"])
            or net is None or net <= 0 or gross is None or gross < net
            or a["publicacio"].get("tipusEsmena")
            or len(row.get("empresesAdjudicataries", [])) != 1
            or number(lot.get("importAdjudicacio")) != net):
        return None
    return dict(reference(a, digest, url), date=date, amount=str(net), tax="excluded",
                gross=str(gross), currency=currency, pointer=f"/publicacio/dadesPublicacioLot/{i}")


def comparison(events, base):
    with localcontext() as context:
        context.prec = 48
        return _compare(events, base)


def _compare(events, base):
    finals = [e for e in events if e["type"] == "extinction"]
    if not base or len(finals) != 1:
        return dict(status="no_unique_final_or_verified_award", delta=None)
    final = finals[0]
    end = final["dates"].get("dataLiquidacio") or final["dates"].get("dataResolucio")
    if (not end or end < base["date"] or not base["currency"] or final["currency"] != base["currency"]
            or base["tax"] != "excluded" or final["tax"] != "excluded"
            or final["amount"] is None or number(final["amount"]) <= 0 or number(base["amount"]) <= 0):
        return dict(status="incomparable", delta=None)
    delta = number(final["amount"]) - number(base["amount"])
    result = dict(status="final_minus_award", delta=str(delta), currency=base["currency"], tax="excluded")
    others = [e for e in events if e is not final]
    if len(others) == 1:
        mod = others[0]
        when = mod["dates"].get("dataModificacio")
        if (mod["type"] == "modification" and mod["subtype"] == "Objectiva"
                and mod["amount"] is not None and mod["currency"] == base["currency"]
                and mod["tax"] == base["tax"] and when and base["date"] <= when <= end):
            result["difference_vs_single_modification"] = str(delta - number(mod["amount"]))
    return result


def extract(doc, digest, catalogue, currency=None, award=None, links=()):
    key, lots, pid = scope(doc, "Execució")
    url = ROOT + "json/" + pid
    output = []
    for n, (i, lot) in lots.items():
        events = []
        for field, (kind, money, dates) in FIELDS.items():
            for j, item in enumerate(lot.get(field, [])):
                subtype = (item.get("tipusModificacio") or {}).get("ca")
                reason = (item.get("motiuExtincio") or {}).get("ca")
                label = item["tipusActuacioExecucio"]["ca"]
                if subtype:
                    label += f" ({subtype})"
                amount = number(item.get(money)) if money else None
                event_dates = {k: day(item[k]) for k in dates if item.get(k)}
                matches = [r for r in catalogue if r["url_json"] == url
                           and str(r["codi_organ"]) == key[0] and r["codi_expedient"] == key[2]
                           and str(r["numero_lot"]) == n and r["tipus_actuacio_execucio"] == label
                           and amount is not None and number(r.get("import_sense_iva")) == amount
                           and (not r.get("data") or r["data"][:10] in event_dates.values())]
                if len(matches) == 1 and any(e.get("catalogue_index") == catalogue.index(matches[0])
                                             for e in events):
                    raise ValueError("one catalogue row for multiple events")
                events.append(dict(type=kind, catalogue_index=catalogue.index(matches[0]) if len(matches) == 1 else None, label=label, subtype=subtype, reason=reason,
                                   pointer=f"/publicacio/dadesPublicacioLot/{i}/{field}/{j}",
                                   identifier=item.get("identificador"), dates=event_dates,
                                   amount_field=money, amount=str(amount) if amount is not None else None,
                                   currency=currency, tax="excluded" if len(matches) == 1 else "unknown"))
        base = original(doc, key, n, lot, award, links, currency)
        output.append(dict(lot_id=None if n == "0" else n, events=events,
                           execution_award_field_not_baseline=lot.get("importAdjudicacio"),
                           original_award=base, comparison=comparison(events, base)))
    return dict(dataset="pscp_execution", source_id=pid, buyer_id=key[0], expediente_id=key[1],
                folder_id=key[2], adapter=VERSION, source=reference(doc, digest, url),
                amendment=(doc["publicacio"].get("tipusEsmena") or {}).get("ca"),
                lots=output, currency_basis="operator_review" if currency else "unknown",
                coverage="selected_publication_only", note=NOTE)


def validate(row):
    if (row["adapter"] != VERSION or row["dataset"] != "pscp_execution"
            or row["source"]["url"] != ROOT + "json/" + row["source_id"]
            or not re.fullmatch("[a-f0-9]{64}", row["source"]["sha256"])
            or not isinstance(row["lots"], list) or len(json.dumps(row, ensure_ascii=False).encode()) > 60000):
        raise ValueError("invalid snapshot")


def lookup(args):
    from .query import RecoverableQueryError
    pid = args.get("source_id")
    if (not isinstance(pid, str) or not re.fullmatch("[0-9]{1,14}", pid)
            or set(args) - {"dataset", "source_id", "execution_sha256"}):
        raise RecoverableQueryError("pscp_execution: use publication ID as source_id, optional execution_sha256 only")
    pin = args.get("execution_sha256")
    if pin is not None and (not isinstance(pin, str) or not re.fullmatch("[0-9a-f]{64}", pin)):
        raise RecoverableQueryError("invalid execution_sha256")
    records, status = load_events("PSCP", validate)
    versions = {}
    for row in records:
        if row["source_id"] != pid:
            continue
        key = row["source"]["sha256"]
        if key in versions and versions[key] != row:
            return dict(status="conflicting_reviews", note=NOTE)
        versions[key] = row
    if not pin and len(versions) > 1:
        return dict(status="select_version", execution_sha256=sorted(versions), note=NOTE)
    hit = versions.get(pin) if pin else next(iter(versions.values()), None)
    if not hit:
        return dict(status="not_in_snapshot" if status == "loaded" else status, note=NOTE)
    return dict(hit, status="partial")


def save(path, raw):
    with open(path, "xb", opener=lambda p, f: os.open(p, f, 0o600)) as out:
        out.write(raw)


def archive(path, directory):
    if path.is_symlink() or not path.is_file():
        raise ValueError("regular input file required")
    with path.open("rb") as src:
        raw = src.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("input too large")
    data = json.loads(raw, parse_float=str)
    if isinstance(data, list) and len(data) > 1000:
        raise ValueError("catalogue row limit")
    digest = sha256(raw).hexdigest()
    target = directory / digest
    archive_local(path, digest, len(raw), directory)
    if target.is_symlink() or target.read_bytes() != raw:
        raise ValueError("archive integrity")
    return data, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("catalogue", type=Path)
    parser.add_argument("documents", nargs="+", type=Path)
    parser.add_argument("--reviewed-eur", action="store_true")
    parser.add_argument("--base", type=Path)
    parser.add_argument("--base-sha256")
    parser.add_argument("--award", type=Path)
    parser.add_argument("--links", type=Path)
    args = parser.parse_args()
    if (len(args.documents) > 20 or bool(args.award) != bool(args.links)
            or (args.award and len(args.documents) != 1)):
        parser.error("1-20 publications or one with --award and --links")
    directory = args.directory
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_mode & 0o077 or directory.stat().st_uid != os.getuid():
        raise ValueError("private archive required")
    catalogue, sha = archive(args.catalogue, directory)
    award = links = None
    refs = {CAT + "8idu-wkjv.json": sha}
    if args.award:
        award = archive(args.award, directory)
        links, refs[CAT + "ybgg-dgi6.json"] = archive(args.links, directory)
    records = []
    if args.base or args.base_sha256:
        if not args.base or not args.base_sha256 or args.base.stat().st_size > MAX_FILE:
            parser.error("base and SHA256 required")
        body = args.base.read_bytes()
        if sha256(body).hexdigest() != args.base_sha256:
            parser.error("base SHA256 mismatch")
        records = json.loads(body)
        if not isinstance(records, list):
            parser.error("invalid manifest")
        for row in records:
            validate(row)
    for path in args.documents:
        doc, digest = archive(path, directory)
        row = extract(doc, digest, catalogue, "EUR" if args.reviewed_eur else None, award, links)
        row["catalogues"] = refs
        if award:
            row["award_input_sha256"] = award[1]
        validate(row)
        if row not in records:
            records.append(row)
    raw = json.dumps(records, ensure_ascii=False).encode()
    if len(records) > 100 or len(raw) > MAX_FILE:
        raise ValueError("manifest budget")
    save(args.output, raw)
    print(sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
