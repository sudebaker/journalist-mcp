"""Read-only MCP endpoint. Never fetch a URL here."""
from contextlib import closing
import json
import os
import re
import sys

if __package__:
    from .archive import CATALOG
else:
    from archive import CATALOG

NOTE = ("Extracción parcial. Importes en céntimos EUR. Inversión declarada y costes de desglose "
        "no son aditivos. IVA y bruto/neto sin determinar. No prueba pago ni titularidad. "
        "Periodo literal de la ficha. HHI (0–10000) por etiqueta exacta dentro de cada subtotal "
        "de medios conciliado, sin agrupar sociedades. Conciliación aritmética, sin revisión visual general.")


def query(db, args):
    if not isinstance(args, dict) or set(args)-{"catalog", "campaign", "card_id", "offset"}:
        raise ValueError
    key = args.get("catalog")
    card = args.get("card_id")
    term = args.get("campaign", "")
    offset = args.get("offset", 0)
    if (not isinstance(key, str) or key not in CATALOG or type(offset) is not int or not 0 <= offset <= 10000
            or not isinstance(term, str) or len(term)>120 or ("campaign" in args and not term.strip())
            or ("card_id" in args and (not isinstance(card, str) or not re.fullmatch(r"\d{1,3}:\d{1,5}", card)
                                       or term or offset))):
        raise ValueError
    with db, db.cursor() as cur:
        cur.execute("SET LOCAL statement_timeout='2s'")
        cur.execute("""SELECT source,stats,adapter FROM ads.published WHERE catalog=%s LIMIT 1""", (key,))
        report = cur.fetchone()
        if not report:
            return dict(status="unavailable", catalog=key)
        source, stats, adapter = report
        cur.execute("""SELECT data FROM ads.published WHERE catalog=%s AND
                       strpos(lower(data->>'name'),lower(%s))>0 AND (%s IS NULL OR data->>'id'=%s)
                       ORDER BY ordinal LIMIT 11 OFFSET %s""", (key, term, card, card, offset))
        rows = [r[0] for r in cur.fetchall()]
    out = []
    for row in rows[:10]:
        if not card:
            row.pop("tables")
        row["reference"] = source["source"]["url"]+"#page="+str(row["page"])
        out.append(row)
    return dict(status="observed" if out else "no_rows_on_page", catalog=key, source=source,
                adapter=adapter, scope=stats, interpretation=NOTE, results=out,
                next_offset=offset+10 if len(rows)>10 else None)


def respond(request):
    try:
        import psycopg2
        with closing(psycopg2.connect(os.environ["ADS_READ_DSN"], connect_timeout=2)) as db:
            db.set_session(readonly=True, isolation_level="REPEATABLE READ")
            data = query(db, request["arguments"])
        text = json.dumps(data, ensure_ascii=False)
        if len(text.encode()) > 96000:
            raise RuntimeError
        return dict(success=True, structured_content=data, content=[dict(type="text", text=text)])
    except ValueError:
        return dict(success=False, error=dict(code="INVALID_ARGUMENTS", message="Check report and filters"))
    except Exception:
        return dict(success=False, error=dict(code="UNAVAILABLE", message="Report unavailable"))


if __name__ == "__main__":
    req = json.load(sys.stdin)
    print(json.dumps(dict(respond(req), request_id=req.get("request_id"))))
