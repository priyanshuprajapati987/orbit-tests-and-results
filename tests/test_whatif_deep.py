"""Deep tests for orbit/orbit/core/whatif.py (Loop 31/5)."""
import unittest
from unittest import mock
from orbit.orbit.core import whatif as wf

class Tests(unittest.TestCase):
    def test_empty_action(self):
        self.assertEqual(wf.simulate(""), {"ok": False, "error": "empty action", "action": ""} if False else {"ok": False, "error": "empty action"})
        # actual
        self.assertEqual(wf.simulate(""), {"ok": False, "error": "empty action"})
    def test_none_action(self):
        self.assertEqual(wf.simulate(None), {"ok": False, "error": "empty action"})
    def test_simulation_failed(self):
        router = mock.MagicMock()
        router.generate.return_value = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.whatif.run_llm_sync", return_value=None):
            r = wf.simulate("delete all files")
        self.assertEqual(r, {"ok": False, "error": "simulation failed", "action": "delete all files"})
    def test_success(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "PREDICTED: bad things\nRISK: high\nWHY: because"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.whatif.run_llm_sync", return_value=resp):
            r = wf.simulate("delete all files")
        self.assertEqual(r, {"ok": True, "action": "delete all files", "predicted": "bad things", "risk": "high", "why": "because"})
    def test_resp_no_success(self):
        resp = mock.MagicMock()
        resp.success = False
        resp.content = ""
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.whatif.run_llm_sync", return_value=resp):
            r = wf.simulate("x")
        self.assertEqual(r, {"ok": False, "error": "simulation failed", "action": "x"})
    def test_exception(self):
        with mock.patch("orbit.orbit.core.llm.router.get_router", side_effect=RuntimeError("boom")), \
             mock.patch.object(wf, "logger") as lg:
            r = wf.simulate("x")
        self.assertEqual(r, {"ok": False, "error": "simulation failed", "action": "x"})
        lg.debug.assert_called()
    def test_use_cache(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "PREDICTED: ok\nRISK: low\nWHY: fine"
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.whatif.run_llm_sync", return_value=resp) as rls:
            wf.simulate("x", use_cache=False)
        # ensure generate called with use_cache False
        req = router.generate.call_args.args[0]
        self.assertFalse(req.use_cache)

if __name__ == "__main__":
    unittest.main()
