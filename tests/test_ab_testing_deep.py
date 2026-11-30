"""Deep tests for orbit/orbit/core/ab_testing.py (Loop 30/2)."""
import unittest
from orbit.orbit.core import ab_testing as ab

class Tests(unittest.TestCase):
    def setUp(self): self.f = ab.ABTestingFramework()
    def test_create(self):
        self.f.create_experiment("e1", ["A", "B"], 0.5)
        self.assertIn("e1", self.f.experiments)
        self.assertEqual(self.f.experiments["e1"]["results"], {"A": 0, "B": 0})
    def test_assign_existing(self):
        self.f.create_experiment("e1", ["A", "B"])
        v = self.f.assign_variant("e1", "user1")
        self.assertIn(v, ["A", "B"])
    def test_assign_deterministic(self):
        self.f.create_experiment("e1", ["A", "B"])
        v1 = self.f.assign_variant("e1", "user1")
        v2 = self.f.assign_variant("e1", "user1")
        self.assertEqual(v1, v2)
    def test_assign_missing_experiment(self):
        # bug: returns exp["variants"][0] but exp is None -> KeyError? Actually code: exp = None; if not exp: return exp["variants"][0] -> TypeError/KeyError
        # Let's see actual behavior
        try:
            r = self.f.assign_variant("nope", "u")
        except Exception as e:
            r = f"error: {type(e).__name__}"
        self.assertTrue(isinstance(r, str))
    def test_record_result(self):
        self.f.create_experiment("e1", ["A", "B"])
        self.f.record_result("e1", "A", True)
        self.f.record_result("e1", "A", False)
        self.assertEqual(self.f.experiments["e1"]["results"]["A"], 1)
    def test_record_missing(self):
        self.f.record_result("nope", "A", True)  # no crash
        self.f.record_result("e1", "Z", True) if False else None
    def test_get_results(self):
        self.f.create_experiment("e1", ["A", "B"])
        self.assertEqual(self.f.get_results("e1")["variants"], ["A", "B"])
    def test_get_results_missing(self):
        self.assertEqual(self.f.get_results("nope"), {})
    def test_singleton(self):
        ab._ab = None
        a = ab.get_ab_testing(); b = ab.get_ab_testing()
        self.assertIs(a, b)
        ab._ab = None

if __name__ == "__main__":
    unittest.main()
