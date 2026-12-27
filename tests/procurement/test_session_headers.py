"""Observe outgoing headers on loopback. No external API or database."""
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from bdns import history
from borme_search.archive import Archive
from common.user_agent import USER_AGENTS
from procurement import archive, minutes


class HeaderTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.seen = seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(self.headers)
                body = b"%PDF-1.4"
                self.send_response(503 if self.path == "/zip" and len(seen) == 1 else 200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = "http://127.0.0.1:%s" % server.server_port

    def test_operator_pages_and_archive_sessions(self):
        with patch.object(history, "URL", self.url):
            for page in (0, 1):
                history.fetch(date(2025, 1, 1), page)
        self.assertIn(self.seen[0]["User-Agent"], USER_AGENTS)
        self.assertEqual(self.seen[0]["User-Agent"], self.seen[1]["User-Agent"])
        for i in range(2):
            job = Archive(None, self.root / str(i), False)
            self.addCleanup(job.session.close)
            job.download(self.url)
        self.assertNotEqual(self.seen[2]["User-Agent"], self.seen[3]["User-Agent"])

    def test_placsp_retry_and_isolated_pdf(self):
        with patch.object(archive.time, "sleep"):
            archive.download(self.url + "/zip", self.root / "pkg", archive.Limits(),
                             validation={"etag": '"fixture"'})
        self.assertEqual(len(self.seen), 2)
        for headers in self.seen:
            self.assertEqual(headers["If-None-Match"], '"fixture"')
        with patch.object(minutes, "allowed", return_value=True):
            self.assertEqual(minutes.download(self.url), b"%PDF-1.4")
        self.assertEqual(len(self.seen), 3)
        self.assertIn(self.seen[0]["User-Agent"], USER_AGENTS)
        self.assertEqual(len({h["User-Agent"] for h in self.seen}), 1)
