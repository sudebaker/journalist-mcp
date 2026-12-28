"""Incremental operator for reviewed official PDFs. Never invoked by an MCP request."""
import argparse
from contextlib import closing, ExitStack
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
from time import monotonic, sleep
from urllib.parse import urlsplit

import requests

from common.release_archive import digest, initialize
from common.user_agent import new_user_agent
from . import cyl, ocex, reviewed
from .regional import admit_review, revision, source_status
from .source import check

MAX_PDF = 32 * 1024**2
STRONG = re.compile(r'"[\x21\x23-\x7e]{1,240}"')


def fetcher(session):
    def reject_redirect(response, **kwargs):
        # requests can otherwise read the entire redirect even with allow_redirects=False.
        if response.is_redirect:
            response.close()
            raise ValueError("Redirección no admitida")

    session.hooks["response"].append(reject_redirect)
    session.trust_env = False
    session.headers.update({"User-Agent": new_user_agent(), "Accept-Encoding": "identity"})
    last = None

    def get(url, tag, limit=MAX_PDF, *, form=None, same_session=False):
        nonlocal last
        target = urlsplit(url)
        check(target.scheme == "https" and target.netloc == target.hostname and not target.fragment,
              "Origen incompatible")
        if last is not None:
            sleep(max(0, last + 1 - monotonic()))
        last = monotonic()
        if not same_session:
            session.cookies.clear()
        headers = {"If-None-Match": tag} if tag else {}
        request = session.get if form is None else session.post
        options = {} if form is None else {"data": form}
        with request(url, headers=headers, allow_redirects=False, stream=True, timeout=(5, 15), **options) as r:
            etag = r.headers.get("ETag", "")
            etag = etag if STRONG.fullmatch(etag) else None
            if r.status_code == 304:
                check(tag and etag == tag, "304 sin corroborar")
                return None, tag
            check(r.status_code == 200 and "Content-Range" not in r.headers
                  and r.headers.get("Content-Encoding", "identity") == "identity", "Respuesta no íntegra")
            raw_size = r.headers.get("Content-Length")
            check(raw_size is None or re.fullmatch(r"[0-9]{1,10}", raw_size), "Longitud inválida")
            size = int(raw_size) if raw_size else -1
            check(-1 <= size <= limit, "Tamaño excesivo")
            body = bytearray()
            for chunk in r.iter_content(65536):
                check(len(body) + len(chunk) <= limit and monotonic() - last <= 60, "Límite excedido")
                body.extend(chunk)
            check(body and size in (-1, len(body)), "Contenido truncado")
            return bytes(body), etag

    get.clear_session = session.cookies.clear
    return get


def selection(kind):
    if kind == "cyl":
        return cyl, cyl.catalog()
    if kind == "appeals":
        from procurement_appeals import source
        return source, reviewed.catalog(kind)
    return ocex, reviewed.catalog(kind)


def parts(kind, meta):
    if kind == "cyl":
        return {name: meta[name] for name in ("report", "erratum", "bulletin") if name in meta}
    return {"pdf": meta}


def cached(root, sha):
    check(re.fullmatch("[0-9a-f]{64}", sha), "Huella inválida")
    path = root / (sha + ".pdf")
    check(not path.is_symlink(), "Enlace no admitido")
    if not path.exists():
        return None
    check(path.is_file() and path.stat().st_size <= MAX_PDF
          and digest(path.read_bytes()) == sha, "Original dañado")
    return path


def preserve(root, body):
    check(0 < len(body) <= MAX_PDF and body.startswith(b"%PDF-")
          and b"%%EOF" in body[-2048:], "PDF no reconocido")
    sha = digest(body)
    if not cached(root, sha):
        with tempfile.NamedTemporaryFile(dir=root) as tmp:
            tmp.write(body)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, root / (sha + ".pdf"))
    return sha


