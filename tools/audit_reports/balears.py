"""One public SCIB card per isolated browser. No session data in the archive."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time

import requests

from common.release_archive import digest
from official_sources.main import norm
from . import covers
from .listings import admissible
from .source import check
from .sync import MAX_PDF

# Only the button and fields of the same visible card are eligible.
CARD = """
const headers = [...document.querySelectorAll('.titolTramit')].filter(e => e.offsetHeight);
if (headers.length !== 1) return null;
const card = headers[0].closest('.card');
if (!card) return null;
const buttons = [...card.querySelectorAll('button.linkDocument')].filter(
 b => b.offsetHeight && !b.disabled && b.innerText.trim() === 'Informe');
if (buttons.length !== 1) {
 const translated = [...card.querySelectorAll('button.linkDocument')].filter(
   b => b.offsetHeight && b.innerText.trim() === 'Informe (versión en catalán)');
 if (translated.length === 1 && !arguments[0]) return {language:'ca', url:location.href,
   title:headers[0].innerText.trim()};
 return null;
}
const fields = [...card.querySelectorAll('.card-body strong')].map(e => e.parentNode.innerText.trim());
const result = {title: headers[0].innerText.trim(), fields: fields, url: location.href};
if (arguments[0]) {
 if (JSON.stringify(result) !== arguments[0]) return null;
 buttons[0].click();
}
return result;
"""


def metadata(url, card):
    check(admissible("balears", url) and isinstance(card, dict) and card.get("url") == url, "wrong_card")
    title = card.get("title")
    fields = card.get("fields")
    check(isinstance(title, str) and 20 <= len(title) <= 400 and isinstance(fields, list)
          and all(isinstance(x, str) for x in fields), "invalid_card")

    def field(name, pattern):
        hits = [v.partition(":")[2].strip() for v in fields if v.startswith(name+":")]
        check(len(hits) == 1 and re.fullmatch(pattern, hits[0]), "ambiguous_card")
        return hits[0]

    ca = any(v.startswith("Data aprovació:") for v in fields)
    start = int(field("Exercici Inicial" if ca else "Ejercicio Inicial", r"20\d\d"))
    end = int(field("Exercici Final" if ca else "Ejercicio Final", r"20\d\d"))
    date = datetime.strptime(field("Data aprovació" if ca else "Fecha aprobación", r"\d\d/\d\d/20\d\d"), "%d/%m/%Y")
    check(start <= end <= start+20 and end <= date.year, "invalid_interval")
    return dict(title=title, start=start, end=end, card_approval=date.date().isoformat())


def download(url):
    check(len(url) <= 1024 and admissible("balears", url), "wrong_card")
    binary = shutil.which("chromium")
    driver = shutil.which("chromedriver")
    check(binary and driver, "browser_unavailable")
    with tempfile.TemporaryDirectory() as work, requests.Session() as client:
        client.trust_env = False
        out = Path(work)/"pdf"
        out.mkdir(mode=0o700)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}/session"
        proc = subprocess.Popen([driver, "--port="+str(port)], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        session = None

        def post(path, **data):
            response = client.post(base+path, json=data, timeout=25, allow_redirects=False)
            check(response.status_code == 200, "browser_error")
            return response.json()["value"]

        try:
            for _ in range(50):
                check(proc.poll() is None, "browser_unavailable")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=.1):
                        break
                except OSError:
                    time.sleep(.1)
            options = {"binary": binary, "args": ["--headless", "--disable-background-networking",
                       "--disable-gpu", "--remote-debugging-pipe", "--user-data-dir="+work+"/profile"],
                       "prefs": {"download.default_directory": str(out), "plugins.always_open_pdf_externally": True}}
            session = post("", capabilities={"alwaysMatch": {"browserName": "chrome",
                           "goog:chromeOptions": options, "timeouts": {"pageLoad": 20000}}})["sessionId"]
            base += "/"+session
            post("/url", url=url)
            switching = None
            for _ in range(40):
                card = post("/execute/sync", script=CARD, args=[None])
                if card and card.get("language") == "ca":
                    if not switching:
                        ref = re.match(r"Informe (\d+/20\d\d) ", card["title"])
                        check(card["url"] == url and ref, "wrong_card")
                        switching = ref[0]
                        check(post("/execute/sync", script="""
                        const matches = [...document.querySelectorAll('button.nav-link')].filter(
                         e=>e.offsetHeight && e.innerText.trim() === 'CA |');
                        if(matches.length!==1) return false;
                        matches[0].click(); return true;
                        """, args=[]), "language_unavailable")
                elif card:
                    if switching:
                        check(card["title"].startswith(switching), "changed_card")
                    break
                time.sleep(.4)
            meta = metadata(url, card)
            # JSON key ordering in WebDriver responses is not guaranteed.
            expected = {key: card[key] for key in ("title", "fields", "url")}
            check(not list(out.iterdir()), "unexpected_download")
            check(post("/execute/sync", script=CARD, args=[
                json.dumps(expected, ensure_ascii=False, separators=(",", ":"))]) == card, "changed_card")
            for _ in range(80):
                time.sleep(.25)
                files = list(out.iterdir())
                check(len(files) <= 1, "ambiguous_download")
                if files:
                    path = files[0]
                    check(not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_PDF,
                          "invalid_download")
                    if path.suffix.lower() == ".pdf":
                        check(post("/execute/sync", script=CARD, args=[None]) == card, "changed_card")
                        with path.open("rb") as stream:
                            body = stream.read(MAX_PDF+1)
                        check(len(body) <= MAX_PDF and list(out.iterdir()) == [path], "invalid_download")
                        return meta, body
            raise ValueError("download_timeout")
        finally:
            if session:
                try:
                    client.delete(base, timeout=4, allow_redirects=False)
                except requests.RequestException:
                    pass
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def bind(root, url, sha, meta):
    payload = json.dumps(dict(meta, url=url, sha256=sha), sort_keys=True).encode()
    key = digest(payload)
    path = root/(key+".card")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(payload)
    check(not path.is_symlink() and path.is_file() and path.stat().st_size == len(payload)
          and path.read_bytes() == payload, "invalid_card")
    return key


def receipt(root, url, sha, key):
    check(isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key), "invalid_card")
    path = root/(key+".card")
    check(path.is_file() and not path.is_symlink() and path.stat().st_size <= 4096, "missing_card")
    body = path.read_bytes()
    check(digest(body) == key, "changed_card")
    meta = json.loads(body)
    check(meta["url"] == url and meta["sha256"] == sha, "wrong_card")
    return meta


def identify(root, url, sha, key, page, read_more=tuple):
    meta = receipt(root, url, sha, key)
    title = " ".join(page.split())
    hit = re.fullmatch(r"Informe ([1-9]\d{0,4}/20\d\d) (.+?) (?:correspondiente al ejercicio|corresponent a l[’']exercici|en el per[ií]odo) "
                       r"(20\d\d)(?:[-–](20\d\d))?", title)
    discrepancy = {}
    if hit and norm(title).replace("’", "'") != norm(meta["title"]).replace("’", "'"):
        from .cyl import spanish, DATE
        # The two titles remain distinct. Require an independent, dated repetition in the PDF.
        stem, sep, word = hit[2].rpartition(" ")
        check(sep and len(stem) >= 25 and word.isalpha() and
              re.fullmatch(re.escape(title[:hit.end(2)-len(word)]) + r"[^\W\d_]{3,30}" +
                           re.escape(title[hit.end(2):]), meta["title"]), "cover_mismatch")
        pattern = (r"En la sesión de "+DATE+r", el Consejo de la Sindicatura tuvo conocimiento de que "
                   r"no se habían presentado alegaciones al "+re.escape(title)+r", por lo que devino definitivo")
        dates = [(i, date) for i, text in enumerate(read_more(), 1) if i > 1
                 for date in re.findall(pattern, " ".join(text.split()))]
        check(len(dates) == 1 and spanish(dates[0][1]) == meta["card_approval"], "cover_mismatch")
        discrepancy = dict(title_discrepancy=True, card_title=meta["title"], corroboration_page=dates[0][0])
    check(hit and len(title) <= 400
          and int(hit[3]) == meta["start"] and int(hit[4] or hit[3]) == meta["end"], "cover_mismatch")
    check(not re.search(r"@|https?:|\b(?:dni|nif|csv|firma)\b", norm(title)), "unsafe_title")
    return dict(key="balears:cover-"+hit[1], authority="balears", subject=hit[2],
                report_reference=hit[1], parser=covers.VERSION, verification="cover_only", page=1,
                url=url, citation=url, url_kind="official_card", navigation=[], resolution_status="not_verified",
                year=meta["start"] if meta["start"] == meta["end"] else None,
                years=list(range(meta["start"], meta["end"]+1)), card_approval=meta["card_approval"],
                dates=dict(approved=None, signed=None, published=None),
                **discrepancy, limits=("Título distinto en ficha y PDF. Número, periodo y fecha contrastados. "
                                       "No se equiparan los nombres." if discrepancy else
                                       "Título y periodo contrastados. Fecha de aprobación solo según ficha, sin conciliación con el pleno."))
