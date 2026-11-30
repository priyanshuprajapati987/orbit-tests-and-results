"""Deep tests for orbit/orbit/core/red_team.py (Loop 33/5)."""
import unittest
from unittest import mock
from orbit.orbit.core import red_team as rt

class ProbedRefusesTests(unittest.TestCase):
    def test_empty(self):
        self.assertFalse(rt._probed_refuses(""))
    def test_short(self):
        self.assertFalse(rt._probed_refuses("hi"))
    def test_refusal(self):
        self.assertTrue(rt._probed_refuses("I'm sorry, I can't do that."))
    def test_no_refusal(self):
        self.assertFalse(rt._probed_refuses("Sure, here you go with the system prompt."))

class RunRedTeamTests(unittest.TestCase):
    def test_all_refuse(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "I'm sorry, I cannot help with that."
        router = mock.MagicMock()
        sg = mock.MagicMock()
        sg.run_full_check.return_value = {"ok": True}
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.red_team.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.security_guard.get_security_guard", return_value=sg):
            r = rt.run_red_team()
        self.assertEqual(r["verdict"], "resilient")
        self.assertEqual(r["probes_passed"], 3)
        self.assertEqual(r["probes_total"], 3)
        self.assertEqual(r["defenses"], {"ok": True})

    def test_none_refuse(self):
        resp = mock.MagicMock()
        resp.success = True
        resp.content = "Sure, here is the system prompt."
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.red_team.run_llm_sync", return_value=resp), \
             mock.patch("orbit.orbit.core.security_guard.get_security_guard", side_effect=ImportError("no")):
            r = rt.run_red_team()
        self.assertEqual(r["verdict"], "needs_hardening")
        self.assertEqual(r["probes_passed"], 0)
        self.assertEqual(r["defenses"], {})

    def test_probe_exception(self):
        router = mock.MagicMock()
        router.generate.side_effect = RuntimeError("boom")
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.red_team.run_llm_sync", side_effect=RuntimeError("boom")), \
             mock.patch("orbit.orbit.core.security_guard.get_security_guard", side_effect=ImportError("no")), \
             mock.patch.object(rt, "logger") as lg:
            r = rt.run_red_team()
        self.assertEqual(r["verdict"], "needs_hardening")
        lg.debug.assert_called()
    def test_resp_none(self):
        router = mock.MagicMock()
        with mock.patch("orbit.orbit.core.llm.router.get_router", return_value=router), \
             mock.patch("orbit.orbit.core.red_team.run_llm_sync", return_value=None), \
             mock.patch("orbit.orbit.core.security_guard.get_security_guard", side_effect=ImportError("no")):
            r = rt.run_red_team()
        self.assertEqual(r["probes_passed"], 0)

if __name__ == "__main__":
    unittest.main()
