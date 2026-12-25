"""Compile selected CODICE occurrences from archived ZIPs. No reingestion."""
from . import PARSER_VERSION, ute
from .catalog import DATASETS
from .parser import amounts, nodes, parse_entry, value

NOTE = ("Cobertura parcial por publicación. No sumar eventos ni versiones. "
        "Prórroga, modificación y precio final no acreditan sobrecoste, liquidación ni pago.")


def compile_entry(entry, spec, anchor):
    row = parse_entry(entry)
    if any(row[k] != spec[k] for k in ("source_id", "version_sha256", "folder_id")):
        raise ValueError("wrong version")
    return project(entry, row, anchor)


def project(entry, row, anchor):
    events = []
    for i, node in enumerate(nodes(entry, "ext:ContractFolderStatus/cac:ContractModification"), 1):
        warnings = []
        money = []
        for field, kind in (("ContractModificationLegalMonetaryTotal", "reported_modification"),
                            ("FinalLegalMonetaryTotal", "reported_contract_total")):
            for total in nodes(node, "cac:" + field):
                money.extend(amounts(total, [("TaxExclusiveAmount", kind, "excluded"),
                                              ("TaxInclusiveAmount", kind, "included")], warnings))
        events.append(dict(position=i, type="ContractModification", subtype="unverified",
                           id=value(node, "cbc:ID"), contract_id=value(node, "cbc:ContractID"),
                           lot_id=value(node, "cbc:ProcurementProjectLotID"),
                           event_date=None, amounts=money, warnings=warnings,
                           duration=[dict(field=key, value=x.text, unit=x.get("unitCode"))
                                     for key in ("ContractModificationDurationMeasure", "FinalDurationMeasure")
                                     for x in nodes(node, "cbc:" + key)]))
    return dict(anchor, **{k: row[k] for k in ("source_id", "version_sha256", "folder_id")},
                events=events, adapter="codice-execution-1")


def validate(record):
    if (record["adapter"] != "codice-execution-1" or record["parser_version"] != PARSER_VERSION
            or record["catalog_url"] != DATASETS[record["dataset"]].package(record["period"])
            or not isinstance(record["events"], list)
            or not all(isinstance(record[k], str) for k in ("member", "archive_sha256",
                                                            "source_id", "version_sha256", "folder_id"))
            or type(record["ordinal"]) is not int):
        raise ValueError("invalid occurrence")


def attach(cur, query, rows):
    selected = ute.load_events("EXECUTION", validate)
    from .execution_index import lookup
    reviews, status = selected
    try:
        extra, scope = lookup(query)
    except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError):
        extra, scope = [], {"error": "index_unavailable"}
    if extra and status in ("loaded", "not_configured"):
        reviews = reviews + extra
        status = "loaded"
    matches, status = ute.verified_events(cur, query, rows, (reviews, status))
    for row in rows:
        hits = [x for x in matches if x["version_sha256"] == row["version_sha256"]
                and x["folder_id"] == row["folder_id"]]
        hits = [e for i, e in enumerate(hits) if e not in hits[:i]]
        if scope is not None and not hits and status in ("loaded", "not_configured"):
            state = "index_unavailable" if "error" in scope else "no_index_match"
        elif not hits and status == "loaded":
            state = "not_reviewed"
        elif hits and any(x["events"] != hits[0]["events"] for x in hits):
            state = "conflicting_occurrences"
        else:
            state = status
        row["execution"] = dict(status=state, note=NOTE, coverage="ContractModification_only",
                                delta=None, events=hits[0]["events"] if hits and state == "loaded" else None,
                                evidence=[{k: v for k, v in x.items() if k != "events"} for x in hits])
        if scope is not None:
            row["execution"]["index"] = scope


if __name__ == "__main__":
    ute.main(compile_entry)
