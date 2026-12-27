"""Operator-only, immutable source catalog. No URLs from MCP."""
from datetime import datetime, timezone
import hashlib
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.parse import urlencode

CAT_API = "https://analisi.transparenciacatalunya.cat/resource/8d5a-6vsk.json"
CAT_LIMIT = 40000


def catalan_source(year):
    params = {"$select": "*,:id as row_id", "$where": f"per_ode_d_execuci='{year}'",
              "$order": ":id", "$limit": CAT_LIMIT + 1}
    return dict(authority="Generalitat de Catalunya", year=year, layout="socrata-net-v1",
                format="json", license="https://web.gencat.cat/ca/avis-legal",
                catalog_url="https://analisi.transparenciacatalunya.cat/d/8d5a-6vsk",
                url=CAT_API + "?" + urlencode(params))


CATALOG = {
    "castilla-y-leon": dict(authority="Junta de Castilla y León", layout="annual-label-v1",
        format="csv", license="https://creativecommons.org/licenses/by/4.0/deed.es_ES",
        catalog_url="https://analisis.datosabiertos.jcyl.es/explore/dataset/publicidad-institucional/",
        url="https://analisis.datosabiertos.jcyl.es/api/explore/v2.1/catalog/datasets/publicidad-institucional"
            "/exports/csv?&timezone=Europe/Madrid&lang=es&use_labels=true&delimiter=%3B"),
    **{f"catalunya-{year}": catalan_source(year) for year in (2024, 2025)},
    "euskadi-2024": dict(authority="Gobierno Vasco", year=2024, layout="campaign-card-v1",
                         url="https://www.euskadi.eus/contenidos/noticia/xiileg_planes_departamentales/es_def/2024-MEMORIA-TOTAL-PUBLI-GV-2024.pdf"),
    "madrid-national-2024": dict(authority="Ayuntamiento de Madrid", year=2024,
        layout="unit-quarter-v1", geography="national", format="xlsx", license="CC BY 4.0",
        catalog_url="https://datos.madrid.es/dataset/300024-0-publicidad-institucional",
        url="https://datos.madrid.es/dataset/300024-0-publicidad-institucional/resource/300024-0-publicidad-institucional-xlsx/download/300024-0-publicidad-institucional-xlsx.xlsx"),
    "madrid-national-2025": dict(authority="Ayuntamiento de Madrid", year=2025,
        layout="unit-quarter-v1", geography="national", format="xlsx", license="CC BY 4.0",
        catalog_url="https://datos.madrid.es/dataset/300024-0-publicidad-institucional",
        url="https://datos.madrid.es/dataset/300024-0-publicidad-institucional/resource/300024-2-publicidad-institucional-xlsx/download/publicidadinstitucionalnacional.xlsx"),
}
MAX_BYTES = 32 * 1024 * 1024


def acquire(root, key, refresh=False):
    import requests
    from common.user_agent import OPERATOR_AGENT
    source = CATALOG[key]
    suffix = "."+source.get("format", "pdf")
    mime, signature = {
        ".csv": ("text/csv", (b"A\xc3\xb1o;", b"\xef\xbb\xbfA\xc3\xb1o;")),
        ".pdf": ("application/pdf", b"%PDF-"),
        ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK\x03\x04"),
        ".json": ("application/json", b"["),
    }[suffix]
    if suffix == ".json":
        suffix = ".rows.json"  # keep the digest.json manifest separate
    folder = Path(root) / key
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    latest = folder / "latest.json"
    if latest.exists() and not refresh:
        ref = json.loads(latest.read_text())
        if ref["source"] != source or not re.fullmatch("[0-9a-f]{64}", ref["sha256"]):
            raise ValueError("catalog changed")
        path = folder / (ref["sha256"] + suffix)
        if path.stat().st_size > MAX_BYTES or hashlib.sha256(path.read_bytes()).hexdigest() != ref["sha256"]:
            raise ValueError("archive integrity")
        return path, ref
    start = time.monotonic()
    with requests.get(source["url"], headers={"User-Agent": OPERATOR_AGENT}, stream=True, timeout=(5, 30), allow_redirects=False) as r:
        if r.status_code != 200 or r.headers.get("Content-Type", "").split(";")[0] != mime:
            raise ValueError("unexpected source")
        body = bytearray()
        for block in r.iter_content(65536):
            body.extend(block)
            if len(body) > MAX_BYTES or time.monotonic()-start > 60:
                raise ValueError("download budget")
        if not body.startswith(signature):
            raise ValueError("unexpected signature")
        digest = hashlib.sha256(body).hexdigest()
        ref = dict(source=source, sha256=digest, bytes=len(body), modified=r.headers.get("Last-Modified"),
                   captured=datetime.now(timezone.utc).isoformat())
    path = folder / (digest + suffix)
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
