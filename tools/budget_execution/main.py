"""Read-only, exact cut, no totals computed across publications."""
from contextlib import closing
import json
import os
import re
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common.documents import project
from budget_execution.store import VERSION, key, load, releases


def missing_markers(report):
    """Report absent references without guessing which note applies to a cell."""
    markers = re.compile(r"\((?:\*{1,2}|[A-Z])\)")
    labels = " ".join(report["published_labels"].values())
    explanations = []
    for address, text in report.get("notes", {}).items():
        if address.startswith("Notas Aclaratorias!"):
            explanations.append(text)
        else:
            labels += " " + text
    return sorted(set(markers.findall(labels)) - set(markers.findall(" ".join(explanations))))


def query(db, args):
    if (set(args) - {"territory", "period", "chapter"} or
            not all(isinstance(args.get(k), str) and args[k].strip() for k in ("territory", "period"))
            or args.get("chapter", "total") not in ("total", *"123456789")):
        raise ValueError("Se requiere territory, period y opcionalmente chapter (total o 1–9).")
    available = releases()
    options = [{"territory": r["territory"], "period": r["period"]} for r in available
               if r["territory"] == args["territory"]]
    matches = [r for r in available if r["territory"] == args["territory"] and r["period"] == args["period"]]
    result = {"scope": args, "reviewed_releases": options,
              "limits": "Cobertura parcial. Cortes acumulados. No sumar meses, capítulos y total. "
                        "Pagos agregados sin identificar perceptores. Un guion no acredita cero. Conservar marcas y notas. Si falta su explicación, interpretación pendiente."}
    if not matches:
        return dict(result, status="outside_reviewed_scope")
    row, = matches
    result.update(row, parser=VERSION, publisher="Ministerio de Hacienda / IGAE" if row["territory"] == "Estado"
                  else "Ministerio de Hacienda", freshness="unknown")
    if not db:
        return dict(result, status="unavailable")
    try:
        with closing(sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            conn.execute("BEGIN")
            report = load(conn, row)
            fallback = False
            if not report:
                previous = conn.execute("SELECT sha FROM checks WHERE scope=? AND parser=? AND status!='failed' "
                                        "ORDER BY seq DESC LIMIT 1", (key(row), VERSION)).fetchone()
                if previous:
                    report = load(conn, dict(row, sha256=previous[0]))
                    fallback = True
            check = conn.execute("SELECT checked,status FROM checks WHERE scope=? ORDER BY seq DESC LIMIT 1",
                                 (key(row),)).fetchone()
        if not report or not check:
            return dict(result, status="not_imported")
        result.update(report["release"], accepted_at=report["accepted_at"])
        chapter = args.get("chapter", "total")
        record = report["rows"][chapter]
        cells = {k: col + str(record["row"]) for k, col in report["columns"].items()}
        return dict(result, status="last_good" if fallback or check[1] == "failed" else "available",
                    last_check=check[0], check_status=check[1], unit="miles de EUR", chapter=chapter,
                    label=record["label"], values=record["values"], sheet=report["sheet"], cells=cells,
                    published_labels=report["published_labels"], notes=report.get("notes", {}),
                    unresolved_markers=missing_markers(report),
                    chapter_sum_minus_total=report["chapter_sum_minus_total"])
    except (sqlite3.Error, OSError, ValueError, KeyError):
        return dict(result, status="unavailable")


if __name__ == "__main__":
    request = json.load(sys.stdin)
    try:
        result = project("budget_execution", lambda a: query(os.environ.get("BUDGET_ARCHIVE"), a), request["arguments"])
        response = dict(success=True, content=[dict(type="text", text=json.dumps(result, ensure_ascii=False))])
    except ValueError as exc:
        response = dict(success=False, error=dict(code="INVALID_ARGUMENT", message=str(exc)))
    print(json.dumps(dict(response, request_id=request.get("request_id", ""))))
