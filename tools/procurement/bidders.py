"""Reviewed bidder lists. Only the offline operator reads documents."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from itertools import combinations
import re

from . import PARSER_VERSION, ute
from .analytics import corporate_number, ref
from .parser import nodes, parse_entry

STATES = {"submitted", "admitted", "excluded", "withdrawn"}
NOTE = ("Muestra documental de adjudicaciones elegibles. Presentados incluye excluidos y "
        "retirados, no implica admisión. Cada UTE cuenta una vez, sin atribución a miembros. "
        "Sin lista fiscal íntegra no se calculan parejas. Cambios entre ganadores observados "
        "no demuestran acuerdos ni irregularidades. No extrapolar al mercado.")


def valid(nif):
    return isinstance(nif, str) and (corporate_number(nif) or bool(
        ute.union_id({"identifiers": [{"scheme": "NIF", "value": nif}]})))


def check(event):
    if "kind" in event:
        from .bidder_mentions import check as check_mentions
        return check_mentions(event)
    if ("mentions" in event or event["parser_version"] != PARSER_VERSION or type(event["complete"]) is not bool
            or not isinstance(event["bidders"], list) or not 1 <= len(event["bidders"]) <= 32
            or ("pdf" not in event and not re.fullmatch("[a-f0-9]{64}", event["description_sha256"]))
            or not re.fullmatch("[a-f0-9]{64}", event["version_sha256"])
            or type(event["result_index"]) is not int or type(event["ordinal"]) is not int
            or any(not isinstance(event[k], str) for k in
                   ("folder_id", "member", "source_id", "dataset", "period", "archive_sha256"))
            or not isinstance(event["lot_id"], (str, type(None)))):
        raise ValueError("invalid review")
    if "pdf" in event:
        from .bidder_pdf import check_pdf
        check_pdf(event)
    seen = set()
    for b in event["bidders"]:
        if (not valid(b["nif"]) or b["nif"] in seen or b["state"] not in STATES
                or type(b["offset"]) is not int or not 0 <= b["offset"] <= 32000):
            raise ValueError("invalid or repeated bidder")
        seen.add(b["nif"])


def checked_record(entry, spec):
    record = parse_entry(entry)
    idx = spec["result_index"]
    if (type(idx) is not int or not 1 <= idx <= len(record["results"])
            or not record["folder_id"] or any(record[k] != spec[k] for k in
                ("source_id", "version_sha256", "folder_id"))
            or ute.lot(record["results"][idx-1]) != spec["lot_id"]
            or (spec["lot_id"] is None and (record["lots"] or len(record["results"]) != 1))):
        raise ValueError("wrong source, version or lot")
    return record


def compile_review(entry, spec, anchor):
    record = checked_record(entry, spec)
    idx = spec["result_index"]
    result = nodes(entry, "ext:ContractFolderStatus/cac:TenderResult")[idx-1]
    descriptions = nodes(result, "cbc:Description")
    if len(descriptions) != 1 or len(descriptions[0]) or not descriptions[0].text:
        raise ValueError("requires one description")
    text = descriptions[0].text
    if len(text) > 32000 or not isinstance(spec["bidders"], list) or len(spec["bidders"]) > 32:
        raise ValueError("review budget")
    event = dict(anchor, reviewed_on=date.today().isoformat(),
                 path=f"cac:TenderResult[{idx}]/cbc:Description",
                 description_sha256=sha256(text.encode()).hexdigest(), bidders=[],
                 **{k: spec[k] for k in ("source_id", "version_sha256", "folder_id",
                                         "result_index", "lot_id", "complete")})
    # The operator checks meaning and stage. Only literal identifiers and offsets leave the compiler.
    for bidder in spec["bidders"]:
        nif, quote = bidder["nif"], bidder["quote"]
        start = ute.literal(text, quote)
        if not valid(nif) or quote.count(nif) != 1:
            raise ValueError("invalid bidder")
        offset = start + quote.index(nif)
        if not re.compile(r"\b" + nif + r"\b").match(text, offset):
            raise ValueError("not a standalone identifier")
        event["bidders"].append(dict(nif=nif, state=bidder["state"], offset=offset))
    check(event)
    return event


def metrics(sample, limit, key_for):
    # Reuse the same buyer/folder key as the exclusion of duplicate lots.
    folders = [key_for(item)[:2] for item in sample]

    def count_folders(indices):
        keys = {folders[i] for i in indices}
        if any(len(ids) != 1 or not ids[0] or not folder for ids, folder in keys):
            return None
        return len(keys)

    pair_lots = defaultdict(list)
    wins = Counter()
    for index, entry in enumerate(sample):
        wins[entry["winner"]] += 1
        for pair in combinations(sorted(b["nif"] for b in entry["review"]["bidders"]), 2):
            pair_lots[pair].append(index)
    pairs = []
    for pair, indices in sorted(pair_lots.items(), key=lambda item: (-len(item[1]), item[0]))[:limit]:
        dates = defaultdict(list)
        for i in indices:
            dates[sample[i]["award_date"]].append(i)
        changes = transitions = 0
        cross_changes = cross_transitions = 0
        previous = None
        for _, lots in sorted(dates.items()):
            # Same-day lots have no order. A third winner breaks this pair's sequence.
            current = lots[0] if len(lots) == 1 and sample[lots[0]]["winner"] in pair else None
            if previous is not None and current is not None:
                transitions += 1
                changed = int(sample[previous]["winner"] != sample[current]["winner"])
                changes += changed
                if count_folders((previous, current)) == 2:
                    cross_transitions += 1
                    cross_changes += changed
            previous = current
        pairs.append(dict(pair=list(pair), joint_lots=len(indices), sample_indices=indices,
                          distinct_buyer_folders=count_folders(indices),
                          winner_changes=changes if transitions else None, comparable_transitions=transitions,
                          cross_folder=dict(comparable_transitions=cross_transitions,
                                            winner_changes=cross_changes if cross_transitions else None)))
    n = len(sample)
    return dict(lots=n, distinct_buyer_folders=count_folders(range(n)), wins_by_nif=dict(wins), hhi_10000=round(10000*sum(v*v for v in wins.values())/n**2, 2),
                distinct_pairs=len(pair_lots), truncated=len(pair_lots)>limit, pairs=pairs)


def competition(rows, awards, packages, q):
    events, status = ute.load_events("BIDDER", check)
    archives = {(p["period"], p["archive_sha256"]) for p in packages}
    reviews = defaultdict(list)
    for e in events:
        if e["dataset"] == q["dataset"] and (e["period"], e["archive_sha256"]) in archives:
            key = (e["source_id"], e["version_sha256"], e["result_index"], e["lot_id"], e["folder_id"])
            if e not in reviews[key]:
                reviews[key].append(e)
    records = {(sid, sha): rec for sid, sha, _, rec in rows}
    sample, excluded = [], Counter()
    documented = []
    def key_for(a):
        rec = records[a["source_id"], a["version_sha256"]]
        buyers = {i["value"] for i in (rec.get("buyer") or {}).get("identifiers", [])
                  if i["scheme"] == "ID_PLATAFORMA"}
        return (tuple(sorted(buyers)), rec.get("folder_id"), a["lot_id"])

    counts = Counter(map(key_for, awards))
    for a in awards:
        if counts[key_for(a)] != 1:
            excluded["duplicate_folder_lot"] += 1
            continue
        sid, sha, idx = a["source_id"], a["version_sha256"], a["result_index"]
        record = records[sid, sha]
        matches = reviews[sid, sha, idx, a["lot_id"], record.get("folder_id")]
        # Separate before comparing signatures or computing fiscal metrics.
        mentions = [e for e in matches if "kind" in e]
        if mentions:
            documented.append(dict(source_id=sid, version_sha256=sha, result_index=idx,
                                   lot_id=a["lot_id"], award_date=a["date"].isoformat(),
                                   received_tenders=a["received_tenders"], evidence=mentions))
            matches = [e for e in matches if "kind" not in e]
            if not matches:
                excluded["documented_only"] += 1
                continue
        if len(matches) > 1 and any("pdf" in e for e in matches):
            # Identical rosters for one result count once. Preserve all references.
            def signature(e):
                return e["complete"], sorted((b["nif"], b["state"]) for b in e["bidders"])
            if all(signature(e) == signature(matches[0]) for e in matches):
                matches = [dict(matches[0], corroborating_reviews=matches[1:])]
        if len(matches) != 1:
            excluded["conflicting_reviews" if matches else "no_matching_list"] += 1
            continue
        event = matches[0]
        ids = record["results"][idx-1]["winners"][0]["identifiers"]
        numbers = {i["value"] for i in ids if i["scheme"] in ("NIF","CIF","VAT")}
        winner = a["supplier"][1]
        states = {b["nif"]: b["state"] for b in event["bidders"]}
        if not event["complete"]:
            excluded["partial_list"] += 1
        elif a["received_tenders"] != len(states):
            excluded["missing_or_conflicting_offer_count"] += 1
        elif (a["supplier"][0] not in ("NIF", "CIF") or numbers != {winner}
              or states.get(winner) not in ("submitted", "admitted")):
            excluded["unresolved_or_inconsistent_winner"] += 1
        else:
            sample.append(dict(ref(a), review=event, winner=winner, received_tenders=a["received_tenders"]))
    sample.sort(key=lambda x: (x["award_date"], x["source_id"], x["result_index"]))
    note = NOTE
    if sample:
        note += (" distinct_buyer_folders cuenta combinaciones de ID_PLATAFORMA y expediente, "
                 "o null si faltan identificadores inequívocos. Varios lotes pueden pertenecer "
                 "al mismo expediente. winner_changes sobre comparable_transitions mide cambios por lote. "
                 "Para cambios entre expedientes usa solo los dos contadores de cross_folder, "
                 "que exige dos claves de órgano y expediente distintas e identificadas.")
    if any("pdf" in e for e in events):
        if any("corroboration" in e.get("pdf", {}) for e in events):
            note += (" Las listas con corroboration proceden de contraste automático XML/PDF/OCR. "
                     "submitted solo acredita presentación. Decisiones por nombre quedan sin atribuir.")
        else:
            note += " PDF revisados por operador."
        note += (" opening = apertura, award = adjudicación. "
                 "Citar URL, SHA-256 y páginas de cada evidencia. "
                 "La admisión inicial no acredita la admisión final.")
    extra = {}
    if documented:
        documented.sort(key=lambda d: (d["award_date"], d["source_id"], d["result_index"]))
        singles = sum(d["lot_id"] is None for d in documented)
        extra["documented_participation"] = dict(
            coverage="selected_mentions_only", identity="unresolved", included_in_metrics=False,
            lots=len(documented) - singles, single_results=singles,
            truncated=len(documented) > q["limit"], sample=documented[:q["limit"]])
        note += (" Participación documental por lote o expediente sin lotes (single_results), identidad fiscal sin resolver. "
                 "No enlazar etiquetas ni sumar menciones como ofertas. "
                 "Solo las listas fiscales completas alimentan las métricas.")
    return dict(**extra, review_status=status, coverage="selected_lists_only" if sample else "unknown",
                eligible_before_review=len(awards) if packages else None, exclusions=dict(excluded),
                sample=sample, metric=metrics(sample, q["limit"], key_for) if sample else None, note=note)


if __name__ == "__main__":
    ute.main(compile_review)
