"""Deep tests for orbit/orbit/core/config_validator.py (Loop 42/4)."""
import os, unittest
from unittest import mock
from unittest import mock
from orbit.orbit.core import config_validator as cv

class ValidationResultTests(unittest.TestCase):
    def test(self):
        r = cv.ValidationResult()
        self.assertTrue(r.is_valid())
        r.errors.append("e")
        self.assertFalse(r.is_valid())

class ValidateApiKeyTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(cv.validate_api_key("K", None), "K: not set")
        self.assertEqual(cv.validate_api_key("K", ""), "K: not set")
    def test_placeholder(self):
        self.assertEqual(cv.validate_api_key("K", "your_gemini_key", ("your_gemini",)), "K: appears to be a placeholder value")
    def test_ok(self):
        self.assertIsNone(cv.validate_api_key("K", "realkey", ("your_gemini",)))

class ValidatePathTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(cv.validate_path("P", None), "P: not set")
        self.assertEqual(cv.validate_path("P", ""), "P: not set")
    def test_must_exist(self):
        self.assertEqual(cv.validate_path("P", "/nope/xyz", must_exist=True), "P: path does not exist: /nope/xyz")
    def test_ok(self):
        self.assertIsNone(cv.validate_path("P", "/tmp", must_exist=False))

class ValidateUrlTests(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(cv.validate_url("U", None), "U: not set")
        self.assertEqual(cv.validate_url("U", ""), "U: not set")
    def test_invalid(self):
        self.assertEqual(cv.validate_url("U", "ftp://x"), "U: invalid URL format: ftp://x")
    def test_ok(self):
        self.assertIsNone(cv.validate_url("U", "http://x"))
        self.assertIsNone(cv.validate_url("U", "https://x"))

class ValidatePortTests(unittest.TestCase):
    def test_missing(self):
        self.assertIsNone(cv.validate_port("P", None))
        self.assertIsNone(cv.validate_port("P", ""))
    def test_valid(self):
        self.assertIsNone(cv.validate_port("P", "8080"))
    def test_out_of_range(self):
        self.assertEqual(cv.validate_port("P", "0"), "P: port out of range (1-65535): 0")
        self.assertEqual(cv.validate_port("P", "70000"), "P: port out of range (1-65535): 70000")
    def test_bad(self):
        self.assertEqual(cv.validate_port("P", "abc"), "P: not a valid integer: abc")

class ValidateAllTests(unittest.TestCase):
    def test_runs(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            r = cv.validate_all()
        self.assertIsInstance(r, cv.ValidationResult)
        # should have warnings for missing optional stuff
        self.assertGreater(len(r.warnings), 0)

class LogValidationTests(unittest.TestCase):
    def test_errors(self):
        r = cv.ValidationResult()
        r.errors.append("e1")
        r.warnings.append("w1")
        r.info.append("i1")
        with mock.patch.object(cv, "logger") as lg:
            cv.log_validation(r)
        lg.error.assert_called()
        lg.info.assert_called()
    def test_warnings_only(self):
        r = cv.ValidationResult()
        r.warnings.append("w1")
        with mock.patch.object(cv, "logger") as lg:
            cv.log_validation(r)
        lg.info.assert_called()
    def test_pass(self):
        r = cv.ValidationResult()
        with mock.patch.object(cv, "logger") as lg:
            cv.log_validation(r)
        lg.info.assert_called()

if __name__ == "__main__":
    unittest.main()
