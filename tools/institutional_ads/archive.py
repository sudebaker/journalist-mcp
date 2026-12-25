"""Operator-only, immutable source catalog. No URLs from MCP."""
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
import time

CATALOG = {
    "euskadi-2024": dict(authority="Gobierno Vasco", year=2024, layout="campaign-card-v1",
                         url="https://www.euskadi.eus/contenidos/noticia/xiileg_planes_departamentales/es_def/2024-MEMORIA-TOTAL-PUBLI-GV-2024.pdf")
}
MAX_BYTES = 32 * 1024 * 1024


def acquire(root, key, refresh=False):
    import requests
    source = CATALOG[key]
    folder = Path(root) / key
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    latest = folder / "latest.json"
    if latest.exists() and not refresh:
        ref = json.loads(latest.read_text())
        if ref["source"] != source or not re.fullmatch("[0-9a-f]{64}", ref["sha256"]):
            raise ValueError("catalog changed")
        path = folder / (ref["sha256"] + ".pdf")
        if path.stat().st_size > MAX_BYTES or hashlib.sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("archive integrity")
        return path, ref
    start = time.monotonic()
    with requests.get(source["url"], stream=True, timeout=(5, 30), allow_redirects=False) as r:
        if r.status_code != 200 or r.headers.get("Content-Type", "").split(";")[0] != "application/pdf":
            raise ValueError("unexpected source")
        body = bytearray()
        for block in r.iter_content(65536):
            body.extend(block)
            if len(body) > MAX_BYTES or time.monotonic()-start > 60:
                raise ValueError("download budget")
        if not body.startswith(b"%PDF-"):
            raise ValueError("not PDF")
        digest = hashlib.sha256(body).hexdigest()
        ref = dict(source=source, sha256=digest, bytes=len(body), modified=r.headers.get("Last-Modified"),
                   captured=datetime.now(timezone.utc).isoformat())
    path = folder / (digest + ".pdf")
    for target, data in [(path, body), (folder / (digest+".json"), json.dumps(ref).encode()),
                         (latest, json.dumps(ref).encode())]:
        if target != latest and target.exists():
            if target == path and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError("archive integrity")
            continue
        with NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(data)
        Path(tmp.name).replace(target)
    return path, ref
