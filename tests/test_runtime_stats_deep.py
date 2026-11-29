"""Deep tests for orbit/orbit/core/runtime_stats.py (Loop 28/1)."""
import unittest
from orbit.orbit.core import runtime_stats as rs

class Tests(unittest.TestCase):
    def setUp(self):
        # reset
        with rs._lock:
            rs._stats.clear()
    def test_set_get(self):
        rs.set_stat("k", 5)
        self.assertEqual(rs.get_stat("k"), 5)
    def test_default(self):
        self.assertEqual(rs.get_stat("missing", "d"), "d")
    def test_snapshot(self):
        rs.set_stat("a", 1)
        rs.set_stat("b", 2)
        snap = rs.snapshot()
        self.assertEqual(snap, {"a": 1, "b": 2})
        # copy
        snap["a"] = 999
        self.assertEqual(rs.get_stat("a"), 1)
    def test_key_str(self):
        rs.set_stat(123, "v")
        self.assertEqual(rs.get_stat("123"), "v")

if __name__ == "__main__":
    unittest.main()
