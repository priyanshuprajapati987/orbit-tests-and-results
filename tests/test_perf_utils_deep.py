"""Deep tests for orbit/orbit/core/perf_utils.py (Loop 32/3)."""
import time, unittest
from orbit.orbit.core import perf_utils as pu

class LRUCacheTests(unittest.TestCase):
    def test_get_miss(self):
        c = pu.LRUCache(2)
        self.assertIsNone(c.get("x"))
    def test_set_get(self):
        c = pu.LRUCache(2)
        c.set("a", 1)
        self.assertEqual(c.get("a"), 1)
    def test_set_existing_moves(self):
        c = pu.LRUCache(2)
        c.set("a", 1)
        c.set("a", 2)
        self.assertEqual(c.get("a"), 2)

    def test_evict(self):
        c = pu.LRUCache(2)
        c.set("a", 1); c.set("b", 2); c.set("c", 3)
        self.assertIsNone(c.get("a"))
        self.assertEqual(c.get("b"), 2)
        self.assertEqual(c.get("c"), 3)
    def test_move_to_end(self):
        c = pu.LRUCache(2)
        c.set("a", 1); c.set("b", 2)
        c.get("a")  # moves a to end
        c.set("c", 3)  # evicts b
        self.assertIsNone(c.get("b"))
        self.assertEqual(c.get("a"), 1)

class TimedTests(unittest.TestCase):
    def test(self):
        @pu.timed
        def f(x):
            return x + 1
        result, elapsed = f(5)
        self.assertEqual(result, 6)
        self.assertGreaterEqual(elapsed, 0)

class MemoizeTests(unittest.TestCase):
    def test_cached(self):
        calls = {"n": 0}
        @pu.memoize(maxsize=2)
        def f(x):
            calls["n"] += 1
            return x * 2
        self.assertEqual(f(3), 6)
        self.assertEqual(f(3), 6)
        self.assertEqual(calls["n"], 1)
    def test_kwargs(self):
        calls = {"n": 0}
        @pu.memoize()
        def f(x, y=1):
            calls["n"] += 1
            return x + y
        self.assertEqual(f(1, y=2), 3)
        self.assertEqual(f(1, y=2), 3)
        self.assertEqual(calls["n"], 1)

if __name__ == "__main__":
    unittest.main()
