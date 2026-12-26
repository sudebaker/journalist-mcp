"""Read-only MCP endpoint. Never fetch a URL here."""
from contextlib import closing
import json
import os
import re
import sys

if __package__:
    from . import catalan, cyl, identity
    from .archive import CATALOG
else:
    import catalan, cyl, identity
    from archive import CATALOG

NOTE = ("Extracción parcial. Importes en céntimos EUR. Inversión declarada y costes de desglose "
        "no son aditivos. IVA y bruto/neto sin determinar. No prueba pago ni titularidad. "
        "Periodo literal de la ficha. HHI (0–10000) por etiqueta exacta dentro de cada subtotal "
        "de medios conciliado, sin agrupar sociedades. Conciliación aritmética, sin revisión visual general.")


SHEET_NOTE = ("Inversión ejecutada publicada en EUR, con y sin IVA por separado. "
              "Las tres hojas son vistas alternativas. No sumar entre hojas ni vincular una campaña "
              "a un soporte. La unidad promotora no identifica adjudicatario, agencia ni pago. "
              "Trimestre según columna. HHI y cuota por etiqueta exacta de soporte, sin IVA, "
              "misma unidad, medio y trimestre conciliados. No acredita titularidad. "
              "Redondeo a microeuros antes del céntimo. Cobertura limitada a las filas del libro.")


CAT_NOTE = ("Generalitat de Catalunya. Año de ejecución. Neto en céntimos EUR sin IVA ni "
            "comisión de agencia. Porcentajes originales sin interpretar. Adjudicatario y soporte "
            "son campos distintos. No acredita pago, titularidad ni identidad fiscal. Se conservan "
            "negativos e importes repetidos con ID distinto. filter_totals cubre todas las páginas "
            "del filtro, por tipo de gasto. scope corresponde al ejercicio publicado completo "
            "de esta captura. No sumar páginas, ejercicios ni categorías.")


def catalan_filters(args, card):
    allowed = {"unit", "awardee", "medium", "support", "expense", "campaign_exact"}
    extra = set(args) - {"catalog", "campaign", "card_id", "offset"}
    if extra - allowed or (card and extra):
        raise ValueError
    fields = {k: args[k] for k in extra}
    if "campaign_exact" in fields:
        if "campaign" in args:
            raise ValueError
        fields["name"] = fields.pop("campaign_exact")
    for v in fields.values():
        catalan.label(v)
    if fields.get("expense", "media") not in ("media", "creative"):
        raise ValueError
    if fields.get("expense") == "creative" and extra & {"medium", "support"}:
        raise ValueError
    return fields


