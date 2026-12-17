"""The deploy script's retry, tested without touching an account."""
from __future__ import annotations

import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("fogline_deploy", os.path.join(ROOT, "deploy", "deploy.py"))
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)


class FakeError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.response = {"Error": {"Code": code, "Message": message}}


class FlakyLambda:
    """Raises the IAM-propagation error a few times, then behaves."""

    def __init__(self, failures, code="InvalidParameterValueException",
                 message="The role defined for the function cannot be assumed by Lambda."):
        self.failures = failures
        self.calls = 0
        self.code = code
        self.message = message

    def create_function(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            raise FakeError(self.code, self.message)
        return {"FunctionArn": "arn:aws:lambda:test:function:fogline"}


class TestCreateRetry(unittest.TestCase):
    def setUp(self):
        self._sleep = deploy.time.sleep
        deploy.time.sleep = lambda _s: None

    def tearDown(self):
        deploy.time.sleep = self._sleep

    def test_retries_until_the_role_is_assumable(self):
        lam = FlakyLambda(failures=3)
        out = deploy.create_function_with_retry(lam, FunctionName="fogline", Timeout=60)
        self.assertEqual(out["FunctionArn"], "arn:aws:lambda:test:function:fogline")
        self.assertEqual(lam.calls, 4)

    def test_gives_up_after_the_deadline(self):
        lam = FlakyLambda(failures=999)
        with self.assertRaises(FakeError):
            deploy.create_function_with_retry(lam, timeout_s=0.001, FunctionName="fogline")
        self.assertGreaterEqual(lam.calls, 1)

    def test_other_errors_are_not_retried(self):
        lam = FlakyLambda(failures=5, code="AccessDeniedException", message="not authorized")
        with self.assertRaises(FakeError):
            deploy.create_function_with_retry(lam, FunctionName="fogline")
        self.assertEqual(lam.calls, 1)

    def test_dry_run_creates_nothing(self):
        argv = ["deploy.py", "--dry-run"]
        original = deploy.sys.argv
        deploy.sys.argv = argv
        try:
            self.assertEqual(deploy.main(), 0)
        finally:
            deploy.sys.argv = original


if __name__ == "__main__":
    unittest.main()
