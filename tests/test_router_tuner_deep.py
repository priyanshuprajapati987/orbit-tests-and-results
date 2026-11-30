"""Deep tests for orbit/orbit/core/router_tuner.py (Loop 33/2)."""
import unittest
from orbit.orbit.core import router_tuner as rt

class ScoreTests(unittest.TestCase):
    def test_failure(self):
        self.assertEqual(rt._score(100, False), 0.0)
    def test_fast(self):
        self.assertAlmostEqual(rt._score(500, True), 1.0)
    def test_slow(self):
        self.assertAlmostEqual(rt._score(5000, True), 0.1)
    def test_floor(self):
        self.assertEqual(rt._score(100000, True), 0.05)
    def test_cap(self):
        self.assertEqual(rt._score(1, True), 1.0)

class Tests(unittest.TestCase):
    def setUp(self): self.t = rt.RouterTuner()
    def test_record_empty(self):
        self.t.record("", "p", 100, True)
        self.t.record("q", "", 100, True)
        self.assertEqual(self.t.stats(), {})
    def test_record(self):
        self.t.record("q", "p", 500, True)
        s = self.t.stats()
        self.assertIn("q", s)
        self.assertIn("p", s["q"])
        self.assertEqual(s["q"]["p"]["calls"], 1)
    def test_optimize_empty(self):
        self.assertEqual(self.t.optimize_chain("q", []), [])
    def test_optimize_unseen(self):
        chain = [("p1", "m1"), ("p2", "m2")]
        r = self.t.optimize_chain("q", chain)
        self.assertEqual(len(r), 2)
    def test_optimize_orders_by_score(self):
        self.t.record("q", "p2", 100, True)
        chain = [("p1", "m1"), ("p2", "m2")]
        r = self.t.optimize_chain("q", chain)
        self.assertEqual(r[0], ("p1", "m1"))
    def test_stats(self):
        self.t.record("q", "p", 500, True)
        self.t.record("q", "p", 500, False)
        s = self.t.stats()["q"]["p"]
        self.assertEqual(s["calls"], 2)
    def test_reset(self):
        self.t.record("q", "p", 500, True)
        self.t.reset()
        self.assertEqual(self.t.stats(), {})
    def test_singleton(self):
        self.assertIs(rt.get_router_tuner(), rt._instance)

if __name__ == "__main__":
    unittest.main()
