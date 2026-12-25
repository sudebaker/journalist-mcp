"""Explicit read-only BDNS search. No fallback to a network request."""
from contextlib import closing
from datetime import date
import os

from .history import LEGAL, URL, corporate_number, today


def lookup(nif, start, end, limit, evidence):
    return lookup_many([nif], start, end, limit, evidence)[nif]


def lookup_many(numbers, start, end, limit, evidence):
    import psycopg2
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    if not (1 <= len(numbers) <= 5 and all(corporate_number(n) for n in numbers)
            and 0 <= (last-first).days < 366 and 1 <= limit <= 50
            and first.year >= today().year-4 and last <= today()):
        raise ValueError("invalid scope")
    with closing(psycopg2.connect(os.environ["BDNS_READ_DSN"], connect_timeout=2)) as conn:
        conn.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with conn, conn.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout='1s'")
            cur.execute("""SELECT day,id,captured,state,manifest->>'scanned',manifest->>'total_reported',
                            captured < now()-interval '7 days',manifest->'impact_region_id',manifest->'filter_pages_read'
                            FROM bdns.latest WHERE day BETWEEN %s AND %s ORDER BY day""", (first, last))
            days = {d.isoformat(): dict(snapshot=s, captured=t.isoformat(), state="expired" if expired else state,
                                         impact_region_id=region, filter_pages_read=read,
                                         scanned=int(n) if n else None, reported=int(total) if total else None)
                    for d, s, t, state, n, total, expired, region, read in cur.fetchall()}
            cur.execute("""SELECT x.nif,x.item,x.digest,x.page,s.manifest->'pages'->x.page,x.captured,x.id
                           FROM unnest(%s::text[]) AS requested(nif)
                           CROSS JOIN LATERAL (
                               SELECT * FROM bdns.public_grants g
                               WHERE g.nif=requested.nif AND g.day BETWEEN %s AND %s
                               ORDER BY g.day DESC,g.code LIMIT %s
                           ) x JOIN bdns.latest s ON x.id=s.id
                           ORDER BY x.nif,x.day DESC,x.code""", (numbers, first, last, limit+1))
            rows = {n: [] for n in numbers}
            for number, *row in cur.fetchall():
                if row[0]["beneficiario"] != number:
                    raise RuntimeError("beneficiary mismatch")
                rows[number].append(row)
    return {n: render(n, start, end, limit, evidence, days, items) for n, items in rows.items()}


def render(nif, start, end, limit, evidence, days, rows):
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    results = []
    lines = ["BDNS local · Origen de los datos: Intervención General de la Administración del Estado.",
             "Journalist-MCP excluye personas físicas y nombres. Solo NIF exacto de SA/SL.",
             f"Fecha de concesión {start} a {end}. Consulta histórica, sin revalidación remota.",
             "Una concesión no acredita pago. Las bases reguladoras no son una resolución individual.",
             "Fecha de alta y fecha de publicación son distintas. Publicación no acreditada.",
             LEGAL]
    for item, digest, page, provenance, captured, snapshot in rows[:limit]:
        ev = evidence(item, "nif:"+nif, nif, "nif")
        ev["metadata"].update(identity_match="explicit_fiscal_id_in_record", currency="EUR",
                              version_sha256=digest, page=page, page_sha256=provenance["sha256"],
                              last_modified=provenance["modified"], snapshot=snapshot,
                              captured_at=captured.isoformat(), publication_date=None,
                              codigoInvente=item.get("codigoInvente"))
        region = days.get(item["fechaConcesion"], {}).get("impact_region_id")
        if region is not None:
            ev["metadata"]["impact_region_id"] = region
            lines.append(f"Filtro de impacto BDNS {region}. No acredita domicilio ni sede del órgano.")
        results.append(ev)
        organ = " / ".join(str(item[k]) for k in ("nivel1", "nivel2", "nivel3") if item.get(k))
        lines.extend([f"{item['codConcesion']} · {item['fechaConcesion']} · {nif} · {item['importe']} EUR",
                      f"Convocatoria {item['numeroConvocatoria']} · {organ} · Alta {item['fechaAlta']}",
                      f"Captura {captured.isoformat()} · versión {digest}", ev["metadata"]["record_lookup_url"]])
    states = {v["state"] for v in days.values()}
    missing = (last-first).days+1-len(days)
    status = ("not_queried" if not days else "unavailable" if not states & {"partial", "pages_read"}
              else "partial" if missing or states != {"pages_read"} else "pages_read")
    regions = sorted({v["impact_region_id"] for v in days.values() if v.get("impact_region_id")})
    if regions:
        lines.append(f"Días con filtro de región de impacto BDNS {regions}. Totales del filtro, no nacionales.")
    lines.append(f"Cobertura {status}. Días sin captura {missing}. No es un censo. "
                 "La falta de coincidencias no acredita ausencia de ayudas.")
    for day, v in list(days.items())[:10]:
        lines.append(f"{day} {v['state']} {v['scanned']}/{v['reported']} filas · {v['captured']}")
    if len(days) > 10:
        lines.append("Solo se muestran los diez primeros días de captura.")
    if len(rows) > limit:
        lines.append("Resultados truncados.")
    return dict(content=[dict(type="text", text="\n".join(lines))],
                structured_content=dict(source="BDNS", mode="local", target=nif, results=results,
                                        count=len(results), truncated=len(rows)>limit, days=days,
                                        date_from=start, date_to=end, coverage=status, missing_days=missing,
                                        endpoint=URL, terms=LEGAL, remote_checked=False))
