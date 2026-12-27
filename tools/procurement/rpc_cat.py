"""Reviewed snapshots from the Catalan public contract register. Only the CLI fetches."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlencode

from common.user_agent import OPERATOR_AGENT
from .archive import archive_local
from .bidder_pdf import read_file
from .pscp import number, save
from .ute import load_events, MAX_FILE

ENDPOINT = "https://analisi.transparenciacatalunya.cat/resource/hb6v-jcbf.json"
VERSION = "rpc-cat-1"
LIMIT = 40
FIELDS = (":id", "id_organisme_contractant", "organisme_contractant", "subjecte_ambit",
          "codi_expedient", "numero_lot", "exercici", "situaci_contractual",
          "data_adjudicacio", "import_adjudicacio", "numero_prorroga", "data_inici_prorroga",
          "data_fi_prorroga", "numero_modificacio", "data_aprovacio_modificacio",
          "import_modificacio", "tipus_liquidacio", "data_liquidacio", "import_liquidacio")
PHASES = {"adjudicació": ("award", "data_adjudicacio", "import_adjudicacio"),
          "menor": ("minor_award", "data_adjudicacio", "import_adjudicacio"),
          "pròrroga": ("extension", "data_inici_prorroga", "import_adjudicacio"),
          "modificació": ("modification", "data_aprovacio_modificacio", "import_modificacio"),
          "liquidació": ("settlement", "data_liquidacio", "import_liquidacio")}
NOTE = ("Selección del Registro público de contratos de Cataluña. Ejercicio de inicio de ejecución. "
        "Cada importe corresponde solo al campo y fase citados. Moneda e IVA sin acreditar en estas filas. "
        "Liquidación por cumplimiento o resolución no prueba pago. No sumar fases, lotes o fuentes "
        "ni inferir sobrecostes, identidad fiscal o correspondencias con PLACSP.")


def require(ok):
    if not ok:
        raise ValueError("invalid register evidence")


def address(key):
    require(isinstance(key, str) and re.fullmatch(r"[0-9]{10}:[\w./ -]{1,100}", key)
            and key == key.strip() and not key.split(":")[1].startswith(" "))
    buyer, folder = key.split(":")
    where = f"id_organisme_contractant='{buyer}' AND codi_expedient='{folder}'"
    return ENDPOINT + "?" + urlencode({"$select": ",".join(FIELDS), "$where": where,
                                       "$order": ":id", "$limit": LIMIT + 1})


def day(value):
    if value is None:
        return None
    require(re.fullmatch(r"\d{4}-\d\d-\d\dT00:00:00(?:\.0+)?", value))
    return datetime.fromisoformat(value).date().isoformat()


def project(key, rows):
    require(isinstance(rows, list) and 1 <= len(rows) <= LIMIT)
    seen, events = {}, []
    for pos, r in enumerate(rows, 1):
        require(isinstance(r, dict) and not r.keys()-set(FIELDS)
                and all(isinstance(v, str) and v.isprintable() and len(v) <= 200 for v in r.values()))
        require(r["id_organisme_contractant"]+":"+r["codi_expedient"] == key)
        rid = r[":id"]
        require(re.fullmatch(r"row-[A-Za-z0-9._~-]{1,64}", rid))
        if rid in seen:
            require(seen[rid] == r)
            continue
        seen[rid] = r
        phase = r["situaci_contractual"]
        kind, date_key, amount_key = PHASES[phase]
        lot, year = r.get("numero_lot"), r.get("exercici")
        require((lot is None or re.fullmatch(r"[0-9]{1,8}", lot))
                and (year is None or re.fullmatch(r"[0-9]{4}", year)))
        event = dict(ordinal=pos, row_id=rid, buyer_id=r["id_organisme_contractant"],
                     buyer=r["organisme_contractant"], authority_scope=r["subjecte_ambit"],
                     folder_id=r["codi_expedient"], lot_id=lot, execution_start_year=year,
                     kind=kind, published_phase=phase, date_field=date_key, date=day(r.get(date_key)),
                     amount_field=amount_key, amount=r.get(amount_key), currency=None, tax_basis=None)
        number(event["amount"])
        if kind == "settlement":
            reason = r.get("tipus_liquidacio")
            require(reason in (None, "COMPLIMENT", "RESOLUCIÓ"))
            event["settlement_basis"] = reason
        if kind in ("extension", "modification"):
            seq = r.get("numero_prorroga" if kind == "extension" else "numero_modificacio")
            require(seq is None or re.fullmatch(r"[0-9]{1,8}", seq))
            event["sequence"] = seq
        if kind == "extension":
            event["end_date"] = day(r.get("data_fi_prorroga"))
        events.append(event)
    return events


def validate(record):
    require(set(record) == {"version", "source_id", "url", "sha256", "retrieved_at", "rows"}
            and record["version"] == VERSION and record["url"] == address(record["source_id"])
            and re.fullmatch("[a-f0-9]{64}", record["sha256"])
            and datetime.fromisoformat(record["retrieved_at"]).tzinfo is not None)
    project(record["source_id"], record["rows"])


def lookup(args):
    from .query import RecoverableQueryError
    key, pin = args.get("source_id"), args.get("execution_sha256")
    try:
        address(key)
        require(not set(args)-{"dataset", "source_id", "execution_sha256"}
                and ("execution_sha256" not in args or re.fullmatch("[a-f0-9]{64}", pin)))
    except (ValueError, TypeError):
        raise RecoverableQueryError("rpc_cat: source_id código de organismo de 10 dígitos:expediente y solo execution_sha256 opcional") from None
    records, state = load_events("RPC_CAT", validate)
    out = dict(dataset="rpc_cat", source_id=key, register_scope=state,
               coverage="partial" if state == "loaded" else "unknown", note=NOTE)
    if state != "loaded":
        return dict(out, status=state)
    versions = {}
    for r in records:
        if r["source_id"] == key:
            if versions.setdefault(r["sha256"], r) != r:
                return dict(out, status="conflicting_reviews")
    if len(versions) > 1 and not pin:
        return dict(out, status="select_version", execution_sha256=sorted(versions))
    record = versions.get(pin) if pin else next(iter(versions.values()), None)
    if not record:
        return dict(out, status="not_in_snapshot")
    return dict(out, status="partial", events=project(key, record["rows"]),
                source={k:v for k,v in record.items() if k != "rows"})


def download(url):
    import requests
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url, headers={"User-Agent": OPERATOR_AGENT, "Accept-Encoding": "identity"}, stream=True,
                         allow_redirects=False, timeout=(5, 15)) as response:
            require(response.status_code == 200 and
                    response.headers.get("Content-Type","").split(";")[0] == "application/json")
            data = response.raw.read(128001, decode_content=False)
            require(len(data) <= 128000)
            return data


def capture(directory, key, records, refresh=False):
    address(key)
    previous = [r for r in records if r["source_id"] == key]
    if previous and not refresh:
        for record in previous:
            raw = read_file(directory/record["sha256"], 128000)
            require(sha256(raw).hexdigest() == record["sha256"] and json.loads(raw) == record["rows"])
        return "reused_offline"
    record = fetch_record(directory, key)
    pin = record["sha256"]
    if any(old["sha256"] == pin for old in previous):
        return "unchanged"
    records.append(record)
    return "new_snapshot"


def fetch_record(directory, key):
    url = address(key)
    raw = download(url)
    pin = sha256(raw).hexdigest()
    record = dict(version=VERSION, source_id=key, url=url, sha256=pin,
                  retrieved_at=datetime.now(timezone.utc).isoformat(), rows=json.loads(raw))
    validate(record)
    with tempfile.NamedTemporaryFile(dir=directory) as f:
        f.write(raw)
        f.flush()
        archive_local(Path(f.name), pin, len(raw), directory)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("keys", nargs="+")
    parser.add_argument("--base", type=Path)
    parser.add_argument("--base-sha256")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    require(len(set(args.keys)) == len(args.keys) <= 4 and not args.output.exists()
            and args.directory.is_dir() and not args.directory.is_symlink()
            and not args.directory.stat().st_mode & 0o077)
    records = []
    if args.base or args.base_sha256:
        require(args.base and args.base_sha256)
        raw = read_file(args.base, MAX_FILE)
        require(sha256(raw).hexdigest() == args.base_sha256)
        records = json.loads(raw)
        require(isinstance(records, list) and 1 <= len(records) <= 100)
        for record in records:
            validate(record)
    states = [capture(args.directory, key, records, args.refresh) for key in args.keys]
    body = json.dumps(records, ensure_ascii=False, sort_keys=True).encode()
    require(len(body) <= MAX_FILE and len(records) <= 100)
    save(args.output, body)
    print(json.dumps(dict(states=states, sha256=sha256(body).hexdigest())))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, KeyError, OSError, RecursionError):
        sys.exit("Check official response, source keys, archive, review and limits.")
