"""Catalan registry. Project a single operator-reviewed institutional entry."""
from datetime import datetime
from decimal import Decimal
import json
import re
from urllib.parse import urlencode, urlsplit

SOURCE = "cataluna.convenios"
BASE = "https://analisi.transparenciacatalunya.cat/resource/exh2-diuf.json"
VERSION = "exh2-diuf/1"
NUMBER = "n_mero_conveni_definitiu"
TOTAL = "sumatori_aportacions_totals"
PARTS = {"generalitat": "total_aportacions_previstes", "local": "total_aportacions_previstes_1",
         "other": "total_aportacions_previstes_2"}
DOCUMENTS = ["desc_rrega_pdf_conveni", *(f"descarrega_annex_{i}" for i in range(1, 7))]
FIELDS = [":id", ":version", ":updated_at", NUMBER, "codi_secci", "secci", "t_tol_conveni",
          "data_signatura", "data_vig_ncia", "vigent", "prorrogable", "convenis_relacionats",
          "organismes_signants_per_part", "organismes_signants_ens_locals", "codi_aoc_organismes_signants",
          *PARTS.values(), TOTAL, *DOCUMENTS]
MAX_BYTES = 65536


def replay(number):
    if not isinstance(number, str) or not re.fullmatch(r"[0-9]{4}/(5|9|11|12)/[0-9]{1,8}", number):
        raise ValueError("Número fuera del ámbito institucional admitido")
    return BASE + "?" + urlencode({"$select": ",".join(FIELDS), "$where": f"{NUMBER}='{number}'", "$limit": 2})


def amount(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"-?[0-9]{1,18}(?:\.[0-9]{1,8})?", value):
        raise ValueError("Importe inválido")
    return value


def day(value):
    if value is None:
        return None
    return datetime.fromisoformat(value).date().isoformat()


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Campos duplicados")
    return result


def parse(body, number):
    url = replay(number)
    rows = json.loads(body, object_pairs_hook=unique_fields)
    if not isinstance(rows, list) or len(rows) != 1:
        raise ValueError("Respuesta ausente o ambigua")
    row = rows[0]
    if not isinstance(row, dict) or set(row) - set(FIELDS):
        raise ValueError("Campos no admitidos")
    for key in DOCUMENTS:
        value = row.get(key)
        if isinstance(value, dict) and isinstance(value.get("url"), str):
            row[key] = value["url"]
    if any(
            not isinstance(v, str) or len(v) > 4000 for v in row.values() if v is not None):
        raise ValueError("Formato no admitido")
    if row.get(NUMBER) != number or row.get("codi_secci") != number.split("/")[1]:
        raise ValueError("Número o sección incoherente")
    required = (":id", ":version", ":updated_at", "secci", "t_tol_conveni", "data_signatura", TOTAL)
    if not all(row.get(k) and row[k].strip() for k in required):
        raise ValueError("Faltan campos de control")
    if datetime.fromisoformat(row[":updated_at"]).tzinfo is None:
        raise ValueError("Versión sin zona horaria")
    parts = {k: amount(row.get(v)) for k, v in PARTS.items()}
    total = amount(row[TOTAL])
    delta = None
    if None not in parts.values():
        delta = str(sum(map(Decimal, parts.values())) - Decimal(total))
    documents = {}
    for key in DOCUMENTS:
        if row.get(key):
            link = urlsplit(row[key])
            if link.scheme != "https" or link.netloc != "documents.dadesobertes.gencat.cat":
                raise ValueError("Destino documental sin revisar")
            documents[key] = row[key]
    return {
        "number": number, "section": row["codi_secci"], "section_label": row["secci"],
        "title": row["t_tol_conveni"], "signed": day(row["data_signatura"]),
        "end_as_reported": day(row.get("data_vig_ncia")), "active_as_reported": row.get("vigent"),
        "extendable": row.get("prorrogable"), "related_as_reported": row.get("convenis_relacionats"),
        "generalitat_bodies": row.get("organismes_signants_per_part"),
        "local_bodies": row.get("organismes_signants_ens_locals"),
        "local_aoc_as_reported": row.get("codi_aoc_organismes_signants"),
        "planned_eur": {"reported_total": total, "components": parts, "sum_minus_total": delta},
        "documents": documents, "row_id": row[":id"], "version": row[":version"],
        "source_updated": row[":updated_at"], "replay": url,
    }


def _pairs(record):
    names = [s.strip() for s in (record["local_bodies"] or "").split(";")]
    codes = [s.strip() for s in (record["local_aoc_as_reported"] or "").split(";")]
    if (len(names) != len(codes) or not all(names) or len(set(names)) != len(names)
            or len(set(codes)) != len(codes) or not all(re.fullmatch(r"[0-9]{10}", x) for x in codes)):
        raise ValueError("Correspondencia de firmantes ambigua")
    return set(zip(names, codes))


def reconcile(old, new, old_body, new_body):
    """Only a strictly later, semantically identical institutional republication can rekey."""
    changed_id = old["row_id"] != new["row_id"]
    fields = ("local_bodies", "local_aoc_as_reported")
    changed_parties = any(old[k] != new[k] for k in fields)
    if not changed_id and not changed_parties:
        return False
    if _pairs(old) != _pairs(new):
        raise ValueError("Cambian los pares de firmante y código AOC")
    if not changed_id:
        return False
    if (datetime.fromisoformat(new["source_updated"]) <= datetime.fromisoformat(old["source_updated"])
            or new["version"] == old["version"] or not old["documents"].get(DOCUMENTS[0])):
        raise ValueError("Cambio de identidad sin anclaje documental o revisión posterior")

    def substantive(body):
        # Compare the selected source fields before projection (including full timestamps).
        row, = json.loads(body, object_pairs_hook=unique_fields)
        for key in (":id", ":version", ":updated_at", "organismes_signants_ens_locals",
                    "codi_aoc_organismes_signants"):
            row.pop(key, None)
        return row

    if substantive(old_body) != substantive(new_body):
        raise ValueError("Cambio de identidad con diferencias de contenido")
    return True
