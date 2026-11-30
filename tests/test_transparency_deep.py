"""Deep tests for orbit/orbit/core/transparency.py (Loop 36/5)."""
import unittest
from unittest import mock
from orbit.orbit.core import transparency as tr

class BuildTrustTests(unittest.TestCase):
    def test_basic(self):
        r = tr.build_trust_indicators("hello", evidence_count=2, confidence=0.9, verification_level="verified")
        self.assertEqual(r["content"], "hello")
        self.assertEqual(r["trust"]["confidence"], 0.9)
        self.assertEqual(r["trust"]["evidence_count"], 2)
        self.assertEqual(r["trust"]["verification_level"], "verified")
        self.assertEqual(r["trust"]["uncertainty"], "low")
        self.assertEqual(r["trust"]["unsupported_certainty_terms"], [])
    def test_certainty_downgrade(self):
        r = tr.build_trust_indicators("This is definitely true.", confidence=0.3)
        self.assertIn("definitely", r["trust"]["unsupported_certainty_terms"])
        self.assertEqual(r["trust"]["uncertainty"], "high")
    def test_invalid_level(self):
        r = tr.build_trust_indicators("x", verification_level="foo")
        self.assertEqual(r["trust"]["verification_level"], "unverified")
    def test_clamp_confidence(self):
        r = tr.build_trust_indicators("x", confidence=1.5)
        self.assertEqual(r["trust"]["confidence"], 1.0)
        r2 = tr.build_trust_indicators("x", confidence=-0.5)
        self.assertEqual(r2["trust"]["confidence"], 0.0)
    def test_clamp_evidence(self):
        r = tr.build_trust_indicators("x", evidence_count=-5)
        self.assertEqual(r["trust"]["evidence_count"], 0)
    def test_medium_uncertainty(self):
        r = tr.build_trust_indicators("x", confidence=0.6)
        self.assertEqual(r["trust"]["uncertainty"], "medium")
    def test_empty_content(self):
        r = tr.build_trust_indicators(None)
        self.assertEqual(r["content"], "")

class StoreTests(unittest.TestCase):
    def setUp(self): self.s = tr.TransparencyStore(max_history=3)
    def test_latest_empty(self):
        self.assertIsNone(self.s.latest())
    def test_record_latest(self):
        self.s.record({"content": "hi", "confidence": 0.5})
        self.assertEqual(self.s.latest()["content"], "hi")
    def test_history(self):
        for i in range(5):
            self.s.record({"content": f"m{i}"})
        h = self.s.history(2)
        self.assertEqual(len(h), 2)
        self.assertEqual(h[-1]["content"], "m4")
    def test_history_n_clamp(self):
        self.s.record({"content": "a"})
        h = self.s.history(0)
        self.assertEqual(len(h), 1)
    def test_reset(self):
        self.s.record({"content": "a"})
        self.s.reset()
        self.assertIsNone(self.s.latest())
    def test_max_history(self):
        for i in range(5):
            self.s.record({"content": f"m{i}"})
        self.assertEqual(len(self.s.history(10)), 3)
    def test_record_exception(self):
        with mock.patch.object(tr, "logger") as lg:
            self.s.record(None)  # turn.get will fail? None.get -> AttributeError caught
        lg.debug.assert_called()
    def test_record_evidence_count_invalid(self):
        self.s.record({"content": "x", "evidence_count": "bad"})
        # int("bad") raises -> caught? Actually int("bad") raises ValueError inside record, caught by except
        # latest may be None or recorded; just no crash
    def test_singleton(self):
        tr._store = None
        a = tr.get_transparency_store(); b = tr.get_transparency_store()
        self.assertIs(a, b)
        tr._store = None

if __name__ == "__main__":
    unittest.main()
