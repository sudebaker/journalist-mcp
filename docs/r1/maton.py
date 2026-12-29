"""Recogida puntual de R1. Solo lectura. Ejecutar desde la raíz con python -B."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
READERS = {"placsp": "PROCUREMENT_READ_DATABASE_URL", "bdns": "BDNS_READ_DSN",
           "borme": "BORME_READ_DSN"}
# No seleccionar adjudicatarios, NIF, documentos, rutas ni cadenas de conexión.
QUERIES = {
    "placsp": """
        SELECT dataset_id, period, acquisition_mode, status, count(*) AS batches,
               count(DISTINCT archive_sha256) AS hashes, max(observed_at) AS last_observed
        FROM procurement.batch WHERE dataset_id IN ('placsp_minor','placsp_profiles')
        GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""",
    "bdns": """
        WITH latest AS (
            SELECT DISTINCT ON (day) day, captured, state FROM bdns.snapshot
            ORDER BY day, id DESC
        )
        SELECT date_trunc('month',day)::date AS month, state, count(*) AS days,
               min(day) AS first_day, max(day) AS last_day, max(captured) AS last_capture,
               count(*) FILTER (WHERE captured < now()-interval '7 days') AS expired
        FROM latest GROUP BY 1,2 ORDER BY 1,2""",
    "borme": """
        SELECT province, parser, date_trunc('month',day)::date AS month, status,
               count(*) AS days, min(day) AS first_day, max(day) AS last_day,
               max(updated) AS last_update
        FROM borme.days GROUP BY 1,2,3,4 ORDER BY 1,2,3,4""",
}


class MissingReader(Exception):
    pass


def reader_dsn(source):
    dsn = os.getenv(READERS[source], "").strip()
    if not dsn:
        raise MissingReader
    return dsn


def summarize(source):
    import psycopg2
    with closing(psycopg2.connect(reader_dsn(source), connect_timeout=5)) as db:
        db.set_session(readonly=True)
        with db, db.cursor() as cur:
            cur.execute("SET LOCAL statement_timeout='15s'")
            cur.execute("SET LOCAL lock_timeout='1s'")
            cur.execute(QUERIES[source])
            fields = [c.name for c in cur.description]
            return [dict(zip(fields, row)) for row in cur]


def plan(job, state):
    from procurement.bidder_pdf import read_file
    source = json.loads(read_file(job, 8192))["source"]
    if source not in ("placsp_minor", "placsp_profiles", "bdns", "borme", "borme_groups"):
        raise ValueError("unsupported job")
    if source == "borme_groups" and not (state / "state.json").is_file():
        raise ValueError("missing ledger state")
    env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT / "tools")}
    if source != "borme_groups":
        reader = READERS[source.split("_")[0]]
        target = "PROCUREMENT_DATABASE_URL" if source.startswith("placsp_") else reader
        env[target] = reader_dsn(source.split("_")[0])
    result = subprocess.run(
        [sys.executable, "-B", "-m", "maintenance", "plan", str(job), "--state-dir", str(state)],
        env=env, capture_output=True, timeout=600, cwd=ROOT,
    )
    if result.returncode not in (0, 1):
        raise RuntimeError("plan unavailable")
    report = json.loads(result.stdout)
    if report["action"] != "plan" or report["apply"] or report["source"] != source:
        raise ValueError("unexpected report")
    if source == "borme_groups":
        report["details"] = {k: v for k, v in report["details"].items()
                             if k in ("from_date", "to_date", "scope", "coverage", "day_status", "verified_at_by_day")}
    return {k: report[k] for k in ("source", "checked_at", "last_audit", "alerts", "details")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", action="append", choices=READERS, default=[])
    parser.add_argument("--job", action="append", nargs=2, type=Path, metavar=("JSON", "ESTADO"), default=[])
    parser.add_argument("--queue", action="append", type=Path, default=[])
    args = parser.parse_args()
    if not (args.db or args.job or args.queue):
        parser.error("Indicar --db, --job o --queue")
    checks = []

    def collect(label, fn, *params):
        try:
            checks.append(dict(check=label, status="ok", data=fn(*params)))
        except Exception as exc:
            # Los mensajes del controlador pueden contener datos de conexión.
            checks.append(dict(check=label, status="unavailable", error=type(exc).__name__))

    for source in dict.fromkeys(args.db):
        collect(source, summarize, source)
    for i, (job, state) in enumerate(args.job, 1):
        collect(f"plan-{i}", plan, job.absolute(), state.absolute())
    if args.queue:
        from audit_reports.coverage import inventory
        collect("listings", inventory, args.queue, 2023, 2026)
    print(json.dumps(dict(checked_at=datetime.now(timezone.utc), checks=checks),
                     default=str, ensure_ascii=False, indent=2))
    return 2 if any(c["status"] != "ok" for c in checks) else int(
        any(c["data"]["alerts"] for c in checks if c["check"].startswith("plan-")))


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    sys.exit(main())
