"""Only explicitly classified input errors are safe to return to a client."""
import contextlib
import io
import json
import sys
import types
import unittest
from unittest.mock import Mock, patch

from procurement import analytics, query


class RecoverableErrorsTests(unittest.TestCase):
    def call(self, module, tool, args, failing_operation=None):
        output = io.StringIO()
        connection = Mock()
        driver = types.SimpleNamespace(connect=Mock(return_value=connection))
        request = {"request_id": "test", "arguments": args}
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict("os.environ", {"PROCUREMENT_READ_DATABASE_URL": "not-a-real-dsn"}))
            stack.enter_context(patch.dict(sys.modules, {"psycopg2": driver}))
            stack.enter_context(patch("sys.stdin", io.StringIO(json.dumps(request))))
            stack.enter_context(contextlib.redirect_stdout(output))
            if failing_operation:
                stack.enter_context(patch.object(module, failing_operation,
                    side_effect=ValueError("internal secret-marker")))
            module.main(tool)
        return json.loads(output.getvalue()), driver

    def test_missing_period_and_hash_guidance(self):
        cases = [
            ("party", {"dataset": "placsp_minor", "scheme": "ID_PLATAFORMA", "identifier": "fixture"},
             "recommended_analysis_periods"),
            ("evidence", {"dataset": "placsp_minor", "source_id": "fixture", "version_sha256": "secret-marker"},
             "64-character lowercase hexadecimal hash"),
        ]
        for tool, args, guidance in cases:
            with self.subTest(tool=tool):
                result, driver = self.call(query, tool, args)
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")
                self.assertIn(guidance, result["error"]["message"])
                self.assertNotIn("secret-marker", json.dumps(result))
                driver.connect.assert_not_called()

    def test_unexpected_value_errors_are_not_exposed(self):
        cases = [
            (query, "party", {"dataset": "placsp_minor", "periods": ["2025-01"],
             "scheme": "ID_PLATAFORMA", "identifier": "fixture"}, "query"),
            (analytics, "concentration", {"dataset": "placsp_minor", "periods": ["2025-01"],
             "award_from": "2025-01-01", "award_to": "2025-12-31", "execution_nuts": "ES412"}, "run"),
        ]
        for module, tool, args, operation in cases:
            with self.subTest(tool=tool):
                result, driver = self.call(module, tool, args, operation)
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "QUERY_FAILED")
                self.assertNotIn("secret-marker", json.dumps(result))
                driver.connect.assert_called_once()

    def test_complete_hash_still_requires_exact_value(self):
        args = {"dataset": "placsp_minor", "source_id": "fixture"}
        for invalid in ("a" * 63, "a" * 65, "A" * 64, "g" * 64):
            with self.subTest(invalid=invalid), self.assertRaises(query.RecoverableQueryError):
                query.shape("evidence", {**args, "version_sha256": invalid})
        full = "a" * 64
        self.assertEqual(query.shape("evidence", {**args, "version_sha256": full})["version_sha256"], full)
