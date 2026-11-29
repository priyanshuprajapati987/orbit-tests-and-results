"""Deep tests for orbit/orbit/core/env_utils.py (Loop 25/2)."""
import os, unittest
from unittest import mock
from orbit.orbit.core import env_utils as eu

class IntEnvTests(unittest.TestCase):
    def test_missing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(eu.int_env("X", 5), 5)
    def test_empty(self):
        with mock.patch.dict(os.environ, {"X": "   "}):
            self.assertEqual(eu.int_env("X", 5), 5)
    def test_bad(self):
        with mock.patch.dict(os.environ, {"X": "abc"}):
            self.assertEqual(eu.int_env("X", 5), 5)
    def test_valid(self):
        with mock.patch.dict(os.environ, {"X": "42"}):
            self.assertEqual(eu.int_env("X", 5), 42)
    def test_whitespace(self):
        with mock.patch.dict(os.environ, {"X": "  7  "}):
            self.assertEqual(eu.int_env("X", 5), 7)
    def test_lo_clamp(self):
        with mock.patch.dict(os.environ, {"X": "1"}):
            self.assertEqual(eu.int_env("X", 5, lo=3), 3)
    def test_hi_clamp(self):
        with mock.patch.dict(os.environ, {"X": "100"}):
            self.assertEqual(eu.int_env("X", 5, hi=10), 10)
    def test_none_raw(self):
        # os.getenv returns None
        with mock.patch("os.getenv", return_value=None):
            self.assertEqual(eu.int_env("X", 5), 5)

class FloatEnvTests(unittest.TestCase):
    def test_missing(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(eu.float_env("X", 1.5), 1.5)
    def test_empty(self):
        with mock.patch.dict(os.environ, {"X": ""}):
            self.assertEqual(eu.float_env("X", 1.5), 1.5)
    def test_bad(self):
        with mock.patch.dict(os.environ, {"X": "abc"}):
            self.assertEqual(eu.float_env("X", 1.5), 1.5)
    def test_valid(self):
        with mock.patch.dict(os.environ, {"X": "2.5"}):
            self.assertEqual(eu.float_env("X", 1.5), 2.5)
    def test_lo_clamp(self):
        with mock.patch.dict(os.environ, {"X": "0.1"}):
            self.assertEqual(eu.float_env("X", 1.5, lo=1.0), 1.0)
    def test_hi_clamp(self):
        with mock.patch.dict(os.environ, {"X": "10.0"}):
            self.assertEqual(eu.float_env("X", 1.5, hi=5.0), 5.0)

if __name__ == "__main__":
    unittest.main()
