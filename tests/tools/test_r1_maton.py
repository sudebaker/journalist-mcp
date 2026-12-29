"""Comprobaciones sin PostgreSQL, red ni configuración de usuario."""
import json
import os
from pathlib import Path
import subprocess
import sys

from tests.common.test_listing_coverage import scan

SCRIPT = Path(__file__).resolve().parents[2] / "docs/r1/maton.py"


def collect(*args, expected):
    proc = subprocess.run([sys.executable, "-B", str(SCRIPT), *args],
                          env={"PATH": os.environ["PATH"]}, capture_output=True, text=True)
    assert proc.returncode == expected, proc.stderr
    assert "private" not in proc.stdout
    return json.loads(proc.stdout)["checks"]


def test_missing_reader_does_not_hide_queue(tmp_path):
    queue = tmp_path / "private.db"
    scan(queue, 1, 1, "a", [("private", None)])
    before = queue.read_bytes()
    missing, listing = collect("--db", "bdns", "--queue", queue, expected=2)
    assert missing["status"] == "unavailable"
    assert listing["status"] == "ok"
    assert any(r["source"] == "navarra" and r["occurrences"] == 1 for r in listing["data"]["rows"])
    assert queue.read_bytes() == before


def test_no_implicit_job_or_queue_creation(tmp_path):
    job = tmp_path / "private.json"
    job.write_text('{"source":"rpc_cat"}')
    queue = tmp_path / "missing.db"
    results = collect("--job", job, tmp_path, "--queue", queue, expected=2)
    assert all(r["status"] == "unavailable" for r in results)
    assert list(tmp_path.iterdir()) == [job]
