"""Deep tests for orbit/orbit/core/digital_twin.py (Loop 31/4)."""
import unittest
from unittest import mock
from orbit.orbit.core import digital_twin as dt

class Tests(unittest.TestCase):
    def test_no_modules(self):
        with mock.patch("builtins.__import__", side_effect=ImportError("no")):
            t = dt.build_twin()
        self.assertEqual(t, {"preferences": [], "agents": [], "relationships": [], "notes": ""})
    def test_with_personalization_str(self):
        pers = mock.MagicMock()
        pers.build_personalization_context.return_value = "note text"
        rt = mock.MagicMock()
        rt.list_people.return_value = []
        with mock.patch.dict("sys.modules", {"orbit.orbit.core.personalization": pers, "orbit.orbit.core.relationship_tracker": rt}):
            # need attributes accessible via 'from . import personalization'
            import sys
            sys.modules["orbit.orbit.core"].personalization = pers
            sys.modules["orbit.orbit.core"].relationship_tracker = rt
            t = dt.build_twin()
        self.assertEqual(t["notes"], "note text")
        # cleanup
        try:
            del sys.modules["orbit.orbit.core"].personalization
            del sys.modules["orbit.orbit.core"].relationship_tracker
        except Exception:
            pass
    def test_with_personalization_dict(self):
        import types, sys
        pers = types.SimpleNamespace()
        pers.build_personalization_context = lambda: {"preferences": ["p1", "p2"], "agents": ["a1"], "notes": "n"}
        rt = types.SimpleNamespace()
        rt.list_people = lambda: [{"name": "Alice"}]
        sys.modules["orbit.orbit.core"].personalization = pers
        sys.modules["orbit.orbit.core"].relationship_tracker = rt
        try:
            t = dt.build_twin()
            self.assertEqual(t["preferences"], ["p1", "p2"])
            self.assertEqual(t["agents"], ["a1"])
            self.assertEqual(t["notes"], "n")
            self.assertEqual(t["relationships"], ["Alice"])
        finally:
            del sys.modules["orbit.orbit.core"].personalization
            del sys.modules["orbit.orbit.core"].relationship_tracker

    def test_twin_summary(self):
        with mock.patch.object(dt, "build_twin", return_value={"preferences": ["p1"], "agents": ["a1"], "relationships": ["r1"], "notes": "n"}):
            s = dt.twin_summary()
        self.assertIn("You (digital twin):", s)
        self.assertIn("Prefers: p1", s)
        self.assertIn("Often uses: a1", s)
        self.assertIn("Knows: r1", s)
        self.assertIn("n", s)
    def test_twin_summary_empty(self):
        with mock.patch.object(dt, "build_twin", return_value={"preferences": [], "agents": [], "relationships": [], "notes": ""}):
            s = dt.twin_summary()
        self.assertEqual(s, "You (digital twin):")

if __name__ == "__main__":
    unittest.main()
