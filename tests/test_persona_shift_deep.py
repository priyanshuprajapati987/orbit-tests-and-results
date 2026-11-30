"""Deep tests for orbit/orbit/core/persona_shift.py (Loop 34/4)."""
import unittest
from unittest import mock
from orbit.orbit.core import persona_shift as ps

class StyleTests(unittest.TestCase):
    def test_known(self):
        self.assertIn("Formal", ps._style_for("boss"))
        self.assertIn("Casual", ps._style_for("friend"))
    def test_unknown(self):
        self.assertEqual(ps._style_for("xyz"), ps.ROLE_STYLES["generic"])
    def test_none(self):
        self.assertEqual(ps._style_for(None), ps.ROLE_STYLES["generic"])
    def test_case(self):
        self.assertEqual(ps._style_for("  BOSS "), ps.ROLE_STYLES["boss"])

class RewriteTests(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(ps.rewrite("", "boss"), {"error": "provide non-empty 'text'", "rewritten": None})
        self.assertEqual(ps.rewrite("   ", "boss"), {"error": "provide non-empty 'text'", "rewritten": None})
    def test_success(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "rewritten text"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest") as LR, \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.persona_shift.run_llm_sync", return_value=resp):
            r = ps.rewrite("hello", "boss", relationship_context="ctx")
        self.assertEqual(r, {"rewritten": "rewritten text", "recipient": "boss", "style": ps.ROLE_STYLES["boss"]})
    def test_no_success(self):
        resp = mock.MagicMock()
        resp.success = False
        resp.content = ""
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest"), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.persona_shift.run_llm_sync", return_value=resp):
            r = ps.rewrite("hello", "friend")
        self.assertEqual(r["error"], "local model unavailable")
        self.assertIsNone(r["rewritten"])
    def test_exception(self):
        with mock.patch("orbit.orbit.core.llm.router.LLMRequest"), \
             mock.patch("orbit.orbit.core.llm.router.get_router", side_effect=RuntimeError("boom")), \
             mock.patch.object(ps, "logger") as lg:
            r = ps.rewrite("hello", "boss")
        self.assertEqual(r["error"], "local model unavailable")
        lg.warning.assert_called()

class RewriteForNameTests(unittest.TestCase):
    def test_with_rel(self):
        rt = mock.MagicMock()
        rt.get.return_value = {"notes": "likes coffee", "type": "colleague"}
        with mock.patch("orbit.orbit.core.relationship_tracker.get_relationship_tracker", return_value=rt), \
             mock.patch("orbit.orbit.core.persona_shift.rewrite", return_value={"rewritten": "x", "recipient": "Alice", "style": "s"}) as rw:
            r = ps.rewrite_for_name("hi", "Alice")
        rw.assert_called_once()
        ctx = rw.call_args.kwargs.get("relationship_context")
        self.assertIn("Alice", ctx)
        self.assertIn("likes coffee", ctx)
    def test_no_rel(self):
        rt = mock.MagicMock()
        rt.get.return_value = None
        with mock.patch("orbit.orbit.core.relationship_tracker.get_relationship_tracker", return_value=rt), \
             mock.patch("orbit.orbit.core.persona_shift.rewrite", return_value={"rewritten": "x", "recipient": "Alice", "style": "s"}) as rw:
            ps.rewrite_for_name("hi", "Alice")
        ctx = rw.call_args.kwargs.get("relationship_context")
        self.assertIsNone(ctx)
    def test_tracker_exception(self):
        with mock.patch("orbit.orbit.core.relationship_tracker.get_relationship_tracker", side_effect=RuntimeError("boom")), \
             mock.patch("orbit.orbit.core.persona_shift.rewrite", return_value={"rewritten": "x", "recipient": "Alice", "style": "s"}) as rw:
            ps.rewrite_for_name("hi", "Alice")
        ctx = rw.call_args.kwargs.get("relationship_context")
        self.assertIsNone(ctx)

if __name__ == "__main__":
    unittest.main()
