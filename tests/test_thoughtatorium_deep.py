"""Deep tests for orbit/orbit/core/thoughtatorium.py (Loop 32/1)."""
import unittest
from unittest import mock
from orbit.orbit.core import thoughtatorium as th

class Tests(unittest.TestCase):
    def test_not_enough_material(self):
        with mock.patch("orbit.orbit.core.companion_memory.get_companion_memory", side_effect=ImportError("no")), \
             mock.patch("orbit.orbit.core.dream_synthesis._gather_fragments", side_effect=ImportError("no")):
            r = th.spark()
        self.assertEqual(r, {"ok": False, "error": "not enough material yet - share more first"})

    def test_success(self):
        cm = mock.MagicMock()
        cm.timeline.return_value = [{"text": "f1"}, {"text": "f2"}, {"text": "f3"}]
        ds = mock.MagicMock()
        ds._gather_fragments.return_value = ["f4"]
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "insight text"
        router = mock.MagicMock()
        # patch imports inside function: companion_memory and dream_synthesis
        with mock.patch("orbit.orbit.core.companion_memory.get_companion_memory", return_value=cm), \
             mock.patch("orbit.orbit.core.dream_synthesis._gather_fragments", return_value=["f4"]), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.thoughtatorium.run_llm_sync", return_value=resp):
            r = th.spark()
        self.assertEqual(r["ok"], True)
        self.assertEqual(r["insight"], "insight text")
        self.assertEqual(len(r["seeds"]), 2)

    def test_insight_failed(self):
        cm = mock.MagicMock()
        cm.timeline.return_value = [{"text": "f1"}, {"text": "f2"}]
        resp = mock.MagicMock()
        resp.success = False
        resp.content = ""
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.companion_memory.get_companion_memory", return_value=cm), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.thoughtatorium.run_llm_sync", return_value=resp):
            r = th.spark()
        self.assertEqual(r, {"ok": False, "error": "insight failed"})

    def test_exception(self):
        cm = mock.MagicMock()
        cm.timeline.return_value = [{"text": "f1"}, {"text": "f2"}]
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.companion_memory.get_companion_memory", return_value=cm), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.thoughtatorium.run_llm_sync", side_effect=RuntimeError("boom")), \
             mock.patch.object(th, "logger") as lg:
            r = th.spark()
        self.assertEqual(r, {"ok": False, "error": "insight failed"})
        lg.debug.assert_called()

    def test_use_cache(self):
        cm = mock.MagicMock()
        cm.timeline.return_value = [{"text": "f1"}, {"text": "f2"}]
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "insight"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.companion_memory.get_companion_memory", return_value=cm), \
             mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.thoughtatorium.run_llm_sync", return_value=resp) as rls:
            th.spark(use_cache=False)
        req = router.generate.call_args.args[0]
        self.assertFalse(req.use_cache)

if __name__ == "__main__":
    unittest.main()
