"""Offline cross-check of a rendered Baleares card and a separately saved PDF."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin

from common.release_archive import digest
from official_sources.main import norm
from .cyl import pdf
from .listings import MAX_LIST, admissible
from .source import check


class Titles(HTMLParser):
    def __init__(self, url):
        super().__init__()
        self.url = url
        self.title = None
        self.titles = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            check(self.title is None, "ambiguous_link")
            href = dict(attrs).get("href")
            if href and urljoin(self.url, href) == self.url:
                self.title = []

    def handle_data(self, data):
        if self.title is not None:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.title is not None:
            self.titles.append(norm(" ".join(self.title)))
            self.title = None


def contrast(url, html, page):
    check(admissible("balears", url) and len(html) <= MAX_LIST, "invalid_card")
    parser = Titles(url)
    parser.feed(html.decode("utf8"))
    parser.close()
    check(len(parser.titles) == 1, "ambiguous_link")
    title = parser.titles[0]
    prefix = title.removesuffix("...").removesuffix("…")
    front = norm(page)
    hit = re.fullmatch(r"informe ([1-9]\d{0,4}/20\d\d) ([a-z ]{20,240}) correspondiente al ejercicio (20\d\d)", front)
    check(hit and len(prefix) >= 50 and (front == title or prefix != title and front.startswith(prefix)),
          "cover_mismatch")
    return dict(status="review_required", verification="local_title_prefix" if prefix != title else "local_title",
                report_reference=hit[1], year=int(hit[3]), page=1, card=url, snapshot_sha256=digest(html),
                limits="Contraste local. Sin prueba de descarga, fecha de aprobación ni alta en el índice.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    for path, limit in ((args.snapshot, MAX_LIST), (args.report, 32*1024**2)):
        check(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit, "invalid_file")
    sha = digest(args.report.read_bytes())
    result = contrast(args.url, args.snapshot.read_bytes(), pdf(args.report, sha, 1)[0])
    print(json.dumps(dict(result, sha256=sha), ensure_ascii=False))


if __name__ == "__main__":
    main()
