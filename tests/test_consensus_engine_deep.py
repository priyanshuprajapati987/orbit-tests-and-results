"""Deep tests for orbit/orbit/core/consensus_engine.py (Loop 31/2)."""
import unittest
from unittest import mock
from orbit.orbit.core import consensus_engine as ce

class Tests(unittest.TestCase):
    def test_majority(self):
        e = ce.ConsensusEngine([lambda p: "yes", lambda p: "yes", lambda p: "no"])
        r = e.query("q")
        self.assertEqual(r["answer"], "yes")
        self.assertEqual(r["consensus"], 0.67)
        self.assertEqual(len(r["responses"]), 3)
    def test_no_responses(self):
        e = ce.ConsensusEngine([lambda p: (_ for _ in ()).throw(Exception("boom"))])
        r = e.query("q")
        self.assertEqual(r, {"answer": None, "consensus": 0.0, "responses": []})
    def test_fallback_longest(self):
        e = ce.ConsensusEngine([lambda p: "short", lambda p: "a much longer response", lambda p: "mid"])
        r = e.query("q")
        self.assertEqual(r["answer"], "a much longer response")
        self.assertEqual(r["consensus"], 0.33)
    def test_provider_exception_logged(self):
        def bad(p):
            raise ValueError("x")
        e = ce.ConsensusEngine([bad, lambda p: "ok"])
        with mock.patch.object(ce, "logger") as lg:
            r = e.query("q")
        lg.warning.assert_called()
        self.assertEqual(r["answer"], "ok")
    def test_singleton_none(self):
        ce._engine = None
        e = ce.get_consensus_engine()
        self.assertIsInstance(e, ce.ConsensusEngine)
        ce._engine = None
    def test_singleton_with_providers(self):
        ce._engine = None
        e = ce.get_consensus_engine([lambda p: "x"])
        self.assertEqual(len(e.providers), 1)
        ce._engine = None

if __name__ == "__main__":
    unittest.main()
