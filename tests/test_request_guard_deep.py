"""Deep tests for orbit/orbit/core/request_guard.py (Loop 37/1)."""
import unittest
from unittest import mock
from orbit.orbit.core import request_guard as rg

class Tests(unittest.TestCase):
    def setUp(self): self.g = rg.RequestGuard(max_body_bytes=100)
    def test_max_body(self):
        self.assertEqual(self.g.max_body_bytes, 100)
    def test_validate_none(self):
        self.assertIsNone(self.g.validate_body_size(None))
    def test_validate_ok(self):
        self.assertIsNone(self.g.validate_body_size(50))
    def test_validate_too_large(self):
        self.assertIn("too large", self.g.validate_body_size(200))
    def test_validate_invalid(self):
        self.assertEqual(self.g.validate_body_size("abc"), "Invalid Content-Length header")
    def test_validate_stats(self):
        self.g.validate_body_size(50)
        self.g.validate_body_size(200)
        self.assertEqual(self.g.get_stats()["checked"], 2)
        self.assertEqual(self.g.get_stats()["rejected"], 1)
    def test_depth_ok(self):
        self.assertIsNone(self.g.validate_json_depth({"a": 1}))
    def test_depth_too_deep(self):
        obj = 1
        for _ in range(12):
            obj = {"a": obj}
        self.assertIn("nesting too deep", self.g.validate_json_depth(obj))
    def test_dict_too_large(self):
        obj = {str(i): i for i in range(1001)}
        self.assertIn("dict too large", self.g.validate_json_depth(obj))
    def test_list_too_large(self):
        obj = list(range(1001))
        self.assertIn("list too large", self.g.validate_json_depth(obj))
    def test_str_too_long(self):
        obj = "a" * 100001
        self.assertIn("too long", self.g.validate_json_depth(obj))
    def test_nested_list(self):
        self.assertIsNone(self.g.validate_json_depth([[1, 2], [3]]))
    def test_singleton(self):
        rg._singleton = None
        a = rg.get_request_guard(); b = rg.get_request_guard()
        self.assertIs(a, b)
        rg._singleton = None
    def test_default_max(self):
        with mock.patch("orbit.orbit.core.request_guard.int_env", return_value=500):
            g = rg.RequestGuard()
        self.assertEqual(g.max_body_bytes, 500)

if __name__ == "__main__":
    unittest.main()