def run_one(db, root, kind, key, meta, adapter, mode, get):
    docs = parts(kind, meta)
    rev = revision(meta)
    result = dict(key=key, mode=mode, parts={}, requests=0, bytes=0)
    files = {}
    attempted = False
    pending = False
    try:
        for name, doc in docs.items():
            url, sha = doc["url"], doc["sha256"]
            info = result["parts"][name] = dict(expected=sha)
            path = cached(root, sha)
            manual = doc.get("url_kind") == "official_card"
            if mode == "plan":
                info["status"] = "cached" if path else "manual" if manual else "missing"
                continue
            if manual and (not path or mode == "refresh"):
                info["status"] = "manual"
                pending = True
                continue
            if mode == "refresh" or not path:
                attempted = True
                row = db.execute("SELECT etag FROM validators WHERE url=? AND sha=?", (url, sha)).fetchone()
                tag = row[0] if path and row and STRONG.fullmatch(row[0]) else None
                result["requests"] += 1
                body, etag = get(url, tag)
                if body is None:
                    check(path and tag and tag == etag, "304 no verificable")
                    info["status"] = "not_modified"
                else:
                    result["bytes"] += len(body)
                    observed = preserve(root, body)
                    info["observed"] = observed
                    if observed != sha:
                        with db:
                            db.execute("DELETE FROM validators WHERE url=? AND sha=?", (url, sha))
                        info["status"] = "review_required"
                        pending = True
                        break
                    path = cached(root, sha)
                    info["status"] = "verified"
                    with db:
                        db.execute("INSERT OR REPLACE INTO validators VALUES(?,?,?)", (url, sha, etag or ""))
            else:
                info["status"] = "cached"
            files[name] = path

        if mode == "plan":
            result["status"] = "plan"
            return result
        if pending:
            result["status"] = "manual" if manual else "review_required"
        else:
            def extract():
                return adapter.extract(key, meta, files if kind == "cyl" else files["pdf"])

            result["status"] = admit_review(db, key, meta, adapter.VERSION, extract, False)
    except (OSError, ValueError, requests.RequestException, subprocess.SubprocessError) as exc:
        result.update(status="failed", error=type(exc).__name__)
    if attempted:
        state = result["status"]
        if state in ("reused", "accepted"):
            state = "verified" if result["requests"] == len(docs) else "partial"
        with db:
            db.execute("INSERT INTO source_checks(scope,revision,checked,status,detail) "
                       "VALUES(?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'),?,?)",
                       (key, rev, state, json.dumps(result, sort_keys=True)))
    return result


def setup(db):
    initialize(db)
    db.execute("CREATE TABLE IF NOT EXISTS validators(url TEXT, sha TEXT, etag TEXT, PRIMARY KEY(url, sha))")
    db.execute("""CREATE TABLE IF NOT EXISTS source_checks(
        seq INTEGER PRIMARY KEY, scope TEXT, revision TEXT, checked TEXT, status TEXT, detail TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS source_history ON source_checks(scope, revision, seq)")


def inventory(db, result, meta, version):
    result["indexed"] = False
    if db is not None:
        key, rev = result["key"], revision(meta)
        row = db.execute("SELECT payload, checksum FROM editions WHERE scope=? AND sha=? AND parser=?",
                         (key, rev, version)).fetchone()
        if row:
            check(digest(row[0].encode()) == row[1], "Índice inconsistente")
            result["indexed"] = True
        result.update(source_status(db, key, rev))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan", "fill", "refresh"])
    parser.add_argument("kind", choices=["ocex", "appeals", "cyl"])
    parser.add_argument("archive", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("keys", nargs="*")
    args = parser.parse_args()
    adapter, catalog = selection(args.kind)
    plan = args.mode == "plan"
    keys = list(dict.fromkeys(args.keys or (sorted(catalog) if plan else [])))
    if not keys or not set(keys) <= catalog.keys() or (not plan and len(keys) > 3):
        parser.error("Indica de una a tres claves revisadas para escribir")
    os.umask(0o077)
    with ExitStack() as stack:
        db = None
        get = None
        if plan:
            if args.archive.exists():
                db = stack.enter_context(closing(sqlite3.connect(args.archive.resolve().as_uri() + "?mode=ro", uri=True)))
                db.execute("BEGIN")
        else:
            args.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            check(not args.root.is_symlink() and args.root.stat().st_mode & 0o077 == 0,
                  "Se requiere un directorio privado")
            lock = stack.enter_context((args.root / ".sync.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            db = stack.enter_context(closing(sqlite3.connect(args.archive)))
            setup(db)
            get = fetcher(stack.enter_context(requests.Session()))
        failed = False
        for key in keys:
            meta = catalog[key]
            result = run_one(db, args.root, args.kind, key, meta, adapter, args.mode, get)
            print(json.dumps(inventory(db, result, meta, adapter.VERSION), ensure_ascii=False), flush=True)
            failed |= result["status"] not in ("plan", "reused", "accepted")
        return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
