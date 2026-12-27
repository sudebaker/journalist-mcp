"""Operator only. One pinned release at a time."""
import argparse
import os
from pathlib import Path
import sqlite3
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, Request

from common.user_agent import new_user_agent
from .store import MAX_BYTES, admit, releases, require


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(row):
    url = row["url"]
    target = urlsplit(url)
    require(target.scheme == "https" and target.netloc in {
        "www.igae.pap.hacienda.gob.es", "serviciostelematicosext.hacienda.gob.es"}, "Origen")
    start = monotonic()
    with build_opener(NoRedirect).open(Request(url, headers={"User-Agent": new_user_agent()}), timeout=10) as r:
        require(r.status == 200 and r.url == url, "Respuesta incompleta")
        data = bytearray()
        while chunk := r.read(65536):
            data.extend(chunk)
            require(len(data) <= MAX_BYTES and monotonic() - start < 30, "Límite")
        return bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("territory")
    parser.add_argument("period")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--original", type=Path)
    group.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    matches = [r for r in releases() if (r["territory"], r["period"]) == (args.territory, args.period)]
    if len(matches) != 1:
        parser.error("Se requiere una distribución revisada y unívoca")
    row = matches[0]

    def acquire():
        if args.original:
            with args.original.open("rb") as f:
                return f.read(MAX_BYTES + 1)
        return download(row)

    os.umask(0o077)
    db = sqlite3.connect(args.archive, timeout=40)
    try:
        print(admit(db, row, acquire, args.refresh), row["sha256"])
    finally:
        db.close()


if __name__ == "__main__":
    main()