def query(db, args):
    if not isinstance(args, dict):
        raise ValueError
    key = args.get("catalog")
    card = args.get("card_id")
    term = args.get("campaign", "")
    offset = args.get("offset", 0)
    if not isinstance(key, str) or key not in CATALOG:
        raise ValueError
    cat = CATALOG[key].get("format") == "json"
    pattern = catalan.ROW_ID if cat else r"\d{1,3}:\d{1,5}"
    annual = CATALOG[key].get("format") == "csv"
    if annual:
        pattern = r"csv-[1-9][0-9]{0,4}"
    if (type(offset) is not int or not 0 <= offset <= 40000
            or not isinstance(term, str) or len(term) > (500 if cat else 120) or ("campaign" in args and not term.strip())
            or ("card_id" in args and (not isinstance(card, str) or not re.fullmatch(pattern, card)
                                       or term or offset))):
        raise ValueError
    workbook = CATALOG[key].get("format") == "xlsx"
    fields = catalan_filters(args, card) if cat else {}
    if annual:
        fields = cyl.filters(args)
    filters = set() if cat or annual else set(args) - {"catalog", "campaign", "card_id", "offset"}
    if filters - {"kind", "unit", "quarter", "support", "medium"}:
        raise ValueError
    if filters and (not workbook or card):
        raise ValueError
    quarter = args.get("quarter")
    if "quarter" in args and (type(quarter) is not int or not 1 <= quarter <= 4):
        raise ValueError
    kind = args.get("kind", "support" if {"medium", "support"} & filters else "campaign")
    if (kind not in ("campaign", "support", "unit") or (kind != "campaign" and term)
            or (kind != "support" and {"medium", "support"} & filters) or (kind == "unit" and quarter)):
        raise ValueError
    for field in filters & {"unit", "medium", "support"}:
        if not isinstance(args[field], str) or not args[field].strip() or len(args[field]) > 500:
            raise ValueError
    # Keep public filter names (campaign_exact is stored as name). The
    # calendar has already been separated and offset only selects detail.
    applied = {k: args[k] for k in sorted(args) if k not in {"catalog", "offset"}}
    if workbook and not card:
        applied["kind"] = kind
    selection = dict(catalog=key, applied_filters=applied, offset=offset)
    with db, db.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout='2s'")
        cur.execute("""SELECT source,stats,adapter FROM ads.published WHERE catalog=%s LIMIT 1""", (key,))
        report = cur.fetchone()
        if not report:
            return dict(status="unavailable", **selection, filter_totals_scope=dict(status="unavailable"), capabilities=identity.capabilities(CATALOG[key]["layout"]))
        source, stats, adapter = report
        clauses = ["catalog=%s"]
        params = [key]
        if card:
            clauses.append("data->>'id'=%s")
            params.append(card)
        elif fields:
            clauses.append("data @> %s::jsonb")
            params.append(json.dumps(fields))
        elif workbook:
            clauses.append("data @> %s::jsonb")
            params.append(json.dumps(dict(kind=kind, **{k:args[k] for k in filters-{"kind"}})))
        if term:
            clauses.append("strpos(lower(data->>'name'),lower(%s))>0")
            params.append(term)
        if annual and "label_contains" in args:
            clauses.append("strpos(lower(data->>'published_label'),lower(%s))>0")
            params.append(args["label_contains"])
        summary = {}
        if annual:
            stats.pop("control_rows", None)
            if "year" in args and str(args["year"]) not in stats["rows_by_year"]:
                return dict(status="year_not_published", **selection, filter_totals_scope=dict(status="year_not_published"),
                            source=source,
                            adapter=adapter, scope=stats, capabilities=identity.capabilities(adapter),
                            interpretation=cyl.NOTE, results=[])
            cur.execute("""SELECT data->>'year', data->>'medium', count(*),
                                  sum((data->>'amount_eur')::numeric)
                           FROM ads.published WHERE """ + " AND ".join(clauses) +
                        " GROUP BY 1,2 ORDER BY 1,2", params)
            summary["filter_totals"] = [dict(year=int(y), medium=m, rows=n, amount_eur=str(v))
                                        for y, m, n, v in cur.fetchall()]
        if cat:
            cur.execute("""SELECT data->>'expense',count(*),sum((data->>'net_cents')::bigint)
                           FROM ads.published WHERE """ + " AND ".join(clauses) +
                        " GROUP BY 1 ORDER BY 1", params)
            summary["filter_totals"] = {k: dict(rows=n, net_cents=int(v)) for k, n, v in cur.fetchall()}
        cur.execute("SELECT data FROM ads.published WHERE " + " AND ".join(clauses) +
                    " ORDER BY ordinal LIMIT 11 OFFSET %s", (*params, offset))
        rows = [r[0] for r in cur.fetchall()]
    if "filter_totals" in summary:
        totals_scope = dict(
            status="all_matching_rows_before_pagination",
            group_by=["expense"] if cat else ["year", "medium"],
            amount_field="net_cents" if cat else "amount_eur",
            currency="EUR",
            basis="net_ex_vat_commission" if cat else "published_tax_basis_unspecified",
            interpretation=("Cada grupo incluye todas las filas de esta captura que cumplen "
                            "applied_filters, sin depender de offset. Los filtros omitidos no "
                            "restringen el total. Si cambian los filtros, cambia el ámbito. "
                            "scope describe el catálogo, results solo la página."),
        )
        if cat and not card:
            totals_scope["unfiltered_dimensions"] = [
                k for k in ("unit", "awardee", "medium", "support", "expense") if k not in applied
            ]
            if not term and "campaign_exact" not in applied:
                totals_scope["unfiltered_dimensions"].append("campaign")
    else:
        totals_scope = dict(status="not_supported",
                            interpretation="La página y el catálogo no acreditan el total filtrado.")
    entries, review_status = identity.reviews()
    out = []
    for row in rows[:10]:
        if not card:
            row.pop("tables", None)
        row["reference"] = source["source"]["url"]
        if cat:
            row["reference"] = catalan.reference(row["id"])
        elif annual:
            row["reference"] += "#row=" + str(row["row"])
        elif not workbook:
            row["reference"] += "#page="+str(row["page"])
        row["corporate_review"] = identity.resolve(key, source, row, entries)
        out.append(row)
    note = cyl.NOTE if annual else CAT_NOTE if cat else SHEET_NOTE if workbook else NOTE
    return dict(status="observed" if out else "no_rows_on_page", **selection,
                filter_totals_scope=totals_scope, **summary,
                source=source, adapter=adapter, scope=stats, interpretation=note,
                capabilities=identity.capabilities(adapter),
                review_status=review_status, identity_note=identity.NOTE,
                results=out,
                next_offset=offset+10 if len(rows)>10 else None)


def respond(request):
    try:
        import psycopg2
        args = request["arguments"]
        calendar = None
        if isinstance(args, dict) and any(k.startswith("calendar_") for k in args):
            from procurement import institutional
            calendar = institutional.options(args, "ads")
            args = {k: v for k, v in args.items() if k not in institutional.FIELDS}
        with closing(psycopg2.connect(os.environ["ADS_READ_DSN"], connect_timeout=2)) as db:
            db.set_session(readonly=True, isolation_level="REPEATABLE READ")
            data = query(db, args)
        if calendar:
            institutional.attach(data, calendar)
        text = json.dumps(data, ensure_ascii=False)
        if len(text.encode()) > 96000:
            raise RuntimeError
        return dict(success=True, structured_content=data, content=[dict(type="text", text=text)])
    except ValueError:
        message = ("Revisa catalog y los filtros admitidos. Solo campos declarados. "
                   "No admite limit. Para más detalle usa next_offset como offset.")
        return dict(success=False, error=dict(code="INVALID_ARGUMENTS", message=message))
    except Exception:
        return dict(success=False, error=dict(code="UNAVAILABLE", message="Report unavailable"))


if __name__ == "__main__":
    req = json.load(sys.stdin)
    print(json.dumps(dict(respond(req), request_id=req.get("request_id"))))
