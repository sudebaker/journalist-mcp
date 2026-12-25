"""Date-only comparisons against reviewed official calls. Offline, no entity matching."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re

from .analytics import day
from .query import RecoverableQueryError
from .temporal import anchors

FIELDS = {"calendar_process", "calendar_basis", "calendar_anchor", "calendar_days"}
BASES = {
    "contract": {"award", "modification"},
    "pscp": {"award", "publication", "modification", "extension_decision", "extension_start",
             "extension_end", "receipt", "settlement"},
    "dossier": {"award", "grant", "registry_publication"},
    "ads": {"advertising_start", "advertising_end"},
}
DATES = {"modification": "dataModificacio", "extension_decision": "dataResolucio",
         "extension_start": "dataIniciProrroga", "extension_end": "dataFiProrroga",
         "receipt": "dataRecepcio", "settlement": "dataLiquidacio"}
LIMIT = 20
NOTE = ("Comparación cronológica de la muestra devuelta. Días = fecha administrativa menos hito. "
        "La convocatoria se elige expresamente. No se verifica aplicación territorial ni jurídica. "
        "Lugar de ejecución, órgano contratante, provincia registral y región de impacto son distintos. "
        "No acredita causalidad, infracción, afiliación ni pago.")


def options(args, channel):
    if not isinstance(args, dict) or not FIELDS.intersection(args):
        return None
    raw = Path(__file__).with_name("official_calendar.json").read_bytes()
    key, basis, anchor, days = (args.get("calendar_" + name)
                                for name in ("process", "basis", "anchor", "days"))
    if not all(isinstance(x, str) for x in (key, basis, anchor)) or type(days) is not int or not 0 <= days <= 366:
        raise RecoverableQueryError("Use calendar_process, calendar_basis, calendar_anchor and integer calendar_days 0..366")
    calendar = json.loads(raw)
    if key not in calendar or basis not in BASES[channel] or anchor not in calendar[key]["dates"]:
        raise RecoverableQueryError("Unknown reviewed process, date type or milestone. Do not project future calls.")
    return dict(process_id=key, process=calendar[key], basis=basis, anchor=anchor, window_days=days,
                calendar_sha256=sha256(raw).hexdigest(), channel=channel)


def ad_date(raw, basis):
    # Only complete literal dates. Never impute the start of a year or quarter.
    def parse(value):
        if re.fullmatch(r"[0-9]{2}/[0-9]{2}/[0-9]{4}", value):
            try:
                return datetime.strptime(value, "%d/%m/%Y").date()
            except ValueError:
                return None
        return day(value)
    parts = re.split(r"\s+[-–—]\s+", (raw or "").strip())
    if len(parts) not in (1, 2):
        return None
    start, end = parse(parts[0]), parse(parts[-1])
    if start and end and start <= end:
        return start if basis == "advertising_start" else end


def events(data, channel, basis, skipped):
    if channel == "ads":
        for i, row in enumerate(data["results"]):
            dt = ad_date(row.get("period_raw"), basis)
            yield dt, dict(path=f"/results/{i}", card_id=row["id"], reference=row["reference"])
    elif channel == "dossier":
        timeline = data["timeline_sample"]
        if basis == "registry_publication":
            for i, item in enumerate(timeline):
                if item["type"] != "corporate_publication":
                    continue
                ref = item["reference"]
                if not ref.get("identificador") or not ref.get("numero_anuncio"):
                    skipped["missing_notice_reference"] += 1
                    continue
                yield day(item["date"]), dict(path=f"/timeline_sample/{i}", identity="name_candidate",
                                             registry_province=ref.get("provincia"))
        else:
            for dt, ref in anchors(timeline, basis, skipped):
                yield dt, ref
    elif channel == "contract":
        for i, row in enumerate(data["rows"]):
            if row["record_kind"] != "contract":
                skipped["withdrawal"] += 1
                continue
            if basis == "modification":
                skipped["no_verified_modification_day_in_codice_projection"] += 1
                continue
            for j, award in enumerate(row.get("results") or []):
                if not award.get("winners"):
                    skipped["no_winner"] += 1
                    continue
                yield day(award.get("award_date")), dict(path=f"/rows/{i}/results/{j}",
                    source_id=row["source_id"], version_sha256=row["version_sha256"], lot_id=award.get("lot_id"))
    elif channel == "pscp":
        if not data.get("source"):
            skipped["unavailable_publication"] += 1
            return
        if basis == "publication":
            from .pscp import day as local_day
            yield day(local_day(data["source"].get("published"))), dict(path="/source/published")
            return
        for i, lot in enumerate(data["lots"]):
            if basis == "award":
                yield day((lot.get("original_award") or {}).get("date")), dict(path=f"/lots/{i}/original_award",
                                                                            lot_id=lot["lot_id"])
                continue
            kind = "extension" if basis.startswith("extension_") else (
                "modification" if basis == "modification" else "extinction")
            for j, event in enumerate(lot["events"]):
                if event["type"] == kind:
                    field = DATES[basis]
                    yield day(event["dates"].get(field)), dict(path=f"/lots/{i}/events/{j}", field=field,
                                                               lot_id=lot["lot_id"])


def attach(data, config):
    if not config:
        return
    anchor = day(config["process"]["dates"][config["anchor"]])
    skipped = Counter()
    rows = []
    for dt, ref in events(data, config["channel"], config["basis"], skipped):
        if not anchor:
            skipped["milestone_unconfirmed"] += 1
        elif not dt:
            skipped["missing_or_imprecise_day"] += 1
        elif len(rows) >= LIMIT:
            skipped["limit"] += 1
        else:
            delta = (dt - anchor).days
            margin = config["window_days"] - abs(delta)
            rows.append(dict(date=dt.isoformat(), signed_days=delta, absolute_days=abs(delta),
                             direction="before" if delta < 0 else "after" if delta else "same_day",
                             within_window=margin >= 0, margin_days=margin, evidence=ref))
    status = "unconfirmed_milestone" if not anchor else "no_comparable_dates" if not rows else "sample"
    data["calendar_comparison"] = dict(config, note=NOTE, status=status, limit=LIMIT, items=rows,
                                       omitted=dict(skipped), source_scope="current_response_only")
