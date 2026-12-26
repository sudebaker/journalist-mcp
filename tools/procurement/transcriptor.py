"""Cliente de operador para Transcriptor v2. Nunca se extrae el tar al disco."""
import gzip
import io
import json
import re
import tarfile
import time
from urllib.parse import urlsplit

import requests

from .bidder_pdf import MAX_TEXT, digest

MAX_PACKAGE = 8_000_000
MAX_EXPANDED = 16_000_000
JOB = re.compile(r"[0-9a-f]{12}")


def require(ok):
    if not ok:
        raise ValueError("invalid transcription evidence")


class Transcriptor:
    def __init__(self, base):
        url = urlsplit(base)
        require(url.hostname and not (url.username or url.password or url.query or url.fragment))
        require(url.scheme == "https" or (url.scheme == "http" and
                url.hostname in ("localhost", "127.0.0.1", "::1")))
        self.base = base.rstrip("/")

    def request(self, path, limit, pdf=None):
        files = {"fichero": (digest(pdf) + ".pdf", pdf, "application/pdf")} if pdf else None
        with requests.Session() as session:
            session.trust_env = False
            with session.request("POST" if files else "GET", self.base + "/documentos" + path,
                                 files=files, headers={"Accept-Encoding": "identity"},
                                 timeout=(5, 20), allow_redirects=False, stream=True) as response:
                if response.status_code == 410 and not files:
                    raise FileNotFoundError("expired")
                require(response.status_code == (202 if files else 200))
                raw = bytearray()
                start = time.monotonic()
                for chunk in response.raw.stream(65536, decode_content=False):
                    require(len(raw) + len(chunk) <= limit and time.monotonic() - start < 45)
                    raw.extend(chunk)
                return bytes(raw)

    def submit(self, pdf):
        receipt = json.loads(self.request("", 16384, pdf))
        require(JOB.fullmatch(receipt["id"]) and receipt["sha256"] == digest(pdf))
        return receipt["id"]

    def status(self, jid, sha):
        require(JOB.fullmatch(jid))
        item = json.loads(self.request("/" + jid, 65536))
        require(item["id"] == jid and item["sha256"] == sha)
        state = item["estado"]
        require(state in ("en_cola", "procesando", "terminado", "listo", "fallido", "caducado"))
        return state

    def result(self, jid):
        require(JOB.fullmatch(jid))
        return self.request("/" + jid + "/resultado", MAX_PACKAGE)


def unpack(raw, sha, jid, count):
    require(len(raw) <= MAX_PACKAGE)
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        body = stream.read(MAX_EXPANDED + 1)
    require(len(body) <= MAX_EXPANDED)
    md, manifest = sha + ".md", sha + ".manifiesto.json"
    files, seen = {}, set()
    with tarfile.open(fileobj=io.BytesIO(body), mode="r:") as archive:
        for item in archive:
            require(item.isfile() and not item.sparse and 0 <= item.size <= MAX_EXPANDED
                    and re.fullmatch(r"[A-Za-z0-9_.-]{1,180}", item.name)
                    and item.name not in (".", "..") and item.name not in seen and len(seen) < 128)
            seen.add(item.name)
            if item.name in (md, manifest, "certificado.json"):
                files[item.name] = archive.extractfile(item).read()
    cert = json.loads(files["certificado.json"])
    data = json.loads(files[manifest])
    # entrega.escribir_md añade exactamente un LF después de calcular el certificado.
    require(files[md].endswith(b"\n"))
    certified_bytes = files[md][:-1]
    text = certified_bytes.decode()
    pages = text.split("\n\n---\n\n")
    rows = data["paginas"]
    require(cert["job"] == jid and data["doc"] == cert["doc"] == sha
            and cert["completo"] is True and cert["sha256_md"] == digest(certified_bytes)
            and cert["caracteres"] == len(text) and cert["paginas"] == len(rows) == len(pages) == count)
    for n, (page, row) in enumerate(zip(pages, rows), 1):
        require(row["pagina"] == n and len(page) <= MAX_TEXT
                and row["estado"] in ("ok", "sin_texto", "fallida", "vacia", "truncada", "bucle")
                and bool(page.strip()) == (row["estado"] == "ok"))
    failed = [r["pagina"] for r in rows if r["estado"] not in ("ok", "sin_texto")]
    require(cert["paginas_vacias"] == failed and cert["certificado"] is (not failed)
            and cert["paginas_truncadas"] == [r["pagina"] for r in rows if r["estado"] == "truncada"]
            and cert["paginas_blancas_justificadas"] == [r["pagina"] for r in rows if r["estado"] == "sin_texto"]
            and cert["paginas_ok"] == sum(r["estado"] == "ok" for r in rows))
    return dict(certified=cert["certificado"], sha256_md=cert["sha256_md"],
                pipeline=data["identidad"]["pipeline"], states=[r["estado"] for r in rows],
                failed_pages=failed), [" ".join(p.split()) for p in pages] if not failed else []
