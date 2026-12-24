"""Bounded read-only adaptation of the operator archive for MCP."""

import json
import os
from contextlib import closing
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import psycopg2
from borme_search.archive import VERSION, lookup, read_notice, require
from common.evidence import build_evidence, build_search_result


def search(target, province, start, end, limit):
    folder = Path(os.environ["BORME_ARCHIVE"])
    require(
        folder.is_absolute()
        and folder.is_dir()
        and not folder.is_symlink()
        and folder.stat().st_uid == os.getuid()
        and not folder.stat().st_mode & 0o077,
        "private archive required",
    )
    with closing(
        psycopg2.connect(
            os.environ["BORME_READ_DSN"],
            connect_timeout=2,
            options="-c statement_timeout=2000",
        )
    ) as db:
        db.set_session(readonly=True, isolation_level="REPEATABLE READ")
        with db, db.cursor() as cur:
            cur.execute("""SELECT bool_or(has_table_privilege(current_user,oid,
                'INSERT,UPDATE,DELETE,TRUNCATE')) FROM pg_class
                WHERE relnamespace='borme'::regnamespace AND relkind='r'""")
            require(cur.fetchone()[0] is False, "reader required")
            if not start:
                cur.execute(
                    "SELECT max(day) FROM borme.days WHERE province=%s AND parser=%s",
                    (province, VERSION),
                )
                latest = cur.fetchone()[0]
                if not latest:
                    data = build_search_result(
                        source="borme", target=target, results=[]
                    )
                    data.update(
                        mode="archive",
                        province=province,
                        section="A",
                        coverage="unknown",
                        outcome="no_indexed_scope",
                        current_status="unverified",
                        count=None,
                    )
                    return data
                start, end = f"{latest.year}-01-01", f"{latest.year}-12-31"
            scope = SimpleNamespace(
                action="find",
                province=province,
                name=target,
                start=date.fromisoformat(start),
                end=date.fromisoformat(end),
            )
            result = lookup(db, scope)
            if result["days"]["pending"] == (scope.end - scope.start).days + 1:
                result["coverage"] = "unknown"
            matches = result.pop("results")
            result["truncated"] |= len(matches) > limit
            records = []
            for hit in matches[:limit]:
                row = read_notice(
                    db,
                    cur,
                    SimpleNamespace(
                        cve=hit["cve"], number=hit["notice"], sha=hit["sha256"]
                    ),
                )
                metadata = {
                    "identificador": row["cve"],
                    "numero_anuncio": row["numero_anuncio"],
                    "provincia": province,
                    "seccion": "A",
                    "actos": row["acts"],
                    "xml_sha256": row["sha256"],
                    "url_xml": row["xml"],
                    "url_pdf": row["pdf"],
                    "parser": VERSION,
                    "identity_match": "name_candidate",
                }
                evidence = build_evidence(
                    source="borme",
                    official=True,
                    confidence=0.9,
                    title=row["name"],
                    date=row["publication"].isoformat(),
                    url=f"https://www.boe.es/diario_borme/txt.php?id={row['cve']}",
                    metadata=metadata,
                    entity=target,
                    query=target,
                )
                evidence["id"] += ":" + row["numero_anuncio"] + ":" + row["sha256"]
                if (
                    len(json.dumps(records + [evidence], ensure_ascii=False).encode())
                    > 20000
                ):
                    require(records, "notice exceeds budget")
                    result["truncated"] = True
                    break
                records.append(evidence)
            if not records:
                result["outcome"] = (
                    "not_found_in_scope"
                    if result["coverage"] == "requested_days_accounted"
                    else "inconclusive"
                )
            result.update(
                mode="archive",
                start=start,
                end=end,
                failed=list(map(str, result["failed"])),
            )
            result.update(
                build_search_result(source="borme", target=target, results=records)
            )
            if not records and result["coverage"] != "requested_days_accounted":
                result["count"] = None
            return result
