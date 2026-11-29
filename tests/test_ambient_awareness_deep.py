"""Deep tests for orbit/orbit/core/ambient_awareness.py (Loop 28/4)."""
import unittest
from unittest import mock
from orbit.orbit.core import ambient_awareness as aa

class Tests(unittest.TestCase):
    def test_no_modules(self):
        with mock.patch("orbit.orbit.core.proactive_context.get_proactive_context", side_effect=ImportError("no")):
            r = aa.situation()
        self.assertEqual(r["ambient"], "")
        self.assertEqual(r["suggestions"], [])
        self.assertFalse(r["offers_help"])

    def test_with_suggestions(self):
        ctx = mock.MagicMock()
        ctx.get_suggestions.return_value = ["s1", "s2", "s3", "s4", "s5", "s6"]
        with mock.patch("orbit.orbit.core.proactive_context.get_proactive_context", return_value=ctx):
            r = aa.situation()
        self.assertEqual(r["ambient"], "")
        self.assertEqual(len(r["suggestions"]), 5)
        self.assertTrue(r["offers_help"])

    def test_suggestions_not_list(self):
        ctx = mock.MagicMock()
        ctx.get_suggestions.return_value = "notalist"
        with mock.patch("orbit.orbit.core.proactive_context.get_proactive_context", return_value=ctx):
            r = aa.situation()
        self.assertEqual(r["suggestions"], [])
        self.assertTrue(r["offers_help"])

    def test_suggestions_exception(self):
        with mock.patch("orbit.orbit.core.proactive_context.get_proactive_context", side_effect=RuntimeError("boom")):
            r = aa.situation()
        self.assertEqual(r["ambient"], "")
        self.assertEqual(r["suggestions"], [])
        self.assertFalse(r["offers_help"])

if __name__ == "__main__":
    unittest.main()
