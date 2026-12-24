import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from procurement import archive, __main__ as cli


class Response(io.BytesIO):
    def __init__(self, body=b"complete", *, status=200, headers=None, interrupt=False):
        super().__init__(body)
        self.status = status
        self.headers = headers or {}
        self.interrupt = interrupt

    def read1(self, size):
        if self.interrupt and self.tell():
            raise ValueError("private-server-detail")
        return self.read(size)


class DownloadDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "download"
        self.diagnostics = {}
        self.opener = Mock()
        self.addCleanup(patch.stopall)
        patch.object(archive, "build_opener", return_value=self.opener).start()
        self.sleep = patch.object(archive.time, "sleep").start()

    def download(self, *responses, limits=archive.Limits()):
        self.opener.open.side_effect = responses
        return archive.download("https://example.invalid/fixture", self.path, limits, self.diagnostics)

    def test_interrupted_body_retries_without_reusing_partial_bytes(self):
        sha, size = self.download(Response(b"partial", interrupt=True), Response(b"complete"))
        self.assertEqual(self.path.read_bytes(), b"complete")
        self.assertEqual(sha, hashlib.sha256(b"complete").hexdigest())
        self.assertEqual(size, 8)
        failure, = self.diagnostics["attempt_failures"]
        self.assertEqual(failure["phase"], "body")
        self.assertEqual(failure["bytes_received"], 7)
        self.assertEqual(failure["error_code"], "SOURCE_READ_FAILED")
        self.assertTrue(failure["retryable"])
        self.assertNotIn("private-server-detail", json.dumps(self.diagnostics))
        self.assertEqual(self.diagnostics["attempts"], 2)
        self.sleep.assert_called_once()

    def test_transient_encoding_retries(self):
        self.download(Response(headers={"Content-Encoding": "gzip"}), Response())
        self.assertEqual(self.diagnostics["attempt_failures"][0]["error_code"], "SOURCE_ENCODING")
        self.assertEqual(self.opener.open.call_count, 2)

    def test_transient_status_retries(self):
        self.download(Response(status=503), Response())
        self.assertEqual(self.diagnostics["attempt_failures"][0]["http_status"], 503)
        self.assertEqual(self.opener.open.call_count, 2)

    def test_permanent_validation_failures(self):
        cases = [
            (Response(headers={"Content-Length": "private-server-detail"}), "INVALID_CONTENT_LENGTH"),
            (Response(headers={"Content-Length": "100"}), "ARCHIVE_LIMIT"),
            (Response(b"too long"), "ARCHIVE_LIMIT"),
            (Response(status=206), "SOURCE_HTTP"),
        ]
        for response, code in cases:
            with self.subTest(code=code):
                self.diagnostics.clear()
                self.opener.reset_mock()
                self.sleep.reset_mock()
                with self.assertRaises(archive.AcquisitionError):
                    self.download(response, limits=archive.Limits(archive=5))
                self.assertEqual(self.opener.open.call_count, 1)
                self.sleep.assert_not_called()
                self.assertFalse(self.path.exists())
                failure, = self.diagnostics["attempt_failures"]
                self.assertEqual(failure["error_code"], code)
                self.assertFalse(failure["retryable"])
                self.assertNotIn("private-server-detail", json.dumps(self.diagnostics))

    def test_retry_exhaustion_cleans_partial_file(self):
        with self.assertRaises(archive.AcquisitionError):
            self.download(Response(b"one", interrupt=True), Response(b"two", interrupt=True),
                          limits=archive.Limits(attempts=2))
        self.assertFalse(self.path.exists())
        self.assertEqual(len(self.diagnostics["attempt_failures"]), 2)

    def test_cli_failure_has_safe_diagnostics_before_database(self):
        def failed_stage(dataset, period, file, limits, diagnostics):
            diagnostics.update(attempts=1, attempt_failures=[{"bytes_received": 7}])
            raise archive.AcquisitionError("SOURCE_READ_FAILED", "official source body read failed")
        output = io.StringIO()
        with patch.object(cli, "stage", side_effect=failed_stage), patch.object(cli, "connect") as conn, contextlib.redirect_stderr(output):
            rc = cli.main(["ingest", "placsp_profiles", "2025-01", "--download",
                           "--archive-dir", str(self.path)])
        self.assertEqual(rc, 1)
        conn.assert_not_called()
        result = json.loads(output.getvalue())
        self.assertEqual(result["phase"], "acquisition")
        self.assertEqual(result["error_code"], "SOURCE_READ_FAILED")
        self.assertEqual(result["download"]["attempt_failures"][0]["bytes_received"], 7)
        self.assertEqual(result["coverage_status"], "unavailable")
